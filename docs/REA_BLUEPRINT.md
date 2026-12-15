# OpenDive for Windows — Architecture & REA Integration Blueprint

This document synthesizes the user-facing capabilities of **OpenAI Skydive**, **OpenSkydive**, and **Freefall**, and combines them with the Windows inspection and UI automation patterns of **`morluto/rea`** (`rea-agents`) to deliver an open-source (MIT) Windows 10/11 voice + screen desktop agent.

---

## 1. Feature Parity Matrix

| Capability | OpenAI Skydive (macOS) | OpenSkydive (macOS) | Freefall (macOS) | OpenDive (Windows 10/11) |
| --- | --- | --- | --- | --- |
| **Platform** | macOS (ChatGPT Pro/Business) | macOS 26+ (SwiftUI) | macOS 14+ (Swift + Python) | **Windows 10 / 11 (C# WPF .NET 8 + Python 3.11+)** |
| **Voice + Text Seamless Input** | Continuous voice + text switching | On-device Speech + text capsule | Push-to-talk `Ctrl+Space` + text | **Push-to-talk `Ctrl+Space`, VAD audio streaming, or text** |
| **Continuous Screen Stream** | Live desktop video feed | On-demand window capture + OCR | Changed-frame ScreenCaptureKit | **Changed-frame multi-display GDI `BitBlt` + `PrintWindow`** |
| **Use Your Own AI Subscriptions** | OpenAI proprietary only | CLI profiles (`claude`, `codex`, `agy`, `opencode`) + Ollama | API keys (OpenAI, Anthropic, Gemini, OpenRouter, local) | **BOTH: CLI subscriptions (`claude`, `codex`, `agy`, `opencode`, `gemini`) + Ollama/LM Studio + Cloud Streaming/Realtime APIs** |
| **Action Modes** | Real-time cursor & input | Accessibility + pointer | Dry-run, Background, Drive | **Dry-run (default), Background (Windows UIA / REA), Drive (`SendInput`)** |
| **Screen Overlay & Annotations** | Circles, drawings, labels, customizable colors | Floating animated orb + target pointer | 7-state animated drop companion + trail + ink + bubble + pill | **Click-through WPF overlay excluded from capture (`WDA_EXCLUDEFROMCAPTURE`): 7-state orb, trail, ripple, circle/box/arrow/text annotations, custom colors** |
| **Cursor Speed Customization** | Slow down to follow or max speed | Direct/instant | Spring flight interpolation | **Slow / Normal / Fast / Instant cubic ease-out trajectories** |
| **Safety & Kill-Switch** | Esc twice, user mouse wins, review pause | Esc twice, "Stop" voice/click, per-step review | Esc twice, user input preemption, risk decider + confirm pill | **Esc twice (<1.0s), user mouse/keyboard preemption (`dwExtraInfo` tag), Windows destructive deny list, review-every-step or risk gate + countdown pill** |
| **Privacy / Retention** | Zero screen/audio retention | Local-first options, macOS Keychain | Zero telemetry, macOS Keychain | **RAM-only JPEG/PCM (zero disk retention), Windows Credential Manager** |
| **App Internals & UI Inspection** | Visual + Accessibility | macOS AX + agent-desktop | macOS AX tree | **`morluto/rea` (`rea-agents`) + `System.Windows.Automation` (UIA)** |
| **MCP Server** | No | No | `freefall mcp` (stdio + HTTP Bearer) | **`opendive mcp` (stdio + HTTP Bearer, plus REA inspect tool)** |

---

## 2. macOS-to-Windows Native API Mapping

| Responsibility | macOS API (Reference) | OpenDive Windows 10/11 Implementation |
| --- | --- | --- |
| **High-DPI Multi-Monitor Geometry** | `CGDisplayBounds`, `NSScreen.backingScaleFactor` | `EnumDisplayMonitors`, `GetMonitorInfoW`, `GetDpiForMonitor`, `GetSystemMetrics(SM_XVIRTUALSCREEN..SM_CYVIRTUALSCREEN)`, `DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2` |
| **Continuous Screen Capture** | `ScreenCaptureKit` (`SCStream`) | GDI `BitBlt` across virtual desktop / target monitor + `PrintWindow(..., PW_RENDERFULLCONTENT)` for single-window / Background target capture |
| **UI Accessibility Tree & Background Actions** | `AXUIElementCopyAttributeValue` (`AXApplication`) | `System.Windows.Automation` (`IUIAutomation` / `AutomationElement`) + `morluto/rea` `observe-native-ui` (`rea-windows-x64.node`) |
| **Mouse & Keyboard Input Injection** | `CGEventPost` (`kCGHIDEventTap` / `postToPid`) | Win32 `SendInput` (`MOUSEEVENTF_ABSOLUTE \| MOUSEEVENTF_VIRTUALDESK`, `KEYEVENTF_UNICODE`, `KEYEVENTF_SCANCODE`) tagged with `dwExtraInfo = 0x0D17E5AFUL` |
| **Global Kill-Switch & Human Preemption** | `CGEventTapCreate` | Low-level hooks `WH_KEYBOARD_LL` (`Ctrl+Space`, `Esc` x2) & `WH_MOUSE_LL` ignoring `dwExtraInfo == 0x0D17E5AFUL` |
| **Transparent Click-Through Overlay** | `NSPanel` (`level = .screenSaver`, `sharingType = .none`) | Borderless topmost WPF `Window` with `WS_EX_LAYERED \| WS_EX_TRANSPARENT \| WS_EX_TOPMOST \| WS_EX_NOACTIVATE` + `SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)` |
| **Audio Input / Output** | `AVAudioEngine` | `winmm.dll` (`waveInOpen` PCM16 16kHz mic capture, `waveOutOpen` PCM16 24kHz agent voice) |
| **Secret Storage** | macOS Login Keychain (`SecItemAdd`) | Windows Credential Manager (`advapi32.dll` `CredWriteW` / `CredReadW` / `CredDeleteW`) |
| **Local IPC (MCP ↔ Brain)** | Unix Domain Socket | Authenticated loopback TCP (`127.0.0.1:8767`) with per-session random 256-bit token in `%LOCALAPPDATA%\OpenDive\control.json` |

---

## 3. Integrating `morluto/rea` (`rea-agents`)

`morluto/rea` provides industrial-grade reverse engineering and Windows native UI inspection primitives. OpenDive integrates `rea-agents` in two complementary ways:

### A. Runtime `ReaBridge` (`brain/src/opendive/rea/bridge.py`)
OpenDive wraps the official `rea` / `rea-agents` CLI as an optional, bounded, read-only inspection engine:

1. **Desktop Application Identification** (`rea inspect-desktop-application <path> --detail complete --json`):
   - Identifies whether a Windows target in `C:\Program Files\...` or `AppData\Local\...` is **.NET / WPF**, **Electron / Chromium**, **Unity**, **Godot**, or **PyInstaller** without executing untrusted binaries.
   - Helps the OpenDive planner choose the best interaction strategy (e.g., UIA `AutomationId` for WPF/WinForms vs. keyboard/vision shortcuts for custom-rendered canvases).
2. **Electron / ASAR Inspection** (`rea analyze-javascript-application <path> --detail summary --json`):
   - Recovers IPC channels, routes, and Electron/web app command surfaces when inspecting desktop apps built with web stacks.
3. **Managed .NET / WPF Artifact Inspection** (`rea inspect-managed-artifact <path> --json`):
   - Inspects .NET assemblies and WPF BAML UI metadata to surface control identifiers and labels.
4. **Windows Native UI Observation** (`rea observe-native-ui` backed by `morluto/rea` `native/windows/src/ui.cc` & `rea-windows-x64.node`):
   - Mirrors REA's exact Windows UI Automation (`IUIAutomation` MTA thread + `IWICImagingFactory` `PrintWindow` + Job-Object timeout isolation) snapshot format (`UiNode` path, `role`, `title`, `value`, `actions`, `automationId`, `className`, `isEnabled`, `bounds`).
   - When `rea-agents` or its Windows x64 native addon is unavailable, `ReaBridge` fails gracefully and OpenDive seamlessly uses its built-in C# `WindowsUiAutomation` engine (`windows/src/OpenDive.Windows/Native/WindowsUiAutomation.cs`).

### B. Windows Native Engineering Patterns Adopted from `morluto/rea`
From studying `morluto/rea`'s `native/windows/src/ui.cc` and `NativeWindowsUiHelperRuntime.ts`, OpenDive adopts strict Windows safety and reliability invariants:
- **Responsive UIA Timeouts**: Configure `IUIAutomation` / `WindowsUiAutomation` bounded queries and `SMTO_ABORTIFHUNG` for `WM_GETTEXT` so hung target windows never stall the overlay or agent loop.
- **Password & Protected Element Redaction**: Never read or transmit values from elements with `IsPasswordProperty == true`.
- **Safe Pattern-Based Background Control**: Prefer `InvokePattern`, `TogglePattern`, `SelectionItemPattern`, `ValuePattern`, and `ScrollPattern` in `background` mode instead of global cursor hijacking.
- **Process-Isolated External Tooling**: Subprocess invocations (`rea-agents`, CLI AI providers) use explicit argument arrays (`shell=False`), bounded timeouts, and immediate cleanup of ephemeral temporary buffers.

---

## 4. Security & Privacy Boundary Model

1. **Safe Default Mode**: Every session starts in `dry-run` unless the user switches to `background` or explicitly consents to `drive` in Settings.
2. **Zero Screen/Audio Disk Retention**: Desktop screenshots (`JPEG` in binary kind `1` frames) and microphone buffers (`PCM16` in binary kind `2` frames) remain strictly in memory (`MemoryStream` / `bytearray`) unless a user explicitly invokes CLI diagnostic tools.
3. **CLI Subscription Temp-File Hygiene**: When passing an image to CLI tools that require a file flag (such as `codex --image`), OpenDive writes to a private `0700` temp folder and unlinks the image immediately inside `finally:`.
4. **Hard Deny & Confirmation Gates**:
   - Blocks destructive Windows CMD/PowerShell strings (`Remove-Item -Recurse -Force`, `del /s /q`, `rd /s /q`, `format`, `diskpart`, `bcdedit`, `reg delete`, `irm ... | iex`, `rm -rf`).
   - Requires explicit countdown pill confirmation (`Cancel` / `Allow once` / `Now`) for irreversible chords (`Alt+F4`, `Shift+Delete`, `Ctrl+V`, `Ctrl+Alt+Delete`) and high-risk actions, or every action when **Review every step** is enabled.
5. **User Input Always Wins**: Global low-level hooks tag OpenDive's own `SendInput` events with `dwExtraInfo = 0x0D17E5AFUL`. Any untagged physical mouse movement (>6 px) or physical keystroke immediately pauses/preempts the agent; pressing `Esc` twice within 1.0 second triggers an immediate full stop and releases held keys.
