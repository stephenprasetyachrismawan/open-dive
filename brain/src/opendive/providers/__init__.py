"""Provider registry mapping vendor:model strings to planner and realtime backends."""
from __future__ import annotations

from ..config import Config, split_spec
from .anthropic import AnthropicProvider
from .base import LiveEvent, Message, Provider, ProviderError, RealtimeProvider, ToolSpec
from .cli_subs import CLI_EXECUTABLES, CliSubscriptionProvider
from .fake import FakeProvider, FakeRealtimeProvider
from .gemini import GeminiProvider
from .gemini_live import GeminiLiveProvider
from .openai_compatible import OpenAICompatibleProvider
from .openai_realtime import OpenAIRealtimeProvider
from .openai_responses import OpenAIResponsesProvider
from .openrouter import OpenRouterProvider

__all__ = [
    "get_provider",
    "get_realtime_provider",
    "Provider",
    "RealtimeProvider",
    "Message",
    "ToolSpec",
    "LiveEvent",
    "ProviderError",
    "SUPPORTED_VENDORS",
]

SUPPORTED_VENDORS = (
    "openai",
    "openai-realtime",
    "anthropic",
    "gemini",
    "gemini-live",
    "openrouter",
    "ollama",
    "lmstudio",
    "vllm",
    "openai-compatible",
    "cli-claude",
    "cli-codex",
    "cli-agy",
    "cli-opencode",
    "cli-gemini",
    "fake",
)


def get_provider(spec: str, config: Config | None = None, *, base_url: str | None = None) -> Provider:
    cfg = config or Config()
    vendor, model = split_spec(spec)

    if vendor in CLI_EXECUTABLES:
        return CliSubscriptionProvider(vendor=vendor, model=model)
    if vendor in {"claude-cli", "claude"} and not model.startswith("claude-"):
        # Support explicit shorthand if used without api prefix? Keep `claude` -> anthropic unless cli-claude.
        pass
    if vendor in {"openai", "openai-responses"}:
        return OpenAIResponsesProvider(model=model or "gpt-5")
    if vendor in {"anthropic", "claude"}:
        return AnthropicProvider(model=model or "claude-sonnet-4-5")
    if vendor in {"gemini", "google"}:
        return GeminiProvider(model=model or "gemini-2.5-flash")
    if vendor == "openrouter":
        if not model:
            raise ValueError("openrouter provider requires a model id, e.g. openrouter:anthropic/claude-sonnet-4")
        return OpenRouterProvider(model=model)
    if vendor == "ollama":
        return OpenAICompatibleProvider(
            model=model or "qwen2.5vl:7b",
            base_url=base_url or cfg.ollama_base_url,
            vendor="ollama",
        )
    if vendor == "lmstudio":
        return OpenAICompatibleProvider(
            model=model or "local-model",
            base_url=base_url or cfg.lmstudio_base_url,
            vendor="lmstudio",
        )
    if vendor == "vllm":
        return OpenAICompatibleProvider(
            model=model or "local-model",
            base_url=base_url or cfg.vllm_base_url,
            vendor="vllm",
        )
    if vendor in {"openai-compatible", "custom"}:
        if not base_url:
            raise ValueError("openai-compatible provider requires base_url")
        return OpenAICompatibleProvider(
            model=model or "gpt-4o-mini",
            base_url=base_url,
            api_key_env="OPENAI_API_KEY",
            vendor=vendor,
        )
    if vendor == "fake":
        return FakeProvider(model=model or "demo")

    raise ValueError(f"Unknown provider {spec!r}; supported vendors: {', '.join(SUPPORTED_VENDORS)}")


def get_realtime_provider(spec: str) -> RealtimeProvider:
    vendor, model = split_spec(spec)
    if vendor in {"gemini-live", "gemini"}:
        return GeminiLiveProvider(model=model or "gemini-2.5-flash-native-audio-preview")
    if vendor in {"openai-realtime", "realtime", "openai"}:
        return OpenAIRealtimeProvider(model=model or "gpt-realtime")
    if vendor in {"fake", "fake-live"}:
        return FakeRealtimeProvider(model=model or "demo")
    raise ValueError(f"Unknown live provider {spec!r}")
