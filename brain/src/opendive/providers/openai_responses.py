"""OpenAI Responses API streaming provider."""
from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from ._http import iter_sse_lines, make_async_client, require_env_key
from .base import Message, Provider, ProviderError


class OpenAIResponsesProvider(Provider):
    def __init__(
        self,
        model: str = "gpt-5",
        *,
        api_key_env: str = "OPENAI_API_KEY",
        base_url: str = "https://api.openai.com/v1",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.name = f"openai:{model}"
        self.api_key_env = api_key_env
        self.base_url = base_url.rstrip("/")
        self._transport = transport

    def _build_input(self, messages: list[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            content: list[dict[str, Any]] = [{"type": "input_text", "text": m.text}]
            for img in m.images:
                b64 = base64.b64encode(img.jpeg).decode("ascii")
                content.append({"type": "input_image", "image_url": f"data:image/jpeg;base64,{b64}"})
            out.append({"role": m.role, "content": content})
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
            "instructions": system,
            "input": self._build_input(messages),
            "max_output_tokens": max_tokens,
            "stream": True,
        }
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        }
        async with make_async_client(transport=self._transport) as client:
            async with client.stream("POST", f"{self.base_url}/responses", headers=headers, json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise ProviderError(f"OpenAI HTTP {resp.status_code}: {body.decode('utf-8', 'replace')}")
                async for raw in iter_sse_lines(resp):
                    try:
                        evt = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    etype = evt.get("type")
                    if etype == "response.output_text.delta":
                        delta = evt.get("delta")
                        if isinstance(delta, str) and delta:
                            yield delta
                    elif etype == "error":
                        raise ProviderError(str(evt.get("error", evt)))
