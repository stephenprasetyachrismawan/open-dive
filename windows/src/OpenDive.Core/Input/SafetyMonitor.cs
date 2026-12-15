namespace OpenDive.Core.Input;

/// <summary>
/// Pure state machine for Esc-twice kill-switch and human-input preemption.
/// Ignores synthetic events injected by OpenDive (tagged with OpenDiveExtraInfo).
/// </summary>
public sealed class SafetyMonitor
{
    public const ulong OpenDiveExtraInfo = 0x0D17E5AFUL;

    private readonly double _escapeWindowSeconds;
    private readonly double _mouseMoveThresholdPx;
    private double? _lastEscapeAt;
    private (int X, int Y)? _lastCursor;

    public bool AgentActing { get; set; }
    public bool Preempted { get; private set; }
    public string? PreemptReason { get; private set; }

    public SafetyMonitor(double escapeWindowSeconds = 1.0, double mouseMoveThresholdPx = 6.0)
    {
        _escapeWindowSeconds = escapeWindowSeconds;
        _mouseMoveThresholdPx = mouseMoveThresholdPx;
    }

    public static bool IsSyntheticEvent(UIntPtr extraInfo) =>
        extraInfo.ToUInt64() == OpenDiveExtraInfo;

    /// <summary>
    /// Processes a low-level keyboard hook event. Returns "escape_twice" or "user_input" if triggered.
    /// </summary>
    public string? OnKeyDown(ushort vkCode, UIntPtr extraInfo, double timestampSeconds)
    {
        if (IsSyntheticEvent(extraInfo))
            return null;

        if (vkCode == KeyMap.VkEscape)
        {
            if (_lastEscapeAt.HasValue && (timestampSeconds - _lastEscapeAt.Value) <= _escapeWindowSeconds)
            {
                _lastEscapeAt = null;
                Preempted = true;
                PreemptReason = "escape_twice";
                return "escape_twice";
            }
            _lastEscapeAt = timestampSeconds;
            return null;
        }

        if (AgentActing && !KeyMap.IsModifier(vkCode))
        {
            Preempted = true;
            PreemptReason = "user_input";
            return "user_input";
        }

        return null;
    }

    /// <summary>
    /// Processes a low-level mouse move or click event. Returns "user_input" if human moved/clicked while acting.
    /// </summary>
    public string? OnMouseEvent(int screenX, int screenY, bool isClick, UIntPtr extraInfo)
    {
        if (IsSyntheticEvent(extraInfo))
        {
            _lastCursor = (screenX, screenY);
            return null;
        }

        if (!AgentActing)
        {
            _lastCursor = (screenX, screenY);
            return null;
        }

        if (isClick)
        {
            Preempted = true;
            PreemptReason = "user_input";
            return "user_input";
        }

        if (_lastCursor is var (lx, ly))
        {
            double dx = screenX - lx;
            double dy = screenY - ly;
            double dist = Math.Sqrt(dx * dx + dy * dy);
            if (dist >= _mouseMoveThresholdPx)
            {
                _lastCursor = (screenX, screenY);
                Preempted = true;
                PreemptReason = "user_input";
                return "user_input";
            }
        }
        else
        {
            _lastCursor = (screenX, screenY);
        }

        return null;
    }

    public void Reset()
    {
        Preempted = false;
        PreemptReason = null;
        _lastEscapeAt = null;
    }
}
