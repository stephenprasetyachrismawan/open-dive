using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Threading;
using OpenDive.Core.Capture;
using OpenDive.Core.Coordinates;
using OpenDive.Core.Input;
using OpenDive.Core.Overlay;
using OpenDive.Core.Protocol;
using OpenDive.Core.Settings;
using OpenDive.Windows.Native;
using OpenDive.Windows.UI;

namespace OpenDive.Windows.Client;

public sealed class SessionController : IAsyncDisposable
{
    private readonly AppSettings _settings;
    private readonly Dispatcher _dispatcher;
    private readonly OverlayWindow _overlay;
    private readonly BrainProcessManager _brainProc = new();
    private readonly BrainConnection _conn = new();
    private readonly WindowsScreenCapturer _capturer = new();
    private readonly WindowsUiAutomation _uia = new();
    private readonly WindowsAudioEngine _audio = new();
    private readonly SafetyMonitor _safety;
    private readonly GlobalHookManager _hooks;
    private readonly WindowsInputExecutor _executor;
    private readonly FrameChangeDetector _frameGate = new();
    private readonly Stopwatch _clock = Stopwatch.StartNew();

    private CancellationTokenSource? _loopCts;
    private Task? _captureTask;
    private uint _frameSeq;
    private uint _audioSeq;
    private CoordinateMapper _latestMapper;
    private bool _liveOn;
    private bool _pttActive;
    private string _sessionId = string.Empty;

    public AppSettings Settings => _settings;
    public bool IsConnected => _conn.IsConnected;
    public bool IsLive => _liveOn;

    public event Action<string>? StateLabelChanged;
    public event Action<string, string, bool>? TranscriptReceived;
    public event Action<string>? AgentSaid;
    public event Action<List<TaskDto>>? TasksUpdated;
    public event Action<string>? StatusMessage;
    public event Action<bool, double, string>? ProfileTestCompleted;
    public event Action<bool, List<string>, string?>? ModelsDiscovered;
    public event Action? PanelToggleRequested;

    public SessionController(AppSettings settings, OverlayWindow overlay, Dispatcher dispatcher)
    {
        _settings = settings;
        _overlay = overlay;
        _dispatcher = dispatcher;
        _safety = new SafetyMonitor(escapeWindowSeconds: 1.0);
        _hooks = new GlobalHookManager(_safety);
        _executor = new WindowsInputExecutor(_uia, _safety, _overlay.Animator);

        var vd = Win32Interop.GetVirtualDesktop();
        var disp = Win32Interop.EnumerateDisplays().First();
        _latestMapper = new CoordinateMapper(disp, vd, Math.Max(1, disp.WidthPx), Math.Max(1, disp.HeightPx));

        _conn.EnvelopeReceived += OnEnvelopeReceived;
        _conn.MediaReceived += OnMediaReceived;
        _conn.Disconnected += reason => StatusMessage?.Invoke($"Disconnected: {reason}");

        _hooks.KillTriggered += reason => _ = HandleKillTriggeredAsync(reason);
        _hooks.PushToTalkChanged += OnPushToTalkChanged;
        _hooks.PanelToggleRequested += () => _ = _dispatcher.BeginInvoke(() => PanelToggleRequested?.Invoke());

        _audio.AudioCaptured += (pcm, rms) =>
        {
            // Barge-in: if agent audio is speaking in Live mode and user talks, halt playback immediately.
            if (_liveOn && _audio.IsPlaying && rms >= 0.025)
                _audio.StopPlayback();

            _ = _dispatcher.BeginInvoke(() => _overlay.Animator.MicLevel = Math.Min(1.0, rms * 14.0));
            _ = _conn.SendMediaAsync(new MediaFrame(MediaKind.MicPcm16_16k, _clock.Elapsed.TotalSeconds, ++_audioSeq, pcm));
        };

        _overlay.StopClicked += () => _ = StopAsync();
        _overlay.ConfirmResponded += (id, ok) => _ = SendConfirmReplyAsync(id, ok);
        _overlay.ApplyTheme(_settings.OverlayTheme);
    }

    public async Task StartAsync()
    {
        _hooks.Install();
        bool brainUp = await _brainProc.EnsureStartedAsync(_settings);
        if (!brainUp)
        {
            StatusMessage?.Invoke("Brain not running. Start `opendive serve` or run setup-windows.ps1.");
            return;
        }

        await _conn.ConnectAsync(new Uri(_settings.BrainUrl));
        await SendSessionCreateAsync();

        _loopCts = new CancellationTokenSource();
        _captureTask = Task.Run(() => CaptureLoopAsync(_loopCts.Token));
        StatusMessage?.Invoke("Connected to OpenDive Brain");
    }

    private async Task SendSessionCreateAsync()
    {
        var displays = Win32Interop.EnumerateDisplays()
            .Select(d => new DisplayPayload
            {
                Id = d.Id,
                WidthPt = d.WidthDip,
                HeightPt = d.HeightDip,
                Scale = d.Scale,
                Origin = [d.LeftPx, d.TopPx]
            }).ToList();

        var payload = new SessionCreatePayload
        {
            Displays = displays,
            Mode = _settings.Mode,
            DriveConsent = _settings.DriveConsent,
            TargetApp = _settings.TargetApp
        };
        await _conn.SendEnvelopeAsync(Envelope.Create("session.create", payload, _sessionId, _clock.Elapsed.TotalSeconds));
    }

    private async Task CaptureLoopAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested && _conn.IsConnected)
        {
            try
            {
                var vd = Win32Interop.GetVirtualDesktop();
                var displays = Win32Interop.EnumerateDisplays();
                var primary = displays.Any(d => d.IsPrimary) ? displays.First(d => d.IsPrimary) : displays[0];

                CapturedFrame? shot = null;
                if (!string.IsNullOrWhiteSpace(_settings.TargetApp))
                {
                    IntPtr targetHwnd = WindowsUiAutomation.FindTargetWindow(_settings.TargetApp);
                    shot = _capturer.CaptureWindow(targetHwnd);
                }
                shot ??= _capturer.CaptureDisplay(primary);

                if (shot is not null)
                {
                    double now = _clock.Elapsed.TotalSeconds;
                    var (shouldSend, _) = _frameGate.Evaluate(shot.LumaSample, now);
                    if (shouldSend)
                    {
                        _latestMapper = new CoordinateMapper(primary, vd, shot.Width, shot.Height);
                        uint seq = ++_frameSeq;
                        Win32Interop.GetCursorPos(out var cur);
                        await _conn.SendMediaAsync(new MediaFrame(MediaKind.JpegFrame, now, seq, shot.JpegBytes), ct);
                        await _conn.SendEnvelopeAsync(Envelope.Create("media.frame.meta", new
                        {
                            seq,
                            width = shot.Width,
                            height = shot.Height,
                            display_id = shot.DisplayId,
                            scale = shot.Scale,
                            cursor = new double[] { cur.X, cur.Y }
                        }, _sessionId, now), ct);
                    }
                }
            }
            catch (OperationCanceledException) { break; }
            catch { }

            await Task.Delay(_liveOn ? 900 : 250, ct);
        }
    }

    public IReadOnlyList<(WindowCandidate Window, byte[]? ThumbnailJpeg)> GetOpenWindowsWithThumbnails()
    {
        int selfPid = Environment.ProcessId;
        var list = _capturer.EnumerateOpenWindows(selfPid);
        var outList = new List<(WindowCandidate, byte[]?)>(list.Count);
        foreach (var win in list)
        {
            byte[]? thumb = _capturer.CaptureWindowThumbnail(win.Hwnd, 280)?.JpegBytes;
            outList.Add((win, thumb));
        }
        return outList;
    }

    public async Task SubmitTextAsync(string text)
    {
        if (string.IsNullOrWhiteSpace(text) || !_conn.IsConnected)
            return;
        _safety.Reset();
        var profile = _settings.GetActiveProfile();
        await _conn.SendEnvelopeAsync(Envelope.Create("input.text.append", new
        {
            text = text.Trim(),
            provider = profile.ToSpec(),
            decider = _settings.Decider,
            mode = _settings.Mode,
            review_every_step = _settings.ReviewEveryStep
        }, _sessionId, _clock.Elapsed.TotalSeconds));
    }

    public async Task ShareActiveWindowQuestionAsync(string question)
    {
        IntPtr hwnd = WindowsUiAutomation.FindTargetWindow(_settings.TargetApp);
        await ShareWindowQuestionAsync(hwnd, question);
    }

    public async Task ShareWindowQuestionAsync(IntPtr hwnd, string question)
    {
        var shot = _capturer.CaptureWindow(hwnd);
        if (shot is not null && _conn.IsConnected)
        {
            uint seq = ++_frameSeq;
            double now = _clock.Elapsed.TotalSeconds;
            await _conn.SendMediaAsync(new MediaFrame(MediaKind.JpegFrame, now, seq, shot.JpegBytes));
            await _conn.SendEnvelopeAsync(Envelope.Create("media.frame.meta", new
            {
                seq,
                width = shot.Width,
                height = shot.Height,
                display_id = shot.DisplayId,
                scale = shot.Scale
            }, _sessionId, now));
        }
        await SubmitTextAsync(question);
    }

    public async Task TestProfileAsync(string providerSpec, string? endpoint)
    {
        if (!_conn.IsConnected)
        {
            ProfileTestCompleted?.Invoke(false, 0.0, "Not connected to OpenDive Brain.");
            return;
        }
        await _conn.SendEnvelopeAsync(Envelope.Create("profile.test", new
        {
            request_id = Guid.NewGuid().ToString("N")[..8],
            provider = providerSpec,
            endpoint
        }, _sessionId, _clock.Elapsed.TotalSeconds));
    }

    public async Task DiscoverModelsAsync(string endpoint)
    {
        if (!_conn.IsConnected)
        {
            ModelsDiscovered?.Invoke(false, [], "Not connected to OpenDive Brain.");
            return;
        }
        await _conn.SendEnvelopeAsync(Envelope.Create("profile.discover_models", new
        {
            request_id = Guid.NewGuid().ToString("N")[..8],
            endpoint
        }, _sessionId, _clock.Elapsed.TotalSeconds));
    }

    public async Task UpdateClientStateAsync()
    {
        _overlay.ApplyTheme(_settings.OverlayTheme);
        if (!_conn.IsConnected) return;
        await _conn.SendEnvelopeAsync(Envelope.Create("client.state", new
        {
            mode = _settings.Mode,
            drive_consent = _settings.DriveConsent,
            cursor_speed = _settings.CursorSpeed,
            review_every_step = _settings.ReviewEveryStep,
            target_app = _settings.TargetApp
        }, _sessionId, _clock.Elapsed.TotalSeconds));
    }

    public async Task ToggleLiveAsync(bool enable)
    {
        if (!_conn.IsConnected) return;
        _liveOn = enable;
        if (enable)
        {
            _audio.StartCapture();
            await _conn.SendEnvelopeAsync(Envelope.Create("live.start", new { provider = _settings.LiveProvider }, _sessionId, _clock.Elapsed.TotalSeconds));
        }
        else
        {
            if (!_pttActive) _audio.StopCapture();
            _audio.StopPlayback();
            await _conn.SendEnvelopeAsync(Envelope.Create("live.stop", new { }, _sessionId, _clock.Elapsed.TotalSeconds));
        }
    }

    public async Task StopAsync()
    {
        _executor.ReleaseAll();
        _audio.StopCapture();
        _audio.StopPlayback();
        _liveOn = false;
        if (_conn.IsConnected)
            await _conn.SendEnvelopeAsync(Envelope.Create("stop", new { }, _sessionId, _clock.Elapsed.TotalSeconds));
        _ = _dispatcher.BeginInvoke(() => _overlay.SetStateLabel("Paused"));
    }

    private async Task SendConfirmReplyAsync(string confirmId, bool approved)
    {
        if (_conn.IsConnected)
        {
            await _conn.SendEnvelopeAsync(Envelope.Create("confirm.reply", new
            {
                confirm_id = confirmId,
                approved
            }, _sessionId, _clock.Elapsed.TotalSeconds));
        }
    }

    private void OnPushToTalkChanged(bool down)
    {
        _pttActive = down;
        if (down)
        {
            _audio.StopPlayback(); // Immediate barge-in when PTT starts
            _audio.StartCapture();
            _ = _dispatcher.BeginInvoke(() => _overlay.SetStateLabel("Listening"));
        }
        else
        {
            if (!_liveOn) _audio.StopCapture();
            _ = _conn.SendEnvelopeAsync(Envelope.Create("input.audio.end", new { seq = _audioSeq }, _sessionId, _clock.Elapsed.TotalSeconds));
        }
    }

    private async Task HandleKillTriggeredAsync(string reason)
    {
        _executor.ReleaseAll();
        _audio.StopCapture();
        _audio.StopPlayback();
        _liveOn = false;
        if (_conn.IsConnected)
            await _conn.SendEnvelopeAsync(Envelope.Create("computer.input.nack", new { reason }, _sessionId, _clock.Elapsed.TotalSeconds));
        _ = _dispatcher.BeginInvoke(() =>
        {
            _overlay.SetStateLabel("Paused");
            _overlay.ShowBubble($"Stopped ({reason})");
        });
    }

    private void OnMediaReceived(MediaFrame frame)
    {
        if (frame.Kind == MediaKind.AgentPcm16_24k)
            _audio.PlayPcm24k(frame.Payload);
    }

    private void OnEnvelopeReceived(Envelope env)
    {
        switch (env.Type)
        {
            case "session.ready":
                _sessionId = env.Session;
                break;

            case "computer.label.updated":
            {
                string label = env.Data.TryGetProperty("label", out var l) ? (l.GetString() ?? "Idle") : "Idle";
                _ = _dispatcher.BeginInvoke(() =>
                {
                    _overlay.SetStateLabel(label);
                    StateLabelChanged?.Invoke(label);
                });
                break;
            }

            case "computer.commands":
            {
                var batch = env.Payload<CommandBatchPayload>();
                if (batch is not null)
                    _ = ExecuteAndReportAsync(batch);
                break;
            }

            case "confirm.request":
            {
                var req = env.Payload<ConfirmRequestPayload>();
                if (req is not null)
                    _ = _dispatcher.BeginInvoke(() => _overlay.ShowConfirmation(req));
                break;
            }

            case "overlay.annotate":
            {
                var ann = env.Payload<AnnotatePayload>();
                if (ann is not null)
                    _ = _dispatcher.BeginInvoke(() => _overlay.AddAnnotation(ann));
                break;
            }

            case "overlay.clear":
                _ = _dispatcher.BeginInvoke(() => _overlay.ClearAnnotations());
                break;

            case "overlay.style":
            {
                var style = env.Payload<OverlayTheme>();
                if (style is not null)
                {
                    if (!string.IsNullOrWhiteSpace(style.Background)) _settings.OverlayTheme.Background = style.Background;
                    if (!string.IsNullOrWhiteSpace(style.Foreground)) _settings.OverlayTheme.Foreground = style.Foreground;
                    if (!string.IsNullOrWhiteSpace(style.Accent)) _settings.OverlayTheme.Accent = style.Accent;
                    if (style.Opacity > 0) _settings.OverlayTheme.Opacity = style.Opacity;
                    if (style.FontSize > 0) _settings.OverlayTheme.FontSize = style.FontSize;
                    _ = _dispatcher.BeginInvoke(() => _overlay.ApplyTheme(_settings.OverlayTheme));
                }
                break;
            }

            case "ax.query":
            {
                string reqId = env.Data.TryGetProperty("request_id", out var r) ? (r.GetString() ?? "") : "";
                string? target = env.Data.TryGetProperty("target_app", out var ta) ? ta.GetString() : _settings.TargetApp;
                _ = Task.Run(async () =>
                {
                    var (title, visibleText, nodes, rects) = _uia.SnapshotForeground(target);
                    await _conn.SendEnvelopeAsync(Envelope.Create("ax.result", new
                    {
                        request_id = reqId,
                        window_title = title,
                        visible_text = visibleText,
                        nodes,
                        target_rects = rects
                    }, _sessionId, _clock.Elapsed.TotalSeconds));
                });
                break;
            }

            case "profile.test.result":
            {
                bool ok = env.Data.TryGetProperty("ok", out var o) && o.GetBoolean();
                double ms = env.Data.TryGetProperty("latency_ms", out var lm) ? lm.GetDouble() : 0.0;
                string msg = env.Data.TryGetProperty("message", out var m) ? (m.GetString() ?? "") : "";
                _ = _dispatcher.BeginInvoke(() => ProfileTestCompleted?.Invoke(ok, ms, msg));
                break;
            }

            case "profile.models.result":
            {
                bool ok = env.Data.TryGetProperty("ok", out var o) && o.GetBoolean();
                var models = new List<string>();
                if (env.Data.TryGetProperty("models", out var arr) && arr.ValueKind == System.Text.Json.JsonValueKind.Array)
                {
                    foreach (var el in arr.EnumerateArray())
                    {
                        if (el.GetString() is { } s) models.Add(s);
                    }
                }
                string? err = env.Data.TryGetProperty("error", out var e) ? e.GetString() : null;
                _ = _dispatcher.BeginInvoke(() => ModelsDiscovered?.Invoke(ok, models, err));
                break;
            }

            case "live.transcript":
            {
                string role = env.Data.TryGetProperty("role", out var r) ? (r.GetString() ?? "agent") : "agent";
                string text = env.Data.TryGetProperty("text", out var t) ? (t.GetString() ?? "") : "";
                bool fin = env.Data.TryGetProperty("final", out var f) && f.GetBoolean();
                _ = _dispatcher.BeginInvoke(() => TranscriptReceived?.Invoke(role, text, fin));
                break;
            }

            case "agent.say":
            {
                string text = env.Data.TryGetProperty("text", out var t) ? (t.GetString() ?? "") : "";
                _ = _dispatcher.BeginInvoke(() =>
                {
                    _overlay.ShowBubble(text);
                    AgentSaid?.Invoke(text);
                });
                break;
            }

            case "task.list":
            {
                if (env.Data.TryGetProperty("tasks", out var arr))
                {
                    var list = System.Text.Json.JsonSerializer.Deserialize<List<TaskDto>>(arr.GetRawText()) ?? [];
                    _ = _dispatcher.BeginInvoke(() => TasksUpdated?.Invoke(list));
                }
                break;
            }

            case "error":
            {
                string msg = env.Data.TryGetProperty("message", out var m) ? (m.GetString() ?? "Error") : "Error";
                _ = _dispatcher.BeginInvoke(() => StatusMessage?.Invoke(msg));
                break;
            }
        }
    }

    private async Task ExecuteAndReportAsync(CommandBatchPayload batch)
    {
        var results = await _executor.ExecuteBatchAsync(batch, _latestMapper, _settings.TargetApp, CancellationToken.None);
        await _conn.SendEnvelopeAsync(Envelope.Create("computer.command.results", new
        {
            batch_id = batch.BatchId,
            results
        }, _sessionId, _clock.Elapsed.TotalSeconds));
    }

    public async ValueTask DisposeAsync()
    {
        _loopCts?.Cancel();
        if (_captureTask is not null)
        {
            try { await _captureTask; } catch { }
        }
        _hooks.Dispose();
        _audio.Dispose();
        await _conn.DisposeAsync();
        _brainProc.Dispose();
    }
}
