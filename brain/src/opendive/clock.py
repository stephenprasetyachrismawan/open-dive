"""Session monotonic clock and Six Clocks latency breakdown."""
from __future__ import annotations

import time
from dataclasses import dataclass, field


class SessionClock:
    """Monotonic clock relative to session start."""

    def __init__(self, start: float | None = None) -> None:
        self._start = time.monotonic() if start is None else start

    def now(self) -> float:
        return max(0.0, time.monotonic() - self._start)

    def from_mono(self, mono_ts: float) -> float:
        return max(0.0, mono_ts - self._start)


@dataclass(slots=True)
class ActionTiming:
    """Six Clocks timing breakdown for a single dispatched action."""

    turn: int
    index: int
    verb: str
    raw: str
    t_observe: float | None = None
    t_transport: float | None = None
    t_inference_first: float | None = None
    t_inference_done: float | None = None
    t_dispatch: float | None = None
    t_app_response: float | None = None
    t_feedback: float | None = None
    risk_ms: float | None = None
    ok: bool = True
    error: str | None = None
    extra: dict[str, float | str | bool] = field(default_factory=dict)

    @property
    def observe_to_dispatch_ms(self) -> float | None:
        if self.t_observe is None or self.t_dispatch is None:
            return None
        return round((self.t_dispatch - self.t_observe) * 1000.0, 2)

    @property
    def inference_ttft_ms(self) -> float | None:
        if self.t_transport is None or self.t_inference_first is None:
            return None
        return round((self.t_inference_first - self.t_transport) * 1000.0, 2)

    @property
    def dispatch_to_app_ms(self) -> float | None:
        if self.t_dispatch is None or self.t_app_response is None:
            return None
        return round((self.t_app_response - self.t_dispatch) * 1000.0, 2)

    @property
    def total_feedback_ms(self) -> float | None:
        if self.t_observe is None or self.t_feedback is None:
            return None
        return round((self.t_feedback - self.t_observe) * 1000.0, 2)

    def to_dict(self) -> dict[str, object]:
        return {
            "turn": self.turn,
            "index": self.index,
            "verb": self.verb,
            "raw": self.raw,
            "t_observe": self.t_observe,
            "t_transport": self.t_transport,
            "t_inference_first": self.t_inference_first,
            "t_inference_done": self.t_inference_done,
            "t_dispatch": self.t_dispatch,
            "t_app_response": self.t_app_response,
            "t_feedback": self.t_feedback,
            "risk_ms": self.risk_ms,
            "observe_to_dispatch_ms": self.observe_to_dispatch_ms,
            "inference_ttft_ms": self.inference_ttft_ms,
            "dispatch_to_app_ms": self.dispatch_to_app_ms,
            "total_feedback_ms": self.total_feedback_ms,
            "ok": self.ok,
            "error": self.error,
        }
