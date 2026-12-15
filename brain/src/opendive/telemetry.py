"""Six Clocks JSONL telemetry recorder, replay formatter, and micro-benchmark."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .clock import ActionTiming, SessionClock
from .config import default_runs_dir


class Telemetry:
    """Writes local Six Clocks timing events as JSONL (never images or audio)."""

    def __init__(self, runs_dir: str | Path, clock: SessionClock, *, session_id: str) -> None:
        self.runs_dir = Path(runs_dir)
        self.clock = clock
        self.session_id = session_id
        try:
            self.runs_dir.mkdir(parents=True, exist_ok=True)
        except PermissionError:
            self.runs_dir = default_runs_dir()
            self.runs_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.runs_dir / f"{session_id}.jsonl"

    def record(self, kind: str, data: dict[str, Any]) -> None:
        entry = {
            "ts": round(self.clock.now(), 6),
            "session": self.session_id,
            "kind": kind,
            "data": data,
        }
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def record_action(self, timing: ActionTiming) -> None:
        self.record("action", timing.to_dict())


def load_run_records(path: Path) -> list[dict[str, Any]]:
    target = path
    if target.is_dir():
        files = sorted(target.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            return []
        target = files[0]
    if not target.is_file():
        return []
    out: list[dict[str, Any]] = []
    for line in target.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def format_replay_table(records: list[dict[str, Any]]) -> str:
    actions = [r["data"] for r in records if r.get("kind") == "action" and isinstance(r.get("data"), dict)]
    if not actions:
        return "No action timing records found."
    header = f"{'Turn':>4} {'Idx':>3} {'Verb':<16} {'Obs->Disp(ms)':>13} {'TTFT(ms)':>10} {'App(ms)':>9} {'Total(ms)':>10} {'OK':>4}"
    lines = [header, "-" * len(header)]
    for a in actions:
        lines.append(
            f"{str(a.get('turn', '-')):>4} "
            f"{str(a.get('index', '-')):>3} "
            f"{str(a.get('verb', ''))[:16]:<16} "
            f"{str(a.get('observe_to_dispatch_ms') or '-'):>13} "
            f"{str(a.get('inference_ttft_ms') or '-'):>10} "
            f"{str(a.get('dispatch_to_app_ms') or '-'):>9} "
            f"{str(a.get('total_feedback_ms') or '-'):>10} "
            f"{'yes' if a.get('ok', True) else 'no':>4}"
        )
    return "\n".join(lines)


def run_benchmark() -> dict[str, float]:
    """Quick local timing check of PIL frame encoding / decoding latency."""
    from io import BytesIO
    from PIL import Image

    img = Image.new("RGB", (1280, 720), color=(16, 24, 40))
    t0 = time.perf_counter()
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=75)
    t1 = time.perf_counter()
    raw = buf.getvalue()
    Image.open(BytesIO(raw)).load()
    t2 = time.perf_counter()
    return {
        "encode_1280x720_ms": round((t1 - t0) * 1000.0, 2),
        "decode_1280x720_ms": round((t2 - t1) * 1000.0, 2),
        "jpeg_bytes": float(len(raw)),
    }
