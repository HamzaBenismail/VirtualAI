from __future__ import annotations

import asyncio
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings
from app.tool_registry import ToolRegistry


class ToolPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        root = ROOT.parents[1]
        self.settings = Settings(
            root_dir=root,
            data_dir=root / "data",
            database_path=root / "data" / "runtime.db",
            artifacts_dir=root / "data" / "artifacts",
            runtime_host="127.0.0.1",
            runtime_port=8765,
            prompt_window=8192,
            safe_workspace=root,
            model_name="stub",
            llama_server_url=None,
            whisper_cli_path=None,
            whisper_model_path=None,
            tts_voice=None,
            app_launch_allowlist=("notepad", "calculator", "calc"),
            event_buffer_size=64,
        )
        self.registry = ToolRegistry(self.settings)

    def test_requires_approval_rules(self) -> None:
        self.assertFalse(self.registry.requires_approval("filesystem.search", {"pattern": "note"}))
        self.assertFalse(self.registry.requires_approval("apps.launch", {"app": "notepad"}))
        self.assertTrue(self.registry.requires_approval("apps.launch", {"app": "unknown-app"}))
        self.assertTrue(self.registry.requires_approval("powershell.exec", {"command": "Get-Date"}))

    def test_read_and_search_tools_execute_inside_workspace(self) -> None:
        search_result = asyncio.run(
            self.registry.execute("session_1", "filesystem.search", {"pattern": "README"})
        )
        read_result = asyncio.run(
            self.registry.execute("session_1", "filesystem.read_text", {"path": "README.md"})
        )

        self.assertTrue(search_result.success)
        self.assertIn("README.md", search_result.output)
        self.assertTrue(read_result.success)
        self.assertIn("VirtualAI", read_result.output)


if __name__ == "__main__":
    unittest.main()
