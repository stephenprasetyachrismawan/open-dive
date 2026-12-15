using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using OpenDive.Core.Input;

namespace OpenDive.Windows.Native;

/// <summary>
/// Installs global WH_KEYBOARD_LL and WH_MOUSE_LL hooks for Esc-twice kill-switch,
/// Ctrl+Space push-to-talk / panel toggle, and user-input preemption.
/// </summary>
public sealed class GlobalHookManager : IDisposable
{
    private readonly SafetyMonitor _safety;
    private readonly Win32Interop.LowLevelProc _kbdProc;
    private readonly Win32Interop.LowLevelProc _mouseProc;
    private IntPtr _kbdHook = IntPtr.Zero;
    private IntPtr _mouseHook = IntPtr.Zero;
    private bool _pttHeld;
    private readonly Stopwatch _clock = Stopwatch.StartNew();

    public event Action<string>? KillTriggered;
    public event Action<bool>? PushToTalkChanged;
    public event Action? PanelToggleRequested;

    public GlobalHookManager(SafetyMonitor safety)
    {
        _safety = safety;
        _kbdProc = KeyboardCallback;
        _mouseProc = MouseCallback;
    }

    public bool Install()
    {
        if (_kbdHook != IntPtr.Zero)
            return true;
        IntPtr mod = Win32Interop.GetModuleHandleW(null);
        _kbdHook = Win32Interop.SetWindowsHookExW(Win32Interop.WH_KEYBOARD_LL, _kbdProc, mod, 0);
        _mouseHook = Win32Interop.SetWindowsHookExW(Win32Interop.WH_MOUSE_LL, _mouseProc, mod, 0);
        return _kbdHook != IntPtr.Zero && _mouseHook != IntPtr.Zero;
    }

    private IntPtr KeyboardCallback(int nCode, IntPtr wParam, IntPtr lParam)
    {
        if (nCode >= 0)
        {
            var data = Marshal.PtrToStructure<Win32Interop.KBDLLHOOKSTRUCT>(lParam);
            int msg = wParam.ToInt32();
            ushort vk = (ushort)data.vkCode;
            bool isDown = msg == Win32Interop.WM_KEYDOWN || msg == Win32Interop.WM_SYSKEYDOWN;
            bool isUp = msg == Win32Interop.WM_KEYUP || msg == Win32Interop.WM_SYSKEYUP;

            if (!SafetyMonitor.IsSyntheticEvent(data.dwExtraInfo))
            {
                bool ctrlHeld = (Win32Interop.GetAsyncKeyState(KeyMap.VkControl) & 0x8000) != 0;
                if (isDown && vk == KeyMap.VkSpace && ctrlHeld)
                {
                    if (!_pttHeld)
                    {
                        _pttHeld = true;
                        PushToTalkChanged?.Invoke(true);
                        PanelToggleRequested?.Invoke();
                    }
                    return Win32Interop.CallNextHookEx(_kbdHook, nCode, wParam, lParam);
                }

                if (isUp && _pttHeld && (vk == KeyMap.VkSpace || vk == KeyMap.VkControl || vk == 0xA2 || vk == 0xA3))
                {
                    _pttHeld = false;
                    PushToTalkChanged?.Invoke(false);
                }

                if (isDown)
                {
                    var trigger = _safety.OnKeyDown(vk, data.dwExtraInfo, _clock.Elapsed.TotalSeconds);
                    if (trigger is not null)
                        KillTriggered?.Invoke(trigger);
                }
            }
        }
        return Win32Interop.CallNextHookEx(_kbdHook, nCode, wParam, lParam);
    }

    private IntPtr MouseCallback(int nCode, IntPtr wParam, IntPtr lParam)
    {
        if (nCode >= 0)
        {
            var data = Marshal.PtrToStructure<Win32Interop.MSLLHOOKSTRUCT>(lParam);
            int msg = wParam.ToInt32();
            bool isClick = msg == Win32Interop.WM_LBUTTONDOWN || msg == Win32Interop.WM_RBUTTONDOWN || msg == Win32Interop.WM_MBUTTONDOWN;
            if (msg == Win32Interop.WM_MOUSEMOVE || isClick)
            {
                var trigger = _safety.OnMouseEvent(data.pt.X, data.pt.Y, isClick, data.dwExtraInfo);
                if (trigger is not null)
                    KillTriggered?.Invoke(trigger);
            }
        }
        return Win32Interop.CallNextHookEx(_mouseHook, nCode, wParam, lParam);
    }

    public void Dispose()
    {
        if (_kbdHook != IntPtr.Zero)
        {
            Win32Interop.UnhookWindowsHookEx(_kbdHook);
            _kbdHook = IntPtr.Zero;
        }
        if (_mouseHook != IntPtr.Zero)
        {
            Win32Interop.UnhookWindowsHookEx(_mouseHook);
            _mouseHook = IntPtr.Zero;
        }
    }
}
