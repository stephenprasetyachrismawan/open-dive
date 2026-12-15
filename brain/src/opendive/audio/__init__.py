"""Voice activity detection and speech-to-text backends."""

from .stt import FakeStt, LocalWhisperCliStt, OpenAiWhisperStt, SttBackend, make_stt
from .vad import EnergyVad, VadEvent

__all__ = [
    "EnergyVad",
    "VadEvent",
    "SttBackend",
    "FakeStt",
    "OpenAiWhisperStt",
    "LocalWhisperCliStt",
    "make_stt",
]
