"""Subscription CLI AI providers: Claude Code, Codex, Antigravity (agy), OpenCode, Gemini CLI."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Awaitable, Callable

from .base import Message, Provider, ProviderError

CLI_EXECUTABLES: dict[str, tuple[str, ...]] = {
    "cli-claude": ("claude",),
    "cli-codex": ("codex",),
    "cli-agy": ("agy",),
    "cli-opencode": ("opencode",),
    "cli-gemini": ("gemini",),
}

CliRunner = Callable[[list[str], str, float], Awaitable[tuple[int, str, str]]]


async def _default_cli_runner(cmd: list[str], stdin_text: str, timeout_s: float) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out_b, err_b = await asyncio.wait_for(
            proc.communicate(input=stdin_text.encode("utf-8")),
            timeout=timeout_s,
        )
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise ProviderError(f"CLI provider {cmd[0]} timed out after {timeout_s:.1f}s")
    return (
        proc.returncode if proc.returncode is not None else 1,
        out_b.decode("utf-8", errors="replace"),
        err_b.decode("utf-8", errors="replace"),
    )


def resolve_cli_executable(
    vendor: str,
    *,
    which: Callable[[str], str | None] | None = None,
    extra_dirs: list[Path] | None = None,
) -> str | None:
    names = CLI_EXECUTABLES.get(vendor, ())
    if not names:
        return None
    finder = which or shutil.which

    search_dirs: list[Path] = list(extra_dirs or [])
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        localapp = os.environ.get("LOCALAPPDATA")
        userprofile = os.environ.get("USERPROFILE")
        if appdata:
            search_dirs.append(Path(appdata) / "npm")
        if localapp:
            search_dirs.append(Path(localapp) / "Programs")
        if userprofile:
            search_dirs.extend(
                [
                    Path(userprofile) / ".local" / "bin",
                    Path(userprofile) / ".opencode" / "bin",
                ]
            )
    else:
        search_dirs.extend(
            [
                Path.home() / ".local" / "bin",
                Path.home() / ".opencode" / "bin",
                Path("/opt/antigravity/bin"),
            ]
        )

    path_env = os.environ.get("PATH", "")
    extra_path = os.pathsep.join([path_env, *(str(d) for d in search_dirs if d.is_dir())])
    for candidate in names:
        found = finder(candidate, path=extra_path) if finder is shutil.which else finder(candidate)
        if found:
            return found
    return None


def _parse_stream_json_text(raw_output: str) -> str:
    """Extract text content from NDJSON stream-json CLI output, or fall back to plain text."""
    lines = raw_output.splitlines()
    extracted: list[str] = []
    saw_json = False
    for line in lines:
        s = line.strip()
        if not s:
            continue
        if s.startswith("{"):
            try:
                obj = json.loads(s)
                saw_json = True
            except json.JSONDecodeError:
                extracted.append(line)
                continue
            if isinstance(obj, dict):
                if isinstance(obj.get("result"), str):
                    extracted.append(obj["result"])
                elif isinstance(obj.get("text"), str):
                    extracted.append(obj["text"])
                elif isinstance(obj.get("content"), str):
                    extracted.append(obj["content"])
                elif isinstance(obj.get("delta"), dict) and isinstance(obj["delta"].get("text"), str):
                    extracted.append(obj["delta"]["text"])
                elif isinstance(obj.get("message"), dict):
                    content = obj["message"].get("content")
                    if isinstance(content, str):
                        extracted.append(content)
                    elif isinstance(content, list):
                        for item in content:
                            if isinstance(item, dict) and isinstance(item.get("text"), str):
                                extracted.append(item["text"])
                elif isinstance(obj.get("part"), dict) and isinstance(obj["part"].get("text"), str):
                    extracted.append(obj["part"]["text"])
                continue
        extracted.append(line)
    return "\n".join(extracted).strip() if saw_json else raw_output.strip()


class CliSubscriptionProvider(Provider):
    """Uses the user's installed & signed-in AI CLI subscription (`claude`, `codex`, `agy`, `opencode`, `gemini`)."""

    def __init__(
        self,
        vendor: str,
        model: str = "",
        *,
        timeout_s: float = 90.0,
        runner: CliRunner | None = None,
        which: Callable[[str], str | None] | None = None,
    ) -> None:
        if vendor not in CLI_EXECUTABLES:
            raise ValueError(f"Unsupported CLI subscription vendor {vendor!r}")
        self.vendor = vendor
        self.name = vendor
        self.model = model
        self.timeout_s = timeout_s
        self._runner = runner or _default_cli_runner
        self._which = which

    def build_command(
        self,
        executable: str,
        *,
        image_path: Path | None = None,
        output_file: Path | None = None,
    ) -> list[str]:
        if self.vendor == "cli-claude":
            cmd = [
                executable,
                "--print",
                "--no-session-persistence",
                "--strict-mcp-config",
                "--disable-slash-commands",
                "--tools",
                "",
                "--output-format",
                "text",
            ]
        elif self.vendor == "cli-codex":
            cmd = [
                executable,
                "exec",
                "--ephemeral",
                "--ignore-user-config",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                "--disable",
                "shell_tool",
                "--disable",
                "unified_exec",
                "--disable",
                "multi_agent",
            ]
            if image_path is not None:
                cmd.extend(["--image", str(image_path)])
            if output_file is not None:
                cmd.extend(["-o", str(output_file)])
        elif self.vendor == "cli-agy":
            cmd = [
                executable,
                "--sandbox",
                "--mode",
                "plan",
                "--disable-slash-commands",
                "--output-format",
                "text",
            ]
        elif self.vendor == "cli-opencode":
            cmd = [
                executable,
                "run",
                "--agent",
                "plan",
                "--format",
                "json",
            ]
        else:  # cli-gemini
            cmd = [
                executable,
                "--output-format",
                "text",
            ]

        if self.model:
            cmd.extend(["--model", self.model])
        if self.vendor == "cli-codex":
            cmd.append("-")
        return cmd

    def _format_prompt(self, system: str, messages: list[Message]) -> str:
        parts = [f"[SYSTEM]\n{system.strip()}"]
        for m in messages:
            parts.append(f"[{m.role.upper()}]\n{m.text.strip()}")
        return "\n\n".join(parts) + "\n"

    async def stream(
        self,
        system: str,
        messages: list[Message],
        *,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        exe = resolve_cli_executable(self.vendor, which=self._which)
        if not exe:
            expected = "/".join(CLI_EXECUTABLES[self.vendor])
            raise ProviderError(
                f"CLI subscription executable ({expected}) not found. Install and sign in first."
            )

        latest_image = None
        for msg in reversed(messages):
            if msg.images:
                latest_image = msg.images[-1]
                break

        prompt = self._format_prompt(system, messages)
        with tempfile.TemporaryDirectory(prefix="opendive-cli-") as tmpdir:
            tmp = Path(tmpdir)
            img_path: Path | None = None
            out_path: Path | None = None
            if latest_image is not None and self.vendor == "cli-codex":
                img_path = tmp / "frame.jpg"
                img_path.write_bytes(latest_image.jpeg)
            if self.vendor == "cli-codex":
                out_path = tmp / "step.txt"

            cmd = self.build_command(exe, image_path=img_path, output_file=out_path)
            code, stdout, stderr = await self._runner(cmd, prompt, self.timeout_s)
            if code != 0 and not stdout.strip() and not (out_path and out_path.is_file()):
                raise ProviderError(f"{self.vendor} failed (exit {code}): {stderr.strip() or 'no output'}")

            if out_path is not None and out_path.is_file():
                text = out_path.read_text(encoding="utf-8").strip()
            else:
                text = _parse_stream_json_text(stdout)

        for line in text.splitlines(keepends=True):
            yield line

    async def test_connection(self) -> tuple[bool, str]:
        exe = resolve_cli_executable(self.vendor, which=self._which)
        if not exe:
            return False, f"Executable not found for {self.vendor}"
        return await super().test_connection()
