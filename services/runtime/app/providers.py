from __future__ import annotations

import asyncio
import json
import re
import subprocess
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Sequence

from .config import Settings
from .domain import Attachment, MemoryRecord, ToolProposal, ToolResult, ToolSuggestion


class ToolIntentDetector:
    def detect(self, user_message: str, attachments: Sequence[Attachment]) -> list[ToolSuggestion]:
        text = user_message.strip()
        lowered = text.lower()
        suggestions: list[ToolSuggestion] = []

        if any(keyword in lowered for keyword in ["find file", "search file", "locate file"]):
            pattern = self._extract_quoted(text) or text.split()[-1]
            suggestions.append(
                ToolSuggestion(
                    tool_name="filesystem.search",
                    reasoning="The user asked to search the local workspace for a file.",
                    input={"pattern": pattern},
                )
            )

        if any(keyword in lowered for keyword in ["read file", "open file", "show file"]):
            path = self._extract_path(text)
            if path:
                suggestions.append(
                    ToolSuggestion(
                        tool_name="filesystem.read_text",
                        reasoning="The user asked to read a file from the approved workspace.",
                        input={"path": path},
                    )
                )

        if any(keyword in lowered for keyword in ["write file", "create file", "save file"]):
            path = self._extract_path(text) or "notes/output.txt"
            suggestions.append(
                ToolSuggestion(
                    tool_name="filesystem.write_text",
                    reasoning="The user asked to create or modify a file.",
                    input={"path": path, "content": user_message},
                )
            )

        if any(keyword in lowered for keyword in ["run powershell", "run command", "execute command"]):
            command = self._extract_quoted(text) or text
            suggestions.append(
                ToolSuggestion(
                    tool_name="powershell.exec",
                    reasoning="The user requested a PowerShell command.",
                    input={"command": command},
                )
            )

        if any(keyword in lowered for keyword in ["open app", "launch app", "open notepad", "open calculator"]):
            app = self._extract_app(text)
            suggestions.append(
                ToolSuggestion(
                    tool_name="apps.launch",
                    reasoning="The user asked to open a local application.",
                    input={"app": app},
                )
            )

        if any(keyword in lowered for keyword in ["clipboard", "copy buffer"]):
            suggestions.append(
                ToolSuggestion(
                    tool_name="clipboard.read",
                    reasoning="The user asked for current clipboard contents.",
                    input={},
                )
            )

        if any(keyword in lowered for keyword in ["research", "search web", "look online"]):
            suggestions.append(
                ToolSuggestion(
                    tool_name="web.search",
                    reasoning="The user asked for online research.",
                    input={"query": text},
                )
            )

        if attachments and any(keyword in lowered for keyword in ["summarize", "describe", "read this"]):
            return suggestions

        return suggestions

    def _extract_quoted(self, value: str) -> str | None:
        match = re.search(r'"([^"]+)"', value)
        return match.group(1) if match else None

    def _extract_path(self, value: str) -> str | None:
        match = re.search(r"([A-Za-z]:\\[^\s]+|[./\\][^\s]+)", value)
        return match.group(1) if match else None

    def _extract_app(self, value: str) -> str:
        lowered = value.lower()
        if "notepad" in lowered:
            return "notepad"
        if "calculator" in lowered or "calc" in lowered:
            return "calculator"
        if "paint" in lowered:
            return "paint"
        if "explorer" in lowered:
            return "explorer"
        return self._extract_quoted(value) or "notepad"


class HeuristicBrain:
    provider_name = "offline-stub"

    async def compose_reply(
        self,
        user_message: str,
        memory: Sequence[MemoryRecord],
        tool_results: Sequence[ToolResult],
        pending_actions: Sequence[ToolProposal],
        attachments: Sequence[Attachment],
    ) -> str:
        lines: list[str] = []

        if memory:
            highlights = ", ".join(record.title for record in memory[:3])
            lines.append(f"I pulled in remembered context: {highlights}.")

        if attachments:
            attachment_names = ", ".join(item.name for item in attachments)
            lines.append(f"I have the attached items available for this session: {attachment_names}.")

        if tool_results:
            lines.append("I executed these local steps:")
            for result in tool_results:
                preview = result.output.replace("\n", " ")[:180]
                lines.append(f"- {result.tool_name}: {preview}")

        if pending_actions:
            requested = ", ".join(action.tool_name for action in pending_actions)
            lines.append(f"I prepared approval-gated actions for: {requested}.")

        if not tool_results and not pending_actions:
            lines.append(
                "I am currently running in local heuristic mode. Memory and tools are active, and you can connect llama.cpp later for stronger generation."
            )
            if user_message.strip():
                lines.append(f"My current understanding of your request: {user_message.strip()[:220]}")

        lines.append("The reflection worker will keep distilling reusable facts and episode summaries from this conversation.")
        return "\n".join(lines)


class LlamaCppBrain:
    provider_name = "llama.cpp"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def compose_reply(
        self,
        user_message: str,
        memory: Sequence[MemoryRecord],
        tool_results: Sequence[ToolResult],
        pending_actions: Sequence[ToolProposal],
        attachments: Sequence[Attachment],
    ) -> str:
        return await asyncio.to_thread(
            self._compose_sync,
            user_message,
            memory,
            tool_results,
            pending_actions,
            attachments,
        )

    def _compose_sync(
        self,
        user_message: str,
        memory: Sequence[MemoryRecord],
        tool_results: Sequence[ToolResult],
        pending_actions: Sequence[ToolProposal],
        attachments: Sequence[Attachment],
    ) -> str:
        if not self.settings.llama_server_url:
            raise RuntimeError("No llama.cpp server configured.")

        memory_context = "\n".join(f"- {item.title}: {item.content}" for item in memory[:6])
        tool_context = "\n".join(
            f"- {item.tool_name}: {item.output}" for item in tool_results[:6]
        )
        approval_context = "\n".join(
            f"- {item.tool_name}: {item.reasoning}" for item in pending_actions[:6]
        )
        attachment_context = "\n".join(
            f"- {item.name} ({item.kind})" for item in attachments[:6]
        )

        messages = [
            {
                "role": "system",
                "content": (
                    "You are VirtualAI, a local-first assistant. Be concise, mention when waiting on approvals, and ground answers in retrieved memory and tool results."
                ),
            },
            {
                "role": "user",
                "content": (
                    f"User message:\n{user_message}\n\n"
                    f"Retrieved memory:\n{memory_context or 'None'}\n\n"
                    f"Tool results:\n{tool_context or 'None'}\n\n"
                    f"Pending approvals:\n{approval_context or 'None'}\n\n"
                    f"Attachments:\n{attachment_context or 'None'}"
                ),
            },
        ]

        payload = json.dumps(
            {
                "model": self.settings.model_name,
                "messages": messages,
                "temperature": 0.2,
                "max_tokens": 500,
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            f"{self.settings.llama_server_url.rstrip('/')}/v1/chat/completions",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=25) as response:
            raw = json.loads(response.read().decode("utf-8"))
        return raw["choices"][0]["message"]["content"]


class CompositeBrain:
    def __init__(self, settings: Settings) -> None:
        self._primary = LlamaCppBrain(settings)
        self._fallback = HeuristicBrain()

    @property
    def provider_name(self) -> str:
        return self._primary.provider_name if self._primary.settings.llama_server_url else self._fallback.provider_name

    async def compose_reply(
        self,
        user_message: str,
        memory: Sequence[MemoryRecord],
        tool_results: Sequence[ToolResult],
        pending_actions: Sequence[ToolProposal],
        attachments: Sequence[Attachment],
    ) -> str:
        if self._primary.settings.llama_server_url:
            try:
                return await self._primary.compose_reply(
                    user_message, memory, tool_results, pending_actions, attachments
                )
            except (RuntimeError, urllib.error.URLError, KeyError, TimeoutError):
                pass

        return await self._fallback.compose_reply(
            user_message, memory, tool_results, pending_actions, attachments
        )


class WhisperCppTranscriber:
    def __init__(self, settings: Settings) -> None:
        self._cli_path = settings.whisper_cli_path
        self._model_path = settings.whisper_model_path

    @property
    def enabled(self) -> bool:
        return bool(self._cli_path and self._model_path)

    async def transcribe(self, audio_path: Path) -> str:
        if not self.enabled:
            raise RuntimeError("whisper.cpp is not configured.")
        return await asyncio.to_thread(self._transcribe_sync, audio_path)

    def _transcribe_sync(self, audio_path: Path) -> str:
        with tempfile.TemporaryDirectory() as temp_dir:
            stem = str(Path(temp_dir) / "transcript")
            subprocess.run(
                [
                    self._cli_path,
                    "-m",
                    self._model_path,
                    "-f",
                    str(audio_path),
                    "-otxt",
                    "-of",
                    stem,
                ],
                check=True,
                timeout=120,
                capture_output=True,
                text=True,
            )
            transcript_path = Path(f"{stem}.txt")
            return transcript_path.read_text(encoding="utf-8").strip()


class WindowsSpeechAdapter:
    def __init__(self, settings: Settings) -> None:
        self._voice = settings.tts_voice

    @property
    def enabled(self) -> bool:
        return True

    async def speak(self, text: str) -> None:
        await asyncio.to_thread(self._speak_sync, text)

    def _speak_sync(self, text: str) -> None:
        escaped = text.replace('"', "`\"")
        commands = [
            "Add-Type -AssemblyName System.Speech",
            "$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer",
        ]
        if self._voice:
            commands.append(f'$speaker.SelectVoice("{self._voice}")')
        commands.append(f'$speaker.Speak("{escaped}")')

        subprocess.run(
            ["powershell", "-NoProfile", "-Command", "; ".join(commands)],
            check=True,
            capture_output=True,
            text=True,
            timeout=45,
        )
