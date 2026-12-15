"""Google Gemini streaming provider (uses norm1000 coordinate space)."""
from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from ._http import iter_sse_lines, make_async_client, require_env_key
from .base import Message, Provider, ProviderError


class GeminiProvider(Provider):
    coordinate_space = "norm1000"

    def __init__(
        self,
        model: str = "gemini-2.5-flash",
        *,
        api_key_env: str = "GEMINI_API_KEY",
        base_url: str = "https://generativelanguage.googleapis.com/v1beta",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.name = f"gemini:{model}"
        self.api_key_env = api_key_env
        self.base_url = base_url.rstrip("/")
        self._transport = transport

    def _build_contents(self, messages: list[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            parts: list[dict[str, Any]] = [{"text": m.text}]
            for img in m.images:
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": base64.b64encode(img.jpeg).decode("ascii"),
                        }
                    }
                )
            role = "model" if m.role == "assistant" else "user"
            out.append({"role": role, "parts": parts})
        return out

    async def stream(
        self,
        system: str,
        messages: list[Message],
        *,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        key = require_env_key(self.api_key_env)
        url = f"{self.base_url}/models/{self.model}:streamGenerateContent?alt=sse&key={key}"
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": self._build_contents(messages),
            "generationConfig": {"maxOutputTokens": max_tokens},
        }
        async with make_async_client(transport=self._transport) as client:
            async with client.stream("POST", url, json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise ProviderError(f"Gemini HTTP {resp.status_code}: {body.decode('utf-8', 'replace')}")
                async for raw in iter_sse_lines(resp):
                    try:
                        evt = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    for cand in evt.get("candidates") or []:
                        content = cand.get("content") or {}
                        for part in content.get("parts") or []:
                            text = part.get("text")
                            if isinstance(text, str) and text:
                                yield text
