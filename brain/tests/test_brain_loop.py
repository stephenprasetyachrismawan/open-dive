from __future__ import annotations

import pytest

from opendive.brain.loop import Brain, BrainConfig
from opendive.capture.ring import FrameRing
from opendive.capture.windows import FakeCapturer
from opendive.clock import SessionClock
from opendive.decide.local import LocalDecider
from opendive.providers.fake import FakeProvider
from opendive.safety.gate import SafetyGate
from opendive.safety.killswitch import KillSwitch
from opendive.server.dispatch import DryRunSink
from opendive.types import Rect, UiNode


@pytest.mark.asyncio
async def test_brain_loop_runs_intent_and_streaming_planner():
    clock = SessionClock()
    ring = FrameRing()
    await ring.push(FakeCapturer().capture(ts=clock.now()))

    sink = DryRunSink()
    brain = Brain(
        provider=FakeProvider(),
        decider=LocalDecider(),
        ring=ring,
        executor=sink,
        gate=SafetyGate(decider=LocalDecider(), live=False),
        clock=clock,
        killswitch=KillSwitch(),
        config=BrainConfig(dry_run=True),
    )

    # 1. Fast intent short-circuit skips provider call
    res1 = await brain.run("open wifi settings")
    assert res1.status == "done"
    assert sink.recorded[0].verb == "open_url"
    assert len(brain.provider.calls) == 0

    # 2. Planner path streams annotate + say + type + done
    sink.recorded.clear()
    res2 = await brain.run("circle the search box and type hello")
    assert res2.status == "done"
    verbs = [r.verb for r in sink.recorded]
    assert "annotate" in verbs
    assert "type" in verbs


@pytest.mark.asyncio
async def test_brain_loop_point_to_uia_control_and_safety_denial():
    clock = SessionClock()
    ring = FrameRing()
    await ring.push(FakeCapturer().capture(ts=clock.now()))

    sink = DryRunSink()

    async def mock_nodes() -> list[UiNode]:
        return [
            UiNode(
                path=[0, 2],
                role="Button",
                title="Play",
                bounds=Rect(400, 250, 90, 36),
            )
        ]

    brain = Brain(
        provider=FakeProvider(),
        decider=LocalDecider(),
        ring=ring,
        executor=sink,
        gate=SafetyGate(decider=LocalDecider(), live=True),
        clock=clock,
        ui_nodes_fn=mock_nodes,
    )

    res_point = await brain.run("point to Play")
    assert res_point.status == "done"
    assert sink.recorded[-1].verb == "annotate"
    assert sink.recorded[-1].args["text"] == "Play"

    # Dangerous command emitted by provider is denied and never reaches sink
    sink.recorded.clear()
    res_danger = await brain.run("run danger command")
    assert res_danger.status == "done"
    assert all(r.verb != "type" for r in sink.recorded)
