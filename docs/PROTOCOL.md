# OpenDive Local WebSocket & Binary Frame Protocol

OpenDive uses a split architecture:
- **Windows Desktop Shell** (`OpenDive.Windows.exe`, C# / WPF .NET 8): Screen & window capture, global keyboard/mouse hooks, transparent Skydive overlay, Windows UI Automation, audio capture/playback with barge-in, `SendInput`, and Windows Credential Manager.
- **Python Brain** (`opendive serve`): Planner loop, Live realtime coordinator, Intent router, local OCR fallback, local STT, Safety gate, Six Clocks telemetry, and MCP bridge.

Default endpoints (bound strictly to `127.0.0.1`):
- WebSocket session: `ws://127.0.0.1:8765/v1/session`
- Authenticated control IPC (for `opendive mcp`): `127.0.0.1:8767`

---

## 1. Binary Media Frames

Binary WebSocket messages pack a **13-byte big-endian header** (`struct.Struct(">BdI")`) followed by the raw payload:

| Offset | Size | Type | Description |
| --- | --- | --- | --- |
| `0` | `1` | `uint8` (`B`) | Kind: `1` = JPEG screen frame (client → brain), `2` = Mic PCM16 16 kHz mono (client → brain), `3` = Agent voice PCM16 24 kHz mono (brain → client) |
| `1` | `8` | `float64` (`d`) | Monotonic / session timestamp in seconds |
| `9` | `4` | `uint32` (`I`) | Strictly increasing frame sequence number |
| `13` | `N` | `bytes` | JPEG bytes (kind `1`) or signed 16-bit little-endian PCM audio (kinds `2`, `3`) |

---

## 2. JSON Message Envelope

Every text WebSocket message is a UTF-8 JSON object:

```json
{
  "type": "session.create",
  "id": "evt_0123456789abcdef",
  "session": "s_...",
  "ts": 1.234,
  "data": {}
}
```

### Client → Brain Messages

| `type` | Key `data` fields | Purpose |
| --- | --- | --- |
| `session.create` | `client`, `displays` (`id`, `width_pt`, `height_pt`, `scale`, `origin`), `modes`, `mode`, `drive_consent`, `input_backend`, `target_app`, `capabilities` | Negotiates session capabilities and initial input mode |
| `media.frame.meta` | `seq`, `width`, `height`, `display_id`, `scale`, `cursor` (`[x, y]`) | Metadata for the preceding binary JPEG frame |
| `input.audio.end` | `seq` | Signals end of push-to-talk audio utterance |
| `input.text.append` | `text`, `provider?`, `decider?`, `mode?`, `review_every_step?` | Submits a user text request |
| `client.state` | `mode`, `drive_consent?`, `cursor_speed?`, `review_every_step?`, `target_app?`, `overlay_style?` | Updates mode, cursor speed, or overlay preferences |
| `computer.command.results` | `batch_id`, `results` (`[{index, ok, verb, error?}]`) | Reports execution results for dispatched commands |
| `confirm.reply` | `confirm_id`, `approved` (`bool`) | User response from the overlay confirmation pill |
| `computer.input.nack` | `reason` (`"escape_twice"` \| `"user_input"` \| `"stop_button"`) | Signals immediate physical preemption from global hooks |
| `live.start` | `provider?` | Starts continuous voice + vision Live mode |
| `live.stop` | `{}` | Stops Live mode |
| `ax.result` | `request_id`, `window_title?`, `visible_text?`, `nodes` (`[...]`), `target_rects?` | Windows UI Automation tree + visible text snapshot |
| `profile.test` | `request_id`, `provider`, `endpoint?` | Tests connectivity of a configured AI profile |
| `profile.discover_models` | `request_id`, `endpoint` | Discovers available models from Ollama / OpenAI-compatible server |
| `task.activate` / `task.dismiss` / `task.finish` | `task_id` | Task lifecycle updates from the floating panel |
| `overlay.style` | `background?`, `foreground?`, `accent?`, `opacity?`, `font_size?` | Restyles overlay colors |
| `stop` | `{}` | Cancels active run & releases any held inputs |

### Brain → Client Messages

| `type` | Key `data` fields | Purpose |
| --- | --- | --- |
| `session.ready` | `session`, `mode`, `modes`, `stt_backend`, `ocr_backend` | Confirms session setup |
| `computer.label.updated` | `label` (`Idle` \| `Listening` \| `Thinking` \| `Working` \| `Waiting` \| `Paused` \| `Error` \| `Done`) | Drives the 7-state Skydive orb / companion |
| `computer.commands` | `batch_id`, `mode`, `cursor_speed`, `commands` (`[{index, verb, args, raw}]`) | Streams parsed, safety-checked commands for execution |
| `confirm.request` | `confirm_id`, `command`, `reason`, `timeout_s`, `x?`, `y?` | Displays the live countdown confirmation pill |
| `overlay.annotate` | `id`, `shape` (`circle` \| `box` \| `arrow` \| `text` \| `spotlight`), `x`, `y`, `width`, `height`, `text?`, `color?`, `step?`, `ttl_ms?` | Draws Skydive visual annotation or spotlight over screen |
| `overlay.clear` | `{}` | Clears active overlay annotations |
| `overlay.style` | `background?`, `foreground?`, `accent?`, `opacity?`, `font_size?` | Dynamically restyles overlay/caption colors |
| `ax.query` | `request_id`, `x?`, `y?`, `target_app?` | Requests Windows UI Automation snapshot |
| `profile.test.result` | `request_id`, `ok`, `latency_ms`, `message` | Returns live profile connection test output |
| `profile.models.result` | `request_id`, `ok`, `models`, `error?` | Returns discovered model IDs |
| `live.state` | `on`, `provider?`, `fps?`, `error?` | Reports Live mode status |
| `live.transcript` | `role` (`user` \| `agent`), `text`, `final` | Streams live user/assistant transcript |
| `task.list` | `tasks` (`[{id, title, status, steps}]`) | Updates task progress list in floating panel |
| `agent.say` | `text` | Shows text reply in speech bubble / panel |
| `error` | `code`, `message` | Reports non-fatal session errors |

---

## 3. Streaming Command Grammar

Models emit one command per line. Each line is parsed and safety-checked immediately as it streams:

```text
move X Y
click X Y [left|right|middle] [xN]
double X Y
drag X1 Y1 X2 Y2
scroll X Y DX DY
type "text"
press KEY[+KEY]
hold KEY | hold mouse [left|right|middle]
release KEY | release mouse
wait MS
inspect X Y W H
annotate circle|box|arrow|text|spotlight X Y W H ["label"] [step=N] [color=#HEX]
clear_annotations
style [bg=#HEX] [fg=#HEX] [accent=#HEX] [opacity=0.85]
speed slow|normal|fast|instant
say "short spoken or bubble reply"
done "summary"
task add "title" | task activate ID | task done ID
note "observation"
```
