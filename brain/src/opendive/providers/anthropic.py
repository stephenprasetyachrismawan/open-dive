"""Anthropic Messages API streaming provider."""
from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from ._http import iter_sse_lines, make_async_client, require_env_key
from .base import Message, Provider, ProviderError


class AnthropicProvider(Provider):
    def __init__(
        self,
        model: str = "claude-sonnet-4-5",
        *,
        api_key_env: str = "ANTHROPIC_API_KEY",
        base_url: str = "https://api.anthropic.com/v1",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.name = f"anthropic:{model}"
        self.api_key_env = api_key_env
        self.base_url = base_url.rstrip("/")
        self._transport = transport

    def _build_messages(self, messages: list[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            blocks: list[dict[str, Any]] = []
            for img in m.images:
                blocks.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/jpeg",
                            "data": base64.b64encode(img.jpeg).decode("ascii"),
                        },
                    }
                )
            blocks.append({"type": "text", "text": m.text})
            out.append({"role": m.role, "content": blocks})
        return out

    async def stream(
        self,
        system: str,
        messages: list[Message],
        *,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        key = require_env_key(self.api_key_env)
        payload = {
            "model": self.model,
            "system": system,
            "messages": self._build_messages(messages),
            "max_tokens": max_tokens,
            "stream": True,
        }
        headers = {
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        }
        async with make_async_client(transport=self._transport) as client:
            async with client.stream("POST", f"{self.base_url}/messages", headers=headers, json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise ProviderError(f"Anthropic HTTP {resp.status_code}: {body.decode('utf-8', 'replace')}")
                async for raw in iter_sse_lines(resp):
                    try:
                        evt = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    if evt.get("type") == "content_block_delta":
                        delta = evt.get("delta") or {}
                        text = delta.get("text")
                        if isinstance(text, str) and text:
                            yield text
