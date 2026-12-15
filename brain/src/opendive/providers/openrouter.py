"""OpenRouter streaming provider (model-aware pixel vs norm1000 coordinates)."""
from __future__ import annotations

import httpx

from ..commands import model_space
from .openai_compatible import OpenAICompatibleProvider


class OpenRouterProvider(OpenAICompatibleProvider):
    def __init__(
        self,
        model: str = "anthropic/claude-sonnet-4",
        *,
        api_key_env: str = "OPENROUTER_API_KEY",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__(
            model=model,
            base_url="https://openrouter.ai/api/v1",
            api_key_env=api_key_env,
            vendor="openrouter",
            transport=transport,
        )
        self.coordinate_space = model_space(model)
