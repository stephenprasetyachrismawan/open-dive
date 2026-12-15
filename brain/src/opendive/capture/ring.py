"""Thread/async ring buffer of recent screen frames."""
from __future__ import annotations

import asyncio
from collections import deque

from ..types import Frame


class FrameRing:
    def __init__(self, maxlen: int = 24) -> None:
        self._frames: deque[Frame] = deque(maxlen=max(1, maxlen))
        self._cond = asyncio.Condition()

    def push_nowait(self, frame: Frame) -> None:
        self._frames.append(frame)

    async def push(self, frame: Frame) -> None:
        async with self._cond:
            self._frames.append(frame)
            self._cond.notify_all()

    def latest(self, n: int = 1) -> list[Frame]:
        if n <= 0 or not self._frames:
            return []
        return list(self._frames)[-n:]

    def newest(self) -> Frame | None:
        return self._frames[-1] if self._frames else None

    async def wait_first(self, timeout: float = 5.0) -> Frame | None:
        if self._frames:
            return self._frames[-1]
        async with self._cond:
            try:
                await asyncio.wait_for(self._cond.wait_for(lambda: len(self._frames) > 0), timeout=timeout)
            except TimeoutError:
                return None
            return self._frames[-1] if self._frames else None

    async def wait_change_after(self, t: float, timeout: float = 1.5) -> Frame | None:
        def _has_newer() -> bool:
            return bool(self._frames and self._frames[-1].ts > t)

        if _has_newer():
            return self._frames[-1]
        async with self._cond:
            try:
                await asyncio.wait_for(self._cond.wait_for(_has_newer), timeout=timeout)
            except TimeoutError:
                return self._frames[-1] if self._frames else None
            return self._frames[-1]
