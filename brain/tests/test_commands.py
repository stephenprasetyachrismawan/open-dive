from __future__ import annotations

import pytest

from opendive.commands import LineParser, NORM1000, PIXELS, Command, Rejected, parse_all, parse_line


def test_parse_all_verbs_and_skydive_overlay():
    script = """
    ```text
    move 100 200
    click 300 400 right x2
    double 50 60
    drag 10 20 300 400
    scroll 500 500 0 -3
    type "hello world"
    press ctrl+shift+t
    hold shift
    release shift
    wait 250
    inspect 0 0 100 100
    annotate spotlight 120 80 200 60 "Search Box" step=1 color=#06B6D4 ttl_ms=5000
    style bg=#E6090D16 fg=#FFFFFFFF accent=#FF10B981 opacity=0.85
    speed fast
    say "Checking results"
    task add "Find privacy"
    done "Finished"
    ```
    """
    items = parse_all(script, width=1920, height=1080, space=PIXELS)
    cmds = [i for i in items if isinstance(i, Command)]
    assert len(cmds) == 17
    assert cmds[1].args == {"x": 300.0, "y": 400.0, "button": "right", "count": 2}
    ann = cmds[11]
    assert ann.verb == "annotate"
    assert ann.args["shape"] == "spotlight"
    assert ann.args["text"] == "Search Box"
    assert ann.args["step"] == 1
    assert ann.args["color"] == "#06B6D4"
    assert ann.args["ttl_ms"] == 5000
    st = cmds[12]
    assert st.verb == "style"
    assert st.args["background"] == "#E6090D16"
    assert st.args["opacity"] == pytest.approx(0.85)


def test_norm1000_coordinate_conversion():
    parser = LineParser(width=1920, height=1080, space=NORM1000)
    out = parser.feed("click 500 250 left\n") + parser.flush()
    assert len(out) == 1
    cmd = out[0]
    assert isinstance(cmd, Command)
    assert cmd.args["x"] == pytest.approx(960.0)
    assert cmd.args["y"] == pytest.approx(270.0)


def test_rejects_out_of_bounds_and_invalid_syntax():
    bad_xy = parse_line("click 2500 100", width=1920, height=1080)
    assert isinstance(bad_xy, Rejected)

    bad_style = parse_line("style opacity=3.5")
    assert isinstance(bad_style, Rejected)

    bad_speed = parse_line("speed warp9")
    assert isinstance(bad_speed, Rejected)

    bad_step = parse_line("annotate circle 10 10 50 50 step=0")
    assert isinstance(bad_step, Rejected)

    bad_step_high = parse_line("annotate circle 10 10 50 50 step=105")
    assert isinstance(bad_step_high, Rejected)
