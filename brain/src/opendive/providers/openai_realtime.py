"""OpenAI Realtime WebSocket live voice + vision adapter."""
from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator
from typing import Any

import websockets

from ._http import require_env_key
from .base import LiveEvent, ProviderError, RealtimeProvider, ToolSpec
from ..types import Frame


class OpenAIRealtimeProvider(RealtimeProvider):
    def __init__(self, model: str = "gpt-realtime", *, api_key_env: str = "OPENAI_API_KEY") -> None:
        self.model = model
        self.name = f"openai-realtime:{model}"
        self.api_key_env = api_key_env
        self._ws: Any = None

    async def connect(self, system: str, tools: list[ToolSpec]) -> None:
        key = require_env_key(self.api_key_env)
        url = f"wss://api.openai.com/v1/realtime?model={self.model}"
        self._ws = await websockets.connect(
            url,
            additional_headers={
                "Authorization": f"Bearer {key}",
                "OpenAI-Beta": "realtime=v1",
            },
        )
        await self._send_json(
            {
                "type": "session.update",
                "session": {
                    "instructions": system,
                    "input_audio_format": "pcm16",
                    "output_audio_format": "pcm16",
                    "tools": [
                        {
                            "type": "function",
                            "name": t.name,
                            "description": t.description,
                            "parameters": t.parameters,
                        }
                        for t in tools
                    ],
                },
            }
        )

    async def _send_json(self, payload: dict[str, Any]) -> None:
        if self._ws is None:
            raise ProviderError("OpenAI Realtime session is not connected")
        await self._ws.send(json.dumps(payload))

    async def send_audio(self, pcm16_16k: bytes) -> None:
        if not pcm16_16k:
            return
        await self._send_json(
            {
                "type": "input_audio_buffer.append",
                "audio": base64.b64encode(pcm16_16k).decode("ascii"),
            }
        )

    async def send_frame(self, frame: Frame) -> None:
        b64 = base64.b64encode(frame.jpeg).decode("ascii")
        await self._send_json(
            {
                "type": "conversation.item.create",
                "item": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_image", "image_url": f"data:image/jpeg;base64,{b64}"}],
                },
            }
        )

    async def send_text(self, text: str) -> None:
        await self._send_json(
            {
                "type": "conversation.item.create",
                "item": {
                    "type": "message",
                    "role": "user",
                    "content": [{"type": "input_text", "text": text}],
                },
            }
        )
        await self._send_json({"type": "response.create"})

    async def send_tool_result(self, call_id: str, result: dict[str, Any]) -> None:
        await self._send_json(
            {
                "type": "conversation.item.create",
                "item": {
                    "type": "function_call_output",
                    "call_id": call_id,
                    "output": json.dumps(result),
                },
            }
        )
        await self._send_json({"type": "response.create"})

    async def events(self) -> AsyncIterator[LiveEvent]:
        if self._ws is None:
            return
        async for raw in self._ws:
            evt = json.loads(raw)
            kind = evt.get("type", "")
            if kind == "response.audio.delta" and evt.get("delta"):
                yield LiveEvent(kind="audio", audio=base64.b64decode(evt["delta"]))
            elif kind == "response.audio_transcript.delta" and evt.get("delta"):
                yield LiveEvent(kind="transcript", role="agent", text=evt["delta"], final=False)
            elif kind == "conversation.item.input_audio_transcription.completed" and evt.get("transcript"):
                yield LiveEvent(kind="transcript", role="user", text=evt["transcript"], final=True)
            elif kind == "response.function_call_arguments.done":
                args = json.loads(evt.get("arguments") or "{}")
                yield LiveEvent(
                    kind="tool_call",
                    call_id=evt.get("call_id", ""),
                    tool_name=evt.get("name", ""),
                    tool_args=args if isinstance(args, dict) else {},
                )
            elif kind == "response.done":
                yield LiveEvent(kind="turn_complete")
            elif kind == "error":
                yield LiveEvent(kind="error", text=str(evt.get("error", evt)))

    async def close(self) -> None:
        if self._ws is not None:
            await self._ws.close()
            self._ws = None
