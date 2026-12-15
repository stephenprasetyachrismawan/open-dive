"""OpenDive MCP server (stdio + bearer-authenticated localhost HTTP) for Claude Code, Codex, and Cursor."""
from __future__ import annotations

import asyncio
import hmac
import json
import os
from contextlib import asynccontextmanager
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.types import ImageContent, TextContent
from pydantic import BaseModel, Field
from starlette.responses import Response

from ..config import load_config
from ..server.session import Session, control_file_path

Mode = Literal["dry-run", "background", "drive"]


class LocalHTTP(MCPServer):
    """Streamable HTTP MCP server requiring an explicit 32+ char Bearer token."""

    def streamable_http_app(self, **kwargs: Any) -> Any:
        token = os.environ.get("OPENDIVE_MCP_TOKEN", "")
        if len(token) < 32 or not token.isascii() or not token.isprintable() or " " in token:
            raise ValueError(
                "Set OPENDIVE_MCP_TOKEN to a random token (32+ printable ASCII characters, no spaces)"
            )
        expected = ("Bearer " + token).encode("ascii")
        kwargs.setdefault("stateless_http", True)
        app = super().streamable_http_app(**kwargs)

        def authenticate(next_app: Any) -> Any:
            async def handle(scope: dict[str, Any], receive: Any, send: Any) -> None:
                if scope["type"] == "http":
                    values = [v for k, v in scope.get("headers", []) if k.lower() == b"authorization"]
                    if len(values) != 1 or not hmac.compare_digest(values[0], expected):
                        resp = Response(status_code=401, headers={"WWW-Authenticate": "Bearer"})
                        await resp(scope, receive, send)
                        return
                await next_app(scope, receive, send)

            return handle

        app.add_middleware(authenticate)
        return app


class Decision(BaseModel):
    name: str
    kind: Literal["predicate", "choice", "score"]
    instructions: str
    options: list[str] | None = None
    levels: int | None = Field(None, ge=2, le=10)


class Bridge:
    """Connects to a running BrainServer via authenticated loopback TCP, or starts a local dry-run Session."""

    def __init__(self, *, port: int | None = None) -> None:
        self.port = port or int(os.environ.get("OPENDIVE_PORT", "8765"))
        self.local: Session | None = None

    async def close(self) -> None:
        if self.local is not None:
            await self.local.close()
            self.local = None

    async def call(self, op: str, **args: Any) -> Any:
        ctrl = control_file_path(self.port)
        if ctrl.is_file():
            try:
                info = json.loads(ctrl.read_text(encoding="utf-8"))
                reader, writer = await asyncio.open_connection(str(info["host"]), int(info["port"]), limit=16 << 20)
                try:
                    req = {"token": info["token"], "op": op, "args": args}
                    writer.write((json.dumps(req) + "\n").encode("utf-8"))
                    await writer.drain()
                    raw = await reader.readline()
                    resp = json.loads(raw.decode("utf-8"))
                finally:
                    writer.close()
                if "error" in resp:
                    raise ValueError(resp["error"])
                if "value" in resp:
                    await self.close()
                    return resp["value"]
            except (OSError, KeyError, json.JSONDecodeError):
                pass

        if self.local is None:
            self.local = Session(load_config())
        return await self.local.call(op, **args)


def build(
    bridge: Bridge | None = None,
    *,
    http: bool = False,
) -> MCPServer:
    bridge = bridge or Bridge()

    @asynccontextmanager
    async def lifespan(_server: Any):
        try:
            yield {}
        finally:
            await bridge.close()

    cls = LocalHTTP if http else MCPServer
    server = cls(
        "opendive",
        lifespan=None if http else lifespan,
    )

    @server.tool()
    async def opendive_observe() -> list[TextContent | ImageContent]:
        """Return latest screen metadata, mode, label, tasks, and optional JPEG frame."""
        data = await bridge.call("observe")
        jpeg = data.pop("jpeg", "")
        out: list[TextContent | ImageContent] = [TextContent(type="text", text=json.dumps(data))]
        if jpeg:
            out.append(ImageContent(type="image", data=jpeg, mimeType="image/jpeg"))
        return out

    @server.tool()
    async def opendive_run_task(
        text: str,
        mode: Mode = "dry-run",
        provider: str | None = None,
        decider: str | None = None,
    ) -> dict[str, Any]:
        """Start an OpenDive Windows automation task."""
        return await bridge.call("run_task", text=text, mode=mode, provider=provider, decider=decider)

    @server.tool()
    async def opendive_task_status(task_id: str) -> dict[str, Any]:
        """Get status of a specific task by id."""
        return await bridge.call("task_status", task_id=task_id)

    @server.tool()
    async def opendive_tasks() -> dict[str, Any]:
        """List active and completed OpenDive tasks."""
        return await bridge.call("tasks")

    @server.tool()
    async def opendive_act(lines: str) -> dict[str, Any]:
        """Execute OpenDive command lines validated by SafetyGate."""
        return await bridge.call("act", lines=lines)

    @server.tool()
    async def opendive_annotate(
        shape: Literal["circle", "box", "arrow", "text"],
        x: float,
        y: float,
        width: float,
        height: float,
        text: str = "",
        color: str = "#06B6D4",
    ) -> dict[str, Any]:
        """Draw a Skydive visual overlay annotation on the Windows screen."""
        label_part = f' "{text}"' if text else ""
        line = f"annotate {shape} {x} {y} {width} {height}{label_part} color={color}"
        return await bridge.call("act", lines=line)

    @server.tool()
    async def opendive_decide(questions: list[Decision], text: str = "") -> dict[str, Any]:
        """Ask typed predicate/choice/score questions about the current screen."""
        return await bridge.call(
            "decide",
            questions=[q.model_dump() for q in questions],
            text=text,
        )

    @server.tool()
    async def opendive_rea_inspect(
        path: str,
        kind: Literal["desktop", "js", "managed"] = "desktop",
    ) -> dict[str, Any]:
        """Inspect a Windows desktop app directory or executable via morluto/rea (`rea-agents`)."""
        return await bridge.call("rea_inspect", path=path, kind=kind)

    @server.tool()
    async def opendive_stop() -> dict[str, Any]:
        """Stop the active task and release held inputs."""
        return await bridge.call("stop")

    @server.tool()
    async def opendive_set_mode(mode: Mode) -> dict[str, Any]:
        """Switch mode between dry-run, background, and drive."""
        return await bridge.call("set_mode", mode=mode)

    return server
