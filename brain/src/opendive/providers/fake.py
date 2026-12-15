"""Offline deterministic fake planner & fake live provider for demos and tests."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from .base import LiveEvent, Message, Provider, RealtimeProvider, ToolSpec
from ..types import Frame


class FakeProvider(Provider):
    """Scriptable offline provider that simulates realistic Skydive command streaming."""

    def __init__(self, model: str = "demo", *, script: list[str] | None = None) -> None:
        self.model = model or "demo"
        self.name = f"fake:{self.model}"
        self._script = script
        self.calls: list[list[Message]] = []

    def _plan_for_request(self, text: str) -> str:
        low = text.lower()
        if self._script:
            idx = min(len(self.calls) - 1, len(self._script) - 1)
            return self._script[idx]
        if "circle" in low or "annotate" in low or "highlight" in low:
            return (
                'annotate circle 520 310 140 48 "Target" color=#06B6D4\n'
                'say "Highlighted target area on screen."\n'
                'type "hello"\n'
                'done "Annotated target and typed hello"\n'
            )
        if "danger" in low:
            return 'type "Remove-Item -Recurse -Force C:\\\\Temp"\ndone "Completed with safety guard"\n'
        return (
            'move 640 360\n'
            'click 640 360 left\n'
            'say "Completed demo step."\n'
            'done "Completed offline demo action"\n'
        )

    async def stream(
        self,
        system: str,
        messages: list[Message],
        *,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        self.calls.append(messages)
        user_text = messages[-1].text if messages else ""
        script = self._plan_for_request(user_text)
        for line in script.splitlines(keepends=True):
            await asyncio.sleep(0)
            yield line


class FakeRealtimeProvider(RealtimeProvider):
    def __init__(self, model: str = "demo", *, events_to_emit: list[LiveEvent] | None = None) -> None:
        self.model = model
        self.name = f"fake-live:{model}"
        self.connected = False
        self.sent_audio: list[bytes] = []
        self.sent_frames: list[Frame] = []
        self.sent_texts: list[str] = []
        self.tool_results: list[tuple[str, dict[str, Any]]] = []
        self._queue: asyncio.Queue[LiveEvent | None] = asyncio.Queue()
        self._initial_events = list(events_to_emit or [])

    async def connect(self, system: str, tools: list[ToolSpec]) -> None:
        self.connected = True
        for ev in self._initial_events:
            await self._queue.put(ev)

    async def send_audio(self, pcm16_16k: bytes) -> None:
        self.sent_audio.append(pcm16_16k)

    async def send_frame(self, frame: Frame) -> None:
        self.sent_frames.append(frame)

    async def send_text(self, text: str) -> None:
        self.sent_texts.append(text)
        if not self._initial_events:
            await self._queue.put(
                LiveEvent(
                    kind="tool_call",
                    call_id="call_1",
                    tool_name="say",
                    tool_args={"text": f"Live heard: {text}"},
                )
            )
            await self._queue.put(LiveEvent(kind="turn_complete"))

    async def send_tool_result(self, call_id: str, result: dict[str, Any]) -> None:
        self.tool_results.append((call_id, result))

    async def push_event(self, event: LiveEvent) -> None:
        await self._queue.put(event)

    async def events(self) -> AsyncIterator[LiveEvent]:
        while self.connected:
            item = await self._queue.get()
            if item is None:
                break
            yield item

    async def close(self) -> None:
        self.connected = False
        await self._queue.put(None)
