"""Lightweight energy-based VAD for PCM16 16kHz mono audio chunks."""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass


def pcm16_rms(pcm: bytes) -> float:
    count = len(pcm) // 2
    if count == 0:
        return 0.0
    samples = struct.unpack(f"<{count}h", pcm[: count * 2])
    mean_sq = sum(s * s for s in samples) / count
    return math.sqrt(mean_sq) / 32768.0


@dataclass(slots=True)
class VadEvent:
    state: str  # speech_start | speech | silence | utterance_end
    rms: float
    audio: bytes = b""


class EnergyVad:
    """Detects speech start and utterance end on 16kHz PCM16 frames."""

    def __init__(self, *, threshold_rms: float = 0.015, silence_end_ms: int = 650, sample_rate: int = 16000) -> None:
        self.threshold_rms = threshold_rms
        self.silence_end_ms = silence_end_ms
        self.sample_rate = sample_rate
        self._in_speech = False
        self._silence_ms = 0.0
        self._buffer = bytearray()

    def feed(self, pcm: bytes) -> VadEvent:
        rms = pcm16_rms(pcm)
        chunk_ms = (len(pcm) / 2 / self.sample_rate) * 1000.0
        if rms >= self.threshold_rms:
            was_in = self._in_speech
            self._in_speech = True
            self._silence_ms = 0.0
            self._buffer.extend(pcm)
            return VadEvent("speech" if was_in else "speech_start", rms)

        if self._in_speech:
            self._buffer.extend(pcm)
            self._silence_ms += chunk_ms
            if self._silence_ms >= self.silence_end_ms:
                audio = bytes(self._buffer)
                self.reset()
                return VadEvent("utterance_end", rms, audio=audio)
            return VadEvent("speech", rms)

        return VadEvent("silence", rms)

    def flush(self) -> bytes:
        audio = bytes(self._buffer)
        self.reset()
        return audio

    def reset(self) -> None:
        self._in_speech = False
        self._silence_ms = 0.0
        self._buffer.clear()
