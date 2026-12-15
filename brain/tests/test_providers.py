from __future__ import annotations

import json
import pytest
import httpx

from opendive.commands import NORM1000
from opendive.providers import get_provider
from opendive.providers.anthropic import AnthropicProvider
from opendive.providers.base import Message
from opendive.providers.gemini import GeminiProvider
from opendive.providers.openai_compatible import OpenAICompatibleProvider, discover_models
from opendive.providers.openai_responses import OpenAIResponsesProvider
from opendive.types import Frame


def _sse_transport(chunks: list[str], status_code: int = 200) -> httpx.MockTransport:
    body = "".join(chunks).encode("utf-8")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code=status_code, content=body, headers={"Content-Type": "text/event-stream"})

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_ollama_stream_and_model_discovery():
    transport = _sse_transport(
        [
            'data: {"choices":[{"delta":{"content":"click 10 20\\n"}}]}\n\n',
            'data: {"choices":[{"delta":{"content":"done \\"ok\\""}}]}\n\n',
            "data: [DONE]\n\n",
        ]
    )
    prov = OpenAICompatibleProvider("qwen2.5vl:7b", base_url="http://127.0.0.1:11434/v1", vendor="ollama", transport=transport)
    out = await prov.complete("sys", [Message("user", "hi", images=[Frame(1, 0.1, 100, 100, b"jpg")])])
    assert 'click 10 20\ndone "ok"' == out

    models_transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json={"data": [{"id": "qwen2.5vl:7b"}, {"id": "llama3.2"}]})
    )
    models = await discover_models("http://127.0.0.1:11434/v1", transport=models_transport)
    assert models == ["qwen2.5vl:7b", "llama3.2"]


@pytest.mark.asyncio
async def test_openai_anthropic_gemini_sse_streams(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "ant-test")
    monkeypatch.setenv("GEMINI_API_KEY", "gem-test")

    oai = OpenAIResponsesProvider(
        "gpt-5",
        transport=_sse_transport(
            ['data: {"type":"response.output_text.delta","delta":"move 1 2\\n"}\n\n', "data: [DONE]\n\n"]
        ),
    )
    assert await oai.complete("sys", [Message("user", "go")]) == "move 1 2\n"

    ant = AnthropicProvider(
        "claude-sonnet-4-5",
        transport=_sse_transport(
            ['data: {"type":"content_block_delta","delta":{"text":"say \\"hi\\""}}\n\n']
        ),
    )
    assert await ant.complete("sys", [Message("user", "go")]) == 'say "hi"'

    gem = GeminiProvider(
        "gemini-2.5-flash",
        transport=_sse_transport(
            ['data: {"candidates":[{"content":{"parts":[{"text":"click 500 500"}]}}]}\n\n']
        ),
    )
    assert gem.coordinate_space == NORM1000
    assert await gem.complete("sys", [Message("user", "go")]) == "click 500 500"


def test_provider_registry():
    assert get_provider("fake:demo").name == "fake:demo"
    assert get_provider("cli-claude").name == "cli-claude"
    assert get_provider("openrouter:google/gemini-2.5-flash").coordinate_space == NORM1000
