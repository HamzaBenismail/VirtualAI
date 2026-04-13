from __future__ import annotations

import unittest
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import RuntimeDatabase
from app.event_bus import EventBus
from app.reflection import ReflectionWorker


class ReflectionTests(unittest.TestCase):
    def setUp(self) -> None:
        memory_uri = f"file:reflection_{uuid4().hex}?mode=memory&cache=shared"
        self.database = RuntimeDatabase(memory_uri)
        self.database.initialize()
        self.events = EventBus()
        self.worker = ReflectionWorker(self.database, self.events)

    def test_reflection_extracts_facts(self) -> None:
        session_id = self.database.create_session("Reflection")
        self.database.add_message(session_id, "user", "My name is Sam.")
        self.database.add_message(session_id, "assistant", "Nice to meet you.")
        self.database.add_message(session_id, "user", "I prefer offline tools.")
        self.database.add_message(session_id, "assistant", "I will remember that.")

        self.worker.reflect_session(session_id)
        recent = self.database.recent_memory()
        contents = {record.content for record in recent}

        self.assertIn("Sam", contents)
        self.assertIn("offline tools", contents)


if __name__ == "__main__":
    unittest.main()
