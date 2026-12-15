"""Speech-to-text backends (Windows SAPI offline, faster-whisper, whisper CLI, OpenAI Whisper, Auto, Fake)."""
from __future__ import annotations

import asyncio
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import wave
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx

SttRunner = Callable[[list[str], float], Awaitable[tuple[int, str, str]]]


async def _default_stt_runner(cmd: list[str], timeout_s: float) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return 124, "", f"STT timed out after {timeout_s:.1f}s"
    return (
        proc.returncode if proc.returncode is not None else 1,
        out_b.decode("utf-8", errors="replace"),
        err_b.decode("utf-8", errors="replace"),
    )


def pcm16_to_wav_bytes(pcm: bytes, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)
    return buf.getvalue()


def load_wav_pcm16(path: str | Path) -> tuple[bytes, int]:
    with wave.open(str(path), "rb") as wf:
        rate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())
    return frames, rate


class SttBackend(ABC):
    @abstractmethod
    async def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> str: ...


class FakeStt(SttBackend):
    def __init__(self, canned: str = "open wifi settings") -> None:
        self.canned = canned

    async def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> str:
        if not pcm:
            return ""
        return self.canned


class OpenAiWhisperStt(SttBackend):
    def __init__(self, model: str = "whisper-1", api_key_env: str = "OPENAI_API_KEY") -> None:
        self.model = model
        self.api_key_env = api_key_env

    async def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> str:
        if not pcm:
            return ""
        key = os.environ.get(self.api_key_env, "").strip()
        if not key:
            raise RuntimeError(f"Missing {self.api_key_env} for OpenAI Whisper STT")
        wav_bytes = pcm16_to_wav_bytes(pcm, sample_rate=sample_rate)
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers={"Authorization": f"Bearer {key}"},
                data={"model": self.model},
                files={"file": ("speech.wav", wav_bytes, "audio/wav")},
            )
            resp.raise_for_status()
            return str(resp.json().get("text", "")).strip()


class LocalWhisperCliStt(SttBackend):
    """Uses local whisper.cpp / whisper CLI if installed; keeps temp WAV strictly ephemeral."""

    def __init__(
        self,
        executable: str = "whisper",
        *,
        runner: SttRunner | None = None,
        which: Callable[[str], str | None] | None = None,
    ) -> None:
        self.executable = executable
        self._runner = runner or _default_stt_runner
        self._which = which or shutil.which

    async def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> str:
        if not pcm:
            return ""
        exe = self._which(self.executable)
        if not exe:
            raise RuntimeError(f"Local STT executable {self.executable!r} not found on PATH")
        wav_bytes = pcm16_to_wav_bytes(pcm, sample_rate=sample_rate)
        with tempfile.TemporaryDirectory(prefix="opendive-stt-") as tmpdir:
            wav_path = Path(tmpdir) / "utt.wav"
            wav_path.write_bytes(wav_bytes)
            await self._runner(
                [exe, str(wav_path), "--output_format", "txt", "--output_dir", tmpdir],
                30.0,
            )
            txt_path = Path(tmpdir) / "utt.txt"
            return txt_path.read_text(encoding="utf-8").strip() if txt_path.is_file() else ""


class FasterWhisperStt(SttBackend):
    """Offline faster-whisper backend when `faster_whisper` package is installed."""

    def __init__(self, model_size: str = "base") -> None:
        self.model_size = model_size
        self._model = None

    async def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> str:
        if not pcm:
            return ""
        if importlib.util.find_spec("faster_whisper") is None:
            raise RuntimeError("faster_whisper is not installed")
        wav_bytes = pcm16_to_wav_bytes(pcm, sample_rate=sample_rate)

        def _sync_transcribe() -> str:
            from faster_whisper import WhisperModel

            if self._model is None:
                self._model = WhisperModel(self.model_size, device="auto", compute_type="int8")
            with tempfile.TemporaryDirectory(prefix="opendive-fw-") as tmpdir:
                wav_path = Path(tmpdir) / "utt.wav"
                wav_path.write_bytes(wav_bytes)
                segments, _ = self._model.transcribe(str(wav_path), vad_filter=True)
                return " ".join(s.text.strip() for s in segments).strip()

        return await asyncio.to_thread(_sync_transcribe)


class WindowsSapiStt(SttBackend):
    """Zero-dependency offline STT on Windows via built-in System.Speech.Recognition."""

    def __init__(
        self,
        *,
        runner: SttRunner | None = None,
        which: Callable[[str], str | None] | None = None,
        platform: str | None = None,
    ) -> None:
        self._runner = runner or _default_stt_runner
        self._which = which or shutil.which
        self._platform = platform or sys.platform

    def _resolve_powershell(self) -> str | None:
        return self._which("powershell.exe") or self._which("powershell")

    async def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> str:
        if not pcm:
            return ""
        if self._platform != "win32":
            raise RuntimeError("Windows SAPI STT is only available on Windows")
        ps = self._resolve_powershell()
        if not ps:
            raise RuntimeError("powershell.exe not found for Windows SAPI STT")

        wav_bytes = pcm16_to_wav_bytes(pcm, sample_rate=sample_rate)
        with tempfile.TemporaryDirectory(prefix="opendive-sapi-") as tmpdir:
            wav_path = Path(tmpdir) / "utt.wav"
            wav_path.write_bytes(wav_bytes)
            escaped = str(wav_path).replace("'", "''")
            script = (
                "Add-Type -AssemblyName System.Speech; "
                "$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
                "$rec.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); "
                f"$rec.SetInputToWaveFile('{escaped}'); "
                "$out = @(); "
                "while ($true) { $r = $rec.Recognize(); if ($null -eq $r) { break }; $out += $r.Text }; "
                "$rec.Dispose(); "
                "Write-Output ($out -join ' ')"
            )
            code, stdout, stderr = await self._runner(
                [ps, "-NoProfile", "-NonInteractive", "-Command", script],
                20.0,
            )
            if code != 0 and not stdout.strip():
                raise RuntimeError(f"Windows SAPI STT failed (exit {code}): {stderr.strip()}")
            return stdout.strip()


class AutoStt(SttBackend):
    """Selects best available STT backend: faster-whisper -> whisper CLI -> OpenAI Whisper -> Windows SAPI."""

    def __init__(
        self,
        *,
        runner: SttRunner | None = None,
        which: Callable[[str], str | None] | None = None,
        platform: str | None = None,
        has_faster_whisper: bool | None = None,
    ) -> None:
        self._runner = runner or _default_stt_runner
        self._which = which or shutil.which
        self._platform = platform or sys.platform
        self._has_fw = (
            has_faster_whisper
            if has_faster_whisper is not None
            else (importlib.util.find_spec("faster_whisper") is not None)
        )

    def resolve_backend(self) -> SttBackend:
        if self._has_fw:
            return FasterWhisperStt()
        if self._which("whisper"):
            return LocalWhisperCliStt("whisper", runner=self._runner, which=self._which)
        if os.environ.get("OPENAI_API_KEY", "").strip():
            return OpenAiWhisperStt()
        if self._platform == "win32":
            return WindowsSapiStt(runner=self._runner, which=self._which, platform=self._platform)
        raise RuntimeError(
            "No STT backend available. Install faster-whisper (`pip install faster-whisper`), "
            "whisper CLI, set OPENAI_API_KEY, or run on Windows for built-in SAPI speech recognition."
        )

    async def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> str:
        if not pcm:
            return ""
        backend = self.resolve_backend()
        return await backend.transcribe(pcm, sample_rate=sample_rate)


def detect_stt_backend(
    *,
    which: Callable[[str], str | None] | None = None,
    platform: str | None = None,
) -> str:
    finder = which or shutil.which
    plat = platform or sys.platform
    if importlib.util.find_spec("faster_whisper") is not None:
        return "faster-whisper (offline)"
    if finder("whisper"):
        return "whisper CLI (offline)"
    if os.environ.get("OPENAI_API_KEY", "").strip():
        return "openai-whisper (cloud)"
    if plat == "win32" and (finder("powershell.exe") or finder("powershell")):
        return "windows-sapi (offline)"
    return "unavailable (install faster-whisper, whisper CLI, or set OPENAI_API_KEY)"


def make_stt(spec: str) -> SttBackend:
    raw = (spec or "auto").strip()
    low = raw.lower()
    if low in {"auto", ""}:
        return AutoStt()
    if low.startswith("fake"):
        _, _, text = raw.partition(":")
        return FakeStt(canned=text or "open wifi settings")
    if low.startswith("sapi"):
        return WindowsSapiStt()
    if low.startswith("faster-whisper"):
        _, _, model = raw.partition(":")
        return FasterWhisperStt(model_size=model or "base")
    if low.startswith("openai"):
        _, _, model = raw.partition(":")
        return OpenAiWhisperStt(model=model or "whisper-1")
    if low.startswith("local"):
        _, _, exe = raw.partition(":")
        return LocalWhisperCliStt(executable=exe or "whisper")
    return AutoStt()
