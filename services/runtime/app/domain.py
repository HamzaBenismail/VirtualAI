from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import uuid4

PresenceState = Literal["idle", "listening", "thinking", "speaking", "acting"]
ToolRiskLevel = Literal["low", "medium", "high"]
ToolStatus = Literal["pending", "approved", "rejected", "completed", "failed"]
MemorySourceTable = Literal["facts", "episodes", "artifacts"]


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex[:12]}"


@dataclass(slots=True)
class Attachment:
    id: str
    name: str
    kind: str
    mime_type: str
    path: str | None = None
    text: str | None = None
    created_at: str = field(default_factory=utc_now)


@dataclass(slots=True)
class MessageRecord:
    id: str
    session_id: str
    role: str
    content: str
    attachments: list[Attachment] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now)


@dataclass(slots=True)
class MemoryRecord:
    id: str
    source_table: MemorySourceTable
    title: str
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)
    score: float | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str | None = None


@dataclass(slots=True)
class ToolDefinition:
    name: str
    input_schema: dict[str, Any]
    risk_level: ToolRiskLevel
    requires_approval: bool
    platform_adapter: str


@dataclass(slots=True)
class ToolSuggestion:
    tool_name: str
    reasoning: str
    input: dict[str, Any]


@dataclass(slots=True)
class ToolProposal:
    id: str
    session_id: str
    tool_name: str
    reasoning: str
    risk_level: ToolRiskLevel
    requires_approval: bool
    input: dict[str, Any]
    status: ToolStatus = "pending"
    created_at: str = field(default_factory=utc_now)
    updated_at: str | None = None


@dataclass(slots=True)
class ToolResult:
    id: str
    tool_name: str
    success: bool
    output: str
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now)
