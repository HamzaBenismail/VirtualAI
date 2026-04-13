from __future__ import annotations

from .db import RuntimeDatabase
from .domain import MemoryRecord


class MemoryService:
    def __init__(self, database: RuntimeDatabase) -> None:
        self.database = database

    def retrieve(self, query: str, limit: int = 6) -> list[MemoryRecord]:
        return self.database.search_memory(query, limit=limit)

    def recent(self, limit: int = 20) -> list[MemoryRecord]:
        return self.database.recent_memory(limit=limit)

    def update(self, source_table: str, record_id: str, title: str, content: str) -> MemoryRecord:
        return self.database.update_memory(source_table, record_id, title, content)

    def delete(self, source_table: str, record_id: str) -> None:
        self.database.delete_memory(source_table, record_id)
