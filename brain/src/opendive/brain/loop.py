"""Streaming planner loop: intent fast-path -> stream model -> line parse -> safety -> execute."""
from __future__ import annotations

import asyncio
import sys
import time
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Protocol, TextIO

from ..capture.ocr import LocalOcrEngine
from ..clock import ActionTiming, SessionClock
from ..commands import Command, LineParser, Rejected, coordinate_space
from ..decide.base import Decider, step_done_question
from ..intent import IntentRouter
from ..providers.base import Message, Provider
from ..safety.gate import SafetyGate
from ..safety.killswitch import KillSwitch
from ..tasks import TaskStore
from ..telemetry import Telemetry
from ..types import ActionResult, Frame, UiNode
from .prompt import build_context, system_prompt


@dataclass(slots=True)
class BrainConfig:
    max_turns: int = 8
    max_seconds: float = 120.0
    max_tokens: int = 800
    frames_per_turn: int = 1
    app_response_timeout_s: float = 1.5
    dry_run: bool = True
    verify_done: bool = True
    done_threshold: float = 0.5
    coordinate_space: str = "auto"


@dataclass(slots=True)
class RunResult:
    status: str  # done | unverified | max_turns | timeout | stopped | error
    summary: str = ""
    turns: int = 0
    commands: int = 0
    timings: list[ActionTiming] = field(default_factory=list)
    error: str | None = None
    verified_p: float | None = None


class FrameSource(Protocol):
    def latest(self, n: int = 1) -> list[Frame]: ...
    def newest(self) -> Frame | None: ...
    async def wait_first(self, timeout: float = 5.0) -> Frame | None: ...
    async def wait_change_after(self, t: float, timeout: float = 1.5) -> Frame | None: ...


class CommandSink(Protocol):
    async def execute(self, cmd: Command, frame: Frame | None) -> ActionResult: ...
    def release_all(self) -> None: ...


class Printer:
    def __init__(self, clock: SessionClock, out: TextIO | None = None) -> None:
        self.clock = clock
        self.out = out or sys.stdout

    def __call__(self, msg: str) -> None:
        self.out.write(f"[{self.clock.now():7.3f}] {msg}\n")
        self.out.flush()


class Brain:
    def __init__(
        self,
        *,
        provider: Provider,
        decider: Decider | None,
        ring: FrameSource,
        executor: CommandSink,
        gate: SafetyGate,
        clock: SessionClock,
        telemetry: Telemetry | None = None,
        tasks: TaskStore | None = None,
        killswitch: KillSwitch | None = None,
        config: BrainConfig | None = None,
        printer: Printer | Callable[[str], None] | None = None,
        intent_router: IntentRouter | None = None,
        ui_nodes_fn: Callable[[], Awaitable[list[UiNode]]] | None = None,
        visible_text_fn: Callable[[], Awaitable[str]] | None = None,
        ocr: LocalOcrEngine | None = None,
        on_label: Callable[[str], Awaitable[None]] | None = None,
        on_say: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self.provider = provider
        self.decider = decider
        self.ring = ring
        self.executor = executor
        self.gate = gate
        self.clock = clock
        self.telemetry = telemetry
        self.tasks = tasks or TaskStore()
        self.killswitch = killswitch or KillSwitch()
        self.config = config or BrainConfig()
        self.printer = printer or Printer(clock)
        self.intent_router = intent_router or IntentRouter()
        self.ui_nodes_fn = ui_nodes_fn
        self.visible_text_fn = visible_text_fn
        self.ocr = ocr
        self.on_label = on_label
        self.on_say = on_say

    async def _set_label(self, label: str) -> None:
        if self.on_label is not None:
            await self.on_label(label)

    async def _dispatch_command(
        self,
        cmd: Command,
        frame: Frame | None,
        *,
        turn: int,
        t_observe: float | None,
        t_transport: float,
        t_first: float | None,
        t_done: float | None,
        context_text: str,
        timings: list[ActionTiming],
        history: list[str],
    ) -> tuple[bool, str | None]:
        if self.killswitch.triggered:
            return False, None

        if cmd.verb == "say":
            msg = str(cmd.args.get("text", ""))
            self.printer(f"say: {msg}")
            if self.on_say is not None:
                await self.on_say(msg)
            return True, None

        if cmd.verb == "note":
            history.append(f"note: {cmd.args.get('text', '')}")
            return True, None

        if cmd.verb == "task":
            act = cmd.args.get("action")
            if act == "add":
                self.tasks.add(cmd.args["title"])
            elif act == "activate":
                self.tasks.activate(cmd.args["id"])
            elif act == "done":
                self.tasks.finish(cmd.args["id"])
            return True, None

        if cmd.verb == "done":
            return False, str(cmd.args.get("text", "Done"))

        verdict = await self.gate.check_and_confirm(cmd, frame, context_text)
        if verdict.action == "deny":
            self.printer(f"DENIED {cmd.raw}: {verdict.reason}")
            history.append(f"DENIED {cmd.raw}: {verdict.reason}")
            return True, None

        if verdict.action == "confirm" and not self.gate.live:
            self.printer(f"[dry-run would ask] {cmd.raw} ({verdict.reason})")

        await self._set_label("Working")
        t_dispatch = self.clock.now()
        res = await self.executor.execute(cmd, frame)
        t_app = self.clock.now()
        if not res.ok:
            self.printer(f"FAILED {cmd.raw}: {res.error}")
            history.append(f"FAILED {cmd.raw}: {res.error}")
        else:
            history.append(cmd.raw)

        timing = ActionTiming(
            turn=turn,
            index=cmd.index,
            verb=cmd.verb,
            raw=cmd.raw,
            t_observe=t_observe,
            t_transport=t_transport,
            t_inference_first=t_first,
            t_inference_done=t_done,
            t_dispatch=t_dispatch,
            t_app_response=t_app,
            t_feedback=self.clock.now(),
            risk_ms=verdict.decision_ms,
            ok=res.ok,
            error=res.error,
        )
        timings.append(timing)
        if self.telemetry is not None:
            self.telemetry.record_action(timing)
        return True, None

    async def run(self, request: str) -> RunResult:
        t_start = time.monotonic()
        timings: list[ActionTiming] = []
        history: list[str] = []

        # 1. Fast local intent routing
        direct = self.intent_router.match(request)
        if direct is not None:
            if direct.kind == "stop":
                self.killswitch.trigger("voice_stop")
                self.executor.release_all()
                await self._set_label("Idle")
                return RunResult(status="stopped", summary=direct.summary, turns=0, commands=0)

            frame = self.ring.newest()
            if direct.kind == "locate_and_annotate" and direct.target_query:
                nodes = await self.ui_nodes_fn() if self.ui_nodes_fn else []
                q = direct.target_query.lower()
                matched = next(
                    (n for n in nodes if n.bounds and n.title and q in n.title.lower()),
                    None,
                )
                if matched and matched.bounds:
                    b = matched.bounds
                    cmd = Command(
                        "annotate",
                        {
                            "shape": "circle",
                            "x": b.x,
                            "y": b.y,
                            "width": max(24.0, b.width),
                            "height": max(24.0, b.height),
                            "text": matched.title,
                            "color": "#06B6D4",
                            "ttl_ms": 8000,
                        },
                        f'annotate circle {b.x} {b.y} {b.width} {b.height} "{matched.title}"',
                        0,
                    )
                    await self.executor.execute(cmd, frame)
                    await self._set_label("Done")
                    return RunResult(status="done", summary=f"Highlighted {matched.title}", turns=1, commands=1)

            if direct.commands:
                await self._set_label("Working")
                for cmd in direct.commands:
                    await self._dispatch_command(
                        cmd,
                        frame,
                        turn=1,
                        t_observe=frame.ts if frame else self.clock.now(),
                        t_transport=self.clock.now(),
                        t_first=self.clock.now(),
                        t_done=self.clock.now(),
                        context_text=request,
                        timings=timings,
                        history=history,
                    )
                await self._set_label("Done")
                return RunResult(
                    status="done",
                    summary=direct.summary,
                    turns=1,
                    commands=len(timings),
                    timings=timings,
                )

        # 2. Multi-turn streaming vision/UIA planner loop
        space = coordinate_space(self.provider, self.config.coordinate_space)
        sys_msg = system_prompt(space)
        done_summary: str | None = None

        for turn in range(1, self.config.max_turns + 1):
            if self.killswitch.triggered:
                self.executor.release_all()
                await self._set_label("Paused")
                return RunResult(status="stopped", summary="Interrupted", turns=turn - 1, commands=len(timings), timings=timings)

            if (time.monotonic() - t_start) > self.config.max_seconds:
                await self._set_label("Paused")
                return RunResult(status="timeout", summary="Run time budget reached", turns=turn - 1, commands=len(timings), timings=timings)

            await self._set_label("Thinking")
            frame = await self.ring.wait_first(timeout=2.0)
            ui_nodes = await self.ui_nodes_fn() if self.ui_nodes_fn else []
            visible_text = await self.visible_text_fn() if self.visible_text_fn else ""
            named_count = sum(1 for n in ui_nodes if n.title and n.title.strip())
            if not visible_text.strip() and named_count < 5 and self.ocr is not None and frame is not None:
                visible_text = await self.ocr.extract_text(frame.jpeg)
            ctx = build_context(
                request,
                frame=frame,
                history=history,
                ui_nodes=ui_nodes,
                visible_text=visible_text,
                turn=turn,
            )
            t_obs = frame.ts if frame else self.clock.now()

            parser = LineParser(
                width=frame.width if frame else 1280,
                height=frame.height if frame else 720,
                space=space,
            )

            t_transport = self.clock.now()
            t_first: float | None = None
            t_done: float | None = None
            saw_done = False

            try:
                msg = Message(role="user", text=ctx, images=[frame] if frame else [])
                async for chunk in self.provider.stream(sys_msg, [msg], max_tokens=self.config.max_tokens):
                    if self.killswitch.triggered:
                        break
                    if t_first is None:
                        t_first = self.clock.now()
                    for parsed in parser.feed(chunk):
                        if isinstance(parsed, Rejected):
                            self.printer(f"REJECTED {parsed.raw}: {parsed.reason}")
                            continue
                        keep_going, summary = await self._dispatch_command(
                            parsed,
                            frame,
                            turn=turn,
                            t_observe=t_obs,
                            t_transport=t_transport,
                            t_first=t_first,
                            t_done=None,
                            context_text=ctx,
                            timings=timings,
                            history=history,
                        )
                        if not keep_going:
                            saw_done = True
                            done_summary = summary or "Done"
                            break
                    if saw_done or self.killswitch.triggered:
                        break

                if not saw_done and not self.killswitch.triggered:
                    for parsed in parser.flush():
                        if isinstance(parsed, Command):
                            keep_going, summary = await self._dispatch_command(
                                parsed,
                                frame,
                                turn=turn,
                                t_observe=t_obs,
                                t_transport=t_transport,
                                t_first=t_first,
                                t_done=self.clock.now(),
                                context_text=ctx,
                                timings=timings,
                                history=history,
                            )
                            if not keep_going:
                                saw_done = True
                                done_summary = summary or "Done"
                                break
                t_done = self.clock.now()
            except Exception as exc:
                await self._set_label("Error")
                self.executor.release_all()
                return RunResult(
                    status="error",
                    summary=str(exc),
                    turns=turn,
                    commands=len(timings),
                    timings=timings,
                    error=str(exc),
                )

            if self.killswitch.triggered:
                self.executor.release_all()
                await self._set_label("Paused")
                return RunResult(status="stopped", summary="Stopped by kill-switch", turns=turn, commands=len(timings), timings=timings)

            if saw_done:
                verified_p: float | None = None
                if self.config.verify_done and self.decider is not None:
                    newest = self.ring.newest() or frame
                    ans = await self.decider.ask(
                        [step_done_question()],
                        text=f"Task: {request}\nSummary: {done_summary}\nHistory: {history[-5:]}",
                        images=[newest] if newest else None,
                    )
                    if ans and ans[0].probability is not None:
                        verified_p = ans[0].probability
                await self._set_label("Done")
                status = "done" if (verified_p is None or verified_p >= self.config.done_threshold) else "unverified"
                return RunResult(
                    status=status,
                    summary=done_summary or "Done",
                    turns=turn,
                    commands=len(timings),
                    timings=timings,
                    verified_p=verified_p,
                )

            # Wait briefly for screen response before next turn
            await self.ring.wait_change_after(t_done or self.clock.now(), timeout=self.config.app_response_timeout_s)

        await self._set_label("Paused")
        return RunResult(
            status="max_turns",
            summary="Reached maximum planner turns",
            turns=self.config.max_turns,
            commands=len(timings),
            timings=timings,
        )
