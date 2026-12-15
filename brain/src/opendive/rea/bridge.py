"""Runtime wrapper around morluto/rea (`rea-agents`) CLI & Windows native UI."""
from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import sys
from pathlib import Path
from typing import Any, Awaitable, Callable

from ..config import ReaConfig
from .models import ReaAppInspection, ReaAvailability, ReaUiNode, ReaUiSnapshot

ReaRunner = Callable[[list[str], float], Awaitable[tuple[int, str, str]]]


async def _default_runner(cmd: list[str], timeout_s: float) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return 124, "", f"REA command timed out after {timeout_s:.1f}s"
    return (
        proc.returncode if proc.returncode is not None else 1,
        out_b.decode("utf-8", errors="replace"),
        err_b.decode("utf-8", errors="replace"),
    )


def _extract_json(stdout: str) -> dict[str, Any]:
    text = (stdout or "").strip()
    if not text:
        raise ValueError("empty REA output")
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    # Handle cases where REA prints diagnostic text before JSON payload.
    for idx, ch in enumerate(text):
        if ch == "{":
            try:
                parsed = json.loads(text[idx:])
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                continue
    raise ValueError("REA did not return a JSON object")


class ReaBridge:
    """Bounded, read-only bridge to `morluto/rea` (`rea-agents`) with graceful fallback."""

    def __init__(
        self,
        config: ReaConfig | None = None,
        *,
        runner: ReaRunner | None = None,
        which: Callable[[str], str | None] | None = None,
        platform: str | None = None,
    ) -> None:
        self.config = config or ReaConfig()
        self._runner = runner or _default_runner
        self._which = which or shutil.which
        self._platform = platform or sys.platform

    def resolve_command(self) -> list[str]:
        if not self.config.enabled:
            return []
        configured = (self.config.command or os.environ.get("REA_COMMAND", "")).strip()
        if configured:
            parts = shlex.split(configured, posix=(os.name != "nt"))
            if parts:
                exe = parts[0]
                if exe.endswith(".mjs") or exe.endswith(".js"):
                    node = self._which("node")
                    return [node, *parts] if node else parts
                return parts

        for name in ("rea", "rea-agents"):
            found = self._which(name)
            if found:
                return [found]

        if self.config.allow_npx:
            npx = self._which("npx")
            if npx:
                return [npx, "-y", "rea-agents@latest"]
        return []

    async def _run_json(self, subargs: list[str]) -> tuple[bool, dict[str, Any], str]:
        base = self.resolve_command()
        if not base:
            return False, {}, "rea / rea-agents CLI not found on PATH"
        cmd = [*base, *subargs]
        code, stdout, stderr = await self._runner(cmd, self.config.timeout_s)
        if stdout.strip():
            try:
                data = _extract_json(stdout)
                return code == 0, data, stderr.strip()
            except ValueError as exc:
                if code == 0:
                    return False, {}, str(exc)
        return False, {}, stderr.strip() or f"REA exited with status {code}"

    async def check_availability(self) -> ReaAvailability:
        base = self.resolve_command()
        if not base:
            return ReaAvailability(
                available=False,
                command=[],
                windows_native_ui=False,
                reason="rea / rea-agents CLI not installed (OpenDive uses built-in Windows UIAutomation fallback).",
            )

        code, ver_out, ver_err = await self._run_text([*base, "--version"])
        version = ver_out.strip().splitlines()[0] if code == 0 and ver_out.strip() else None

        ok, doc, err = await self._run_json([*[], "doctor", "--json"])
        windows_native_ui = False
        if doc:
            windows_native = doc.get("windowsNative") or doc.get("windows_native") or {}
            if isinstance(windows_native, dict):
                windows_native_ui = bool(
                    windows_native.get("nativeUi")
                    or windows_native.get("available")
                    or windows_native.get("healthy")
                )
            elif self._platform == "win32" and bool(doc.get("healthy")):
                windows_native_ui = True
        if version or ok or doc:
            return ReaAvailability(
                available=True,
                command=base,
                version=version or doc.get("version"),
                windows_native_ui=windows_native_ui,
                reason="" if ok else err,
            )
        return ReaAvailability(
            available=False,
            command=base,
            reason=err or ver_err or "REA invocation failed",
        )

    async def _run_text(self, cmd: list[str]) -> tuple[int, str, str]:
        return await self._runner(cmd, min(self.config.timeout_s, 10.0))

    async def inspect_desktop_application(self, target_path: str) -> ReaAppInspection:
        path_str = str(Path(target_path))
        ok, data, err = await self._run_json(
            ["inspect-desktop-application", path_str, "--detail", "complete", "--json"]
        )
        if not data:
            return ReaAppInspection(
                ok=False,
                target_path=path_str,
                kind="desktop",
                error=err or "Unable to inspect desktop application via REA",
            )

        norm = data.get("normalized_result") if isinstance(data.get("normalized_result"), dict) else data
        candidates = norm.get("candidates") if isinstance(norm.get("candidates"), list) else []
        components = norm.get("components") if isinstance(norm.get("components"), list) else []
        files = norm.get("files") if isinstance(norm.get("files"), list) else []
        next_probes = norm.get("next_probes") if isinstance(norm.get("next_probes"), list) else []
        families = [
            str(c.get("family"))
            for c in candidates
            if isinstance(c, dict) and c.get("family")
        ]
        summary = (
            f"Detected {', '.join(families)} ({len(components)} components, {len(files)} files)"
            if families
            else f"Inspected {path_str} ({len(files)} files)"
        )
        return ReaAppInspection(
            ok=ok or bool(candidates or files),
            target_path=path_str,
            kind="desktop",
            families=families,
            candidates=candidates,
            components=components,
            files_count=len(files),
            next_probes=next_probes,
            summary=summary,
            error=None if ok else (err or None),
            raw=data,
        )

    async def analyze_javascript_application(self, target_path: str) -> ReaAppInspection:
        path_str = str(Path(target_path))
        ok, data, err = await self._run_json(
            ["analyze-javascript-application", path_str, "--detail", "summary", "--json"]
        )
        if not data:
            return ReaAppInspection(
                ok=False,
                target_path=path_str,
                kind="javascript",
                error=err or "Unable to analyze JavaScript/Electron application via REA",
            )
        norm = data.get("normalized_result") if isinstance(data.get("normalized_result"), dict) else data
        modules = norm.get("modules") if isinstance(norm.get("modules"), list) else []
        routes = norm.get("routes") if isinstance(norm.get("routes"), list) else []
        return ReaAppInspection(
            ok=ok or bool(modules or routes),
            target_path=path_str,
            kind="javascript",
            families=["Electron/JavaScript"],
            components=routes,
            files_count=len(modules),
            summary=f"Analyzed JS/Electron bundle: {len(modules)} modules, {len(routes)} routes",
            error=None if ok else (err or None),
            raw=data,
        )

    async def inspect_managed_artifact(self, target_path: str) -> ReaAppInspection:
        path_str = str(Path(target_path))
        ok, data, err = await self._run_json(["inspect-managed-artifact", path_str, "--json"])
        if not data:
            return ReaAppInspection(
                ok=False,
                target_path=path_str,
                kind="managed",
                error=err or "Unable to inspect .NET/WPF managed artifact via REA",
            )
        norm = data.get("normalized_result") if isinstance(data.get("normalized_result"), dict) else data
        types = norm.get("types") if isinstance(norm.get("types"), list) else []
        return ReaAppInspection(
            ok=ok or bool(types),
            target_path=path_str,
            kind="managed",
            families=[".NET/Managed"],
            components=types[:50],
            files_count=len(types),
            summary=f"Inspected .NET managed assembly: {len(types)} metadata types",
            error=None if ok else (err or None),
            raw=data,
        )

    async def observe_native_ui(
        self,
        *,
        pid: int = 0,
        window_id: int = 0,
        executable: str | None = None,
        screenshot: bool = False,
        accessibility: bool = True,
        max_nodes: int = 300,
        action: dict[str, Any] | None = None,
    ) -> ReaUiSnapshot:
        if self._platform != "win32" and not (self.config.command or os.environ.get("REA_COMMAND")):
            return ReaUiSnapshot(
                ok=False,
                pid=pid,
                window_id=window_id,
                error_code="platform-unsupported",
                error_message="REA Windows native UI requires Windows x64; using built-in UIAutomation fallback.",
                fallback_recommended=True,
            )

        args = ["observe-native-ui", "--json", "--max-nodes", str(max_nodes)]
        if pid > 0:
            args.extend(["--pid", str(pid)])
        if window_id > 0:
            args.extend(["--window-id", str(window_id)])
        if executable:
            args.extend(["--executable", executable])
        if not screenshot:
            args.append("--no-screenshot")
        if not accessibility:
            args.append("--no-accessibility")
        if action:
            args.extend(["--action", json.dumps(action)])

        ok, data, err = await self._run_json(args)
        if not data:
            return ReaUiSnapshot(
                ok=False,
                pid=pid,
                window_id=window_id,
                error_code="rea-unavailable",
                error_message=err or "REA observe-native-ui unavailable",
                fallback_recommended=True,
            )

        if data.get("ok") is False:
            return ReaUiSnapshot(
                ok=False,
                pid=pid,
                window_id=window_id,
                error_code=str(data.get("code", "capture-failed")),
                error_message=str(data.get("message", err or "Native UI observation failed")),
                fallback_recommended=True,
            )

        snap = data.get("result") if isinstance(data.get("result"), dict) else data
        raw_nodes = snap.get("nodes") if isinstance(snap.get("nodes"), list) else []
        nodes = [ReaUiNode.from_raw(n) for n in raw_nodes if isinstance(n, dict)]
        shot = snap.get("screenshot") if isinstance(snap.get("screenshot"), dict) else None
        gaps = [str(g) for g in snap.get("gaps", [])] if isinstance(snap.get("gaps"), list) else []
        return ReaUiSnapshot(
            ok=ok or bool(nodes),
            pid=int(snap.get("pid", pid)),
            window_id=int(snap.get("windowId", snap.get("window_id", window_id))),
            title=snap.get("title"),
            nodes=nodes,
            screenshot_base64=shot.get("base64") if shot else None,
            gaps=gaps,
            fallback_recommended=False,
        )
