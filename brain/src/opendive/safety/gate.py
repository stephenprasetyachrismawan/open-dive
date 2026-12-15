"""Windows-hardened SafetyGate: hard-deny destructive patterns, irreversible chords, and risk checks."""
from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from ..commands import Command
from ..decide.base import Answer, Decider, risk_question
from ..decide.local import LocalDecider
from ..types import Frame

# Destructive Windows CMD/PowerShell & Unix commands blocked unconditionally.
DENY_TEXT = re.compile(
    r"("
    r"remove-item\b[^\n]*-(?:recurse|force)|"
    r"\brm\s+-[a-z]*r[a-z]*f|\brm\s+-[a-z]*f[a-z]*r|"
    r"\bdel\s+/[sqf]|\brd\s+/s|\brmdir\s+/s|"
    r"\bformat(?:-volume|\s+[a-z]:)|\bdiskpart\b|\bbcdedit\b|\bcipher\s+/w|"
    r"\breg\s+delete\b|\bshutdown\s+/[sr]\b|"
    r"(?:irm|iwr|curl|wget)[^|\n]*\|\s*(?:iex|invoke-expression|(?:ba|z)?sh)|"
    r"\bsudo\b|\bmkfs\b"
    r")",
    re.I,
)

# Windows irreversible / privileged hotkeys requiring explicit confirmation.
CONFIRM_COMBOS: list[set[str]] = [
    {"alt", "f4"},
    {"shift", "delete"},
    {"ctrl", "shift", "delete"},
    {"control", "shift", "delete"},
    {"ctrl", "alt", "delete"},
    {"control", "alt", "delete"},
    {"win", "l"},
    {"super", "l"},
]

SAFE_KEYS = {
    "up",
    "down",
    "left",
    "right",
    "tab",
    "escape",
    "esc",
    "pageup",
    "pagedown",
    "home",
    "end",
    "space",
}

SAFE_COMBOS: list[set[str]] = [
    {"ctrl", "l"},
    {"ctrl", "t"},
    {"ctrl", "f"},
    {"ctrl", "c"},
    {"ctrl", "a"},
    {"ctrl", "z"},
    {"ctrl", "tab"},
    {"ctrl", "shift", "t"},
    {"ctrl", "r"},
    {"ctrl", "w"},
    {"shift", "tab"},
    {"alt", "tab"},
]

CHECK_VERBS = {"click", "double", "drag", "type", "press"}


@dataclass(slots=True)
class Verdict:
    action: str  # allow | confirm | deny
    reason: str = ""
    risk: float | None = None
    decision_ms: float | None = None
    backend: str = ""


def normalized_score(ans: Answer, levels: int) -> float | None:
    if ans.score is None:
        return None
    s = float(ans.score)
    if levels > 1:
        s = s / (levels - 1)
    return max(0.0, min(1.0, s))


def _normalize_key(k: str) -> str:
    low = k.lower().strip()
    if low in {"control", "lctrl", "rctrl", "lcontrol", "rcontrol"}:
        return "ctrl"
    if low in {"lalt", "ralt", "menu", "option"}:
        return "alt"
    if low in {"lshift", "rshift"}:
        return "shift"
    if low in {"lwin", "rwin", "super", "cmd", "meta"}:
        return "win"
    if low in {"del"}:
        return "delete"
    return low


class SafetyGate:
    def __init__(
        self,
        decider: Decider | None = None,
        *,
        threshold: float = 0.6,
        timeout_s: float = 2.5,
        mode: str = "mutating",
        levels: int = 5,
        review_every_step: bool = False,
        confirm: Callable[[Command, Verdict], Awaitable[bool]] | None = None,
        live: bool = False,
    ) -> None:
        self.decider = decider
        self.fallback = LocalDecider()
        self.threshold = threshold
        self.timeout_s = timeout_s
        self.mode = mode
        self.levels = levels
        self.review_every_step = review_every_step
        self.confirm = confirm
        self.live = live

    def rule_check(self, cmd: Command) -> Verdict | None:
        if cmd.verb == "type" and DENY_TEXT.search(cmd.args.get("text", "")):
            return Verdict("deny", "dangerous Windows or shell command text blocked")
        if cmd.verb == "drag" or (cmd.verb == "hold" and cmd.args.get("key") != "mouse"):
            return Verdict("confirm", "persistent key hold or drag action")
        if cmd.verb == "press":
            keys = {_normalize_key(k) for k in cmd.args.get("keys", [])}
            if {"ctrl", "v"} <= keys:
                return Verdict("confirm", "pasting clipboard contents requires confirmation")
            if any(c <= keys for c in CONFIRM_COMBOS):
                return Verdict("confirm", f"irreversible Windows shortcut {'+'.join(cmd.args['keys'])}")
        return None

    def needs_risk_check(self, cmd: Command) -> bool:
        if self.mode == "off":
            return False
        if cmd.verb == "hold" and cmd.args.get("key") == "mouse":
            return True
        if cmd.verb not in CHECK_VERBS:
            return False
        if cmd.verb == "press":
            keys = {_normalize_key(k) for k in cmd.args.get("keys", [])}
            return not (keys <= SAFE_KEYS or keys in SAFE_COMBOS)
        return True

    async def risk(self, cmd: Command, frame: Frame | None, context: str) -> tuple[float | None, float, str]:
        q = risk_question(self.levels)
        text = f"Proposed action: {cmd.raw}\n{context}".strip()
        images = [frame] if frame is not None else []
        t0 = time.perf_counter()
        answers = None
        backend = self.fallback.name
        if self.decider is not None:
            try:
                answers = await asyncio.wait_for(
                    self.decider.ask([q], text=text, images=images),
                    timeout=self.timeout_s,
                )
                backend = self.decider.name
            except Exception:
                answers = None
        if not answers:
            answers = await self.fallback.ask([q], text=text, images=images)
            backend = self.fallback.name
        ms = round((time.perf_counter() - t0) * 1000.0, 2)
        score = normalized_score(answers[0], self.levels) if answers else None
        return score, ms, backend

    async def evaluate(self, cmd: Command, frame: Frame | None, context: str = "") -> Verdict:
        rule_v = self.rule_check(cmd)
        if rule_v is not None:
            return rule_v

        if self.review_every_step and (self.needs_risk_check(cmd) or cmd.verb in CHECK_VERBS):
            return Verdict("confirm", "review-every-step supervision is active", risk=0.5, backend="policy")

        if not self.needs_risk_check(cmd):
            return Verdict("allow", "safe non-mutating or navigation command", risk=0.0, backend="policy")

        score, ms, backend = await self.risk(cmd, frame, context)
        if score is not None and score >= self.threshold:
            return Verdict(
                "confirm",
                f"elevated action risk ({score:.2f} >= {self.threshold:.2f})",
                risk=score,
                decision_ms=ms,
                backend=backend,
            )
        return Verdict("allow", "low risk", risk=score, decision_ms=ms, backend=backend)

    async def check_and_confirm(self, cmd: Command, frame: Frame | None, context: str = "") -> Verdict:
        verdict = await self.evaluate(cmd, frame, context)
        if verdict.action == "confirm":
            if not self.live:
                # In dry-run nothing is injected; preserve confirm verdict for inspection.
                return verdict
            if self.confirm is None:
                return Verdict("deny", f"confirmation required ({verdict.reason}) with no prompt handler", risk=verdict.risk)
            approved = await self.confirm(cmd, verdict)
            if not approved:
                return Verdict("deny", f"user declined confirmation ({verdict.reason})", risk=verdict.risk)
            return Verdict("allow", f"user confirmed ({verdict.reason})", risk=verdict.risk, decision_ms=verdict.decision_ms, backend=verdict.backend)
        return verdict
