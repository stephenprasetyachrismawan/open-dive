"""Kill-switch state machine: Esc twice within 1.0s, user-input preemption, and stop button."""
from __future__ import annotations

import asyncio
import time


class KillSwitch:
    def __init__(self, *, escape_window_s: float = 1.0) -> None:
        self.escape_window_s = escape_window_s
        self.triggered = False
        self.reason: str | None = None
        self._event = asyncio.Event()
        self._last_escape_t: float | None = None

    def trigger(self, reason: str) -> None:
        if not self.triggered:
            self.triggered = True
            self.reason = reason
            self._event.set()

    def record_escape(self, now: float | None = None) -> bool:
        t = time.monotonic() if now is None else now
        if self._last_escape_t is not None and (t - self._last_escape_t) <= self.escape_window_s:
            self.trigger("escape_twice")
            return True
        self._last_escape_t = t
        return False

    def trigger_user_interrupt(self) -> None:
        self.trigger("user_input")

    def reset(self) -> None:
        self.triggered = False
        self.reason = None
        self._last_escape_t = None
        self._event.clear()

    async def wait(self) -> str:
        await self._event.wait()
        return self.reason or "stopped"
