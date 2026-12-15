from __future__ import annotations

import asyncio
import json
import pytest
import websockets

from opendive.capture.windows import FakeCapturer
from opendive.config import Config
from opendive.rea.bridge import ReaBridge
from opendive.server.session import HEADER, BrainServer


@pytest.mark.asyncio
async def test_ws_server_session_roundtrip(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENDIVE_CONTROL_FILE", str(tmp_path / "control.json"))
    cfg = Config(host="127.0.0.1", port=0, control_port=0, log_sessions=False, default_planner="fake:demo")

    async def mock_rea_runner(cmd: list[str], timeout_s: float) -> tuple[int, str, str]:
        if "inspect-desktop-application" in cmd:
            return 0, json.dumps({"candidates": [{"family": "WPF"}], "files": []}), ""
        return 0, json.dumps({"healthy": True, "version": "7.1.0"}), ""

    rea = ReaBridge(cfg.rea, runner=mock_rea_runner, which=lambda n: "/usr/bin/rea" if n == "rea" else None)
    server = BrainServer(cfg, rea=rea)
    await server.start()

    try:
        uri = f"ws://127.0.0.1:{server.ws_port}/v1/session"
        async with websockets.connect(uri) as ws:
            # 1. session.create
            await ws.send(
                json.dumps(
                    {
                        "type": "session.create",
                        "id": "1",
                        "session": "",
                        "ts": 0.0,
                        "data": {
                            "modes": ["dry-run", "background", "drive"],
                            "mode": "dry-run",
                            "drive_consent": False,
                            "capabilities": ["ax.query", "live"],
                        },
                    }
                )
            )
            ready = json.loads(await ws.recv())
            assert ready["type"] == "session.ready"
            assert ready["data"]["rea_available"] is True

            # 2. Binary JPEG frame + metadata
            frame = FakeCapturer().capture(ts=0.1)
            await ws.send(HEADER.pack(1, frame.ts, frame.seq) + frame.jpeg)
            await ws.send(
                json.dumps(
                    {
                        "type": "media.frame.meta",
                        "id": "2",
                        "session": ready["data"]["session"],
                        "ts": 0.1,
                        "data": {"seq": frame.seq, "width": frame.width, "height": frame.height},
                    }
                )
            )

            # 3. REA inspection over WS
            await ws.send(
                json.dumps(
                    {
                        "type": "rea.inspect",
                        "id": "3",
                        "session": ready["data"]["session"],
                        "ts": 0.2,
                        "data": {"request_id": "r1", "path": "C:\\Apps\\Demo"},
                    }
                )
            )
            seen = []
            for _ in range(4):
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0))
                seen.append(msg)
                if msg["type"] == "rea.result":
                    break
            rea_msg = next(m for m in seen if m["type"] == "rea.result")
            assert rea_msg["data"]["ok"] is True
            assert rea_msg["data"]["inspection"]["families"] == ["WPF"]

            # 4. Run text task -> produces commands/annotations/agent.say
            await ws.send(
                json.dumps(
                    {
                        "type": "input.text.append",
                        "id": "4",
                        "session": ready["data"]["session"],
                        "ts": 0.3,
                        "data": {"text": "circle the button and type hello"},
                    }
                )
            )
            collected_types = set()
            for _ in range(15):
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0))
                collected_types.add(msg["type"])
                if msg["type"] == "ax.query":
                    await ws.send(
                        json.dumps(
                            {
                                "type": "ax.result",
                                "id": "ax_reply",
                                "session": ready["data"]["session"],
                                "ts": 0.35,
                                "data": {
                                    "request_id": msg["data"]["request_id"],
                                    "window_title": "Demo",
                                    "nodes": [
                                        {
                                            "path": [0, 1],
                                            "role": "Button",
                                            "title": "Search",
                                            "bounds": {"x": 520, "y": 310, "width": 140, "height": 48},
                                        }
                                    ],
                                },
                            }
                        )
                    )
                if msg["type"] == "agent.say" and "Annotated" in msg["data"].get("text", ""):
                    break
            assert "ax.query" in collected_types
            assert "overlay.annotate" in collected_types
            assert "computer.commands" in collected_types
    finally:
        await server.close()
