"""Command sink implementations (WireSink over WebSocket and DryRunSink for CLI)."""
from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from ..commands import MUTATING, Command
from ..types import ActionResult, Frame


class WireSink:
    """Sends commands, overlay annotations, and style updates to the connected Windows client."""

    def __init__(
        self,
        emit_fn: Callable[[str, dict[str, Any]], Awaitable[None]],
        request_fn: Callable[[str, str, float, dict[str, Any]], Awaitable[dict[str, Any] | None]],
        *,
        mode_getter: Callable[[], str],
        speed_getter: Callable[[], str],
        timeout_s: float = 10.0,
    ) -> None:
        self._emit = emit_fn
        self._request = request_fn
        self._mode = mode_getter
        self._speed = speed_getter
        self._timeout_s = timeout_s

    async def execute(self, cmd: Command, frame: Frame | None) -> ActionResult:
        if cmd.verb == "annotate":
            await self._emit(
                "overlay.annotate",
                {
                    "id": "ann_" + uuid.uuid4().hex[:8],
                    "shape": cmd.args.get("shape", "circle"),
                    "x": cmd.args.get("x", 0),
                    "y": cmd.args.get("y", 0),
                    "width": cmd.args.get("width", 40),
                    "height": cmd.args.get("height", 40),
                    "text": cmd.args.get("text"),
                    "color": cmd.args.get("color"),
                    "step": cmd.args.get("step"),
                    "ttl_ms": cmd.args.get("ttl_ms", 8000),
                },
            )
            return ActionResult(index=cmd.index, verb=cmd.verb, ok=True)

        if cmd.verb == "clear_annotations":
            await self._emit("overlay.clear", {})
            return ActionResult(index=cmd.index, verb=cmd.verb, ok=True)

        if cmd.verb == "style":
            await self._emit("overlay.style", dict(cmd.args))
            return ActionResult(index=cmd.index, verb=cmd.verb, ok=True)

        if cmd.verb == "wait":
            ms = int(cmd.args.get("ms", 0))
            await asyncio.sleep(ms / 1000.0)
            return ActionResult(index=cmd.index, verb=cmd.verb, ok=True)

        mode = self._mode()
        if mode == "dry-run" and cmd.verb in MUTATING:
            # Notify overlay companion of previewed target without executing mutating OS input.
            await self._emit(
                "computer.commands",
                {
                    "batch_id": "dry_" + uuid.uuid4().hex[:8],
                    "mode": "dry-run",
                    "cursor_speed": self._speed(),
                    "commands": [{"index": cmd.index, "verb": cmd.verb, "args": cmd.args, "raw": cmd.raw}],
                },
            )
            return ActionResult(index=cmd.index, verb=cmd.verb, ok=True, extra={"dry_run": True})

        batch_id = "b_" + uuid.uuid4().hex[:10]
        reply = await self._request(
            f"batch:{batch_id}",
            "computer.commands",
            self._timeout_s,
            {
                "batch_id": batch_id,
                "mode": mode,
                "cursor_speed": self._speed(),
                "commands": [{"index": cmd.index, "verb": cmd.verb, "args": cmd.args, "raw": cmd.raw}],
            },
        )
        if reply is None:
            return ActionResult(index=cmd.index, verb=cmd.verb, ok=False, error="client command timeout")
        results = reply.get("results") or []
        if results and isinstance(results[0], dict):
            item = results[0]
            return ActionResult(
                index=cmd.index,
                verb=cmd.verb,
                ok=bool(item.get("ok", True)),
                error=item.get("error"),
            )
        return ActionResult(index=cmd.index, verb=cmd.verb, ok=True)

    def release_all(self) -> None:
        # Client releases held keys locally on stop/nack; nothing synchronous needed here.
        return None


@dataclass(slots=True)
class RecordedCommand:
    verb: str
    args: dict[str, Any]
    raw: str


class DryRunSink:
    """Offline/CLI command sink that records commands and never injects input."""

    def __init__(self, *, live_executor: Callable[[Command, Frame | None], ActionResult] | None = None) -> None:
        self.recorded: list[RecordedCommand] = []
        self._live_executor = live_executor

    async def execute(self, cmd: Command, frame: Frame | None) -> ActionResult:
        self.recorded.append(RecordedCommand(verb=cmd.verb, args=dict(cmd.args), raw=cmd.raw))
        if cmd.verb == "wait":
            await asyncio.sleep(min(0.05, int(cmd.args.get("ms", 0)) / 1000.0))
        if self._live_executor is not None:
            return self._live_executor(cmd, frame)
        return ActionResult(index=cmd.index, verb=cmd.verb, ok=True, extra={"dry_run": True})

    def release_all(self) -> None:
        return None
