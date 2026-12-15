"""OpenAI-compatible chat completions provider (Ollama, LM Studio, vLLM, Custom API)."""
from __future__ import annotations

import base64
import json
import os
from collections.abc import AsyncIterator
from typing import Any

import httpx

from ._http import iter_sse_lines, make_async_client, validate_endpoint_url
from .base import Message, Provider, ProviderError


class OpenAICompatibleProvider(Provider):
    def __init__(
        self,
        model: str,
        *,
        base_url: str = "http://127.0.0.1:11434/v1",
        api_key_env: str | None = None,
        vendor: str = "openai-compatible",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.model = model
        self.vendor = vendor
        self.name = f"{vendor}:{model}"
        self.base_url = validate_endpoint_url(base_url)
        self.api_key_env = api_key_env
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key_env:
            key = os.environ.get(self.api_key_env, "").strip()
            if key:
                headers["Authorization"] = f"Bearer {key}"
        return headers

    def _build_messages(self, system: str, messages: list[Message]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for m in messages:
            if m.images:
                parts: list[dict[str, Any]] = [{"type": "text", "text": m.text}]
                for img in m.images:
                    b64 = base64.b64encode(img.jpeg).decode("ascii")
                    parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
                out.append({"role": m.role, "content": parts})
            else:
                out.append({"role": m.role, "content": m.text})
        return out

    async def stream(
        self,
        system: str,
        messages: list[Message],
        *,
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        payload = {
            "model": self.model,
            "messages": self._build_messages(system, messages),
            "max_tokens": max_tokens,
            "stream": True,
        }
        url = f"{self.base_url}/chat/completions"
        async with make_async_client(transport=self._transport) as client:
            async with client.stream("POST", url, headers=self._headers(), json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise ProviderError(f"{self.vendor} HTTP {resp.status_code}: {body.decode('utf-8', 'replace')}")
                async for raw in iter_sse_lines(resp):
                    try:
                        chunk = json.loads(raw)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if not choices:
                        continue
                    delta = choices[0].get("delta") or {}
                    text = delta.get("content")
                    if isinstance(text, str) and text:
                        yield text


async def discover_models(
    base_url: str,
    *,
    api_key: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[str]:
    clean = validate_endpoint_url(base_url)
    headers: dict[str, str] = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    async with make_async_client(timeout=15.0, transport=transport) as client:
        resp = await client.get(f"{clean}/models", headers=headers)
        resp.raise_for_status()
        data = resp.json()
    items = data.get("data") if isinstance(data, dict) else []
    if not isinstance(items, list):
        return []
    return [str(m["id"]) for m in items if isinstance(m, dict) and m.get("id")]
