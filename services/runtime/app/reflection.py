from __future__ import annotations

import asyncio
import re

from .db import RuntimeDatabase
from .domain import MessageRecord
from .event_bus import EventBus


class ReflectionWorker:
    def __init__(self, database: RuntimeDatabase, events: EventBus) -> None:
        self.database = database
        self.events = events
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="virtualai-reflection")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    async def enqueue(self, session_id: str) -> None:
        await self._queue.put(session_id)

    async def _run(self) -> None:
        while True:
            session_id = await self._queue.get()
            try:
                await asyncio.to_thread(self.reflect_session, session_id)
            finally:
                self._queue.task_done()

    def reflect_session(self, session_id: str) -> None:
        messages = self.database.list_messages(session_id, limit=18)
        if not messages:
            return

        for title, content in self._extract_fact_candidates(messages):
            if not self.database.memory_exists("facts", content):
                record = self.database.store_fact(
                    title=title,
                    content=content,
                    metadata={"session_id": session_id, "source": "reflection"},
                )
                self.events.publish(
                    "memory_updated",
                    {
                        "record": {
                            "id": record.id,
                            "sourceTable": record.source_table,
                            "title": record.title,
                            "content": record.content,
                        }
                    },
                )

        if len(messages) % 4 == 0:
            summary = self._summarize_episode(messages[-4:])
            if summary and not self.database.memory_exists("episodes", summary):
                record = self.database.store_episode(
                    session_id=session_id,
                    title=f"Conversation pulse {len(messages)}",
                    content=summary,
                    metadata={"message_count": len(messages)},
                )
                self.events.publish(
                    "memory_updated",
                    {
                        "record": {
                            "id": record.id,
                            "sourceTable": record.source_table,
                            "title": record.title,
                            "content": record.content,
                        }
                    },
                )

    def _extract_fact_candidates(self, messages: list[MessageRecord]) -> list[tuple[str, str]]:
        candidates: list[tuple[str, str]] = []
        patterns = [
            (re.compile(r"\bmy name is ([^.!\n]+)", re.IGNORECASE), "User name"),
            (re.compile(r"\bi (?:really )?like ([^.!\n]+)", re.IGNORECASE), "User likes"),
            (re.compile(r"\bi prefer ([^.!\n]+)", re.IGNORECASE), "User preference"),
            (re.compile(r"\bremember that ([^.!\n]+)", re.IGNORECASE), "Explicit memory"),
            (re.compile(r"\bi use ([^.!\n]+)", re.IGNORECASE), "User setup"),
        ]

        for message in messages:
            if message.role != "user":
                continue
            for pattern, title in patterns:
                for match in pattern.findall(message.content):
                    content = match.strip().rstrip(".")
                    if content:
                        candidates.append((title, content))
        return candidates

    def _summarize_episode(self, messages: list[MessageRecord]) -> str:
        segments = []
        for message in messages:
            speaker = "User" if message.role == "user" else "Assistant"
            segments.append(f"{speaker}: {message.content[:140]}")
        return " | ".join(segments)
