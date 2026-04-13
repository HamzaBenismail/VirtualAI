from __future__ import annotations

import asyncio
import fnmatch
import json
import os
import subprocess
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from .config import Settings
from .domain import ToolDefinition, ToolResult, new_id


class ToolRegistry:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._definitions = {
            "filesystem.search": ToolDefinition(
                name="filesystem.search",
                input_schema={"pattern": "string", "root": "string?"},
                risk_level="low",
                requires_approval=False,
                platform_adapter="windows.filesystem",
            ),
            "filesystem.read_text": ToolDefinition(
                name="filesystem.read_text",
                input_schema={"path": "string"},
                risk_level="low",
                requires_approval=False,
                platform_adapter="windows.filesystem",
            ),
            "filesystem.write_text": ToolDefinition(
                name="filesystem.write_text",
                input_schema={"path": "string", "content": "string"},
                risk_level="high",
                requires_approval=True,
                platform_adapter="windows.filesystem",
            ),
            "apps.launch": ToolDefinition(
                name="apps.launch",
                input_schema={"app": "string"},
                risk_level="medium",
                requires_approval=True,
                platform_adapter="windows.shell",
            ),
            "clipboard.read": ToolDefinition(
                name="clipboard.read",
                input_schema={},
                risk_level="low",
                requires_approval=False,
                platform_adapter="windows.clipboard",
            ),
            "powershell.exec": ToolDefinition(
                name="powershell.exec",
                input_schema={"command": "string"},
                risk_level="high",
                requires_approval=True,
                platform_adapter="windows.powershell",
            ),
            "web.search": ToolDefinition(
                name="web.search",
                input_schema={"query": "string"},
                risk_level="low",
                requires_approval=False,
                platform_adapter="optional.web",
            ),
        }
        self._app_aliases = {
            "notepad": "notepad.exe",
            "calc": "calc.exe",
            "calculator": "calc.exe",
            "paint": "mspaint.exe",
            "mspaint": "mspaint.exe",
            "explorer": "explorer.exe",
        }

    def get_definition(self, tool_name: str) -> ToolDefinition:
        return self._definitions[tool_name]

    def requires_approval(self, tool_name: str, payload: dict[str, Any]) -> bool:
        definition = self.get_definition(tool_name)
        if tool_name == "apps.launch":
            target = str(payload.get("app", "")).strip().lower()
            return target not in self.settings.app_launch_allowlist
        return definition.requires_approval

    async def execute(self, session_id: str, tool_name: str, payload: dict[str, Any]) -> ToolResult:
        handler = {
            "filesystem.search": self._search_files,
            "filesystem.read_text": self._read_text,
            "filesystem.write_text": self._write_text,
            "apps.launch": self._launch_app,
            "clipboard.read": self._read_clipboard,
            "powershell.exec": self._run_powershell,
            "web.search": self._web_search,
        }[tool_name]

        try:
            output, metadata = await asyncio.to_thread(handler, payload)
            return ToolResult(
                id=new_id("tool"),
                tool_name=tool_name,
                success=True,
                output=output,
                metadata=metadata,
            )
        except Exception as error:  # noqa: BLE001 - surfaced as tool failure
            return ToolResult(
                id=new_id("tool"),
                tool_name=tool_name,
                success=False,
                output=str(error),
                metadata={"session_id": session_id},
            )

    def _resolve_workspace_path(self, raw_path: str) -> Path:
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = self.settings.safe_workspace / candidate
        candidate = candidate.resolve()
        workspace = self.settings.safe_workspace.resolve()
        if workspace not in candidate.parents and candidate != workspace:
            raise ValueError(f"Path is outside approved workspace: {candidate}")
        return candidate

    def _search_files(self, payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        pattern = str(payload.get("pattern", "")).strip()
        if not pattern:
            raise ValueError("A search pattern is required.")

        root = self._resolve_workspace_path(str(payload.get("root", self.settings.safe_workspace)))
        matches: list[str] = []

        for base, _, files in os.walk(root):
            for file_name in files:
                if fnmatch.fnmatch(file_name.lower(), f"*{pattern.lower()}*") or fnmatch.fnmatch(
                    file_name.lower(), pattern.lower()
                ):
                    matches.append(str(Path(base) / file_name))
                if len(matches) >= 20:
                    break
            if len(matches) >= 20:
                break

        if not matches:
            return ("No matching files were found in the approved workspace.", {"paths": []})

        return ("\n".join(matches), {"paths": matches})

    def _read_text(self, payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        path = self._resolve_workspace_path(str(payload.get("path", "")))
        content = path.read_text(encoding="utf-8", errors="ignore")
        trimmed = content[:24000]
        return (trimmed, {"path": str(path), "truncated": len(trimmed) < len(content)})

    def _write_text(self, payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        path = self._resolve_workspace_path(str(payload.get("path", "")))
        content = str(payload.get("content", ""))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return (f"Wrote {len(content)} characters to {path}", {"path": str(path)})

    def _launch_app(self, payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        target = str(payload.get("app", "")).strip().lower()
        if not target:
            raise ValueError("An application alias is required.")

        program = self._app_aliases.get(target)
        if program:
            subprocess.Popen([program], shell=False)
            return (f"Launched {target}.", {"app": target})

        path = Path(target)
        if path.exists():
            os.startfile(path)  # type: ignore[attr-defined]
            return (f"Launched {path}.", {"app": str(path)})

        raise ValueError(f"Unknown application target: {target}")

    def _read_clipboard(self, payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        output = completed.stdout.strip() or completed.stderr.strip() or "Clipboard is empty."
        return (output, {"return_code": completed.returncode})

    def _run_powershell(self, payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        command = str(payload.get("command", "")).strip()
        if not command:
            raise ValueError("A PowerShell command is required.")

        completed = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        output = completed.stdout.strip() or completed.stderr.strip() or "Command completed with no output."
        return (
            output,
            {"return_code": completed.returncode, "stderr": completed.stderr.strip()},
        )

    def _web_search(self, payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        query = str(payload.get("query", "")).strip()
        if not query:
            raise ValueError("A web query is required.")

        encoded = urllib.parse.urlencode(
            {"q": query, "format": "json", "no_redirect": "1", "no_html": "1"}
        )
        url = f"https://api.duckduckgo.com/?{encoded}"
        with urllib.request.urlopen(url, timeout=8) as response:
            raw = json.loads(response.read().decode("utf-8"))

        snippets: list[str] = []
        if raw.get("AbstractText"):
            snippets.append(raw["AbstractText"])

        for item in raw.get("RelatedTopics", [])[:5]:
            if isinstance(item, dict) and item.get("Text"):
                snippets.append(item["Text"])

        if not snippets:
            snippets.append("Online search returned no instant-answer snippets.")

        return ("\n".join(snippets), {"query": query, "source": "duckduckgo"})
