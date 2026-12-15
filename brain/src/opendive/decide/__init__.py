"""Decision model registry."""
from __future__ import annotations

from ..config import Config, split_spec
from ..providers import get_provider
from .base import Answer, Decider, Question, needs_replan_question, risk_question, step_done_question
from .local import LocalDecider
from .structured import StructuredDecider

__all__ = [
    "Answer",
    "Decider",
    "Question",
    "LocalDecider",
    "StructuredDecider",
    "get_decider",
    "risk_question",
    "step_done_question",
    "needs_replan_question",
]


def get_decider(spec: str | None = None, config: Config | None = None) -> Decider:
    raw = (spec or "local").strip()
    if raw == "local":
        return LocalDecider()
    if raw.startswith("structured:"):
        _, _, inner = raw.partition(":")
        return StructuredDecider(get_provider(inner, config=config))
    vendor, _ = split_spec(raw)
    if vendor == "local":
        return LocalDecider()
    return StructuredDecider(get_provider(raw, config=config))
