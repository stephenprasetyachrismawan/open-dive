"""Headless / CLI screen capture backends (mss and deterministic fake)."""
from __future__ import annotations

import time
from io import BytesIO

from PIL import Image, ImageDraw

from ..types import Frame


class FakeCapturer:
    """Produces deterministic synthetic desktop frames for offline testing and demos."""

    def __init__(self, width: int = 1280, height: int = 720) -> None:
        self.width = width
        self.height = height
        self._seq = 0

    def capture(self, *, ts: float | None = None, label: str = "OpenDive Desktop") -> Frame:
        self._seq += 1
        img = Image.new("RGB", (self.width, self.height), color=(18, 25, 38))
        draw = ImageDraw.Draw(img)
        draw.rectangle([40, 40, self.width - 40, 100], fill=(30, 41, 59), outline=(6, 182, 212))
        draw.text((64, 62), f"{label} #{self._seq}", fill=(241, 245, 249))
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=75)
        now = time.monotonic() if ts is None else ts
        return Frame(seq=self._seq, ts=now, width=self.width, height=self.height, jpeg=buf.getvalue(), mono_ts=now)


class MssCapturer:
    """Fallback local monitor capturer via `mss` when running CLI standalone."""

    def __init__(self, monitor_index: int = 1, max_width: int = 1440) -> None:
        self.monitor_index = monitor_index
        self.max_width = max_width
        self._seq = 0

    def capture(self, *, ts: float | None = None) -> Frame:
        import mss

        with mss.mss() as sct:
            mon = sct.monitors[min(self.monitor_index, len(sct.monitors) - 1)]
            shot = sct.grab(mon)
            img = Image.frombytes("RGB", shot.size, shot.rgb)
        if img.width > self.max_width:
            new_h = max(1, int(img.height * self.max_width / img.width))
            img = img.resize((self.max_width, new_h), Image.Resampling.BILINEAR)
        buf = BytesIO()
        img.save(buf, format="JPEG", quality=78)
        self._seq += 1
        now = time.monotonic() if ts is None else ts
        return Frame(
            seq=self._seq,
            ts=now,
            width=img.width,
            height=img.height,
            jpeg=buf.getvalue(),
            display_id=self.monitor_index,
            mono_ts=now,
        )
