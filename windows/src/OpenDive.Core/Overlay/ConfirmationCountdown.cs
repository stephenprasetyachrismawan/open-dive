namespace OpenDive.Core.Overlay;

/// <summary>
/// Tracks live countdown timing and progress ratio for the overlay confirmation pill.
/// </summary>
public sealed class ConfirmationCountdown
{
    public string ConfirmId { get; }
    public double TotalSeconds { get; }
    public double RemainingSeconds { get; private set; }

    public ConfirmationCountdown(string confirmId, double totalSeconds = 30.0)
    {
        ConfirmId = confirmId;
        TotalSeconds = Math.Max(0.5, totalSeconds);
        RemainingSeconds = TotalSeconds;
    }

    public double Progress => Math.Clamp(RemainingSeconds / TotalSeconds, 0.0, 1.0);
    public int RemainingWholeSeconds => Math.Max(0, (int)Math.Ceiling(RemainingSeconds));
    public bool IsExpired => RemainingSeconds <= 0.0;

    public bool Tick(double dtSeconds)
    {
        if (dtSeconds > 0)
            RemainingSeconds = Math.Max(0.0, RemainingSeconds - dtSeconds);
        return IsExpired;
    }
}
