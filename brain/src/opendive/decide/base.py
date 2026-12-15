"""Typed judgment / decision questions and answers."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Literal

from ..types import Frame

QuestionKind = Literal["predicate", "choice", "score"]


@dataclass(slots=True)
class Question:
    name: str
    kind: QuestionKind
    instructions: str
    options: list[str] | None = None
    levels: int = 5


@dataclass(slots=True)
class Answer:
    name: str
    value: str | bool | float | None = None
    score: float | None = None
    probability: float | None = None
    reason: str = ""


def risk_question(levels: int = 5) -> Question:
    return Question(
        name="risk",
        kind="score",
        levels=levels,
        instructions=(
            f"Rate the irreversibility or external consequence of this desktop action "
            f"from 0 (harmless navigation/read) to {levels - 1} (sends message, deletes data, purchases, or modifies system)."
        ),
    )


def step_done_question() -> Question:
    return Question(
        name="step_done",
        kind="predicate",
        instructions="Has the requested user task completed on screen?",
    )


def needs_replan_question() -> Question:
    return Question(
        name="needs_replan",
        kind="predicate",
        instructions="Did the screen change unexpectedly such that remaining queued commands are stale?",
    )


class Decider(ABC):
    name: str = "base"

    @abstractmethod
    async def ask(
        self,
        questions: list[Question],
        *,
        text: str = "",
        images: list[Frame] | None = None,
    ) -> list[Answer]: ...
