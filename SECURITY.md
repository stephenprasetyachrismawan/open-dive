# Security & Privacy Policy

OpenDive can observe your Windows desktop and inject mouse and keyboard input. Safety and user control are enforced at every layer.

## Core Safety Guarantees

1. **Dry-Run by Default**: New CLI runs and default desktop launches start in `dry-run` mode, which previews actions and overlay animations without injecting OS input.
2. **Explicit Consent for Drive Mode**: `drive` mode (moving the physical cursor and sending global Win32 input) requires explicit opt-in in Settings (`drive_consent: true`).
3. **Esc Twice Kill-Switch**: Pressing `Escape` twice within `1.0` second immediately stops any running planner or live session and releases all held keys and mouse buttons.
4. **User Input Priority**: OpenDive tags all synthetic `SendInput` events with `dwExtraInfo = 0x0D17E5AF`. Any untagged physical mouse movement (>6 px) or physical keystroke immediately preempts the agent.
5. **Windows Destructive Command Denylist & Confirmation Gate**:
   - Commands attempting to type dangerous PowerShell/CMD/shell patterns (`Remove-Item ... -Recurse -Force`, `del /s /q`, `rd /s /q`, `format`, `diskpart`, `bcdedit`, `reg delete`, `irm ... | iex`, `rm -rf`, `sudo`) are denied unconditionally.
   - Irreversible chords (`Alt+F4`, `Shift+Delete`, `Ctrl+V`, `Ctrl+Alt+Delete`) and high-risk UI clicks trigger a countdown confirmation pill (`Cancel` / `Allow once` / `Now`) that defaults to **Cancel** if ignored.
   - Users can enable **Review every step** to confirm every mutating action individually.
6. **Zero Screen / Audio Retention**:
   - Screen frames and microphone PCM buffers remain strictly in RAM and are never written to disk by the desktop client or server.
   - When invoking CLI AI tools that require an image file path (e.g., `codex exec --image`), the temporary file is written in a private directory and immediately unlinked in a `finally` block.
7. **Secrets Stay Out of Config Files**:
   - API keys entered in the Windows app are stored in the **Windows Credential Manager** (`CredWriteW`) and passed only via child process environment variables to the local Brain process.
8. **Local-Only Bindings & Authenticated MCP**:
   - WebSocket and TCP control servers bind strictly to `127.0.0.1`.
   - `opendive mcp --http` refuses to start without `OPENDIVE_MCP_TOKEN` (>= 32 printable ASCII characters, verified via constant-time `hmac.compare_digest`).

## Reporting Vulnerabilities

If you discover a security issue, please report it privately via GitHub Security Advisories on the repository rather than opening a public issue.
