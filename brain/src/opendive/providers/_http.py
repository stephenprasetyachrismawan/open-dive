"""HTTP & SSE streaming helpers with strict HTTPS/loopback validation."""
from __future__ import annotations

import ipaddress
import os
from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import urlparse

import httpx

from .base import ProviderError


def validate_endpoint_url(url: str) -> str:
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in {"https", "http"} or not parsed.netloc:
        raise ProviderError(f"Invalid endpoint URL: {url!r}")
    if parsed.scheme == "http":
        host = (parsed.hostname or "").lower()
        is_loopback = host in {"localhost", "127.0.0.1", "::1"}
        if not is_loopback:
            try:
                is_loopback = ipaddress.ip_address(host).is_loopback
            except ValueError:
                is_loopback = False
        if not is_loopback:
            raise ProviderError("Non-loopback endpoints must use HTTPS")
    return url.rstrip("/")


def require_env_key(env_name: str) -> str:
    key = os.environ.get(env_name, "").strip()
    if not key:
        raise ProviderError(f"Missing API key environment variable {env_name}")
    return key


async def iter_sse_lines(response: httpx.Response) -> AsyncIterator[str]:
    async for line in response.aiter_lines():
        if not line:
            continue
        if line.startswith("data:"):
            data = line[5:].strip()
            if data == "[DONE]":
                break
            yield data


def make_async_client(
    *,
    timeout: float = 60.0,
    transport: httpx.AsyncBaseTransport | None = None,
) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, transport=transport)
