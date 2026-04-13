from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class CamelModel(BaseModel):
    model_config = ConfigDict(populate_by_name=True)


class AttachmentModel(CamelModel):
    id: str
    name: str
    kind: str
    mime_type: str = Field(alias="mimeType")
    path: str | None = None
    text: str | None = None
    created_at: str | None = Field(default=None, alias="createdAt")


class ChatMessageModel(CamelModel):
    id: str
    session_id: str = Field(alias="sessionId")
    role: str
    content: str
    created_at: str = Field(alias="createdAt")
    attachments: list[AttachmentModel] = Field(default_factory=list)


class ToolProposalModel(CamelModel):
    id: str
    session_id: str = Field(alias="sessionId")
    tool_name: str = Field(alias="toolName")
    reasoning: str
    risk_level: str = Field(alias="riskLevel")
    requires_approval: bool = Field(alias="requiresApproval")
    input: dict
    status: str
    created_at: str = Field(alias="createdAt")
    updated_at: str | None = Field(default=None, alias="updatedAt")


class ApprovalDecisionModel(CamelModel):
    approved: bool
    reviewer: str | None = None
    note: str | None = None


class MemoryRecordModel(CamelModel):
    id: str
    source_table: str = Field(alias="sourceTable")
    title: str
    content: str
    metadata: dict = Field(default_factory=dict)
    score: float | None = None
    created_at: str = Field(alias="createdAt")
    updated_at: str | None = Field(default=None, alias="updatedAt")


class ToolResultModel(CamelModel):
    id: str
    tool_name: str = Field(alias="toolName")
    success: bool
    output: str
    metadata: dict = Field(default_factory=dict)
    created_at: str = Field(alias="createdAt")


class ChatTurnRequestModel(CamelModel):
    session_id: str | None = Field(default=None, alias="sessionId")
    user_message: str = Field(alias="userMessage")
    attachments: list[AttachmentModel] = Field(default_factory=list)
    voice_reply: bool = Field(default=False, alias="voiceReply")


class ChatTurnResponseModel(CamelModel):
    session_id: str = Field(alias="sessionId")
    assistant_message: ChatMessageModel = Field(alias="assistantMessage")
    pending_actions: list[ToolProposalModel] = Field(alias="pendingActions")
    tool_results: list[ToolResultModel] = Field(alias="toolResults")
    retrieved_memory: list[MemoryRecordModel] = Field(alias="retrievedMemory")
    presence: str


class MemoryPatchModel(CamelModel):
    title: str | None = None
    content: str | None = None


class SpeechRequestModel(CamelModel):
    text: str


class SpeechResponseModel(CamelModel):
    ok: bool


class TranscriptionResponseModel(CamelModel):
    text: str


class HealthResponseModel(CamelModel):
    status: str
    model_provider: str
    speech_enabled: bool
    transcription_enabled: bool
