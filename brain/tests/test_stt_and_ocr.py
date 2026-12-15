from __future__ import annotations

from pathlib import Path
import pytest

from opendive.audio.stt import AutoStt, WindowsSapiStt, detect_stt_backend
from opendive.brain.loop import Brain, BrainConfig
from opendive.capture.ocr import LocalOcrEngine, detect_ocr_backend
from opendive.capture.ring import FrameRing
from opendive.capture.windows import FakeCapturer
from opendive.clock import SessionClock
from opendive.decide.local import LocalDecider
from opendive.providers.fake import FakeProvider
from opendive.safety.gate import SafetyGate
from opendive.server.dispatch import DryRunSink
from opendive.types import UiNode


@pytest.mark.asyncio
async def test_windows_sapi_stt_and_auto_stt_selection():
    seen_cmds: list[list[str]] = []

    async def mock_runner(cmd: list[str], timeout_s: float) -> tuple[int, str, str]:
        seen_cmds.append(cmd)
        return 0, "open wifi settings\n", ""

    sapi = WindowsSapiStt(
        runner=mock_runner,
        which=lambda name: "C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" if "powershell" in name else None,
        platform="win32",
    )
    text = await sapi.transcribe(b"\x00\x01" * 160)
    assert text == "open wifi settings"
    assert "-NoProfile" in seen_cmds[0]

    auto = AutoStt(
        runner=mock_runner,
        which=lambda name: "powershell.exe" if "powershell" in name else None,
        platform="win32",
        has_faster_whisper=False,
    )
    assert isinstance(auto.resolve_backend(), WindowsSapiStt)
    assert "windows-sapi" in detect_stt_backend(
        which=lambda name: "powershell.exe" if "powershell" in name else None,
        platform="win32",
    )


@pytest.mark.asyncio
async def test_local_ocr_winrt_and_tesseract_fallback():
    async def winrt_runner(cmd: list[str], timeout_s: float) -> tuple[int, str, str]:
        assert "Windows.Media.Ocr.OcrEngine" in cmd[-1]
        return 0, "File\nEdit\nPrivacy Settings\n", ""

    win_ocr = LocalOcrEngine(
        backend="auto",
        runner=winrt_runner,
        which=lambda n: "powershell.exe" if "powershell" in n else None,
        platform="win32",
    )
    extracted = await win_ocr.extract_text(b"fakejpeg")
    assert "Privacy Settings" in extracted
    assert "windows-winrt-ocr" in detect_ocr_backend(
        which=lambda n: "powershell.exe" if "powershell" in n else None,
        platform="win32",
    )

    async def tess_runner(cmd: list[str], timeout_s: float) -> tuple[int, str, str]:
        assert Path(cmd[0]).name == "tesseract"
        return 0, "Layer Mask\n", ""

    tess_ocr = LocalOcrEngine(
        backend="tesseract",
        runner=tess_runner,
        which=lambda n: "/usr/bin/tesseract" if n == "tesseract" else None,
        platform="linux",
    )
    assert await tess_ocr.extract_text(b"fakejpeg") == "Layer Mask"


@pytest.mark.asyncio
async def test_brain_loop_falls_back_to_ocr_when_uia_sparse():
    clock = SessionClock()
    ring = FrameRing()
    await ring.push(FakeCapturer().capture(ts=clock.now()))

    async def ocr_runner(cmd: list[str], timeout_s: float) -> tuple[int, str, str]:
        return 0, "Sign In Button\nForgot Password", ""

    ocr = LocalOcrEngine(
        backend="tesseract",
        runner=ocr_runner,
        which=lambda n: "/usr/bin/tesseract" if n == "tesseract" else None,
        platform="linux",
    )
    provider = FakeProvider()
    sink = DryRunSink()

    async def sparse_nodes() -> list[UiNode]:
        return [UiNode(path=[0], role="Window", title="Custom Canvas")]

    brain = Brain(
        provider=provider,
        decider=LocalDecider(),
        ring=ring,
        executor=sink,
        gate=SafetyGate(decider=LocalDecider(), live=False),
        clock=clock,
        config=BrainConfig(dry_run=True),
        ui_nodes_fn=sparse_nodes,
        ocr=ocr,
    )
    res = await brain.run("find sign in button")
    assert res.status == "done"
    assert len(provider.calls) == 1
    ctx_sent = provider.calls[0][0].text
    assert "Visible window text (UIA / local OCR):" in ctx_sent
    assert "Sign In Button" in ctx_sent
