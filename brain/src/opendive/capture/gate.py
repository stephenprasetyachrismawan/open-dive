"""Pixel-difference and heartbeat gate to avoid sending redundant screen frames."""
from __future__ import annotations

from io import BytesIO

from PIL import Image, ImageChops


class FrameGate:
    def __init__(
        self,
        *,
        min_diff_ratio: float = 0.008,
        heartbeat_s: float = 4.0,
        min_interval_s: float = 0.15,
    ) -> None:
        self.min_diff_ratio = min_diff_ratio
        self.heartbeat_s = heartbeat_s
        self.min_interval_s = min_interval_s
        self._last_thumb: Image.Image | None = None
        self._last_sent_ts: float | None = None

    @staticmethod
    def _thumb(jpeg: bytes) -> Image.Image:
        img = Image.open(BytesIO(jpeg)).convert("L")
        return img.resize((64, 36), Image.Resampling.BILINEAR)

    def change_ratio(self, jpeg: bytes) -> float:
        thumb = self._thumb(jpeg)
        if self._last_thumb is None:
            return 1.0
        diff = ImageChops.difference(self._last_thumb, thumb)
        # Count pixels changing by > 12 luminance steps
        data = diff.get_flattened_data() if hasattr(diff, "get_flattened_data") else diff.getdata()
        changed = sum(1 for px in data if px > 12)
        return changed / max(1, len(data))

    def should_send(self, jpeg: bytes, ts: float) -> tuple[bool, float]:
        ratio = self.change_ratio(jpeg)
        if self._last_sent_ts is None:
            self._last_thumb = self._thumb(jpeg)
            self._last_sent_ts = ts
            return True, ratio
        dt = ts - self._last_sent_ts
        if dt < self.min_interval_s:
            return False, ratio
        if ratio >= self.min_diff_ratio or dt >= self.heartbeat_s:
            self._last_thumb = self._thumb(jpeg)
            self._last_sent_ts = ts
            return True, ratio
        return False, ratio
