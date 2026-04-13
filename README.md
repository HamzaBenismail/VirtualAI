# VirtualAI

VirtualAI is a Windows-first, offline-first assistant prototype designed around a thin local model, durable memory, and tool use instead of a huge knowledge-heavy runtime. The practical track gives us a usable desktop assistant, while the research track explores a tiny from-scratch model for long-term experimentation.

## Workspace Layout

- `apps/desktop`: Electron + React desktop shell.
- `packages/contracts`: shared TypeScript contracts for the desktop app.
- `services/runtime`: FastAPI runtime with SQLite memory, approvals, and tool execution.
- `research/tiny-core`: tiny from-scratch model experiments and scripted evaluation.

## Quick Start

1. Install desktop dependencies with `npm install`.
2. Create a Python virtual environment and install runtime dependencies:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r services/runtime/requirements.txt
```

3. Start the runtime:

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8765 --app-dir services/runtime
```

4. Start the desktop app:

```powershell
npm run dev:desktop
```

## Optional Local Integrations

- `llama.cpp`: point `VIRTUALAI_LLAMA_SERVER_URL` at a local `llama-server` instance.
- `whisper.cpp`: set `VIRTUALAI_WHISPER_CLI_PATH` and `VIRTUALAI_WHISPER_MODEL_PATH`.
- Windows TTS is already wired through PowerShell `System.Speech`.

## Practical V1 Goals

- Chat with durable memory and rolling summaries.
- Safe tool use with approval gates for high-risk actions.
- Text first, with early speech and attachment plumbing.
- Local-only contracts so a future avatar or cross-device sync layer can sit on top.

## Research Track

The tiny-core experiments are intentionally separate from the usable assistant runtime. The goal is to measure how far a very small model can go when external memory, structured tools, and synthetic traces carry most of the load.
