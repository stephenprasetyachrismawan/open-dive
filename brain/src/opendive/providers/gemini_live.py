"""Gemini Live API bidirectional WebSocket adapter."""
from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator
from typing import Any

import websockets

from ._http import require_env_key
from .base import LiveEvent, ProviderError, RealtimeProvider, ToolSpec
from ..types import Frame


class GeminiLiveProvider(RealtimeProvider):
    def __init__(
        self,
        model: str = "gemini-2.5-flash-native-audio-preview",
        *,
        api_key_env: str = "GEMINI_API_KEY",
    ) -> None:
        self.model = model
        self.name = f"gemini-live:{model}"
        self.api_key_env = api_key_env
        self._ws: Any = None

    async def connect(self, system: str, tools: list[ToolSpec]) -> None:
        key = require_env_key(self.api_key_env)
        url = (
            "wss://generativelanguage.googleapis.com/ws/"
            f"google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key={key}"
        )
        self._ws = await websockets.connect(url)
        await self._send_json(
            {
                "setup": {
                    "model": f"models/{self.model}",
                    "systemInstruction": {"parts": [{"text": system}]},
                    "generationConfig": {"responseModalities": ["AUDIO"]},
                    "tools": [
                        {
                            "functionDeclarations": [
                                {
                                    "name": t.name,
                                    "description": t.description,
                                    "parameters": t.parameters,
                                }
                                for t in tools
                            ]
                        }
                    ],
                }
            }
        )

    async def _send_json(self, payload: dict[str, Any]) -> None:
        if self._ws is None:
            raise ProviderError("Gemini Live session is not connected")
        await self._ws.send(json.dumps(payload))

    async def send_audio(self, pcm16_16k: bytes) -> None:
        if not pcm16_16k:
            return
        await self._send_json(
            {
                "realtimeInput": {
                    "mediaChunks": [
                        {
                            "mimeType": "audio/pcm;rate=16000",
                            "data": base64.b64encode(pcm16_16k).decode("ascii"),
                        }
                    ]
                }
            }
        )

    async def send_frame(self, frame: Frame) -> None:
        await self._send_json(
            {
                "realtimeInput": {
                    "mediaChunks": [
                        {
                            "mimeType": "image/jpeg",
                            "data": base64.b64encode(frame.jpeg).decode("ascii"),
                        }
                    ]
                }
            }
        )

    async def send_text(self, text: str) -> None:
        await self._send_json(
            {
                "clientContent": {
                    "turns": [{"role": "user", "parts": [{"text": text}]}],
                    "turnComplete": True,
                }
            }
        )

    async def send_tool_result(self, call_id: str, result: dict[str, Any]) -> None:
        await self._send_json(
            {
                "toolResponse": {
                    "functionResponses": [
                        {
                            "id": call_id,
                            "response": result,
                        }
                    ]
                }
            }
        )

    async def events(self) -> AsyncIterator[LiveEvent]:
        if self._ws is None:
            return
        async for raw in self._ws:
            evt = json.loads(raw)
            sc = evt.get("serverContent") or {}
            model_turn = sc.get("modelTurn") or {}
            for part in model_turn.get("parts") or []:
                if isinstance(part.get("text"), str):
                    yield LiveEvent(kind="transcript", role="agent", text=part["text"], final=False)
                inline = part.get("inlineData") or {}
                if inline.get("data") and "audio" in str(inline.get("mimeType", "")):
                    yield LiveEvent(kind="audio", audio=base64.b64decode(inline["data"]))
            if sc.get("turnComplete"):
                yield LiveEvent(kind="turn_complete")
            tc = evt.get("toolCall") or {}
            for call in tc.get("functionCalls") or []:
                yield LiveEvent(
                    kind="tool_call",
                    call_id=str(call.get("id", "")),
                    tool_name=str(call.get("name", "")),
                    tool_args=call.get("args") if isinstance(call.get("args"), dict) else {},
                )

    async def close(self) -> None:
        if self._ws is not None:
            await self._ws.close()
            self._ws = None
