"""Privacy guardrails: target-app frame masking, sensitive title checks, zero-disk enforcement."""
from __future__ import annotations

import re
from io import BytesIO

from PIL import Image, ImageDraw

from .types import Frame, Rect

SENSITIVE_WINDOW_RE = re.compile(
    r"(1password|bitwarden|keepass|lastpass|dashlane|windows security|credential manager|"
    r"inprivate|incognito|private browsing|password|passphrase|secret key)",
    re.I,
)


def is_sensitive_window(title: str | None) -> bool:
    if not title:
        return False
    return bool(SENSITIVE_WINDOW_RE.search(title))


class FrameGuard:
    """Masks out pixels outside the declared target application's window rectangles."""

    def __init__(self, target_app: str | None = None, *, redact_sensitive_titles: bool = True) -> None:
        self.target_app = target_app
        self.redact_sensitive_titles = redact_sensitive_titles

    def mask_frame(
        self,
        frame: Frame,
        allowed_rects: list[Rect] | None,
        *,
        window_title: str | None = None,
    ) -> Frame:
        if self.redact_sensitive_titles and is_sensitive_window(window_title):
            img = Image.new("RGB", (max(1, frame.width), max(1, frame.height)), color=(10, 14, 24))
            buf = BytesIO()
            img.save(buf, format="JPEG", quality=70)
            return Frame(
                seq=frame.seq,
                ts=frame.ts,
                width=frame.width,
                height=frame.height,
                jpeg=buf.getvalue(),
                display_id=frame.display_id,
                scale=frame.scale,
                cursor=frame.cursor,
                mono_ts=frame.mono_ts,
            )

        if not self.target_app or not allowed_rects:
            return frame

        src = Image.open(BytesIO(frame.jpeg)).convert("RGB")
        canvas = Image.new("RGB", src.size, color=(12, 16, 28))
        draw = ImageDraw.Draw(canvas)
        for rect in allowed_rects:
            x0 = max(0, int(rect.x))
            y0 = max(0, int(rect.y))
            x1 = min(src.width, int(rect.right))
            y1 = min(src.height, int(rect.bottom))
            if x1 > x0 and y1 > y0:
                crop = src.crop((x0, y0, x1, y1))
                canvas.paste(crop, (x0, y0))
                draw.rectangle([x0, y0, x1 - 1, y1 - 1], outline=(6, 182, 212), width=1)
        buf = BytesIO()
        canvas.save(buf, format="JPEG", quality=80)
        return Frame(
            seq=frame.seq,
            ts=frame.ts,
            width=src.width,
            height=src.height,
            jpeg=buf.getvalue(),
            display_id=frame.display_id,
            scale=frame.scale,
            cursor=frame.cursor,
            mono_ts=frame.mono_ts,
        )
