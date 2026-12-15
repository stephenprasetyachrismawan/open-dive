# OpenDive for Windows

**Talk, type, and watch your Windows desktop act at the speed of thought — using your own AI subscriptions or any model.**

OpenDive brings the voice-and-screen desktop agent experience of **[OpenAI Skydive](https://openai.com/index/meet-skydive/)**, **[Open-Dev-Society/OpenSkydive](https://github.com/Open-Dev-Society/OpenSkydive)**, and **[walidboulanouar/freefall](https://github.com/walidboulanouar/freefall)** natively to **Windows 10 / 11**, integrated with **[`morluto/rea`](https://github.com/morluto/rea)** (`rea-agents`) for deep Windows desktop, Electron, `.NET`/WPF, and UI Automation inspection.

---

## Key Features

- **Native Windows C# / WPF Desktop Shell (`OpenDive.Windows`) + Python Brain (`opendive`)**:
  - **Push-to-Talk & Voice + Text Switching**: Hold `Ctrl+Space` to speak or type in the floating glass capsule; switch seamlessly between voice and text in the same session.
  - **Continuous Screen & Audio Streaming**: Low-overhead changed-frame GDI `BitBlt` / `PrintWindow` capture and 16 kHz PCM16 voice streamed over a local WebSocket (`ws://127.0.0.1:8765/v1/session`).
  - **Skydive Transparent Overlay (`WDA_EXCLUDEFROMCAPTURE`)**: Click-through, multi-monitor DPI-aware overlay invisible to screen capture, featuring:
    - 7-state animated orb/companion (`Idle`, `Listening`, `Thinking`, `Working`, `Waiting`, `Paused`, `Error`, `Done`)
    - Cursor flight trail and click ripples
    - Live screen annotations (`circle`, `box`, `arrow`, `text`) — e.g. *"point to Search"* or *"circle the layer mask button"*
    - Dynamic overlay color customization (*"change overlay background color to dark"* or via Settings)
    - Hit-testable `Stop (Esc×2)` pill and Confirmation countdown pill (`Cancel` / `Allow once`)
  - **Three Windows Execution Modes**:
    - `dry-run` (default): previews companion movement & ripples without touching your OS.
    - `background`: clicks, toggles, selects, and sets values via **Windows UI Automation** (`System.Windows.Automation`) without hijacking your physical mouse.
    - `drive` (opt-in in Settings): smooth cubic ease-out Win32 `SendInput` trajectories with customizable **Cursor Speed** (`Slow`, `Normal`, `Fast`, `Instant`).
- **Use Your Own AI Subscriptions & Any Model**:
  - **CLI Subscriptions (no separate API billing)**: `cli-claude` (`claude`), `cli-codex` (`codex`), `cli-agy` (`agy`), `cli-opencode` (`opencode`), `cli-gemini` (`gemini`).
  - **Local Models**: `ollama`, `lmstudio`, `vllm`, or any OpenAI-compatible HTTP endpoint (with model discovery).
  - **Cloud Streaming & Realtime**: `openai`, `anthropic`, `gemini`, `openrouter`, `openai-realtime`, `gemini-live`, plus `fake:demo` for zero-cost offline testing.
- **`morluto/rea` (`rea-agents`) Integration**:
  - Runtime `ReaBridge` wraps `inspect-desktop-application`, `analyze-javascript-application`, `inspect-managed-artifact`, and `observe-native-ui` (`rea-windows-x64.node`).
  - Available from the Windows **Settings → REA Inspector** tab, CLI (`opendive inspect-app`), Live tools (`rea_inspect`), and MCP (`opendive_rea_inspect`).
  - Automatically falls back to OpenDive's built-in C# `WindowsUiAutomation` engine when `rea-agents` is not installed.
- **Safety & Privacy First**:
  - **Esc twice within 1 second** stops everything and releases held keys.
  - **Human input always wins**: synthetic events are tagged (`dwExtraInfo = 0x0D17E5AF`); any physical mouse move or keypress immediately preempts the agent.
  - **Windows destructive command denylist** blocks dangerous CMD/PowerShell strings (`Remove-Item -Recurse -Force`, `del /s /q`, `format`, `diskpart`, `reg delete`, `irm ... | iex`, etc.).
  - **Zero disk retention** for screen frames and voice audio; API keys are stored in **Windows Credential Manager**.
- **Local MCP Server (`opendive mcp`)**: Let Claude Code, Codex, or Cursor observe your screen, annotate UI elements, run tasks, or inspect apps with REA over stdio or Bearer-authenticated localhost HTTP.

---

## Quick Start (Windows 10 / 11)

Prerequisites: **Python 3.11+**, **.NET 8 SDK**, and optionally [`rea-agents`](https://github.com/morluto/rea) (`npm install -g rea-agents`).

```powershell
git clone https://github.com/stephenprasetyachrismawan/open-dive.git
cd open-dive
.\scripts\setup-windows.ps1
.\scripts\run-dev.ps1
```

Or run the Python Brain CLI directly:

```powershell
.\.venv\Scripts\opendive.exe doctor
.\.venv\Scripts\opendive.exe run --dry-run --provider fake:demo --text "open wifi settings"
.\.venv\Scripts\opendive.exe run --dry-run --provider cli-claude --text "find privacy on this page"
.\.venv\Scripts\opendive.exe inspect-app "C:\Program Files\MyApp"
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

Available MCP tools: `opendive_observe`, `opendive_run_task`, `opendive_task_status`, `opendive_tasks`, `opendive_act`, `opendive_annotate`, `opendive_decide`, `opendive_rea_inspect`, `opendive_stop`, `opendive_set_mode`.

---

## Architecture & Documentation

- [Architecture & REA Integration Blueprint](docs/REA_BLUEPRINT.md)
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

MIT License — see [LICENSE](LICENSE). Inspired by OpenAI Skydive, [Open-Dev-Society/OpenSkydive](https://github.com/Open-Dev-Society/OpenSkydive), [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall), and [morluto/rea](https://github.com/morluto/rea).
