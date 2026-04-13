from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterable

from .domain import (
    Attachment,
    MemoryRecord,
    MessageRecord,
    ToolProposal,
    ToolResult,
    new_id,
    utc_now,
)


class RuntimeDatabase:
    def __init__(self, database_path: Path | str) -> None:
        self.database_path = str(database_path)
        self._write_lock = threading.Lock()
        self.fts_available = False
        self._use_uri = self.database_path.startswith("file:")
        self._persistent_connection: sqlite3.Connection | None = None

    def initialize(self) -> None:
        if not self._use_uri and self.database_path != ":memory:":
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)

        with self._connect() as connection:
            connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    summary TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    attachments_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(id)
                );
                CREATE TABLE IF NOT EXISTS facts (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                );
                CREATE TABLE IF NOT EXISTS episodes (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT,
                    FOREIGN KEY(session_id) REFERENCES sessions(id)
                );
                CREATE TABLE IF NOT EXISTS artifacts (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    path TEXT,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                );
                CREATE TABLE IF NOT EXISTS tool_runs (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    input_json TEXT NOT NULL,
                    output_json TEXT NOT NULL,
                    requires_approval INTEGER NOT NULL,
                    approved INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS pending_actions (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    reasoning TEXT NOT NULL,
                    risk_level TEXT NOT NULL,
                    requires_approval INTEGER NOT NULL,
                    input_json TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

            try:
                connection.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts
                    USING fts5(
                        source_table UNINDEXED,
                        source_id UNINDEXED,
                        title,
                        content,
                        metadata
                    );
                    """
                )
                self.fts_available = True
            except sqlite3.OperationalError:
                self.fts_available = False

    def _connect(self) -> sqlite3.Connection:
        if self.database_path == ":memory:" or self._use_uri:
            if self._persistent_connection is None:
                self._persistent_connection = sqlite3.connect(
                    self.database_path,
                    check_same_thread=False,
                    uri=self._use_uri,
                )
                self._persistent_connection.row_factory = sqlite3.Row
            return self._persistent_connection

        connection = sqlite3.connect(self.database_path, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        return connection

    def create_session(self, title: str) -> str:
        session_id = new_id("session")
        now = utc_now()

        with self._write_lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO sessions (id, title, summary, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, title, "", now, now),
            )

        return session_id

    def touch_session(self, session_id: str) -> None:
        with self._write_lock, self._connect() as connection:
            connection.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (utc_now(), session_id),
            )

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        attachments: Iterable[Attachment] | None = None,
    ) -> MessageRecord:
        record = MessageRecord(
            id=new_id("msg"),
            session_id=session_id,
            role=role,
            content=content,
            attachments=list(attachments or []),
        )

        with self._write_lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO messages (id, session_id, role, content, attachments_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.session_id,
                    record.role,
                    record.content,
                    self._serialize_attachments(record.attachments),
                    record.created_at,
                ),
            )
            connection.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (utc_now(), session_id),
            )

        return record

    def list_messages(self, session_id: str, limit: int = 24) -> list[MessageRecord]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, session_id, role, content, attachments_json, created_at
                FROM messages
                WHERE session_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()

        return [self._row_to_message(row) for row in reversed(rows)]

    def store_fact(
        self, title: str, content: str, metadata: dict[str, Any] | None = None
    ) -> MemoryRecord:
        record = MemoryRecord(
            id=new_id("fact"),
            source_table="facts",
            title=title,
            content=content,
            metadata=metadata or {},
        )

        with self._write_lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO facts (id, title, content, metadata_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.title,
                    record.content,
                    json.dumps(record.metadata),
                    record.created_at,
                    record.updated_at,
                ),
            )
            self._upsert_memory_index(connection, record)

        return record

    def store_episode(
        self,
        session_id: str,
        title: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> MemoryRecord:
        record = MemoryRecord(
            id=new_id("episode"),
            source_table="episodes",
            title=title,
            content=content,
            metadata={"session_id": session_id, **(metadata or {})},
        )

        with self._write_lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO episodes (id, session_id, title, content, metadata_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    session_id,
                    record.title,
                    record.content,
                    json.dumps(record.metadata),
                    record.created_at,
                    record.updated_at,
                ),
            )
            self._upsert_memory_index(connection, record)

        return record

    def store_artifact(
        self,
        title: str,
        content: str,
        path: str | None,
        metadata: dict[str, Any] | None = None,
    ) -> MemoryRecord:
        record = MemoryRecord(
            id=new_id("artifact"),
            source_table="artifacts",
            title=title,
            content=content,
            metadata={**(metadata or {}), "path": path},
        )

        with self._write_lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO artifacts (id, title, content, path, metadata_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.id,
                    record.title,
                    record.content,
                    path,
                    json.dumps(record.metadata),
                    record.created_at,
                    record.updated_at,
                ),
            )
            self._upsert_memory_index(connection, record)

        return record

    def memory_exists(self, source_table: str, content: str) -> bool:
        table = self._validate_memory_table(source_table)
        with self._connect() as connection:
            row = connection.execute(
                f"SELECT 1 FROM {table} WHERE content = ? LIMIT 1",
                (content,),
            ).fetchone()
        return row is not None

    def search_memory(self, query: str, limit: int = 8) -> list[MemoryRecord]:
        normalized = query.strip()
        if not normalized:
            return self.recent_memory(limit)

        if self.fts_available:
            tokens = [token.strip() for token in normalized.split() if token.strip()]
            statement = " OR ".join(f'"{token}"' for token in tokens) or normalized
            try:
                with self._connect() as connection:
                    rows = connection.execute(
                        """
                        SELECT source_table, source_id, bm25(memory_fts) AS rank
                        FROM memory_fts
                        WHERE memory_fts MATCH ?
                        ORDER BY rank
                        LIMIT ?
                        """,
                        (statement, limit),
                    ).fetchall()
                results: list[MemoryRecord] = []
                for row in rows:
                    record = self.get_memory_record(row["source_table"], row["source_id"])
                    if record:
                        record.score = float(row["rank"])
                        results.append(record)
                if results:
                    return results
            except sqlite3.OperationalError:
                pass

        like_query = f"%{normalized.lower()}%"
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT 'facts' AS source_table, id, title, content, metadata_json, created_at, updated_at
                FROM facts
                WHERE lower(title) LIKE ? OR lower(content) LIKE ?
                UNION ALL
                SELECT 'episodes' AS source_table, id, title, content, metadata_json, created_at, updated_at
                FROM episodes
                WHERE lower(title) LIKE ? OR lower(content) LIKE ?
                UNION ALL
                SELECT 'artifacts' AS source_table, id, title, content, metadata_json, created_at, updated_at
                FROM artifacts
                WHERE lower(title) LIKE ? OR lower(content) LIKE ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (
                    like_query,
                    like_query,
                    like_query,
                    like_query,
                    like_query,
                    like_query,
                    limit,
                ),
            ).fetchall()

        return [self._row_to_memory_record(row) for row in rows]

    def recent_memory(self, limit: int = 20) -> list[MemoryRecord]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT 'facts' AS source_table, id, title, content, metadata_json, created_at, updated_at
                FROM facts
                UNION ALL
                SELECT 'episodes' AS source_table, id, title, content, metadata_json, created_at, updated_at
                FROM episodes
                UNION ALL
                SELECT 'artifacts' AS source_table, id, title, content, metadata_json, created_at, updated_at
                FROM artifacts
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [self._row_to_memory_record(row) for row in rows]

    def get_memory_record(self, source_table: str, record_id: str) -> MemoryRecord | None:
        table = self._validate_memory_table(source_table)
        with self._connect() as connection:
            row = connection.execute(
                f"""
                SELECT ? AS source_table, id, title, content, metadata_json, created_at, updated_at
                FROM {table}
                WHERE id = ?
                """,
                (table, record_id),
            ).fetchone()
        return self._row_to_memory_record(row) if row else None

    def update_memory(
        self, source_table: str, record_id: str, title: str, content: str
    ) -> MemoryRecord:
        table = self._validate_memory_table(source_table)
        updated_at = utc_now()

        with self._write_lock, self._connect() as connection:
            connection.execute(
                f"UPDATE {table} SET title = ?, content = ?, updated_at = ? WHERE id = ?",
                (title, content, updated_at, record_id),
            )
            row = connection.execute(
                f"""
                SELECT ? AS source_table, id, title, content, metadata_json, created_at, updated_at
                FROM {table}
                WHERE id = ?
                """,
                (table, record_id),
            ).fetchone()
            record = self._row_to_memory_record(row) if row else None
            if record is None:
                raise KeyError(f"Unknown memory record: {record_id}")
            self._upsert_memory_index(connection, record)

        return record

    def delete_memory(self, source_table: str, record_id: str) -> None:
        table = self._validate_memory_table(source_table)
        with self._write_lock, self._connect() as connection:
            connection.execute(f"DELETE FROM {table} WHERE id = ?", (record_id,))
            if self.fts_available:
                connection.execute(
                    "DELETE FROM memory_fts WHERE source_table = ? AND source_id = ?",
                    (table, record_id),
                )

    def create_pending_action(self, proposal: ToolProposal) -> ToolProposal:
        with self._write_lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO pending_actions (
                    id, session_id, tool_name, reasoning, risk_level,
                    requires_approval, input_json, status, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    proposal.id,
                    proposal.session_id,
                    proposal.tool_name,
                    proposal.reasoning,
                    proposal.risk_level,
                    int(proposal.requires_approval),
                    json.dumps(proposal.input),
                    proposal.status,
                    proposal.created_at,
                    proposal.updated_at,
                ),
            )
        return proposal

    def list_pending_actions(self, session_id: str | None = None) -> list[ToolProposal]:
        query = """
            SELECT id, session_id, tool_name, reasoning, risk_level, requires_approval,
                   input_json, status, created_at, updated_at
            FROM pending_actions
            WHERE status = 'pending'
        """
        params: tuple[Any, ...] = ()
        if session_id:
            query += " AND session_id = ?"
            params = (session_id,)
        query += " ORDER BY created_at DESC"

        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [self._row_to_tool_proposal(row) for row in rows]

    def get_pending_action(self, action_id: str) -> ToolProposal | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT id, session_id, tool_name, reasoning, risk_level, requires_approval,
                       input_json, status, created_at, updated_at
                FROM pending_actions
                WHERE id = ?
                """,
                (action_id,),
            ).fetchone()
        return self._row_to_tool_proposal(row) if row else None

    def update_pending_action_status(self, action_id: str, status: str) -> ToolProposal:
        updated_at = utc_now()
        with self._write_lock, self._connect() as connection:
            connection.execute(
                "UPDATE pending_actions SET status = ?, updated_at = ? WHERE id = ?",
                (status, updated_at, action_id),
            )
        proposal = self.get_pending_action(action_id)
        if proposal is None:
            raise KeyError(f"Unknown action: {action_id}")
        return proposal

    def record_tool_run(
        self,
        session_id: str,
        tool_name: str,
        input_payload: dict[str, Any],
        result: ToolResult,
        requires_approval: bool,
        approved: bool | None,
        status: str,
    ) -> None:
        now = utc_now()
        with self._write_lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO tool_runs (
                    id, session_id, tool_name, status, input_json, output_json,
                    requires_approval, approved, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result.id,
                    session_id,
                    tool_name,
                    status,
                    json.dumps(input_payload),
                    json.dumps(
                        {
                            "success": result.success,
                            "output": result.output,
                            "metadata": result.metadata,
                        }
                    ),
                    int(requires_approval),
                    None if approved is None else int(approved),
                    result.created_at,
                    now,
                ),
            )

    def append_event(self, event_type: str, payload: dict[str, Any]) -> None:
        with self._write_lock, self._connect() as connection:
            connection.execute(
                "INSERT INTO events (event_type, payload_json, created_at) VALUES (?, ?, ?)",
                (event_type, json.dumps(payload), utc_now()),
            )

    def _upsert_memory_index(self, connection: sqlite3.Connection, record: MemoryRecord) -> None:
        if not self.fts_available:
            return
        connection.execute(
            "DELETE FROM memory_fts WHERE source_table = ? AND source_id = ?",
            (record.source_table, record.id),
        )
        connection.execute(
            """
            INSERT INTO memory_fts (source_table, source_id, title, content, metadata)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                record.source_table,
                record.id,
                record.title,
                record.content,
                json.dumps(record.metadata),
            ),
        )

    def _serialize_attachments(self, attachments: Iterable[Attachment]) -> str:
        payload = [
            {
                "id": item.id,
                "name": item.name,
                "kind": item.kind,
                "mime_type": item.mime_type,
                "path": item.path,
                "text": item.text,
                "created_at": item.created_at,
            }
            for item in attachments
        ]
        return json.dumps(payload)

    def _row_to_message(self, row: sqlite3.Row) -> MessageRecord:
        attachments_raw = json.loads(row["attachments_json"])
        attachments = [
            Attachment(
                id=item["id"],
                name=item["name"],
                kind=item["kind"],
                mime_type=item["mime_type"],
                path=item.get("path"),
                text=item.get("text"),
                created_at=item.get("created_at") or utc_now(),
            )
            for item in attachments_raw
        ]
        return MessageRecord(
            id=row["id"],
            session_id=row["session_id"],
            role=row["role"],
            content=row["content"],
            attachments=attachments,
            created_at=row["created_at"],
        )

    def _row_to_memory_record(self, row: sqlite3.Row) -> MemoryRecord:
        return MemoryRecord(
            id=row["id"],
            source_table=row["source_table"],
            title=row["title"],
            content=row["content"],
            metadata=json.loads(row["metadata_json"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _row_to_tool_proposal(self, row: sqlite3.Row) -> ToolProposal:
        return ToolProposal(
            id=row["id"],
            session_id=row["session_id"],
            tool_name=row["tool_name"],
            reasoning=row["reasoning"],
            risk_level=row["risk_level"],
            requires_approval=bool(row["requires_approval"]),
            input=json.loads(row["input_json"]),
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _validate_memory_table(self, source_table: str) -> str:
        if source_table not in {"facts", "episodes", "artifacts"}:
            raise ValueError(f"Unsupported memory table: {source_table}")
        return source_table
