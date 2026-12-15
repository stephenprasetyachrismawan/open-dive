"""Streaming command grammar parser and coordinate normalization."""
from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from typing import Any

PIXELS = "pixels"
NORM1000 = "norm1000"
COORDINATE_SPACES = {PIXELS, NORM1000}
GRID = 1000

MOUSE_BUTTONS = {"left", "right", "middle"}
ANNOTATE_SHAPES = {"circle", "box", "arrow", "text", "spotlight"}
CURSOR_SPEEDS = {"slow", "normal", "fast", "instant"}

MUTATING = {
    "click",
    "double",
    "drag",
    "scroll",
    "type",
    "press",
    "hold",
    "release",
}

VERBS = MUTATING | {
    "move",
    "wait",
    "inspect",
    "annotate",
    "clear_annotations",
    "style",
    "speed",
    "say",
    "done",
    "task",
    "note",
    "open_app",
    "open_url",
}

COORD_PAIRS: dict[str, tuple[tuple[str, str], ...]] = {
    "move": (("x", "y"),),
    "click": (("x", "y"),),
    "double": (("x", "y"),),
    "scroll": (("x", "y"),),
    "drag": (("x1", "y1"), ("x2", "y2")),
    "inspect": (("x", "y"), ("width", "height")),
    "annotate": (("x", "y"), ("width", "height")),
}


@dataclass(slots=True)
class Command:
    verb: str
    args: dict[str, Any] = field(default_factory=dict)
    raw: str = ""
    index: int = 0


@dataclass(slots=True)
class Rejected:
    raw: str
    reason: str
    index: int = 0


Parsed = Command | Rejected

_KV_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.+)$")


def _parse_num(token: str) -> float:
    val = float(token)
    if not (-1_000_000.0 <= val <= 1_000_000.0):
        raise ValueError("number out of range")
    return val


def _check_xy(x: float, y: float, width: int | None, height: int | None) -> str | None:
    if width is not None and not (0 <= x <= width):
        return f"x={x} outside frame width {width}"
    if height is not None and not (0 <= y <= height):
        return f"y={y} outside frame height {height}"
    return None


def _tokenize(line: str) -> list[str]:
    return shlex.split(line, posix=True)


def parse_line(
    line: str,
    *,
    width: int | None = None,
    height: int | None = None,
    index: int = 0,
) -> Parsed | None:
    raw = line.strip()
    if not raw or raw.startswith("#") or raw.startswith("//"):
        return None
    try:
        tokens = _tokenize(raw)
    except ValueError as exc:
        return Rejected(raw=raw, reason=f"invalid quoting: {exc}", index=index)
    if not tokens:
        return None

    verb = tokens[0].lower()
    if verb not in VERBS:
        return None  # treat prose outside commands as non-command text

    rest = tokens[1:]
    try:
        if verb in {"move", "double"}:
            if len(rest) != 2:
                return Rejected(raw, f"{verb} requires X Y", index)
            x, y = _parse_num(rest[0]), _parse_num(rest[1])
            err = _check_xy(x, y, width, height)
            if err:
                return Rejected(raw, err, index)
            return Command(verb, {"x": x, "y": y}, raw, index)

        if verb == "click":
            if len(rest) < 2 or len(rest) > 4:
                return Rejected(raw, "click requires X Y [button] [xN]", index)
            x, y = _parse_num(rest[0]), _parse_num(rest[1])
            err = _check_xy(x, y, width, height)
            if err:
                return Rejected(raw, err, index)
            button = "left"
            count = 1
            for tok in rest[2:]:
                low = tok.lower()
                if low in MOUSE_BUTTONS:
                    button = low
                elif low.startswith("x") and low[1:].isdigit():
                    count = max(1, min(5, int(low[1:])))
                else:
                    return Rejected(raw, f"unexpected click option {tok!r}", index)
            return Command("click", {"x": x, "y": y, "button": button, "count": count}, raw, index)

        if verb == "drag":
            if len(rest) != 4:
                return Rejected(raw, "drag requires X1 Y1 X2 Y2", index)
            x1, y1, x2, y2 = (_parse_num(t) for t in rest)
            for x, y in ((x1, y1), (x2, y2)):
                err = _check_xy(x, y, width, height)
                if err:
                    return Rejected(raw, err, index)
            return Command("drag", {"x1": x1, "y1": y1, "x2": x2, "y2": y2}, raw, index)

        if verb == "scroll":
            if len(rest) != 4:
                return Rejected(raw, "scroll requires X Y DX DY", index)
            x, y, dx, dy = (_parse_num(t) for t in rest)
            err = _check_xy(x, y, width, height)
            if err:
                return Rejected(raw, err, index)
            return Command("scroll", {"x": x, "y": y, "dx": dx, "dy": dy}, raw, index)

        if verb == "type":
            if len(rest) != 1:
                return Rejected(raw, 'type requires a single quoted string: type "..."', index)
            return Command("type", {"text": rest[0]}, raw, index)

        if verb == "press":
            if len(rest) != 1:
                return Rejected(raw, "press requires KEY[+KEY]", index)
            keys = [k.strip().lower() for k in rest[0].split("+") if k.strip()]
            if not keys:
                return Rejected(raw, "press requires at least one key", index)
            return Command("press", {"keys": keys}, raw, index)

        if verb in {"hold", "release"}:
            if not rest or len(rest) > 2:
                return Rejected(raw, f"{verb} requires KEY or mouse [button]", index)
            target = rest[0].lower()
            if target == "mouse":
                btn = rest[1].lower() if len(rest) == 2 else "left"
                if btn not in MOUSE_BUTTONS:
                    return Rejected(raw, f"invalid mouse button {btn!r}", index)
                return Command(verb, {"key": "mouse", "button": btn}, raw, index)
            if len(rest) != 1:
                return Rejected(raw, f"{verb} KEY takes one key name", index)
            return Command(verb, {"key": target}, raw, index)

        if verb == "wait":
            if len(rest) != 1:
                return Rejected(raw, "wait requires MS", index)
            ms = int(float(rest[0]))
            if ms < 0 or ms > 60_000:
                return Rejected(raw, "wait MS must be between 0 and 60000", index)
            return Command("wait", {"ms": ms}, raw, index)

        if verb == "inspect":
            if len(rest) != 4:
                return Rejected(raw, "inspect requires X Y W H", index)
            x, y, w, h = (_parse_num(t) for t in rest)
            err = _check_xy(x, y, width, height)
            if err:
                return Rejected(raw, err, index)
            return Command("inspect", {"x": x, "y": y, "width": w, "height": h}, raw, index)

        if verb == "annotate":
            if len(rest) < 5:
                return Rejected(raw, "annotate requires SHAPE X Y W H [label] [color=#HEX]", index)
            shape = rest[0].lower()
            if shape not in ANNOTATE_SHAPES:
                return Rejected(raw, f"unknown annotate shape {shape!r}", index)
            x, y, w, h = (_parse_num(t) for t in rest[1:5])
            err = _check_xy(x, y, width, height)
            if err:
                return Rejected(raw, err, index)
            label: str | None = None
            color: str | None = None
            step: int | None = None
            ttl_ms = 8000
            for tok in rest[5:]:
                m = _KV_RE.match(tok)
                if m:
                    k, v = m.group(1).lower(), m.group(2)
                    if k == "color":
                        color = v
                    elif k in {"ttl", "ttl_ms"}:
                        ttl_ms = max(250, min(60_000, int(v)))
                    elif k == "label":
                        label = v
                    elif k == "step":
                        parsed_step = int(v)
                        if parsed_step < 1 or parsed_step > 99:
                            return Rejected(raw, "step must be between 1 and 99", index)
                        step = parsed_step
                elif label is None:
                    label = tok
            return Command(
                "annotate",
                {
                    "shape": shape,
                    "x": x,
                    "y": y,
                    "width": w,
                    "height": h,
                    "text": label,
                    "color": color,
                    "step": step,
                    "ttl_ms": ttl_ms,
                },
                raw,
                index,
            )

        if verb == "clear_annotations":
            return Command("clear_annotations", {}, raw, index)

        if verb == "style":
            if not rest:
                return Rejected(raw, "style requires at least one key=value setting", index)
            args: dict[str, Any] = {}
            for tok in rest:
                m = _KV_RE.match(tok)
                if not m:
                    return Rejected(raw, f"style expects key=value, got {tok!r}", index)
                k, v = m.group(1).lower(), m.group(2)
                if k in {"bg", "background"}:
                    args["background"] = v
                elif k in {"fg", "foreground", "text"}:
                    args["foreground"] = v
                elif k in {"accent", "border"}:
                    args["accent"] = v
                elif k == "opacity":
                    op = float(v)
                    if not (0.1 <= op <= 1.0):
                        return Rejected(raw, "opacity must be between 0.1 and 1.0", index)
                    args["opacity"] = op
                elif k == "font_size":
                    args["font_size"] = max(9.0, min(36.0, float(v)))
                else:
                    return Rejected(raw, f"unknown style key {k!r}", index)
            return Command("style", args, raw, index)

        if verb == "speed":
            if len(rest) != 1 or rest[0].lower() not in CURSOR_SPEEDS:
                return Rejected(raw, "speed requires slow|normal|fast|instant", index)
            return Command("speed", {"speed": rest[0].lower()}, raw, index)

        if verb in {"say", "done", "note"}:
            if len(rest) != 1:
                return Rejected(raw, f'{verb} requires a single quoted string', index)
            return Command(verb, {"text": rest[0]}, raw, index)

        if verb == "task":
            if not rest:
                return Rejected(raw, "task requires add|activate|done", index)
            sub = rest[0].lower()
            if sub == "add" and len(rest) == 2:
                return Command("task", {"action": "add", "title": rest[1]}, raw, index)
            if sub in {"activate", "done"} and len(rest) == 2:
                return Command("task", {"action": sub, "id": rest[1]}, raw, index)
            return Rejected(raw, "invalid task subcommand", index)

        if verb in {"open_app", "open_url"}:
            if len(rest) != 1:
                return Rejected(raw, f"{verb} requires one target argument", index)
            key = "app" if verb == "open_app" else "url"
            return Command(verb, {key: rest[0]}, raw, index)
    except ValueError as exc:
        return Rejected(raw, str(exc), index)

    return Rejected(raw, f"unsupported command {verb}", index)


def grid_to_frame(cmd: Command, width: int, height: int) -> Command:
    """Convert normalized 0..1000 coordinates into frame pixels."""
    pairs = COORD_PAIRS.get(cmd.verb)
    if not pairs:
        return cmd
    new_args = dict(cmd.args)
    for xk, yk in pairs:
        if xk in new_args and yk in new_args:
            new_args[xk] = round(float(new_args[xk]) * width / GRID, 1)
            new_args[yk] = round(float(new_args[yk]) * height / GRID, 1)
    return Command(verb=cmd.verb, args=new_args, raw=cmd.raw, index=cmd.index)


class LineParser:
    """Incrementally parses streamed LLM tokens line-by-line."""

    def __init__(self, *, width: int | None = None, height: int | None = None, space: str = PIXELS) -> None:
        self.width = width
        self.height = height
        self.space = space
        if self.space not in COORDINATE_SPACES:
            raise ValueError(f"unknown coordinate space {self.space!r}; use one of {sorted(COORDINATE_SPACES)}")
        if self.space == NORM1000 and not (self.width and self.height and self.width > 0 and self.height > 0):
            raise ValueError(f"{NORM1000} needs positive frame width and height, got {self.width}x{self.height}")
        self.buffer = ""
        self.in_fence = False
        self.count = 0
        self.prose: list[str] = []

    def feed(self, chunk: str) -> list[Parsed]:
        self.buffer += chunk
        out: list[Parsed] = []
        while "\n" in self.buffer:
            line, self.buffer = self.buffer.split("\n", 1)
            out.extend(self._line(line))
        return out

    def flush(self) -> list[Parsed]:
        line, self.buffer = self.buffer, ""
        return self._line(line) if line.strip() else []

    def _line(self, line: str) -> list[Parsed]:
        stripped = line.strip()
        if stripped.startswith("```"):
            self.in_fence = not self.in_fence
            rest = stripped.lstrip("`").strip()
            if not rest or (re.fullmatch(r"[A-Za-z0-9_-]+", rest) and rest.lower() not in VERBS):
                return []
            line = rest
        if self.space == NORM1000:
            parsed = parse_line(line, width=GRID, height=GRID, index=self.count)
            if isinstance(parsed, Command):
                parsed = grid_to_frame(parsed, self.width or GRID, self.height or GRID)
        else:
            parsed = parse_line(line, width=self.width, height=self.height, index=self.count)
        if parsed is None:
            if stripped:
                self.prose.append(stripped)
            return []
        self.count += 1
        return [parsed]


def parse_all(text: str, *, width: int | None = None, height: int | None = None, space: str = PIXELS) -> list[Parsed]:
    parser = LineParser(width=width, height=height, space=space)
    return parser.feed(text) + parser.flush()


def coordinate_space(provider: Any, override: str | None = None) -> str:
    if override and override != "auto":
        if override not in COORDINATE_SPACES:
            raise ValueError(f"unknown coordinate space {override!r}")
        return override
    space = getattr(provider, "coordinate_space", PIXELS)
    return space if space in COORDINATE_SPACES else PIXELS


def model_space(model: str) -> str:
    return NORM1000 if "gemini" in (model or "").lower() else PIXELS
