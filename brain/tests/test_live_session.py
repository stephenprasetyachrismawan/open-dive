from __future__ import annotations

import asyncio
import json
import pytest

from opendive.brain.live import LiveSession
from opendive.config import ReaConfig
from opendive.decide.local import LocalDecider
from opendive.providers.base import LiveEvent
from opendive.providers.fake import FakeRealtimeProvider
from opendive.rea.bridge import ReaBridge
from opendive.safety.gate import SafetyGate
from opendive.safety.killswitch import KillSwitch
from opendive.server.dispatch import DryRunSink
from opendive.types import Frame, Rect, UiNode


@pytest.mark.asyncio
async def test_live_session_handles_tools_and_rea_inspect():
    said: list[str] = []
    sink = DryRunSink()

    async def mock_runner(cmd: list[str], timeout_s: float) -> tuple[int, str, str]:
        return 0, json.dumps({"candidates": [{"family": "Electron"}], "files": [{"path": "app.asar"}]}), ""

    rea = ReaBridge(ReaConfig(), runner=mock_runner, which=lambda n: "/usr/bin/rea" if n == "rea" else None)

    rt = FakeRealtimeProvider(
        events_to_emit=[
            LiveEvent(kind="tool_call", call_id="c1", tool_name="find", tool_args={"query": "Submit"}),
            LiveEvent(
                kind="tool_call",
                call_id="c2",
                tool_name="annotate",
                tool_args={"shape": "circle", "x": 100, "y": 200, "width": 80, "height": 40, "text": "Submit"},
            ),
            LiveEvent(kind="tool_call", call_id="c3", tool_name="act", tool_args={"lines": "click 140 220\n"}),
            LiveEvent(kind="tool_call", call_id="c4", tool_name="rea_inspect", tool_args={"path": "C:\\Apps\\Slack"}),
            LiveEvent(kind="tool_call", call_id="c5", tool_name="say", tool_args={"text": "Found Submit"}),
            LiveEvent(kind="turn_complete"),
        ]
    )

    async def ui_nodes() -> list[UiNode]:
        return [UiNode(path=[0, 1], role="Button", title="Submit Form", bounds=Rect(100, 200, 80, 40))]

    live = LiveSession(
        provider=rt,
        executor=sink,
        gate=SafetyGate(decider=LocalDecider(), live=False),
        killswitch=KillSwitch(),
        decider=LocalDecider(),
        rea=rea,
        ui_nodes_fn=ui_nodes,
        latest_frame_fn=lambda: Frame(1, 0.0, 1280, 720, b"jpg"),
        on_say=lambda t: _append_async(said, t),
    )

    await live.start()
    await asyncio.sleep(0.05)
    await live.stop()

    assert len(rt.tool_results) == 5
    find_res = rt.tool_results[0][1]
    assert find_res["matches"][0]["title"] == "Submit Form"
    rea_res = rt.tool_results[3][1]
    assert rea_res["families"] == ["Electron"]
    assert said == ["Found Submit"]
    assert [r.verb for r in sink.recorded] == ["annotate", "click"]


async def _append_async(lst: list[str], val: str) -> None:
    lst.append(val)
