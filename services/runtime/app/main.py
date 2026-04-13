from __future__ import annotations

import asyncio
import json
import tempfile
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .config import Settings, get_settings
from .db import RuntimeDatabase
from .domain import Attachment, ToolProposal, new_id, utc_now
from .event_bus import EventBus
from .memory import MemoryService
from .models import (
    ApprovalDecisionModel,
    AttachmentModel,
    ChatMessageModel,
    ChatTurnRequestModel,
    ChatTurnResponseModel,
    HealthResponseModel,
    MemoryPatchModel,
    MemoryRecordModel,
    SpeechRequestModel,
    SpeechResponseModel,
    ToolProposalModel,
    ToolResultModel,
    TranscriptionResponseModel,
)
from .providers import CompositeBrain, ToolIntentDetector, WhisperCppTranscriber, WindowsSpeechAdapter
from .reflection import ReflectionWorker
from .tool_registry import ToolRegistry


@dataclass(slots=True)
class RuntimeServices:
    settings: Settings
    database: RuntimeDatabase
    memory: MemoryService
    events: EventBus
    tools: ToolRegistry
    intent_detector: ToolIntentDetector
    brain: CompositeBrain
    reflection: ReflectionWorker
    transcriber: WhisperCppTranscriber
    speech: WindowsSpeechAdapter


def create_services() -> RuntimeServices:
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.artifacts_dir.mkdir(parents=True, exist_ok=True)

    database = RuntimeDatabase(settings.database_path)
    database.initialize()
    events = EventBus(settings.event_buffer_size)
    memory = MemoryService(database)
    return RuntimeServices(
        settings=settings,
        database=database,
        memory=memory,
        events=events,
        tools=ToolRegistry(settings),
        intent_detector=ToolIntentDetector(),
        brain=CompositeBrain(settings),
        reflection=ReflectionWorker(database, events),
        transcriber=WhisperCppTranscriber(settings),
        speech=WindowsSpeechAdapter(settings),
    )


def publish_event(services: RuntimeServices, event_type: str, payload: dict) -> dict:
    event = services.events.publish(event_type, payload)
    services.database.append_event(event_type, payload)
    return event


def message_to_model(record) -> ChatMessageModel:
    return ChatMessageModel(
        id=record.id,
        sessionId=record.session_id,
        role=record.role,
        content=record.content,
        createdAt=record.created_at,
        attachments=[attachment_to_model(item) for item in record.attachments],
    )


def attachment_to_model(record: Attachment) -> AttachmentModel:
    return AttachmentModel(
        id=record.id,
        name=record.name,
        kind=record.kind,
        mimeType=record.mime_type,
        path=record.path,
        text=record.text,
        createdAt=record.created_at,
    )


def memory_to_model(record) -> MemoryRecordModel:
    return MemoryRecordModel(
        id=record.id,
        sourceTable=record.source_table,
        title=record.title,
        content=record.content,
        metadata=record.metadata,
        score=record.score,
        createdAt=record.created_at,
        updatedAt=record.updated_at,
    )


def proposal_to_model(record: ToolProposal) -> ToolProposalModel:
    return ToolProposalModel(
        id=record.id,
        sessionId=record.session_id,
        toolName=record.tool_name,
        reasoning=record.reasoning,
        riskLevel=record.risk_level,
        requiresApproval=record.requires_approval,
        input=record.input,
        status=record.status,
        createdAt=record.created_at,
        updatedAt=record.updated_at,
    )


def tool_result_to_model(record) -> ToolResultModel:
    return ToolResultModel(
        id=record.id,
        toolName=record.tool_name,
        success=record.success,
        output=record.output,
        metadata=record.metadata,
        createdAt=record.created_at,
    )


def title_from_message(message: str) -> str:
    words = [word for word in message.strip().split() if word]
    if not words:
        return "New local session"
    return " ".join(words[:8])


async def set_presence(services: RuntimeServices, state: str) -> None:
    publish_event(services, "presence", {"state": state})


@asynccontextmanager
async def lifespan(app: FastAPI):
    services = create_services()
    app.state.services = services
    await services.reflection.start()
    yield
    await services.reflection.stop()


app = FastAPI(title="VirtualAI Runtime", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", response_model=HealthResponseModel)
async def health() -> HealthResponseModel:
    services: RuntimeServices = app.state.services
    return HealthResponseModel(
        status="ok",
        model_provider=services.brain.provider_name,
        speech_enabled=services.speech.enabled,
        transcription_enabled=services.transcriber.enabled,
    )


@app.post("/chat/turn", response_model=ChatTurnResponseModel)
async def chat_turn(request: ChatTurnRequestModel) -> ChatTurnResponseModel:
    services: RuntimeServices = app.state.services

    if not request.user_message.strip() and not request.attachments:
        raise HTTPException(status_code=400, detail="A message or attachment is required.")

    session_id = request.session_id or services.database.create_session(
        title_from_message(request.user_message)
    )
    attachments = [
        Attachment(
            id=item.id,
            name=item.name,
            kind=item.kind,
            mime_type=item.mime_type,
            path=item.path,
            text=item.text,
            created_at=item.created_at or utc_now(),
        )
        for item in request.attachments
    ]

    await set_presence(services, "thinking")
    services.database.add_message(
        session_id,
        "user",
        request.user_message.strip() or "Attached files",
        attachments,
    )

    retrieved_memory = services.memory.retrieve(
        request.user_message or " ".join(item.name for item in attachments),
        limit=6,
    )
    suggestions = services.intent_detector.detect(request.user_message, attachments)
    pending_actions: list[ToolProposal] = []
    tool_results = []

    for suggestion in suggestions:
        requires_approval = services.tools.requires_approval(
            suggestion.tool_name, suggestion.input
        )
        definition = services.tools.get_definition(suggestion.tool_name)
        proposal = ToolProposal(
            id=new_id("action"),
            session_id=session_id,
            tool_name=suggestion.tool_name,
            reasoning=suggestion.reasoning,
            risk_level=definition.risk_level,
            requires_approval=requires_approval,
            input=suggestion.input,
        )

        if requires_approval:
            services.database.create_pending_action(proposal)
            pending_actions.append(proposal)
            publish_event(
                services,
                "tool_proposal",
                {"action": proposal_to_model(proposal).model_dump(by_alias=True)},
            )
            continue

        result = await services.tools.execute(session_id, suggestion.tool_name, suggestion.input)
        status = "completed" if result.success else "failed"
        services.database.record_tool_run(
            session_id=session_id,
            tool_name=suggestion.tool_name,
            input_payload=suggestion.input,
            result=result,
            requires_approval=False,
            approved=True,
            status=status,
        )
        tool_results.append(result)
        publish_event(
            services,
            "tool_result",
            {"result": tool_result_to_model(result).model_dump(by_alias=True)},
        )

    assistant_text = await services.brain.compose_reply(
        request.user_message,
        retrieved_memory,
        tool_results,
        pending_actions,
        attachments,
    )

    if request.voice_reply and services.speech.enabled:
        await set_presence(services, "speaking")
        try:
            await services.speech.speak(assistant_text)
        finally:
            await set_presence(services, "thinking")

    assistant_message = services.database.add_message(
        session_id,
        "assistant",
        assistant_text,
        [],
    )
    publish_event(
        services,
        "message",
        {"message": message_to_model(assistant_message).model_dump(by_alias=True)},
    )
    await set_presence(services, "idle")
    await services.reflection.enqueue(session_id)

    return ChatTurnResponseModel(
        sessionId=session_id,
        assistantMessage=message_to_model(assistant_message),
        pendingActions=[proposal_to_model(item) for item in pending_actions],
        toolResults=[tool_result_to_model(item) for item in tool_results],
        retrievedMemory=[memory_to_model(item) for item in retrieved_memory],
        presence="idle",
    )


@app.post("/attachments/ingest", response_model=AttachmentModel)
async def ingest_attachment(file: UploadFile = File(...)) -> AttachmentModel:
    services: RuntimeServices = app.state.services
    raw = await file.read()
    extension = Path(file.filename or "artifact.bin").suffix
    stored_path = services.settings.artifacts_dir / f"{new_id('upload')}{extension}"
    stored_path.write_bytes(raw)

    mime_type = file.content_type or "application/octet-stream"
    kind = "image" if mime_type.startswith("image/") else "file"
    text_preview = None
    if mime_type.startswith("text/") or extension.lower() in {".md", ".txt", ".json"}:
        text_preview = raw.decode("utf-8", errors="ignore")[:4000]

    record = services.database.store_artifact(
        title=file.filename or stored_path.name,
        content=text_preview or f"Stored artifact {stored_path.name}",
        path=str(stored_path),
        metadata={"mime_type": mime_type, "size": len(raw)},
    )
    publish_event(
        services,
        "memory_updated",
        {"record": memory_to_model(record).model_dump(by_alias=True)},
    )
    attachment = Attachment(
        id=record.id,
        name=file.filename or stored_path.name,
        kind=kind,
        mime_type=mime_type,
        path=str(stored_path),
        text=text_preview,
    )
    return attachment_to_model(attachment)


@app.post("/audio/transcribe", response_model=TranscriptionResponseModel)
async def transcribe_audio(file: UploadFile = File(...)) -> TranscriptionResponseModel:
    services: RuntimeServices = app.state.services
    await set_presence(services, "listening")
    raw = await file.read()

    with tempfile.NamedTemporaryFile(
        delete=False,
        suffix=Path(file.filename or "audio.webm").suffix or ".webm",
        dir=services.settings.artifacts_dir,
    ) as handle:
        handle.write(raw)
        audio_path = Path(handle.name)

    try:
        if services.transcriber.enabled:
            text = await services.transcriber.transcribe(audio_path)
        else:
            text = "Speech transcription is not configured yet. Set whisper.cpp paths to enable local STT."
    finally:
        audio_path.unlink(missing_ok=True)
        await set_presence(services, "idle")

    return TranscriptionResponseModel(text=text)


@app.post("/speech/speak", response_model=SpeechResponseModel)
async def speak_text(request: SpeechRequestModel) -> SpeechResponseModel:
    services: RuntimeServices = app.state.services
    await set_presence(services, "speaking")
    try:
        await services.speech.speak(request.text)
    finally:
        await set_presence(services, "idle")
    return SpeechResponseModel(ok=True)


@app.get("/memory/search", response_model=list[MemoryRecordModel])
async def search_memory(
    query: str = Query("", min_length=0),
    limit: int = Query(12, ge=1, le=50),
) -> list[MemoryRecordModel]:
    services: RuntimeServices = app.state.services
    return [memory_to_model(item) for item in services.memory.retrieve(query, limit=limit)]


@app.get("/memory/recent", response_model=list[MemoryRecordModel])
async def recent_memory(limit: int = Query(20, ge=1, le=50)) -> list[MemoryRecordModel]:
    services: RuntimeServices = app.state.services
    return [memory_to_model(item) for item in services.memory.recent(limit=limit)]


@app.patch("/memory/{source_table}/{record_id}", response_model=MemoryRecordModel)
async def update_memory(
    source_table: str, record_id: str, patch: MemoryPatchModel
) -> MemoryRecordModel:
    services: RuntimeServices = app.state.services
    current = services.database.get_memory_record(source_table, record_id)
    if current is None:
        raise HTTPException(status_code=404, detail="Memory record not found.")

    updated = services.memory.update(
        source_table,
        record_id,
        patch.title or current.title,
        patch.content or current.content,
    )
    publish_event(
        services,
        "memory_updated",
        {"record": memory_to_model(updated).model_dump(by_alias=True)},
    )
    return memory_to_model(updated)


@app.delete("/memory/{source_table}/{record_id}")
async def delete_memory(source_table: str, record_id: str) -> dict[str, bool]:
    services: RuntimeServices = app.state.services
    services.memory.delete(source_table, record_id)
    publish_event(
        services,
        "memory_updated",
        {"deleted": {"sourceTable": source_table, "id": record_id}},
    )
    return {"ok": True}


@app.get("/actions/pending", response_model=list[ToolProposalModel])
async def list_pending_actions(session_id: str | None = None) -> list[ToolProposalModel]:
    services: RuntimeServices = app.state.services
    actions = services.database.list_pending_actions(session_id=session_id)
    return [proposal_to_model(item) for item in actions]


@app.post("/actions/{action_id}/approve", response_model=ToolProposalModel)
async def approve_action(
    action_id: str, decision: ApprovalDecisionModel
) -> ToolProposalModel:
    services: RuntimeServices = app.state.services
    proposal = services.database.get_pending_action(action_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Action not found.")

    services.database.update_pending_action_status(action_id, "approved")
    await set_presence(services, "acting")
    result = await services.tools.execute(proposal.session_id, proposal.tool_name, proposal.input)
    status = "completed" if result.success else "failed"
    proposal = services.database.update_pending_action_status(action_id, status)
    services.database.record_tool_run(
        session_id=proposal.session_id,
        tool_name=proposal.tool_name,
        input_payload=proposal.input,
        result=result,
        requires_approval=True,
        approved=True,
        status=status,
    )
    publish_event(
        services,
        "tool_result",
        {
            "result": tool_result_to_model(result).model_dump(by_alias=True),
            "actionId": action_id,
        },
    )
    assistant_message = services.database.add_message(
        proposal.session_id,
        "assistant",
        f"Action {proposal.tool_name} finished with status {status}: {result.output}",
        [],
    )
    publish_event(
        services,
        "message",
        {"message": message_to_model(assistant_message).model_dump(by_alias=True)},
    )
    await services.reflection.enqueue(proposal.session_id)
    await set_presence(services, "idle")
    return proposal_to_model(proposal)


@app.post("/actions/{action_id}/reject", response_model=ToolProposalModel)
async def reject_action(
    action_id: str, decision: ApprovalDecisionModel
) -> ToolProposalModel:
    services: RuntimeServices = app.state.services
    proposal = services.database.get_pending_action(action_id)
    if proposal is None:
        raise HTTPException(status_code=404, detail="Action not found.")

    proposal = services.database.update_pending_action_status(action_id, "rejected")
    assistant_message = services.database.add_message(
        proposal.session_id,
        "assistant",
        f"Action {proposal.tool_name} was rejected. Note: {decision.note or 'No note supplied.'}",
        [],
    )
    publish_event(
        services,
        "message",
        {"message": message_to_model(assistant_message).model_dump(by_alias=True)},
    )
    await services.reflection.enqueue(proposal.session_id)
    return proposal_to_model(proposal)


@app.get("/events")
async def stream_events() -> StreamingResponse:
    services: RuntimeServices = app.state.services
    queue = services.events.subscribe()

    async def event_stream():
        try:
            while True:
                event = await queue.get()
                yield f"data: {json.dumps(event)}\n\n"
        finally:
            services.events.unsubscribe(queue)

    return StreamingResponse(event_stream(), media_type="text/event-stream")
