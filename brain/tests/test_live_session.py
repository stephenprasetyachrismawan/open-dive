from __future__ import annotations

import asyncio
import pytest

from opendive.brain.live import LiveSession
from opendive.decide.local import LocalDecider
from opendive.providers.base import LiveEvent
from opendive.providers.fake import FakeRealtimeProvider
from opendive.safety.gate import SafetyGate
from opendive.safety.killswitch import KillSwitch
from opendive.server.dispatch import DryRunSink
from opendive.types import Frame, Rect, UiNode


@pytest.mark.asyncio
async def test_live_session_handles_tools_spotlight_and_find():
    said: list[str] = []
    sink = DryRunSink()

    rt = FakeRealtimeProvider(
        events_to_emit=[
            LiveEvent(kind="tool_call", call_id="c1", tool_name="find", tool_args={"query": "Submit"}),
            LiveEvent(
                kind="tool_call",
                call_id="c2",
                tool_name="annotate",
                tool_args={
                    "shape": "spotlight",
                    "x": 100,
                    "y": 200,
                    "width": 80,
                    "height": 40,
                    "text": "Submit",
                    "step": 1,
                },
            ),
            LiveEvent(kind="tool_call", call_id="c3", tool_name="act", tool_args={"lines": "click 140 220\n"}),
            LiveEvent(kind="tool_call", call_id="c4", tool_name="say", tool_args={"text": "Found Submit"}),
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
        ui_nodes_fn=ui_nodes,
        latest_frame_fn=lambda: Frame(1, 0.0, 1280, 720, b"jpg"),
        on_say=lambda t: _append_async(said, t),
    )

    await live.start()
    await asyncio.sleep(0.05)
    await live.stop()

    assert len(rt.tool_results) == 4
    find_res = rt.tool_results[0][1]
    assert find_res["matches"][0]["title"] == "Submit Form"
    assert said == ["Found Submit"]
    assert [r.verb for r in sink.recorded] == ["annotate", "click"]
    assert sink.recorded[0].args["shape"] == "spotlight"
    assert sink.recorded[0].args["step"] == 1


async def _append_async(lst: list[str], val: str) -> None:
    lst.append(val)
