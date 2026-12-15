"""Shared core data models for OpenDive Brain."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class Rect:
    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    def contains(self, px: float, py: float) -> bool:
        return self.x <= px <= self.right and self.y <= py <= self.bottom


@dataclass(slots=True)
class DisplayInfo:
    id: int
    width_pt: float
    height_pt: float
    scale: float = 1.0
    origin: tuple[float, float] = (0.0, 0.0)


@dataclass(slots=True)
class Frame:
    seq: int
    ts: float
    width: int
    height: int
    jpeg: bytes
    display_id: int = 0
    scale: float = 1.0
    cursor: tuple[float, float] | None = None
    mono_ts: float = 0.0


@dataclass(slots=True)
class UiNode:
    path: list[int]
    role: str | None = None
    title: str | None = None
    value: str | int | float | bool | None = None
    actions: list[str] = field(default_factory=list)
    automation_id: str | None = None
    class_name: str | None = None
    is_enabled: bool | None = None
    bounds: Rect | None = None

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"path": self.path}
        if self.role is not None:
            out["role"] = self.role
        if self.title is not None:
            out["title"] = self.title
        if self.value is not None:
            out["value"] = self.value
        if self.actions:
            out["actions"] = self.actions
        if self.automation_id is not None:
            out["automation_id"] = self.automation_id
        if self.class_name is not None:
            out["class_name"] = self.class_name
        if self.is_enabled is not None:
            out["is_enabled"] = self.is_enabled
        if self.bounds is not None:
            out["bounds"] = {
                "x": self.bounds.x,
                "y": self.bounds.y,
                "width": self.bounds.width,
                "height": self.bounds.height,
            }
        return out


@dataclass(slots=True)
class OverlayAnnotation:
    id: str
    shape: str  # circle | box | arrow | text
    x: float
    y: float
    width: float
    height: float
    text: str | None = None
    color: str | None = None
    ttl_ms: int = 8000


@dataclass(slots=True)
class OverlayStyle:
    background: str | None = None
    foreground: str | None = None
    accent: str | None = None
    opacity: float | None = None
    font_size: float | None = None


@dataclass(slots=True)
class ActionResult:
    index: int
    verb: str
    ok: bool
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
