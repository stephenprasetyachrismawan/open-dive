from __future__ import annotations

from pathlib import Path
import pytest

from opendive.providers.base import Message, ProviderError
from opendive.providers.cli_subs import CliSubscriptionProvider, _parse_stream_json_text
from opendive.types import Frame


@pytest.mark.asyncio
async def test_cli_claude_and_agy_flags_and_streaming():
    seen_cmds: list[list[str]] = []

    async def fake_runner(cmd: list[str], stdin_text: str, timeout_s: float) -> tuple[int, str, str]:
        seen_cmds.append(cmd)
        assert "[USER]" in stdin_text
        return 0, 'move 100 100\ndone "CLI ok"\n', ""

    claude = CliSubscriptionProvider(
        "cli-claude",
        model="sonnet",
        runner=fake_runner,
        which=lambda name: f"C:\\Users\\dev\\.local\\bin\\{name}.exe",
    )
    out = await claude.complete("sys", [Message("user", "open menu")])
    assert "move 100 100" in out
    assert "--print" in seen_cmds[0]
    assert "--tools" in seen_cmds[0]
    assert "--model" in seen_cmds[0]

    agy = CliSubscriptionProvider(
        "cli-agy",
        runner=fake_runner,
        which=lambda name: f"/usr/bin/{name}",
    )
    await agy.complete("sys", [Message("user", "check")])
    assert "--sandbox" in seen_cmds[1]
    assert "--mode" in seen_cmds[1]


@pytest.mark.asyncio
async def test_cli_codex_cleans_up_temp_image_file():
    staged_paths: list[Path] = []

    async def codex_runner(cmd: list[str], stdin_text: str, timeout_s: float) -> tuple[int, str, str]:
        img_idx = cmd.index("--image") + 1
        img_path = Path(cmd[img_idx])
        assert img_path.is_file()
        staged_paths.append(img_path)
        out_idx = cmd.index("-o") + 1
        Path(cmd[out_idx]).write_text('click 50 50\ndone "codex"', encoding="utf-8")
        return 0, "", ""

    codex = CliSubscriptionProvider(
        "cli-codex",
        runner=codex_runner,
        which=lambda name: "/usr/bin/codex",
    )
    res = await codex.complete("sys", [Message("user", "click", images=[Frame(1, 0.0, 100, 100, b"fakejpg")])])
    assert 'done "codex"' in res
    assert staged_paths and not staged_paths[0].exists()


@pytest.mark.asyncio
async def test_cli_missing_executable_raises_clean_error():
    prov = CliSubscriptionProvider("cli-opencode", which=lambda _: None)
    with pytest.raises(ProviderError, match="not found"):
        await prov.complete("sys", [Message("user", "hi")])


def test_stream_json_parser():
    ndjson = '\n'.join([
        '{"type":"assistant","message":{"content":[{"type":"text","text":"move 10 20"}]}}',
        '{"type":"result","result":"done \\"ok\\""}',
    ])
    parsed = _parse_stream_json_text(ndjson)
    assert "move 10 20" in parsed
    assert 'done "ok"' in parsed
