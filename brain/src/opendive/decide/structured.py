"""Structured JSON decider layered over any streaming Provider."""
from __future__ import annotations

import json
import re

from ..providers.base import Message, Provider
from ..types import Frame
from .base import Answer, Decider, Question
from .local import LocalDecider

_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.S)


class StructuredDecider(Decider):
    def __init__(self, provider: Provider) -> None:
        self.provider = provider
        self.name = f"structured:{provider.name}"
        self._fallback = LocalDecider()

    async def ask(
        self,
        questions: list[Question],
        *,
        text: str = "",
        images: list[Frame] | None = None,
    ) -> list[Answer]:
        schema_lines = []
        for q in questions:
            desc = f"- {q.name} ({q.kind}): {q.instructions}"
            if q.options:
                desc += f" options={q.options}"
            if q.kind == "score":
                desc += f" integer 0..{q.levels - 1}"
            schema_lines.append(desc)

        system = (
            "Return ONLY a JSON object mapping each question name to its answer "
            "(boolean for predicate, integer for score, string for choice)."
        )
        prompt = f"Questions:\n" + "\n".join(schema_lines) + f"\n\nContext:\n{text}"
        try:
            raw = await self.provider.complete(
                system,
                [Message(role="user", text=prompt, images=images or [])],
                max_tokens=200,
            )
            m = _JSON_BLOCK_RE.search(raw)
            if not m:
                return await self._fallback.ask(questions, text=text, images=images)
            parsed = json.loads(m.group(0))
            out: list[Answer] = []
            for q in questions:
                val = parsed.get(q.name)
                if q.kind == "score" and isinstance(val, (int, float)):
                    out.append(Answer(name=q.name, score=float(val)))
                elif q.kind == "predicate":
                    b = bool(val)
                    out.append(Answer(name=q.name, value=b, probability=0.9 if b else 0.1))
                else:
                    out.append(Answer(name=q.name, value=str(val) if val is not None else ""))
            return out
        except Exception:
            return await self._fallback.ask(questions, text=text, images=images)
