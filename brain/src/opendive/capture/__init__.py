"""Screen capture ring buffer, pixel change gate, local OCR, and capture backends."""

from .gate import FrameGate
from .ocr import LocalOcrEngine, detect_ocr_backend
from .ring import FrameRing
from .windows import FakeCapturer, MssCapturer

__all__ = ["FrameGate", "FrameRing", "FakeCapturer", "MssCapturer", "LocalOcrEngine", "detect_ocr_backend"]
