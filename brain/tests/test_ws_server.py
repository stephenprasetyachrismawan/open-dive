from __future__ import annotations

import asyncio
import json
import pytest
import websockets

from opendive.capture.windows import FakeCapturer
from opendive.config import Config
from opendive.server.session import HEADER, BrainServer


@pytest.mark.asyncio
async def test_ws_server_session_roundtrip(tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("OPENDIVE_CONTROL_FILE", str(tmp_path / "control.json"))
    cfg = Config(host="127.0.0.1", port=0, control_port=0, log_sessions=False, default_planner="fake:demo")
    server = BrainServer(cfg)
    await server.start()

    try:
        uri = f"ws://127.0.0.1:{server.ws_port}/v1/session"
        async with websockets.connect(uri) as ws:
            # 1. session.create -> session.ready advertises STT & OCR backends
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
            assert "stt_backend" in ready["data"]
            assert "ocr_backend" in ready["data"]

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

            # 3. Profile connection test over WS using fake:demo
            await ws.send(
                json.dumps(
                    {
                        "type": "profile.test",
                        "id": "3",
                        "session": ready["data"]["session"],
                        "ts": 0.2,
                        "data": {"request_id": "pt_1", "provider": "fake:demo"},
                    }
                )
            )
            test_res = None
            for _ in range(4):
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=2.0))
                if msg["type"] == "profile.test.result":
                    test_res = msg
                    break
            assert test_res is not None
            assert test_res["data"]["ok"] is True
            assert test_res["data"]["request_id"] == "pt_1"

            # 4. Run text task -> handles ax.query (with visible_text), overlay.annotate, computer.commands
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
                                    "visible_text": "Search button\nWelcome",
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
