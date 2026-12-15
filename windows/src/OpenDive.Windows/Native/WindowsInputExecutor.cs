using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using OpenDive.Core.Coordinates;
using OpenDive.Core.Input;
using OpenDive.Core.Overlay;
using OpenDive.Core.Protocol;

namespace OpenDive.Windows.Native;

/// <summary>
/// Executes validated OpenDive commands across Dry-run (preview only),
/// Background (Windows UI Automation), and Drive (Win32 SendInput with CursorSpeed).
/// Every synthetic event is tagged with SafetyMonitor.OpenDiveExtraInfo.
/// </summary>
public sealed class WindowsInputExecutor
{
    private readonly WindowsUiAutomation _uia;
    private readonly SafetyMonitor _safety;
    private readonly CompanionAnimator _animator;
    private readonly HashSet<ushort> _heldKeys = [];
    private string? _heldMouseButton;

    public WindowsInputExecutor(WindowsUiAutomation uia, SafetyMonitor safety, CompanionAnimator animator)
    {
        _uia = uia;
        _safety = safety;
        _animator = animator;
    }

    public async Task<List<CommandResultItem>> ExecuteBatchAsync(
        CommandBatchPayload batch,
        CoordinateMapper mapper,
        string? targetApp,
        CancellationToken ct)
    {
        var results = new List<CommandResultItem>();
        var mode = InputModeExtensions.ParseWire(batch.Mode);
        var speed = CursorSpeed.Parse(batch.CursorSpeed);

        _safety.AgentActing = mode == InputMode.Drive;
        try
        {
            foreach (var cmd in batch.Commands)
            {
                if (ct.IsCancellationRequested || _safety.Preempted)
                {
                    results.Add(new CommandResultItem { Index = cmd.Index, Verb = cmd.Verb, Ok = false, Error = "Interrupted" });
                    break;
                }

                var (ok, err) = await ExecuteOneAsync(cmd, mode, speed, mapper, targetApp, ct);
                results.Add(new CommandResultItem { Index = cmd.Index, Verb = cmd.Verb, Ok = ok, Error = err });
            }
        }
        finally
        {
            _safety.AgentActing = false;
        }
        return results;
    }

    private async Task<(bool Ok, string? Error)> ExecuteOneAsync(
        CommandDto cmd,
        InputMode mode,
        CursorSpeedMode speed,
        CoordinateMapper mapper,
        string? targetApp,
        CancellationToken ct)
    {
        try
        {
            switch (cmd.Verb)
            {
                case "open_url":
                {
                    string url = GetString(cmd.Args, "url");
                    Process.Start(new ProcessStartInfo { FileName = url, UseShellExecute = true });
                    return (true, null);
                }
                case "open_app":
                {
                    string app = GetString(cmd.Args, "app");
                    Process.Start(new ProcessStartInfo { FileName = app, UseShellExecute = true });
                    return (true, null);
                }
                case "move":
                {
                    double fx = GetDouble(cmd.Args, "x");
                    double fy = GetDouble(cmd.Args, "y");
                    var (dx, dy) = mapper.FrameToOverlayDip(fx, fy);
                    _animator.MoveTo(dx, dy);
                    if (mode == InputMode.Drive)
                        await MoveCursorSmoothAsync(fx, fy, speed, mapper, ct);
                    return (true, null);
                }
                case "click":
                case "double":
                {
                    double fx = GetDouble(cmd.Args, "x");
                    double fy = GetDouble(cmd.Args, "y");
                    string button = cmd.Verb == "double" ? "left" : GetString(cmd.Args, "button", "left");
                    int count = cmd.Verb == "double" ? 2 : (int)GetDouble(cmd.Args, "count", 1);
                    var (dx, dy) = mapper.FrameToOverlayDip(fx, fy);
                    _animator.MoveTo(dx, dy);
                    _animator.TriggerRipple(dx, dy);

                    if (mode == InputMode.DryRun)
                        return (true, null);

                    if (mode == InputMode.Background)
                    {
                        var (sx, sy) = mapper.FrameToScreenPixels(fx, fy);
                        return _uia.ClickAtPoint(sx, sy, targetApp);
                    }

                    await MoveCursorSmoothAsync(fx, fy, speed, mapper, ct);
                    for (int i = 0; i < count; i++)
                    {
                        SendMouseClick(button);
                        if (i + 1 < count) await Task.Delay(45, ct);
                    }
                    return (true, null);
                }
                case "drag":
                {
                    double x1 = GetDouble(cmd.Args, "x1");
                    double y1 = GetDouble(cmd.Args, "y1");
                    double x2 = GetDouble(cmd.Args, "x2");
                    double y2 = GetDouble(cmd.Args, "y2");
                    var (dx, dy) = mapper.FrameToOverlayDip(x2, y2);
                    _animator.MoveTo(dx, dy);

                    if (mode != InputMode.Drive)
                        return (true, null);

                    await MoveCursorSmoothAsync(x1, y1, speed, mapper, ct);
                    SendMouseFlag(Win32Interop.MOUSEEVENTF_LEFTDOWN);
                    await MoveCursorSmoothAsync(x2, y2, speed, mapper, ct);
                    SendMouseFlag(Win32Interop.MOUSEEVENTF_LEFTUP);
                    return (true, null);
                }
                case "scroll":
                {
                    double fx = GetDouble(cmd.Args, "x");
                    double fy = GetDouble(cmd.Args, "y");
                    int dy = (int)GetDouble(cmd.Args, "dy");
                    int dx = (int)GetDouble(cmd.Args, "dx");
                    if (mode == InputMode.Drive)
                    {
                        await MoveCursorSmoothAsync(fx, fy, speed, mapper, ct);
                        if (dy != 0) SendWheel(Win32Interop.MOUSEEVENTF_WHEEL, dy * 120);
                        if (dx != 0) SendWheel(Win32Interop.MOUSEEVENTF_HWHEEL, dx * 120);
                    }
                    return (true, null);
                }
                case "type":
                {
                    string text = GetString(cmd.Args, "text");
                    if (mode == InputMode.DryRun)
                        return (true, null);
                    if (mode == InputMode.Background)
                        return _uia.SetFocusedValue(text, targetApp);
                    SendUnicodeText(text);
                    return (true, null);
                }
                case "press":
                {
                    if (mode != InputMode.Drive)
                        return (true, null);
                    var keys = GetStringArray(cmd.Args, "keys");
                    var vks = KeyMap.ResolveChord(keys);
                    foreach (var vk in vks) SendKey(vk, up: false);
                    for (int i = vks.Count - 1; i >= 0; i--) SendKey(vks[i], up: true);
                    return (true, null);
                }
                case "hold":
                {
                    if (mode != InputMode.Drive) return (true, null);
                    string key = GetString(cmd.Args, "key");
                    if (key == "mouse")
                    {
                        _heldMouseButton = GetString(cmd.Args, "button", "left");
                        SendMouseDown(_heldMouseButton);
                    }
                    else if (KeyMap.TryResolveVirtualKey(key, out ushort vk))
                    {
                        _heldKeys.Add(vk);
                        SendKey(vk, up: false);
                    }
                    return (true, null);
                }
                case "release":
                {
                    if (mode != InputMode.Drive) return (true, null);
                    string key = GetString(cmd.Args, "key");
                    if (key == "mouse")
                    {
                        SendMouseUp(_heldMouseButton ?? GetString(cmd.Args, "button", "left"));
                        _heldMouseButton = null;
                    }
                    else if (KeyMap.TryResolveVirtualKey(key, out ushort vk))
                    {
                        _heldKeys.Remove(vk);
                        SendKey(vk, up: true);
                    }
                    return (true, null);
                }
                default:
                    return (true, null);
            }
        }
        catch (Exception ex)
        {
            return (false, ex.Message);
        }
    }

    public void ReleaseAll()
    {
        foreach (ushort vk in _heldKeys)
            SendKey(vk, up: true);
        _heldKeys.Clear();
        if (_heldMouseButton is not null)
        {
            SendMouseUp(_heldMouseButton);
            _heldMouseButton = null;
        }
    }

    private static async Task MoveCursorSmoothAsync(
        double frameX,
        double frameY,
        CursorSpeedMode speed,
        CoordinateMapper mapper,
        CancellationToken ct)
    {
        var (targetSx, targetSy) = mapper.FrameToScreenPixels(frameX, frameY);
        Win32Interop.GetCursorPos(out var cur);
        var path = CursorSpeed.BuildTrajectory(cur.X, cur.Y, targetSx, targetSy, speed);
        foreach (var (px, py, delay) in path)
        {
            ct.ThrowIfCancellationRequested();
            var (ax, ay) = mapper.ScreenPixelsToSendInputAbsolute((int)Math.Round(px), (int)Math.Round(py));
            SendMouseMoveAbs(ax, ay);
            if (delay > 0)
                await Task.Delay(delay, ct);
        }
    }

    private static void SendMouseMoveAbs(int absX, int absY)
    {
        var input = new Win32Interop.INPUT
        {
            type = Win32Interop.INPUT_MOUSE,
            U = new Win32Interop.INPUTUNION
            {
                mi = new Win32Interop.MOUSEINPUT
                {
                    dx = absX,
                    dy = absY,
                    dwFlags = Win32Interop.MOUSEEVENTF_MOVE | Win32Interop.MOUSEEVENTF_ABSOLUTE | Win32Interop.MOUSEEVENTF_VIRTUALDESK,
                    dwExtraInfo = new UIntPtr(SafetyMonitor.OpenDiveExtraInfo)
                }
            }
        };
        Win32Interop.SendInput(1, [input], Marshal.SizeOf<Win32Interop.INPUT>());
    }

    private static void SendMouseClick(string button)
    {
        SendMouseDown(button);
        SendMouseUp(button);
    }

    private static void SendMouseDown(string button) => SendMouseFlag(button switch
    {
        "right" => Win32Interop.MOUSEEVENTF_RIGHTDOWN,
        "middle" => Win32Interop.MOUSEEVENTF_MIDDLEDOWN,
        _ => Win32Interop.MOUSEEVENTF_LEFTDOWN
    });

    private static void SendMouseUp(string button) => SendMouseFlag(button switch
    {
        "right" => Win32Interop.MOUSEEVENTF_RIGHTUP,
        "middle" => Win32Interop.MOUSEEVENTF_MIDDLEUP,
        _ => Win32Interop.MOUSEEVENTF_LEFTUP
    });

    private static void SendMouseFlag(uint flag)
    {
        var input = new Win32Interop.INPUT
        {
            type = Win32Interop.INPUT_MOUSE,
            U = new Win32Interop.INPUTUNION
            {
                mi = new Win32Interop.MOUSEINPUT
                {
                    dwFlags = flag,
                    dwExtraInfo = new UIntPtr(SafetyMonitor.OpenDiveExtraInfo)
                }
            }
        };
        Win32Interop.SendInput(1, [input], Marshal.SizeOf<Win32Interop.INPUT>());
    }

    private static void SendWheel(uint flag, int delta)
    {
        var input = new Win32Interop.INPUT
        {
            type = Win32Interop.INPUT_MOUSE,
            U = new Win32Interop.INPUTUNION
            {
                mi = new Win32Interop.MOUSEINPUT
                {
                    mouseData = unchecked((uint)delta),
                    dwFlags = flag,
                    dwExtraInfo = new UIntPtr(SafetyMonitor.OpenDiveExtraInfo)
                }
            }
        };
        Win32Interop.SendInput(1, [input], Marshal.SizeOf<Win32Interop.INPUT>());
    }

    private static void SendKey(ushort vk, bool up)
    {
        var input = new Win32Interop.INPUT
        {
            type = Win32Interop.INPUT_KEYBOARD,
            U = new Win32Interop.INPUTUNION
            {
                ki = new Win32Interop.KEYBDINPUT
                {
                    wVk = vk,
                    dwFlags = up ? Win32Interop.KEYEVENTF_KEYUP : 0,
                    dwExtraInfo = new UIntPtr(SafetyMonitor.OpenDiveExtraInfo)
                }
            }
        };
        Win32Interop.SendInput(1, [input], Marshal.SizeOf<Win32Interop.INPUT>());
    }

    private static void SendUnicodeText(string text)
    {
        if (string.IsNullOrEmpty(text)) return;
        var list = new List<Win32Interop.INPUT>(text.Length * 2);
        foreach (char ch in text)
        {
            list.Add(new Win32Interop.INPUT
            {
                type = Win32Interop.INPUT_KEYBOARD,
                U = new Win32Interop.INPUTUNION
                {
                    ki = new Win32Interop.KEYBDINPUT
                    {
                        wScan = ch,
                        dwFlags = Win32Interop.KEYEVENTF_UNICODE,
                        dwExtraInfo = new UIntPtr(SafetyMonitor.OpenDiveExtraInfo)
                    }
                }
            });
            list.Add(new Win32Interop.INPUT
            {
                type = Win32Interop.INPUT_KEYBOARD,
                U = new Win32Interop.INPUTUNION
                {
                    ki = new Win32Interop.KEYBDINPUT
                    {
                        wScan = ch,
                        dwFlags = Win32Interop.KEYEVENTF_UNICODE | Win32Interop.KEYEVENTF_KEYUP,
                        dwExtraInfo = new UIntPtr(SafetyMonitor.OpenDiveExtraInfo)
                    }
                }
            });
        }
        Win32Interop.SendInput((uint)list.Count, list.ToArray(), Marshal.SizeOf<Win32Interop.INPUT>());
    }

    private static double GetDouble(Dictionary<string, JsonElement> args, string key, double fallback = 0.0) =>
        args.TryGetValue(key, out var el) && el.ValueKind == JsonValueKind.Number ? el.GetDouble() : fallback;

    private static string GetString(Dictionary<string, JsonElement> args, string key, string fallback = "") =>
        args.TryGetValue(key, out var el) && el.ValueKind == JsonValueKind.String ? (el.GetString() ?? fallback) : fallback;

    private static List<string> GetStringArray(Dictionary<string, JsonElement> args, string key)
    {
        var outList = new List<string>();
        if (args.TryGetValue(key, out var el) && el.ValueKind == JsonValueKind.Array)
        {
            foreach (var item in el.EnumerateArray())
            {
                if (item.ValueKind == JsonValueKind.String && item.GetString() is { } s)
                    outList.Add(s);
            }
        }
        return outList;
    }
}
