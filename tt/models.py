from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Project:
    id: int
    name: str
    status: str
    created_at: datetime
    description: Optional[str] = None


@dataclass
class Tag:
    id: int
    name: str


@dataclass
class Entry:
    id: int
    name: str
    start_time: datetime
    end_time: datetime
    duration_sec: int
    mode: str
    created_at: datetime
    project_id: Optional[int] = None
    project_name: Optional[str] = None
    tags: list[str] = field(default_factory=list)
