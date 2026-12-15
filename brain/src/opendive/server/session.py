"""WebSocket session handler, binary media framing (>BdI), and authenticated loopback TCP control."""
from __future__ import annotations

import asyncio
import base64
import json
import os
import secrets
import struct
import time
import uuid
from pathlib import Path
from typing import Any

from websockets.asyncio.server import Server, ServerConnection, serve

from ..audio.stt import SttBackend, detect_stt_backend, make_stt
from ..brain.live import LiveSession
from ..brain.loop import Brain, BrainConfig
from ..capture.ocr import LocalOcrEngine, detect_ocr_backend
from ..capture.ring import FrameRing
from ..clock import SessionClock
from ..config import Config, default_data_dir
from ..decide import Question, get_decider
from ..privacy import FrameGuard, is_sensitive_window
from ..providers import get_provider, get_realtime_provider
from ..providers.openai_compatible import discover_models
from ..safety.gate import SafetyGate
from ..safety.killswitch import KillSwitch
from ..tasks import TaskStore
from ..telemetry import Telemetry
from ..types import Frame, Rect, UiNode
from .dispatch import DryRunSink, WireSink

HEADER = struct.Struct(">BdI")  # kind (uint8), ts (float64), seq (uint32)
MODES = {"dry-run", "background", "drive"}


def control_file_path(port: int) -> Path:
    override = os.environ.get("OPENDIVE_CONTROL_FILE")
    if override:
        return Path(override)
    return default_data_dir() / f"control-{port}.json"


class Session:
    def __init__(
        self,
        cfg: Config,
        ws: ServerConnection | None = None,
        *,
        ocr: LocalOcrEngine | None = None,
    ) -> None:
        self.cfg = cfg
        self.ws = ws
        self.local = ws is None
        self.id = "s_" + uuid.uuid4().hex[:16]
        self.clock = SessionClock()
        self.ring = FrameRing(cfg.ring_size)
        self.tasks = TaskStore()
        self.killswitch = KillSwitch(escape_window_s=cfg.safety.escape_kill_window_s)
        self.stt: SttBackend = make_stt(cfg.stt_backend)
        self.ocr: LocalOcrEngine | None = ocr or (LocalOcrEngine(backend=cfg.ocr_backend) if cfg.ocr_enabled else None)

        self.mode = "dry-run"
        self.modes = {"dry-run"}
        self.consent = False
        self.cursor_speed = cfg.cursor_speed
        self.review_every_step = cfg.safety.review_every_step
        self.target_app: str | None = None
        self.capabilities: set[str] = set()
        self.status = "Idle"

        self._pending: dict[str, asyncio.Future[Any]] = {}
        self._pending_meta: dict[int, dict[str, Any]] = {}
        self._pending_frames: dict[int, tuple[float, bytes]] = {}
        self._audio_buf = bytearray()
        self._media_seq = 0
        self._active_task: asyncio.Task[Any] | None = None
        self._live: LiveSession | None = None
        self._latest_nodes: list[UiNode] = []
        self._visible_text: str = ""
        self._target_rects: list[Rect] = []
        self._window_title: str | None = None
        self._guard = FrameGuard()

        self.telemetry: Telemetry | None = None
        if cfg.log_sessions:
            self.telemetry = Telemetry(cfg.runs_dir, self.clock, session_id=self.id)

    async def emit(self, kind: str, data: dict[str, Any] | None = None, **kwargs: Any) -> None:
        if self.ws is None:
            return
        payload = dict(data or {})
        payload.update(kwargs)
        msg = {
            "type": kind,
            "id": "evt_" + uuid.uuid4().hex[:16],
            "session": self.id,
            "ts": round(self.clock.now(), 6),
            "data": payload,
        }
        await self.ws.send(json.dumps(msg, allow_nan=False))

    async def emit_media(self, kind: int, payload: bytes) -> None:
        if self.ws is None or not payload:
            return
        self._media_seq += 1
        frame = HEADER.pack(kind, self.clock.now(), self._media_seq) + payload
        await self.ws.send(frame)

    async def request(
        self,
        key: str,
        kind: str,
        timeout_s: float,
        data: dict[str, Any],
    ) -> dict[str, Any] | None:
        if self.ws is None:
            return None
        loop = asyncio.get_running_loop()
        fut: asyncio.Future[Any] = loop.create_future()
        self._pending[key] = fut
        try:
            await self.emit(kind, data)
            return await asyncio.wait_for(fut, timeout=timeout_s)
        except TimeoutError:
            return None
        finally:
            self._pending.pop(key, None)

    def _resolve(self, key: str, value: Any) -> None:
        fut = self._pending.get(key)
        if fut is not None and not fut.done():
            fut.set_result(value)

    async def set_label(self, label: str) -> None:
        if label != self.status:
            self.status = label
            await self.emit("computer.label.updated", label=label)

    def validate_mode(self, mode: str) -> None:
        if mode not in MODES or mode not in self.modes:
            raise ValueError(f"Mode {mode!r} is unavailable on this client")
        if mode == "drive" and not self.consent and self.cfg.safety.require_drive_consent:
            raise ValueError("Drive mode requires explicit drive_consent=True")

    async def handle_binary(self, payload: bytes) -> None:
        if len(payload) < HEADER.size:
            return
        kind, ts, seq = HEADER.unpack_from(payload, 0)
        body = payload[HEADER.size :]
        if kind == 1:  # JPEG screen frame
            meta = self._pending_meta.pop(seq, None)
            if meta is not None:
                await self._commit_frame(seq, ts, body, meta)
            else:
                self._pending_frames[seq] = (ts, body)
        elif kind == 2:  # Mic PCM16 16kHz
            self._audio_buf.extend(body)
            if self._live is not None:
                await self._live.send_audio(body)

    async def _commit_frame(self, seq: int, ts: float, jpeg: bytes, meta: dict[str, Any]) -> None:
        cursor_raw = meta.get("cursor")
        cursor = (float(cursor_raw[0]), float(cursor_raw[1])) if isinstance(cursor_raw, list) and len(cursor_raw) == 2 else None
        frame = Frame(
            seq=seq,
            ts=ts,
            width=int(meta.get("width", 1280)),
            height=int(meta.get("height", 720)),
            jpeg=jpeg,
            display_id=int(meta.get("display_id", 0)),
            scale=float(meta.get("scale", 1.0)),
            cursor=cursor,
        )
        masked = self._guard.mask_frame(frame, self._target_rects or None, window_title=self._window_title)
        await self.ring.push(masked)
        if self._live is not None:
            await self._live.send_frame(masked)

    async def handle_text(self, raw: str) -> None:
        msg = json.loads(raw)
        kind = str(msg.get("type", ""))
        data = msg.get("data") or {}
        if not isinstance(data, dict):
            await self.emit("error", code="invalid_payload", message="data must be an object")
            return

        if kind == "session.create":
            modes = data.get("modes") or ["dry-run"]
            self.modes = MODES.intersection(modes) | {"dry-run"}
            self.consent = data.get("drive_consent") is True
            req_mode = str(data.get("mode", "dry-run"))
            self.validate_mode(req_mode)
            self.mode = req_mode
            self.capabilities = {str(c) for c in (data.get("capabilities") or [])}
            self.target_app = data.get("target_app")
            self._guard = FrameGuard(self.target_app)
            await self.emit(
                "session.ready",
                session=self.id,
                mode=self.mode,
                modes=sorted(self.modes),
                stt_backend=detect_stt_backend(),
                ocr_backend=detect_ocr_backend(),
            )
            await self.set_label("Idle")
            return

        if kind == "media.frame.meta":
            seq = int(data.get("seq", 0))
            pending = self._pending_frames.pop(seq, None)
            if pending is not None:
                ts, jpeg = pending
                await self._commit_frame(seq, ts, jpeg, data)
            else:
                self._pending_meta[seq] = data
            return

        if kind == "input.audio.end":
            pcm = bytes(self._audio_buf)
            self._audio_buf.clear()
            try:
                text = await self.stt.transcribe(pcm)
            except Exception as exc:
                await self.emit("error", code="stt_failed", message=str(exc))
                return
            if text:
                await self.emit("live.transcript", role="user", text=text, final=True)
                await self.start_task(text)
            return

        if kind == "input.text.append":
            text = str(data.get("text", "")).strip()
            if not text:
                return
            if "review_every_step" in data:
                self.review_every_step = bool(data["review_every_step"])
            if "mode" in data and data["mode"] != self.mode:
                self.validate_mode(str(data["mode"]))
                self.mode = str(data["mode"])
            await self.start_task(
                text,
                provider_spec=data.get("provider"),
                decider_spec=data.get("decider"),
            )
            return

        if kind == "client.state":
            if "drive_consent" in data:
                self.consent = data["drive_consent"] is True
            if "mode" in data:
                self.validate_mode(str(data["mode"]))
                self.mode = str(data["mode"])
            if "cursor_speed" in data:
                self.cursor_speed = str(data["cursor_speed"])
            if "review_every_step" in data:
                self.review_every_step = bool(data["review_every_step"])
            if "target_app" in data:
                self.target_app = data.get("target_app")
                self._guard = FrameGuard(self.target_app)
            return

        if kind == "computer.command.results":
            batch_id = str(data.get("batch_id", ""))
            self._resolve(f"batch:{batch_id}", data)
            return

        if kind == "confirm.reply":
            cid = str(data.get("confirm_id", ""))
            self._resolve(f"confirm:{cid}", bool(data.get("approved", False)))
            return

        if kind == "computer.input.nack":
            reason = str(data.get("reason", "user_input"))
            self.killswitch.trigger(reason)
            await self.stop(notify=True)
            return

        if kind == "ax.result":
            req_id = str(data.get("request_id", ""))
            self._window_title = data.get("window_title")
            self._visible_text = str(data.get("visible_text") or "")
            raw_nodes = data.get("nodes") or []
            nodes: list[UiNode] = []
            for raw_n in raw_nodes:
                if not isinstance(raw_n, dict):
                    continue
                b = raw_n.get("bounds")
                rect = (
                    Rect(float(b["x"]), float(b["y"]), float(b["width"]), float(b["height"]))
                    if isinstance(b, dict)
                    else None
                )
                nodes.append(
                    UiNode(
                        path=[int(p) for p in raw_n.get("path", [])],
                        role=raw_n.get("role"),
                        title=raw_n.get("title"),
                        value=raw_n.get("value"),
                        actions=[str(a) for a in raw_n.get("actions", [])],
                        automation_id=raw_n.get("automation_id") or raw_n.get("automationId"),
                        class_name=raw_n.get("class_name") or raw_n.get("className"),
                        is_enabled=raw_n.get("is_enabled"),
                        bounds=rect,
                    )
                )
            self._latest_nodes = nodes
            rects = []
            for tr in data.get("target_rects") or []:
                if isinstance(tr, dict):
                    rects.append(Rect(float(tr["x"]), float(tr["y"]), float(tr["width"]), float(tr["height"])))
            self._target_rects = rects
            self._resolve(f"ax:{req_id}", nodes)
            return

        if kind == "profile.test":
            req_id = str(data.get("request_id", "pt_1"))
            spec = str(data.get("provider", self.cfg.default_planner))
            endpoint = data.get("endpoint")
            t0 = time.perf_counter()
            try:
                prov = get_provider(spec, config=self.cfg, base_url=endpoint)
                ok, reply = await prov.test_connection()
            except Exception as exc:
                ok, reply = False, str(exc)
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            await self.emit(
                "profile.test.result",
                request_id=req_id,
                ok=ok,
                latency_ms=latency_ms,
                message=reply,
            )
            return

        if kind == "profile.discover_models":
            req_id = str(data.get("request_id", "pm_1"))
            endpoint = str(data.get("endpoint") or self.cfg.ollama_base_url)
            try:
                models = await discover_models(endpoint)
                await self.emit("profile.models.result", request_id=req_id, ok=True, models=models)
            except Exception as exc:
                await self.emit(
                    "profile.models.result",
                    request_id=req_id,
                    ok=False,
                    models=[],
                    error=str(exc),
                )
            return

        if kind == "live.start":
            await self.live_start(provider_spec=data.get("provider"))
            return

        if kind == "live.stop":
            await self.live_stop()
            return

        if kind == "task.activate":
            self.tasks.activate(str(data.get("task_id", "")))
            await self.emit("task.list", tasks=self.tasks.to_payload())
            return

        if kind == "task.finish":
            self.tasks.finish(str(data.get("task_id", "")))
            await self.emit("task.list", tasks=self.tasks.to_payload())
            return

        if kind == "task.dismiss":
            self.tasks.dismiss(str(data.get("task_id", "")))
            await self.emit("task.list", tasks=self.tasks.to_payload())
            return

        if kind == "overlay.style":
            await self.emit("overlay.style", data)
            return

        if kind == "stop":
            self.killswitch.trigger("stop_request")
            await self.stop(notify=True)
            return

        await self.emit("error", code="unknown_message", message=f"Unsupported message type {kind!r}")

    async def _confirm_via_ws(self, cmd: Any, verdict: Any) -> bool:
        if self.ws is None:
            return False
        cid = "c_" + uuid.uuid4().hex[:10]
        approved = await self.request(
            f"confirm:{cid}",
            "confirm.request",
            30.0,
            {
                "confirm_id": cid,
                "command": cmd.raw,
                "reason": verdict.reason,
                "timeout_s": 30.0,
                "x": cmd.args.get("x"),
                "y": cmd.args.get("y"),
            },
        )
        return bool(approved)

    async def _query_ax_nodes(self) -> list[UiNode]:
        if self.ws is None or "ax.query" not in self.capabilities:
            return self._latest_nodes
        req_id = "ax_" + uuid.uuid4().hex[:8]
        res = await self.request(
            f"ax:{req_id}",
            "ax.query",
            2.0,
            {"request_id": req_id, "target_app": self.target_app},
        )
        return res if isinstance(res, list) else self._latest_nodes

    async def _get_visible_text(self) -> str:
        if is_sensitive_window(self._window_title):
            return ""
        return self._visible_text

    def _build_brain(self, provider_spec: str | None = None, decider_spec: str | None = None) -> Brain:
        provider = get_provider(provider_spec or self.cfg.default_planner, config=self.cfg)
        decider = get_decider(decider_spec or self.cfg.default_decider, config=self.cfg)
        live = self.mode in {"background", "drive"}
        gate = SafetyGate(
            decider=decider,
            threshold=self.cfg.safety.risk_threshold,
            timeout_s=self.cfg.safety.risk_timeout_s,
            review_every_step=self.review_every_step,
            confirm=self._confirm_via_ws if self.ws is not None else None,
            live=live,
        )
        sink = (
            WireSink(
                self.emit,
                self.request,
                mode_getter=lambda: self.mode,
                speed_getter=lambda: self.cursor_speed,
            )
            if self.ws is not None
            else DryRunSink()
        )
        return Brain(
            provider=provider,
            decider=decider,
            ring=self.ring,
            executor=sink,
            gate=gate,
            clock=self.clock,
            telemetry=self.telemetry,
            tasks=self.tasks,
            killswitch=self.killswitch,
            config=BrainConfig(
                max_turns=self.cfg.max_turns,
                max_seconds=self.cfg.max_seconds,
                max_tokens=self.cfg.max_tokens,
                frames_per_turn=self.cfg.frames_per_turn,
                app_response_timeout_s=self.cfg.app_response_timeout_s,
                dry_run=not live,
                coordinate_space=self.cfg.coordinate_space,
            ),
            ui_nodes_fn=self._query_ax_nodes,
            visible_text_fn=self._get_visible_text,
            ocr=self.ocr,
            on_label=self.set_label,
            on_say=lambda txt: self.emit("agent.say", text=txt),
        )

    async def start_task(
        self,
        text: str,
        *,
        provider_spec: str | None = None,
        decider_spec: str | None = None,
    ) -> dict[str, Any]:
        if self._active_task is not None and not self._active_task.done():
            self.killswitch.trigger("preempted_by_new_task")
            await self._active_task
        self.killswitch.reset()
        item = self.tasks.add(text, active=True)
        await self.emit("task.list", tasks=self.tasks.to_payload())

        brain = self._build_brain(provider_spec=provider_spec, decider_spec=decider_spec)

        async def _runner() -> dict[str, Any]:
            result = await brain.run(text)
            if result.status == "done":
                self.tasks.finish(item.id)
            await self.emit("task.list", tasks=self.tasks.to_payload())
            await self.emit("agent.say", text=result.summary)
            return {
                "task_id": item.id,
                "status": result.status,
                "summary": result.summary,
                "turns": result.turns,
                "commands": result.commands,
            }

        self._active_task = asyncio.create_task(_runner())
        return item.to_dict()

    async def live_start(self, provider_spec: str | None = None) -> None:
        if self._live is not None:
            return
        spec = provider_spec or self.cfg.live_provider
        rt = get_realtime_provider(spec)
        live = self.mode in {"background", "drive"}
        gate = SafetyGate(
            decider=get_decider(self.cfg.default_decider, config=self.cfg),
            threshold=self.cfg.safety.risk_threshold,
            timeout_s=self.cfg.safety.risk_timeout_s,
            review_every_step=self.review_every_step,
            confirm=self._confirm_via_ws if self.ws is not None else None,
            live=live,
        )
        sink = (
            WireSink(
                self.emit,
                self.request,
                mode_getter=lambda: self.mode,
                speed_getter=lambda: self.cursor_speed,
            )
            if self.ws is not None
            else DryRunSink()
        )
        self._live = LiveSession(
            provider=rt,
            executor=sink,
            gate=gate,
            killswitch=self.killswitch,
            tasks=self.tasks,
            ui_nodes_fn=self._query_ax_nodes,
            latest_frame_fn=self.ring.newest,
            on_transcript=lambda r, t, f: self.emit("live.transcript", role=r, text=t, final=f),
            on_audio=lambda pcm: self.emit_media(3, pcm),
            on_say=lambda txt: self.emit("agent.say", text=txt),
        )
        await self._live.start()
        await self.emit("live.state", on=True, provider=spec, fps=self.cfg.live_active_fps)

    async def live_stop(self) -> None:
        if self._live is not None:
            await self._live.stop()
            self._live = None
        await self.emit("live.state", on=False)

    async def stop(self, *, notify: bool = True) -> None:
        self.killswitch.trigger("stopped")
        if self._live is not None:
            await self.live_stop()
        if self._active_task is not None and not self._active_task.done():
            self._active_task.cancel()
            try:
                await self._active_task
            except BaseException:
                pass
        for fut in list(self._pending.values()):
            if not fut.done():
                fut.cancel()
        if notify:
            await self.set_label("Paused")

    async def close(self) -> None:
        await self.stop(notify=False)

    async def call(self, op: str, **args: Any) -> Any:
        if op == "observe":
            f = self.ring.newest()
            return {
                "frame_seq": f.seq if f else 0,
                "width": f.width if f else 0,
                "height": f.height if f else 0,
                "mode": self.mode,
                "label": self.status,
                "tasks": self.tasks.to_payload(),
                "jpeg": base64.b64encode(f.jpeg).decode("ascii") if f else "",
            }
        if op == "tasks":
            return {"tasks": self.tasks.to_payload()}
        if op == "task_status":
            t = self.tasks.get(str(args.get("task_id", "")))
            if t is None:
                raise ValueError("Task not found")
            return t.to_dict()
        if op == "set_mode":
            m = str(args.get("mode", "dry-run"))
            self.validate_mode(m)
            self.mode = m
            await self.emit("client.state", mode=self.mode)
            return {"mode": self.mode}
        if op == "stop":
            await self.stop(notify=True)
            return {"ok": True}
        if op == "run_task":
            text = str(args.get("text", "")).strip()
            if not text:
                raise ValueError("text is required")
            if args.get("mode"):
                self.validate_mode(str(args["mode"]))
                self.mode = str(args["mode"])
            return await self.start_task(
                text,
                provider_spec=args.get("provider"),
                decider_spec=args.get("decider"),
            )
        if op == "act":
            from ..commands import parse_all

            lines = str(args.get("lines", ""))
            f = self.ring.newest()
            cmds = parse_all(lines, width=f.width if f else 1920, height=f.height if f else 1080)
            sink = (
                WireSink(
                    self.emit,
                    self.request,
                    mode_getter=lambda: self.mode,
                    speed_getter=lambda: self.cursor_speed,
                )
                if self.ws is not None
                else DryRunSink()
            )
            gate = SafetyGate(live=self.mode in {"background", "drive"}, review_every_step=self.review_every_step)
            out = []
            for item in cmds:
                if not hasattr(item, "verb"):
                    out.append({"ok": False, "error": item.reason})
                    continue
                v = await gate.check_and_confirm(item, f, f"mcp act: {item.raw}")
                if v.action == "deny":
                    out.append({"verb": item.verb, "ok": False, "error": v.reason})
                    continue
                r = await sink.execute(item, f)
                out.append({"verb": item.verb, "ok": r.ok, "error": r.error})
            return {"results": out}
        if op == "decide":
            dec = get_decider(args.get("decider") or self.cfg.default_decider, config=self.cfg)
            f = self.ring.newest()
            qs = [
                Question(
                    name=str(q.get("name", "q")),
                    kind=q.get("kind", "predicate"),
                    instructions=str(q.get("instructions", "")),
                    options=q.get("options"),
                    levels=int(q.get("levels", 5)),
                )
                for q in (args.get("questions") or [])
            ]
            ans = await dec.ask(qs, text=str(args.get("text", "")), images=[f] if f else None)
            return {
                "answers": [
                    {"name": a.name, "value": a.value, "score": a.score, "probability": a.probability, "reason": a.reason}
                    for a in ans
                ]
            }
        raise ValueError(f"Unknown operation {op!r}")


class BrainServer:
    """Hosts the WebSocket session endpoint and an authenticated loopback TCP control bridge."""

    def __init__(self, cfg: Config, *, ocr: LocalOcrEngine | None = None) -> None:
        self.cfg = cfg
        self.ocr = ocr
        self.active_session: Session | None = None
        self.control_token = secrets.token_hex(32)
        self.ws_server: Server | None = None
        self.control_server: asyncio.AbstractServer | None = None
        self.ws_port = cfg.port
        self.control_port = cfg.control_port

    async def _ws_handler(self, ws: ServerConnection) -> None:
        session = Session(self.cfg, ws=ws, ocr=self.ocr)
        self.active_session = session
        try:
            async for message in ws:
                if isinstance(message, bytes):
                    await session.handle_binary(message)
                else:
                    await session.handle_text(message)
        finally:
            await session.close()
            if self.active_session is session:
                self.active_session = None

    async def _control_handler(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            line = await reader.readline()
            if not line:
                return
            req = json.loads(line.decode("utf-8"))
            if req.get("token") != self.control_token:
                writer.write((json.dumps({"error": "unauthorized"}) + "\n").encode("utf-8"))
                await writer.drain()
                return
            if self.active_session is None:
                self.active_session = Session(self.cfg, ws=None, ocr=self.ocr)
            val = await self.active_session.call(str(req.get("op", "")), **(req.get("args") or {}))
            writer.write((json.dumps({"value": val}) + "\n").encode("utf-8"))
            await writer.drain()
        except Exception as exc:
            writer.write((json.dumps({"error": str(exc)}) + "\n").encode("utf-8"))
            await writer.drain()
        finally:
            writer.close()

    async def start(self) -> None:
        self.ws_server = await serve(self._ws_handler, self.cfg.host, self.cfg.port, max_size=16 * 1024 * 1024)
        ws_sock = self.ws_server.sockets[0]
        self.ws_port = int(ws_sock.getsockname()[1])

        ctrl_port = self.cfg.control_port if self.cfg.port != 0 else 0
        self.control_server = await asyncio.start_server(self._control_handler, "127.0.0.1", ctrl_port)
        ctrl_sock = self.control_server.sockets[0]
        self.control_port = int(ctrl_sock.getsockname()[1])

        ctrl_path = control_file_path(self.ws_port)
        ctrl_path.parent.mkdir(parents=True, exist_ok=True)
        ctrl_path.write_text(
            json.dumps({"host": "127.0.0.1", "port": self.control_port, "token": self.control_token}),
            encoding="utf-8",
        )

    async def close(self) -> None:
        ctrl_path = control_file_path(self.ws_port)
        if ctrl_path.is_file():
            try:
                ctrl_path.unlink()
            except OSError:
                pass
        if self.active_session is not None:
            await self.active_session.close()
        if self.control_server is not None:
            self.control_server.close()
            await self.control_server.wait_closed()
        if self.ws_server is not None:
            self.ws_server.close()
            await self.ws_server.wait_closed()
