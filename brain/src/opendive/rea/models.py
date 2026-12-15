"""Typed models for morluto/rea inspection and Windows native UI observation."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..types import Rect


@dataclass(slots=True)
class ReaAvailability:
    available: bool
    command: list[str] = field(default_factory=list)
    version: str | None = None
    windows_native_ui: bool = False
    reason: str = ""
    install_hint: str = "npm install -g rea-agents (or set REA_COMMAND / [rea].command)"

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "command": list(self.command),
            "version": self.version,
            "windows_native_ui": self.windows_native_ui,
            "reason": self.reason,
            "install_hint": self.install_hint,
        }


@dataclass(slots=True)
class ReaAppInspection:
    ok: bool
    target_path: str
    kind: str = "desktop"
    families: list[str] = field(default_factory=list)
    candidates: list[dict[str, Any]] = field(default_factory=list)
    components: list[dict[str, Any]] = field(default_factory=list)
    files_count: int = 0
    next_probes: list[dict[str, Any]] = field(default_factory=list)
    summary: str = ""
    error: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "target_path": self.target_path,
            "kind": self.kind,
            "families": list(self.families),
            "candidates": list(self.candidates),
            "components": list(self.components),
            "files_count": self.files_count,
            "next_probes": list(self.next_probes),
            "summary": self.summary,
            "error": self.error,
        }


@dataclass(slots=True)
class ReaUiNode:
    path: list[int]
    role: str | None = None
    title: str | None = None
    value: str | int | float | bool | None = None
    actions: list[str] = field(default_factory=list)
    automation_id: str | None = None
    class_name: str | None = None
    is_enabled: bool | None = None
    bounds: Rect | None = None

    @classmethod
    def from_raw(cls, raw: dict[str, Any]) -> ReaUiNode:
        b = raw.get("bounds")
        rect = None
        if isinstance(b, dict):
            rect = Rect(
                x=float(b.get("x", 0.0)),
                y=float(b.get("y", 0.0)),
                width=float(b.get("width", 0.0)),
                height=float(b.get("height", 0.0)),
            )
        return cls(
            path=[int(p) for p in raw.get("path", [])],
            role=raw.get("role"),
            title=raw.get("title"),
            value=raw.get("value"),
            actions=[str(a) for a in raw.get("actions", [])],
            automation_id=raw.get("automationId") or raw.get("automation_id"),
            class_name=raw.get("className") or raw.get("class_name"),
            is_enabled=raw.get("isEnabled") if "isEnabled" in raw else raw.get("is_enabled"),
            bounds=rect,
        )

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
class ReaUiSnapshot:
    ok: bool
    pid: int = 0
    window_id: int = 0
    title: str | None = None
    nodes: list[ReaUiNode] = field(default_factory=list)
    screenshot_base64: str | None = None
    gaps: list[str] = field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    fallback_recommended: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "pid": self.pid,
            "window_id": self.window_id,
            "title": self.title,
            "nodes": [n.to_dict() for n in self.nodes],
            "gaps": list(self.gaps),
            "error_code": self.error_code,
            "error_message": self.error_message,
            "fallback_recommended": self.fallback_recommended,
        }
