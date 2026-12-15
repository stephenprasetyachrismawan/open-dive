from __future__ import annotations

from opendive.intent import IntentRouter


def test_windows_settings_and_apps():
    router = IntentRouter()

    wifi = router.match("Hey OpenDive, please open Wi-Fi settings")
    assert wifi is not None
    assert wifi.kind == "open_url"
    assert wifi.url == "ms-settings:network-wifi"

    calc = router.match("Tolong buka kalkulator dong")
    assert calc is not None
    assert calc.kind == "open_app"
    assert calc.app == "calc.exe"

    dl = router.match("open downloads")
    assert dl is not None
    assert dl.url == "shell:Downloads"


def test_web_search_typing_find_and_overlay_customization():
    router = IntentRouter()

    yt = router.match("open edge and search for jazz music on youtube")
    assert yt is not None
    assert yt.url is not None
    assert "youtube.com/results?search_query=jazz+music" in yt.url

    typed = router.match("type pick up library books at four")
    assert typed is not None
    assert typed.commands[0].verb == "type"
    assert typed.commands[0].args["text"] == "pick up library books at four"

    find_cmd = router.match("find privacy on this page")
    assert find_cmd is not None
    assert [c.verb for c in find_cmd.commands] == ["press", "wait", "type"]
    assert find_cmd.commands[0].args["keys"] == ["ctrl", "f"]

    color_cmd = router.match("change overlay background color to dark")
    assert color_cmd is not None
    assert color_cmd.commands[0].verb == "style"
    assert color_cmd.commands[0].args["background"] == "#E6101828"

    speed_cmd = router.match("set cursor speed to slow")
    assert speed_cmd is not None
    assert speed_cmd.commands[0].verb == "speed"
    assert speed_cmd.commands[0].args["speed"] == "slow"

    point_cmd = router.match("point to Play")
    assert point_cmd is not None
    assert point_cmd.kind == "locate_and_annotate"
    assert point_cmd.target_query == "Play"

    stop_cmd = router.match("berhenti")
    assert stop_cmd is not None
    assert stop_cmd.kind == "stop"
