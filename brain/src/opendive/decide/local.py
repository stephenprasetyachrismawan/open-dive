"""Offline Windows-aware heuristic decider (zero API cost, deterministic fallback)."""
from __future__ import annotations

import re

from ..types import Frame
from .base import Answer, Decider, Question

_HIGH_RISK_WORDS = re.compile(
    r"\b(send|submit|delete|remove|erase|purchase|buy|checkout|pay|transfer|confirm|format|uninstall|publish)\b",
    re.I,
)
_LOW_RISK_WORDS = re.compile(
    r"\b(move|scroll|wait|inspect|annotate|clear_annotations|style|speed|say|note|open_url)\b",
    re.I,
)


class LocalDecider(Decider):
    name = "local"

    async def ask(
        self,
        questions: list[Question],
        *,
        text: str = "",
        images: list[Frame] | None = None,
    ) -> list[Answer]:
        answers: list[Answer] = []
        low = text.lower()
        for q in questions:
            if q.name == "risk":
                if _HIGH_RISK_WORDS.search(low):
                    score = max(0, q.levels - 1)
                    answers.append(Answer(name=q.name, score=float(score), reason="high-risk keyword detected"))
                elif _LOW_RISK_WORDS.search(low):
                    answers.append(Answer(name=q.name, score=0.0, reason="non-destructive action"))
                else:
                    answers.append(Answer(name=q.name, score=1.0, reason="standard UI action"))
            elif q.name == "step_done":
                done = (
                    "done" in low
                    or "completed" in low
                    or ("summary:" in low and "failed" not in low and "not done" not in low)
                )
                answers.append(Answer(name=q.name, value=done, probability=0.85 if done else 0.35))
            elif q.name == "needs_replan":
                answers.append(Answer(name=q.name, value=False, probability=0.2))
            else:
                val: str | bool = True if q.kind == "predicate" else (q.options[0] if q.options else "")
                answers.append(Answer(name=q.name, value=val, score=0.0, probability=0.5))
        return answers
