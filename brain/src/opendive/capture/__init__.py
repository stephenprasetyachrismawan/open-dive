"""Screen capture ring buffer, pixel change gate, and capture backends."""

from .gate import FrameGate
from .ring import FrameRing
from .windows import FakeCapturer, MssCapturer

__all__ = ["FrameGate", "FrameRing", "FakeCapturer", "MssCapturer"]
