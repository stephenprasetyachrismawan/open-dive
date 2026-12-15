"""Task store for multi-step OpenDive runs."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Literal

TaskStatus = Literal["pending", "active", "done", "dismissed"]


@dataclass(slots=True)
class TaskItem:
    id: str
    title: str
    status: TaskStatus = "pending"
    steps: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "title": self.title,
            "status": self.status,
            "steps": list(self.steps),
        }


class TaskStore:
    """In-memory task queue shown in the floating Windows panel."""

    def __init__(self) -> None:
        self._items: dict[str, TaskItem] = {}
        self._order: list[str] = []

    def add(self, title: str, *, active: bool = False) -> TaskItem:
        tid = "t_" + uuid.uuid4().hex[:8]
        item = TaskItem(id=tid, title=title.strip(), status="active" if active else "pending")
        if active:
            self._deactivate_current()
        self._items[tid] = item
        self._order.append(tid)
        return item

    def _deactivate_current(self) -> None:
        for item in self._items.values():
            if item.status == "active":
                item.status = "pending"

    def activate(self, task_id: str) -> TaskItem | None:
        item = self._items.get(task_id)
        if item is None:
            return None
        self._deactivate_current()
        item.status = "active"
        return item

    def finish(self, task_id: str) -> TaskItem | None:
        item = self._items.get(task_id)
        if item is None:
            return None
        item.status = "done"
        return item

    def dismiss(self, task_id: str) -> TaskItem | None:
        item = self._items.get(task_id)
        if item is None:
            return None
        item.status = "dismissed"
        return item

    def append_step(self, task_id: str, step: str) -> None:
        item = self._items.get(task_id)
        if item is not None:
            item.steps.append(step)

    def get(self, task_id: str) -> TaskItem | None:
        return self._items.get(task_id)

    def list(self) -> list[TaskItem]:
        return [self._items[tid] for tid in self._order if self._items[tid].status != "dismissed"]

    def to_payload(self) -> list[dict[str, object]]:
        return [item.to_dict() for item in self.list()]
