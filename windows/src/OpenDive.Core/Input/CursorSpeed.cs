namespace OpenDive.Core.Input;

public enum CursorSpeedMode
{
    Slow,
    Normal,
    Fast,
    Instant
}

public static class CursorSpeed
{
    public static CursorSpeedMode Parse(string? value) => value?.Trim().ToLowerInvariant() switch
    {
        "slow" => CursorSpeedMode.Slow,
        "fast" => CursorSpeedMode.Fast,
        "instant" => CursorSpeedMode.Instant,
        _ => CursorSpeedMode.Normal
    };

    public static string ToWire(this CursorSpeedMode mode) => mode switch
    {
        CursorSpeedMode.Slow => "slow",
        CursorSpeedMode.Normal => "normal",
        CursorSpeedMode.Fast => "fast",
        CursorSpeedMode.Instant => "instant",
        _ => "normal"
    };

    public static int DurationMs(CursorSpeedMode mode) => mode switch
    {
        CursorSpeedMode.Slow => 420,
        CursorSpeedMode.Normal => 200,
        CursorSpeedMode.Fast => 85,
        CursorSpeedMode.Instant => 0,
        _ => 200
    };

    /// <summary>
    /// Generates a smooth cubic ease-out trajectory between two screen coordinates.
    /// </summary>
    public static IReadOnlyList<(double X, double Y, int StepDelayMs)> BuildTrajectory(
        double startX,
        double startY,
        double endX,
        double endY,
        CursorSpeedMode mode)
    {
        int duration = DurationMs(mode);
        if (duration <= 0)
            return [(endX, endY, 0)];

        double dx = endX - startX;
        double dy = endY - startY;
        double dist = Math.Sqrt(dx * dx + dy * dy);
        if (dist < 2.0)
            return [(endX, endY, 0)];

        int steps = Math.Clamp(duration / 12, 6, 40);
        int delayMs = Math.Max(4, duration / steps);
        var points = new List<(double X, double Y, int StepDelayMs)>(steps);

        for (int i = 1; i <= steps; i++)
        {
            double t = (double)i / steps;
            double eased = 1.0 - Math.Pow(1.0 - t, 3.0);
            double x = startX + (endX - startX) * eased;
            double y = startY + (endY - startY) * eased;
            points.Add((x, y, i == steps ? 0 : delayMs));
        }
        return points;
    }
}
