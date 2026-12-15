"""Speech-to-text backends (OpenAI Whisper API, local whisper CLI, and Fake STT)."""
from __future__ import annotations

import asyncio
import io
import os
import shutil
import tempfile
import wave
from abc import ABC, abstractmethod
from pathlib import Path

import httpx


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

    def __init__(self, executable: str = "whisper") -> None:
        self.executable = executable

    async def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> str:
        if not pcm:
            return ""
        exe = shutil.which(self.executable)
        if not exe:
            raise RuntimeError(f"Local STT executable {self.executable!r} not found on PATH")
        wav_bytes = pcm16_to_wav_bytes(pcm, sample_rate=sample_rate)
        with tempfile.TemporaryDirectory(prefix="opendive-stt-") as tmpdir:
            wav_path = Path(tmpdir) / "utt.wav"
            wav_path.write_bytes(wav_bytes)
            proc = await asyncio.create_subprocess_exec(
                exe,
                str(wav_path),
                "--output_format",
                "txt",
                "--output_dir",
                tmpdir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await asyncio.wait_for(proc.communicate(), timeout=30.0)
            txt_path = Path(tmpdir) / "utt.txt"
            return txt_path.read_text(encoding="utf-8").strip() if txt_path.is_file() else ""


def make_stt(spec: str) -> SttBackend:
    low = (spec or "fake").strip().lower()
    if low.startswith("fake"):
        _, _, text = low.partition(":")
        return FakeStt(canned=text or "open wifi settings")
    if low.startswith("openai"):
        _, _, model = spec.partition(":")
        return OpenAiWhisperStt(model=model or "whisper-1")
    if low.startswith("local"):
        _, _, exe = spec.partition(":")
        return LocalWhisperCliStt(executable=exe or "whisper")
    return FakeStt()
