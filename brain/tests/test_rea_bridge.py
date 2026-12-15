from __future__ import annotations

import json
import pytest

from opendive.config import ReaConfig
from opendive.rea.bridge import ReaBridge


@pytest.mark.asyncio
async def test_rea_bridge_availability_and_desktop_inspection():
    async def mock_runner(cmd: list[str], timeout_s: float) -> tuple[int, str, str]:
        if "--version" in cmd:
            return 0, "7.1.0\n", ""
        if "doctor" in cmd:
            return 0, json.dumps({"healthy": True, "version": "7.1.0", "windowsNative": {"nativeUi": True}}), ""
        if "inspect-desktop-application" in cmd:
            return 0, json.dumps({
                "normalized_result": {
                    "candidates": [{"family": ".NET"}, {"family": "WPF"}],
                    "components": [{"name": "OpenDive.exe"}],
                    "files": [{"path": "OpenDive.exe"}, {"path": "OpenDive.Core.dll"}],
                    "next_probes": [{"tool": "inspect_managed_artifact"}],
                }
            }), ""
        if "analyze-javascript-application" in cmd:
            return 0, json.dumps({"modules": [{"id": "main.js"}], "routes": [{"path": "/ipc"}]}), ""
        if "inspect-managed-artifact" in cmd:
            return 0, json.dumps({"types": [{"name": "MainWindow"}]}), ""
        if "observe-native-ui" in cmd:
            return 0, json.dumps({
                "ok": True,
                "result": {
                    "pid": 4242,
                    "windowId": 999,
                    "title": "Calculator",
                    "nodes": [
                        {
                            "path": [0, 1],
                            "role": "Button",
                            "title": "Equals",
                            "actions": ["Invoke"],
                            "automationId": "equalButton",
                            "isEnabled": True,
                            "bounds": {"x": 200, "y": 400, "width": 64, "height": 48},
                        }
                    ],
                    "gaps": [],
                },
            }), ""
        return 1, "", "unknown"

    bridge = ReaBridge(
        ReaConfig(enabled=True),
        runner=mock_runner,
        which=lambda name: "/usr/local/bin/rea" if name == "rea" else None,
        platform="win32",
    )

    avail = await bridge.check_availability()
    assert avail.available
    assert avail.version == "7.1.0"
    assert avail.windows_native_ui

    desk = await bridge.inspect_desktop_application("C:\\Program Files\\MyApp")
    assert desk.ok
    assert desk.families == [".NET", "WPF"]
    assert desk.files_count == 2

    js = await bridge.analyze_javascript_application("C:\\Apps\\app.asar")
    assert js.ok
    assert js.files_count == 1

    managed = await bridge.inspect_managed_artifact("C:\\Apps\\OpenDive.dll")
    assert managed.ok
    assert managed.files_count == 1

    ui = await bridge.observe_native_ui(pid=4242)
    assert ui.ok
    assert ui.title == "Calculator"
    assert ui.nodes[0].automation_id == "equalButton"
    assert ui.nodes[0].bounds is not None and ui.nodes[0].bounds.width == 64


@pytest.mark.asyncio
async def test_rea_bridge_graceful_fallback_when_missing():
    bridge = ReaBridge(ReaConfig(enabled=True), which=lambda _: None, platform="linux")
    avail = await bridge.check_availability()
    assert not avail.available
    assert "fallback" in avail.reason.lower()

    snap = await bridge.observe_native_ui(pid=1)
    assert not snap.ok
    assert snap.fallback_recommended
