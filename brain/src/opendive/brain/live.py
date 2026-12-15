"""Live mode coordinator: continuous voice + changed frames + realtime tool execution."""
from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from ..commands import Command, parse_all
from ..decide.base import Decider, step_done_question
from ..providers.base import LiveEvent, RealtimeProvider, ToolSpec
from ..rea.bridge import ReaBridge
from ..safety.gate import SafetyGate
from ..safety.killswitch import KillSwitch
from ..tasks import TaskStore
from ..types import Frame, UiNode
from .loop import CommandSink


LIVE_TOOLS: list[ToolSpec] = [
    ToolSpec(
        name="act",
        description="Execute one or more OpenDive command lines (click, type, press, drag, scroll, annotate, style).",
        parameters={
            "type": "object",
            "properties": {"lines": {"type": "string", "description": "Command lines separated by newline."}},
            "required": ["lines"],
        },
    ),
    ToolSpec(
        name="find",
        description="Find a UI control by label in the active Windows UI Automation tree.",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Label or automation id substring."}},
            "required": ["query"],
        },
    ),
    ToolSpec(
        name="annotate",
        description="Draw a visual overlay annotation (circle, box, arrow, text) on screen.",
        parameters={
            "type": "object",
            "properties": {
                "shape": {"type": "string", "enum": ["circle", "box", "arrow", "text"]},
                "x": {"type": "number"},
                "y": {"type": "number"},
                "width": {"type": "number"},
                "height": {"type": "number"},
                "text": {"type": "string"},
                "color": {"type": "string"},
            },
            "required": ["shape", "x", "y", "width", "height"],
        },
    ),
    ToolSpec(
        name="check",
        description="Ask the decider whether a step or condition has completed on the current screen.",
        parameters={
            "type": "object",
            "properties": {"question": {"type": "string"}},
            "required": ["question"],
        },
    ),
    ToolSpec(
        name="rea_inspect",
        description="Inspect a Windows application directory or binary with morluto/rea (`rea-agents`).",
        parameters={
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
        },
    ),
    ToolSpec(
        name="say",
        description="Show a short text message in the on-screen speech bubble.",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    ),
    ToolSpec(
        name="task",
        description="Add, activate, or finish a visible task item.",
        parameters={
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["add", "activate", "done"]},
                "value": {"type": "string"},
            },
            "required": ["action", "value"],
        },
    ),
]


class LiveSession:
    """Runs an always-on multimodal session with the same SafetyGate & KillSwitch."""

    def __init__(
        self,
        *,
        provider: RealtimeProvider,
        executor: CommandSink,
        gate: SafetyGate,
        killswitch: KillSwitch,
        decider: Decider | None = None,
        tasks: TaskStore | None = None,
        rea: ReaBridge | None = None,
        ui_nodes_fn: Callable[[], Awaitable[list[UiNode]]] | None = None,
        latest_frame_fn: Callable[[], Frame | None] | None = None,
        on_transcript: Callable[[str, str, bool], Awaitable[None]] | None = None,
        on_audio: Callable[[bytes], Awaitable[None]] | None = None,
        on_say: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        self.provider = provider
        self.executor = executor
        self.gate = gate
        self.killswitch = killswitch
        self.decider = decider
        self.tasks = tasks or TaskStore()
        self.rea = rea or ReaBridge()
        self.ui_nodes_fn = ui_nodes_fn
        self.latest_frame_fn = latest_frame_fn
        self.on_transcript = on_transcript
        self.on_audio = on_audio
        self.on_say = on_say
        self._running = False
        self._task: asyncio.Task[None] | None = None

    async def start(self, system: str | None = None) -> None:
        sys_prompt = system or (
            "You are OpenDive Live for Windows. You watch the screen continuously and hear the user. "
            "Use `find` before `act` when locating buttons, `annotate` to circle or explain UI elements, "
            "and `say` for concise responses."
        )
        await self.provider.connect(sys_prompt, LIVE_TOOLS)
        self._running = True
        self._task = asyncio.create_task(self._consume_events())

    async def send_audio(self, pcm16: bytes) -> None:
        if self._running:
            await self.provider.send_audio(pcm16)

    async def send_frame(self, frame: Frame) -> None:
        if self._running:
            await self.provider.send_frame(frame)

    async def send_text(self, text: str) -> None:
        if self._running:
            await self.provider.send_text(text)

    async def stop(self) -> None:
        self._running = False
        await self.provider.close()
        if self._task is not None:
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _consume_events(self) -> None:
        async for ev in self.provider.events():
            if not self._running or self.killswitch.triggered:
                break
            await self._handle_event(ev)

    async def _handle_event(self, ev: LiveEvent) -> None:
        if ev.kind == "transcript" and self.on_transcript is not None:
            await self.on_transcript(ev.role, ev.text, ev.final)
        elif ev.kind == "audio" and self.on_audio is not None:
            await self.on_audio(ev.audio)
        elif ev.kind == "tool_call":
            result = await self._execute_tool(ev.tool_name, ev.tool_args)
            await self.provider.send_tool_result(ev.call_id, result)

    async def _execute_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if self.killswitch.triggered:
            return {"ok": False, "error": "stopped"}

        frame = self.latest_frame_fn() if self.latest_frame_fn else None

        if name == "act":
            lines = str(args.get("lines", ""))
            w = frame.width if frame else 1920
            h = frame.height if frame else 1080
            parsed = parse_all(lines, width=w, height=h)
            executed = []
            for item in parsed:
                if not isinstance(item, Command):
                    executed.append({"raw": item.raw, "ok": False, "error": item.reason})
                    continue
                verdict = await self.gate.check_and_confirm(item, frame, f"live tool act: {item.raw}")
                if verdict.action == "deny":
                    executed.append({"raw": item.raw, "ok": False, "error": verdict.reason})
                    continue
                res = await self.executor.execute(item, frame)
                executed.append({"raw": item.raw, "ok": res.ok, "error": res.error})
            return {"ok": True, "results": executed}

        if name == "find":
            query = str(args.get("query", "")).lower().strip()
            nodes = await self.ui_nodes_fn() if self.ui_nodes_fn else []
            matches = [
                n.to_dict()
                for n in nodes
                if query and ((n.title and query in n.title.lower()) or (n.automation_id and query in n.automation_id.lower()))
            ]
            return {"ok": True, "matches": matches[:10]}

        if name == "annotate":
            cmd = Command(
                "annotate",
                {
                    "shape": args.get("shape", "circle"),
                    "x": float(args.get("x", 0)),
                    "y": float(args.get("y", 0)),
                    "width": float(args.get("width", 40)),
                    "height": float(args.get("height", 40)),
                    "text": args.get("text"),
                    "color": args.get("color"),
                    "ttl_ms": 8000,
                },
                "annotate",
                0,
            )
            res = await self.executor.execute(cmd, frame)
            return {"ok": res.ok, "error": res.error}

        if name == "check":
            if self.decider is None:
                return {"ok": True, "done": False}
            ans = await self.decider.ask(
                [step_done_question()],
                text=str(args.get("question", "")),
                images=[frame] if frame else None,
            )
            return {"ok": True, "done": bool(ans and ans[0].value), "probability": ans[0].probability if ans else None}

        if name == "rea_inspect":
            path = str(args.get("path", ""))
            insp = await self.rea.inspect_desktop_application(path)
            return insp.to_dict()

        if name == "say":
            text = str(args.get("text", ""))
            if self.on_say is not None:
                await self.on_say(text)
            return {"ok": True}

        if name == "task":
            act = str(args.get("action", "add"))
            val = str(args.get("value", ""))
            if act == "add":
                item = self.tasks.add(val)
                return {"ok": True, "task": item.to_dict()}
            if act == "activate":
                item = self.tasks.activate(val)
                return {"ok": item is not None}
            if act == "done":
                item = self.tasks.finish(val)
                return {"ok": item is not None}

        return {"ok": False, "error": f"Unknown tool {name}"}
