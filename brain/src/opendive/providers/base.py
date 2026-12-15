"""Abstract provider contracts for streaming planners and live realtime models."""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from ..types import Frame


class ProviderError(RuntimeError):
    pass


@dataclass(slots=True)
class Message:
    role: str  # system | user | assistant
    text: str
    images: list[Frame] = field(default_factory=list)


@dataclass(slots=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(slots=True)
class LiveEvent:
    kind: str  # transcript | audio | tool_call | turn_complete | error
    role: str = "agent"
    text: str = ""
    final: bool = True
    audio: bytes = b""
    call_id: str = ""
    tool_name: str = ""
    tool_args: dict[str, Any] = field(default_factory=dict)


class Provider(ABC):
    coordinate_space: str = "pixels"
    name: str = "base"

    @abstractmethod
    async def stream(
        self,
        system: str,
        messages: list[Message],
        *,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        yield ""

    async def complete(
        self,
        system: str,
        messages: list[Message],
        *,
        max_tokens: int = 800,
    ) -> str:
        chunks: list[str] = []
        async for chunk in self.stream(system, messages, max_tokens=max_tokens):
            chunks.append(chunk)
        return "".join(chunks)

    async def test_connection(self) -> tuple[bool, str]:
        try:
            reply = await self.complete(
                "You are a diagnostic check.",
                [Message(role="user", text="Reply with OK")],
                max_tokens=16,
            )
            return True, reply.strip() or "OK"
        except Exception as exc:
            return False, str(exc)


class RealtimeProvider(ABC):
    name: str = "realtime"

    @abstractmethod
    async def connect(self, system: str, tools: list[ToolSpec]) -> None: ...

    @abstractmethod
    async def send_audio(self, pcm16_16k: bytes) -> None: ...

    @abstractmethod
    async def send_frame(self, frame: Frame) -> None: ...

    @abstractmethod
    async def send_text(self, text: str) -> None: ...

    @abstractmethod
    async def send_tool_result(self, call_id: str, result: dict[str, Any]) -> None: ...

    @abstractmethod
    async def events(self) -> AsyncIterator[LiveEvent]:
        yield LiveEvent(kind="turn_complete")

    @abstractmethod
    async def close(self) -> None: ...
