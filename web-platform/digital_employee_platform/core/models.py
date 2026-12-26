from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


@dataclass
class DigitalEmployee:
    id: str
    name: str
    role: str
    summary: str
    status: str = "ready"
    accepted_inputs: list[str] = field(default_factory=list)
    default_workflow: list[str] = field(default_factory=list)
    future_extensions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class SkillProfile:
    id: str
    employee_id: str
    name: str
    source_type: str
    source_text: str
    summary: str
    rules: list[dict[str, str]]
    created_at: str = field(default_factory=now_iso)
    usage_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


@dataclass
class TaskRecord:
    id: str
    employee_id: str
    title: str
    status: str = "pending"
    progress: int = 0
    current_step: str = "waiting"
    params: dict[str, Any] = field(default_factory=dict)
    material_paths: list[str] = field(default_factory=list)
    skill_id: str | None = None
    logs: list[str] = field(default_factory=list)
    artifacts: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None
    created_at: str = field(default_factory=now_iso)
    started_at: str | None = None
    completed_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()
