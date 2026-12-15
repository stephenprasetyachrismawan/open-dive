"""Prompt builders for the OpenDive streaming planner and Live realtime session."""
from __future__ import annotations

from ..commands import NORM1000
from ..types import Frame, UiNode


def system_prompt(coordinate_space: str = "pixels") -> str:
    coord_hint = (
        "Coordinates X Y W H are on a normalized 0..1000 grid (0,0 top-left; 1000,1000 bottom-right)."
        if coordinate_space == NORM1000
        else "Coordinates X Y W H are in image pixels of the latest screenshot."
    )
    return (
        "You are OpenDive, a fast Windows desktop voice-and-screen assistant.\n"
        "Emit one command per line. Each line executes immediately as you stream it.\n"
        f"{coord_hint}\n\n"
        "Supported commands:\n"
        "  move X Y\n"
        "  click X Y [left|right|middle] [xN]\n"
        "  double X Y\n"
        "  drag X1 Y1 X2 Y2\n"
        "  scroll X Y DX DY\n"
        '  type "text"\n'
        "  press KEY[+KEY]   (e.g. ctrl+f, enter, alt+tab)\n"
        "  wait MS\n"
        '  annotate circle|box|arrow|text|spotlight X Y W H "label" [step=1] [color=#06B6D4]\n'
        "  clear_annotations\n"
        "  style bg=#E6101828 fg=#FFF8FAFC accent=#FF06B6D4\n"
        "  speed slow|normal|fast|instant\n"
        '  say "short user-facing message"\n'
        '  done "concise summary"\n'
        '  task add "step" | task activate ID | task done ID\n'
    )


def build_context(
    request: str,
    *,
    frame: Frame | None,
    history: list[str],
    ui_nodes: list[UiNode] | None = None,
    visible_text: str | None = None,
    turn: int = 1,
) -> str:
    lines = [f"Turn: {turn}", f"Request: {request}"]
    if frame is not None:
        lines.append(f"Frame: {frame.width}x{frame.height} seq={frame.seq}")
        if frame.cursor is not None:
            lines.append(f"Cursor: ({frame.cursor[0]:.0f}, {frame.cursor[1]:.0f})")
    if history:
        lines.append("Recent executed actions:")
        lines.extend(f"  - {h}" for h in history[-10:])
    if ui_nodes:
        lines.append("Visible Windows UI Automation nodes (bounded):")
        for node in ui_nodes[:35]:
            b = (
                f"@({node.bounds.x:.0f},{node.bounds.y:.0f},{node.bounds.width:.0f}x{node.bounds.height:.0f})"
                if node.bounds
                else ""
            )
            lines.append(f"  - [{node.role or 'Control'}] {node.title or ''} {b} id={node.automation_id or ''}")
    if visible_text and visible_text.strip():
        lines.append("Visible window text (UIA / local OCR):")
        lines.append(visible_text.strip()[:3000])
    return "\n".join(lines)
