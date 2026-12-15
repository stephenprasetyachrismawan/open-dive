# OpenDive for Windows

**Talk, type, and watch your Windows desktop act at the speed of thought — using your own AI subscriptions or any model.**

OpenDive brings the voice-and-screen desktop agent experience of **[OpenAI Skydive](https://openai.com/index/meet-skydive/)**, **[Open-Dev-Society/OpenSkydive](https://github.com/Open-Dev-Society/OpenSkydive)**, and **[walidboulanouar/freefall](https://github.com/walidboulanouar/freefall)** natively to **Windows 10 / 11**.

---

## Key Features

- **Native Windows C# / WPF Desktop Shell (`OpenDive.Windows`) + Python Brain (`opendive`)**:
  - **Offline Voice + Push-to-Talk & Barge-In**: Hold `Ctrl+Space` to talk using built-in Windows Speech Recognition (`SAPI`), `faster-whisper`, local `whisper`, or OpenAI Whisper — or type in the floating glass capsule. Speaking in Live mode immediately stops agent audio playback (*barge-in*).
  - **Fast Changed-Frame Capture & Local Windows OCR**: High-speed `LockBits` GDI screen streaming, visual **Window Picker** for *Share Window*, and local WinRT `Windows.Media.Ocr` / `tesseract` fallback so text-only CLI models can still read what is on screen.
  - **Skydive Transparent Overlay (`WDA_EXCLUDEFROMCAPTURE`)**: Click-through, multi-monitor DPI-aware overlay invisible to screen capture, featuring:
    - 7-state animated orb/companion (`Idle`, `Listening`, `Thinking`, `Working`, `Waiting`, `Paused`, `Error`, `Done`)
    - Cursor flight trail and click ripples
    - Screen teaching annotations (`circle`, `box`, `arrow`, `text`, **`spotlight`**) with **numbered step badges (`step=1`, `2`, `3`)**
    - Dynamic overlay color customization (*"change overlay background color to dark"* or via Settings)
    - Hit-testable `Stop (Esc×2)` pill and live **countdown confirmation pill** (`Cancel (29s)` / `Allow once` / `Now`)
  - **Three Windows Execution Modes**:
    - `dry-run` (default): previews companion movement & ripples without touching your OS.
    - `background`: clicks, toggles, selects, and sets values via **Windows UI Automation** (`System.Windows.Automation`) without hijacking your physical mouse.
    - `drive` (opt-in in Settings): smooth cubic ease-out Win32 `SendInput` trajectories with customizable **Cursor Speed** (`Slow`, `Normal`, `Fast`, `Instant`).
- **Use Your Own AI Subscriptions & Any Model**:
  - **CLI Subscriptions (no separate API billing)**: `cli-claude` (`claude`), `cli-codex` (`codex`), `cli-agy` (`agy`), `cli-opencode` (`opencode`), `cli-gemini` (`gemini`).
  - **Local Models**: `ollama`, `lmstudio`, `vllm`, or any OpenAI-compatible HTTP endpoint — with in-app **Discover Models** and **Test Connection**.
  - **Cloud Streaming & Realtime**: `openai`, `anthropic`, `gemini`, `openrouter`, `openai-realtime`, `gemini-live`, plus `fake:demo` for zero-cost offline testing.
- **Safety & Privacy First**:
  - **Esc twice within 1 second** stops everything and releases held keys.
  - **Human input always wins**: synthetic events are tagged (`dwExtraInfo = 0x0D17E5AF`); any physical mouse move or keypress immediately preempts the agent.
  - **Windows destructive command denylist** blocks dangerous CMD/PowerShell strings (`Remove-Item -Recurse -Force`, `del /s /q`, `format`, `diskpart`, `reg delete`, `irm ... | iex`, etc.).
  - **Zero disk retention** for screen frames and voice audio; API keys are stored in **Windows Credential Manager**.
- **Local MCP Server (`opendive mcp`)**: Let Claude Code, Codex, or Cursor observe your screen, draw spotlight/step annotations, or run tasks over stdio or Bearer-authenticated localhost HTTP.

---

## Quick Start (Windows 10 / 11)

### Option A — Windows `.msi` Installer (Recommended)

Download **`OpenDive-<version>-win-x64.msi`** from **[GitHub Releases](https://github.com/stephenprasetyachrismawan/open-dive/releases)** and double-click to install.

- **Zero runtime prerequisites**: bundles self-contained .NET 8 desktop runtime and Python 3.12 with `opendive` pre-installed.
- Creates **Start Menu** and **Desktop** shortcuts, registers `OpenDive` in Installed Apps / Add or Remove Programs, and adds `opendive` to your system `PATH`.
- Launch **OpenDive** from the Start Menu or Desktop, complete onboarding, hold **`Ctrl + Space`** to speak or type in the floating capsule, and press **`Esc` twice** anytime as the kill-switch.

### Option B — Build & Run from Source

Prerequisites: **Python 3.11+** and **.NET 8 SDK**.

```powershell
git clone https://github.com/stephenprasetyachrismawan/open-dive.git
cd open-dive
.\scripts\setup-windows.ps1
.\scripts\run-dev.ps1
```

Or build the `.msi` installer and portable ZIP yourself on Windows:

```powershell
.\scripts\build-msi.ps1 -Version 0.1.0
```

Or run the Python Brain CLI directly:

```powershell
.\.venv\Scripts\opendive.exe doctor
.\.venv\Scripts\opendive run --dry-run --provider fake:demo --text "open wifi settings"
.\.venv\Scripts\opendive run --dry-run --provider cli-claude --text "find privacy on this page"
```

---

## Using Your AI Subscriptions & Providers

| Provider Spec | Backend | Requirements |
| --- | --- | --- |
| `cli-claude` | Claude Code CLI | Signed-in `claude` CLI on PATH |
| `cli-codex` | OpenAI Codex CLI | Signed-in `codex` CLI on PATH |
| `cli-agy` | Antigravity CLI | Signed-in `agy` CLI on PATH |
| `cli-opencode` | OpenCode CLI | Configured `opencode` CLI on PATH |
| `cli-gemini` | Gemini CLI | Signed-in `gemini` CLI on PATH |
| `ollama:<model>` | Ollama Local | Running Ollama at `http://127.0.0.1:11434/v1` |
| `openai:<model>` | OpenAI Responses API | `OPENAI_API_KEY` (or Windows Credential Manager) |
| `anthropic:<model>` | Anthropic Messages API | `ANTHROPIC_API_KEY` |
| `gemini:<model>` | Google Gemini API | `GEMINI_API_KEY` |
| `openrouter:<model>` | OpenRouter | `OPENROUTER_API_KEY` |
| `gemini-live:<model>` | Gemini Live Realtime | `GEMINI_API_KEY` |
| `openai-realtime:<model>` | OpenAI Realtime | `OPENAI_API_KEY` |
| `fake:demo` | Offline scripted demo | None |

---

## MCP Integration (Claude Code / Codex / Cursor)

```json
{
  "mcpServers": {
    "opendive": {
      "command": "opendive",
      "args": ["mcp"]
    }
  }
}
```

For streamable HTTP on localhost:

```powershell
$env:OPENDIVE_MCP_TOKEN = "<random 32+ ASCII char secret>"
opendive mcp --http 127.0.0.1:8766
```

Available MCP tools: `opendive_observe`, `opendive_run_task`, `opendive_task_status`, `opendive_tasks`, `opendive_act`, `opendive_annotate`, `opendive_decide`, `opendive_stop`, `opendive_set_mode`.

---

## Architecture & Documentation

- [Windows Architecture & Feature Parity](docs/ARCHITECTURE.md)
- [WebSocket, Binary Media (`>BdI`), and Command Grammar Spec](docs/PROTOCOL.md)
- [Security & Privacy Policy](SECURITY.md)

## Development & Testing

```bash
# Python Brain tests
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v

# .NET 8 Windows Core + WPF cross-build + xUnit tests
dotnet test windows/OpenDive.sln --verbosity normal
dotnet build windows/OpenDive.sln -c Release
```

## License

MIT License — see [LICENSE](LICENSE). Inspired by OpenAI Skydive, [Open-Dev-Society/OpenSkydive](https://github.com/Open-Dev-Society/OpenSkydive), and [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall).
