from __future__ import annotations

import unittest
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import RuntimeDatabase


class MemoryStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        memory_uri = f"file:memory_store_{uuid4().hex}?mode=memory&cache=shared"
        self.database = RuntimeDatabase(memory_uri)
        self.database.initialize()

    def test_store_and_search_memory_records(self) -> None:
        session_id = self.database.create_session("Testing session")
        self.database.add_message(session_id, "user", "remember that I like strategy games")
        fact = self.database.store_fact("User likes", "strategy games")
        episode = self.database.store_episode(
            session_id,
            "Conversation pulse 4",
            "User: likes strategy games | Assistant: acknowledged memory",
        )
        artifact = self.database.store_artifact(
            "notes.txt",
            "strategy game build notes",
            "virtual://notes.txt",
        )

        results = self.database.search_memory("strategy", limit=10)
        result_ids = {record.id for record in results}
        self.assertIn(fact.id, result_ids)
        self.assertIn(episode.id, result_ids)
        self.assertIn(artifact.id, result_ids)

    def test_update_and_delete_memory(self) -> None:
        record = self.database.store_fact("User name", "alex")
        updated = self.database.update_memory("facts", record.id, "Preferred name", "alex")
        self.assertEqual(updated.title, "Preferred name")

        self.database.delete_memory("facts", record.id)
        self.assertIsNone(self.database.get_memory_record("facts", record.id))


if __name__ == "__main__":
    unittest.main()
