from __future__ import annotations

import json
import pytest
from starlette.testclient import TestClient

from opendive.config import Config
from opendive.mcp import Bridge, build
from opendive.server.session import BrainServer


@pytest.mark.asyncio
async def test_mcp_bridge_talk_to_running_brain_server(tmp_path, monkeypatch: pytest.MonkeyPatch):
    ctrl_file = tmp_path / "control.json"
    monkeypatch.setenv("OPENDIVE_CONTROL_FILE", str(ctrl_file))

    cfg = Config(host="127.0.0.1", port=0, control_port=0, log_sessions=False, default_planner="fake:demo")
    server = BrainServer(cfg)
    await server.start()

    try:
        bridge = Bridge(port=server.ws_port)
        obs = await bridge.call("observe")
        assert obs["mode"] == "dry-run"

        act = await bridge.call("act", lines='annotate circle 10 10 50 50 "Hi"\n')
        assert act["results"][0]["ok"] is True

        dec = await bridge.call(
            "decide",
            questions=[{"name": "risk", "kind": "score", "instructions": "rate", "levels": 5}],
            text="move 10 20",
        )
        assert dec["answers"][0]["score"] == 0.0
    finally:
        await server.close()


def test_mcp_http_bearer_authentication_enforced(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("OPENDIVE_MCP_TOKEN", raising=False)
    http_mcp = build(http=True)
    with pytest.raises(ValueError, match="OPENDIVE_MCP_TOKEN"):
        http_mcp.streamable_http_app()

    token = "0123456789abcdef0123456789abcdef"
    monkeypatch.setenv("OPENDIVE_MCP_TOKEN", token)
    app = http_mcp.streamable_http_app()
    client = TestClient(app)

    unauth = client.post("/mcp", json={"jsonrpc": "2.0", "method": "initialize", "id": 1})
    assert unauth.status_code == 401

    wrong = client.post(
        "/mcp",
        headers={"Authorization": "Bearer wrong-token"},
        json={"jsonrpc": "2.0", "method": "initialize", "id": 1},
    )
    assert wrong.status_code == 401
