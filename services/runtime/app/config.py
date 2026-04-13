from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(slots=True)
class Settings:
    root_dir: Path
    data_dir: Path
    database_path: Path
    artifacts_dir: Path
    runtime_host: str
    runtime_port: int
    prompt_window: int
    safe_workspace: Path
    model_name: str
    llama_server_url: str | None
    whisper_cli_path: str | None
    whisper_model_path: str | None
    tts_voice: str | None
    app_launch_allowlist: tuple[str, ...]
    event_buffer_size: int


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    root_dir = Path(__file__).resolve().parents[1]
    data_dir = Path(os.getenv("VIRTUALAI_DATA_DIR", root_dir / "data"))
    database_path = Path(os.getenv("VIRTUALAI_DATABASE_PATH", data_dir / "virtualai.db"))
    artifacts_dir = Path(os.getenv("VIRTUALAI_ARTIFACTS_DIR", data_dir / "artifacts"))
    allowlist = tuple(
        item.strip().lower()
        for item in os.getenv(
            "VIRTUALAI_APP_ALLOWLIST", "notepad,calc,calculator,paint,mspaint,explorer"
        ).split(",")
        if item.strip()
    )

    return Settings(
        root_dir=root_dir,
        data_dir=data_dir,
        database_path=database_path,
        artifacts_dir=artifacts_dir,
        runtime_host=os.getenv("VIRTUALAI_RUNTIME_HOST", "127.0.0.1"),
        runtime_port=int(os.getenv("VIRTUALAI_RUNTIME_PORT", "8765")),
        prompt_window=int(os.getenv("VIRTUALAI_PROMPT_WINDOW", "8192")),
        safe_workspace=Path(os.getenv("VIRTUALAI_SAFE_WORKSPACE", root_dir.parents[1])),
        model_name=os.getenv("VIRTUALAI_MODEL_NAME", "gemma-thin-local"),
        llama_server_url=os.getenv("VIRTUALAI_LLAMA_SERVER_URL"),
        whisper_cli_path=os.getenv("VIRTUALAI_WHISPER_CLI_PATH"),
        whisper_model_path=os.getenv("VIRTUALAI_WHISPER_MODEL_PATH"),
        tts_voice=os.getenv("VIRTUALAI_TTS_VOICE"),
        app_launch_allowlist=allowlist,
        event_buffer_size=int(os.getenv("VIRTUALAI_EVENT_BUFFER_SIZE", "64")),
    )
