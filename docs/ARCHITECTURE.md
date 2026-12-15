# OpenDive for Windows — Architecture & Feature Parity

OpenDive brings the voice-and-screen desktop agent model of **OpenAI Skydive**, **OpenSkydive**, and **Freefall** natively to **Windows 10 / 11**, engineered with clean-room MIT-licensed code and informed by reverse-engineering design lessons (including Windows UI Automation reliability patterns inspired by `morluto/rea`).

---

## 1. Feature Parity Matrix

| Capability | OpenAI Skydive (macOS) | OpenSkydive (macOS) | Freefall (macOS) | OpenDive (Windows 10/11) |
| --- | --- | --- | --- | --- |
| **Platform** | macOS (ChatGPT Pro/Business) | macOS 26+ (SwiftUI) | macOS 14+ (Swift + Python) | **Windows 10 / 11 (C# WPF .NET 8 + Python 3.11+)** |
| **Voice + Text Input** | Continuous voice + text switching | On-device Speech + text capsule | Push-to-talk `Ctrl+Space` + text | **Push-to-talk `Ctrl+Space`, offline Windows SAPI / Whisper / Live voice + barge-in** |
| **Screen Capture & OCR** | Live desktop video feed | On-demand window capture + Apple Vision OCR | Changed-frame ScreenCaptureKit | **Fast `LockBits` multi-display GDI + `PrintWindow` picker + local WinRT / Tesseract OCR** |
| **Use Your Own AI Subscriptions** | OpenAI proprietary only | CLI profiles (`claude`, `codex`, `agy`, `opencode`) + Ollama | API keys (OpenAI, Anthropic, Gemini, OpenRouter, local) | **BOTH: CLI subscriptions (`claude`, `codex`, `agy`, `opencode`, `gemini`) + Ollama/LM Studio + Cloud Streaming/Realtime APIs** |
| **Action Modes** | Real-time cursor & input | Accessibility + pointer | Dry-run, Background, Drive | **Dry-run (default), Background (`System.Windows.Automation`), Drive (`SendInput`)** |
| **Screen Overlay & Teaching** | Circles, spotlight, labels, custom colors | Floating animated orb + target pointer | 7-state drop companion + trail + ink + bubble + pill | **Click-through WPF overlay (`WDA_EXCLUDEFROMCAPTURE`): 7-state orb, trail, ripple, spotlight, numbered steps (`1-2-3`), custom colors** |
| **Cursor Speed** | Slow down to follow or max speed | Direct/instant | Spring flight interpolation | **Slow / Normal / Fast / Instant cubic ease-out trajectories** |
| **Safety & Kill-Switch** | Esc twice, user mouse wins, review pause | Esc twice, "Stop" voice/click, per-step review | Esc twice, user input preemption, risk decider + confirm pill | **Esc twice (<1.0s), user preemption (`dwExtraInfo`), Windows destructive deny list, live countdown confirmation pill** |
| **Privacy / Retention** | Zero screen/audio retention | Local-first options, macOS Keychain | Zero telemetry, macOS Keychain | **RAM-only JPEG/PCM (zero disk retention), Windows Credential Manager** |
| **MCP Server** | No | No | `freefall mcp` (stdio + HTTP Bearer) | **`opendive mcp` (stdio + HTTP Bearer)** |

---

## 2. macOS-to-Windows Native API Mapping

| Responsibility | macOS API (Reference) | OpenDive Windows 10/11 Implementation |
| --- | --- | --- |
| **High-DPI Multi-Monitor Geometry** | `CGDisplayBounds`, `NSScreen.backingScaleFactor` | `EnumDisplayMonitors`, `GetMonitorInfoW`, `GetDpiForMonitor`, `GetSystemMetrics(SM_XVIRTUALSCREEN..SM_CYVIRTUALSCREEN)`, `DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2` |
| **Screen & Window Capture** | `ScreenCaptureKit` (`SCStream`) | Fast `LockBits` multi-display GDI `BitBlt` + `PrintWindow(..., PW_RENDERFULLCONTENT)` window thumbnails & capture |
| **Local OCR Fallback** | Apple `Vision` (`VNRecognizeTextRequest`) | Built-in WinRT `Windows.Media.Ocr.OcrEngine` (with `tesseract` CLI fallback) |
| **Offline Speech-to-Text** | Apple `Speech` (`SFSpeechRecognizer`) | Built-in Windows `System.Speech.Recognition` / `faster-whisper` / `whisper` / OpenAI Whisper |
| **UI Accessibility Tree & Background Actions** | `AXUIElementCopyAttributeValue` | `System.Windows.Automation` (`InvokePattern`, `TogglePattern`, `SelectionItemPattern`, `ValuePattern`, `TextPattern`) with password redaction |
| **Mouse & Keyboard Input Injection** | `CGEventPost` | Win32 `SendInput` (`MOUSEEVENTF_ABSOLUTE \| MOUSEEVENTF_VIRTUALDESK`, `KEYEVENTF_UNICODE`) tagged with `dwExtraInfo = 0x0D17E5AFUL` |
| **Global Kill-Switch & Human Preemption** | `CGEventTapCreate` | Low-level hooks `WH_KEYBOARD_LL` (`Ctrl+Space`, `Esc` x2) & `WH_MOUSE_LL` ignoring `dwExtraInfo == 0x0D17E5AFUL` |
| **Transparent Click-Through Overlay** | `NSPanel` (`level = .screenSaver`, `sharingType = .none`) | Borderless topmost WPF `Window` with `WS_EX_LAYERED \| WS_EX_TRANSPARENT \| WS_EX_TOPMOST \| WS_EX_NOACTIVATE` + `SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)` |
| **Audio Input / Output & Barge-In** | `AVAudioEngine` | `winmm.dll` (`waveInOpen` 16kHz PCM16, `waveOutOpen` 24kHz PCM16 + instant `waveOutReset` barge-in) |
| **Secret Storage** | macOS Login Keychain | Windows Credential Manager (`advapi32.dll` `CredWriteW` / `CredReadW` / `CredDeleteW`) |
| **Local IPC (MCP ↔ Brain)** | Unix Domain Socket | Authenticated loopback TCP (`127.0.0.1:8767`) with per-session random 256-bit token |
