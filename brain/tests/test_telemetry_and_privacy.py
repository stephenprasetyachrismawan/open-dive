from __future__ import annotations

from io import BytesIO
from PIL import Image

from opendive.capture.gate import FrameGate
from opendive.clock import ActionTiming, SessionClock
from opendive.privacy import FrameGuard, is_sensitive_window
from opendive.telemetry import Telemetry, format_replay_table, load_run_records
from opendive.types import Frame, Rect


def _make_jpeg(color: tuple[int, int, int], w: int = 120, h: int = 80) -> bytes:
    img = Image.new("RGB", (w, h), color=color)
    buf = BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def test_frame_guard_masks_outside_target_and_redacts_password_managers():
    assert is_sensitive_window("1Password — Vault")
    assert is_sensitive_window("InPrivate Window - Microsoft Edge")
    assert not is_sensitive_window("Notepad - notes.txt")

    guard = FrameGuard(target_app="notepad.exe")
    frame = Frame(seq=1, ts=0.1, width=120, height=80, jpeg=_make_jpeg((240, 240, 240)))

    # Sensitive title blacks out entire frame
    redacted = guard.mask_frame(frame, [Rect(10, 10, 50, 40)], window_title="Bitwarden Vault")
    img_r = Image.open(BytesIO(redacted.jpeg))
    assert img_r.getpixel((30, 25))[0] < 30

    # Target rect preserved while outside area is masked dark
    masked = guard.mask_frame(frame, [Rect(20, 20, 40, 30)], window_title="Notepad")
    img_m = Image.open(BytesIO(masked.jpeg))
    assert img_m.getpixel((40, 35))[0] > 180
    assert img_m.getpixel((5, 5))[0] < 35


def test_frame_gate_and_six_clocks_telemetry(tmp_path):
    gate = FrameGate(min_diff_ratio=0.05, heartbeat_s=4.0, min_interval_s=0.1)
    j1 = _make_jpeg((20, 20, 20))
    j2 = _make_jpeg((240, 240, 240))

    assert gate.should_send(j1, 0.0)[0] is True
    assert gate.should_send(j1, 0.5)[0] is False
    assert gate.should_send(j1, 4.5)[0] is True
    assert gate.should_send(j2, 5.0)[0] is True

    clock = SessionClock()
    tel = Telemetry(tmp_path, clock, session_id="s_test")
    tel.record_action(
        ActionTiming(
            turn=1,
            index=0,
            verb="click",
            raw="click 10 20",
            t_observe=0.1,
            t_transport=0.12,
            t_inference_first=0.25,
            t_inference_done=0.30,
            t_dispatch=0.31,
            t_app_response=0.35,
            t_feedback=0.36,
            ok=True,
        )
    )
    records = load_run_records(tmp_path)
    table = format_replay_table(records)
    assert "click" in table
    assert "210.0" in table


def test_config_env_runs_dir_and_module_entrypoint(monkeypatch, tmp_path):
    from click.testing import CliRunner

    from opendive.__main__ import main as main_entry
    from opendive.config import load_config

    custom_runs = str(tmp_path / "custom-runs")
    monkeypatch.setenv("OPENDIVE_RUNS_DIR", custom_runs)
    cfg = load_config()
    assert cfg.runs_dir == custom_runs

    res = CliRunner().invoke(main_entry, ["--version"])
    assert res.exit_code == 0
    assert "opendive" in res.output.lower()
