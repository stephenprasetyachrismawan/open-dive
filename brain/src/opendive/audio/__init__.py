"""Voice activity detection and speech-to-text backends."""

from .stt import (
    AutoStt,
    FakeStt,
    FasterWhisperStt,
    LocalWhisperCliStt,
    OpenAiWhisperStt,
    SttBackend,
    WindowsSapiStt,
    detect_stt_backend,
    make_stt,
)
from .vad import EnergyVad, VadEvent

__all__ = [
    "AutoStt",
    "EnergyVad",
    "VadEvent",
    "SttBackend",
    "FakeStt",
    "FasterWhisperStt",
    "OpenAiWhisperStt",
    "LocalWhisperCliStt",
    "WindowsSapiStt",
    "detect_stt_backend",
    "make_stt",
]
