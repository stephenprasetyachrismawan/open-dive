namespace OpenDive.Core.Overlay;

public enum CompanionState
{
    Idle,
    Listening,
    Thinking,
    Working,
    Waiting,
    Paused,
    Error,
    Done
}

public static class CompanionStateExtensions
{
    public static CompanionState ParseLabel(string? label) => label?.Trim().ToLowerInvariant() switch
    {
        "listening" => CompanionState.Listening,
        "thinking" => CompanionState.Thinking,
        "working" => CompanionState.Working,
        "waiting" => CompanionState.Waiting,
        "paused" => CompanionState.Paused,
        "error" => CompanionState.Error,
        "done" => CompanionState.Done,
        _ => CompanionState.Idle
    };
}

public readonly record struct TrailDot(double X, double Y, double AgeSeconds, double Size)
{
    public double Alpha => Math.Clamp(1.0 - AgeSeconds / 0.45, 0.0, 0.65);
}

public readonly record struct RippleEffect(double X, double Y, double AgeSeconds)
{
    public bool IsAlive => AgeSeconds < 0.6;
    public double Scale => 0.4 + 1.2 * Math.Clamp(AgeSeconds / 0.6, 0.0, 1.0);
    public double Opacity => Math.Max(0.0, 0.75 * (1.0 - AgeSeconds / 0.6));
}

/// <summary>
/// Frame-independent spring physics and trail dynamics for the Skydive floating companion orb.
/// </summary>
public sealed class CompanionAnimator
{
    private double _x;
    private double _y;
    private double _vx;
    private double _vy;
    private double _targetX;
    private double _targetY;
    private readonly List<TrailDot> _trail = [];
    private RippleEffect? _ripple;
    private double _time;
    private double _lastTrailSpawn;

    public double X => _x;
    public double Y => _y;
    public double TiltDegrees => Math.Clamp(_vx * 0.025, -22.0, 22.0);
    public double Breath => Math.Sin(_time * 2.6);
    public double Time => _time;
    public CompanionState State { get; set; } = CompanionState.Idle;
    public double MicLevel { get; set; }
    public IReadOnlyList<TrailDot> Trail => _trail;
    public RippleEffect? Ripple => _ripple is { IsAlive: true } r ? r : null;

    public void SetImmediate(double x, double y)
    {
        _x = _targetX = x;
        _y = _targetY = y;
        _vx = _vy = 0;
    }

    public void MoveTo(double x, double y)
    {
        _targetX = x;
        _targetY = y;
    }

    public void TriggerRipple(double x, double y)
    {
        _ripple = new RippleEffect(x, y, 0.0);
    }

    public void Step(double dtSeconds)
    {
        double dt = Math.Clamp(dtSeconds, 0.001, 0.05);
        _time += dt;

        // Critically damped spring toward target
        const double stiffness = 190.0;
        const double damping = 22.0;
        double ax = (_targetX - _x) * stiffness - _vx * damping;
        double ay = (_targetY - _y) * stiffness - _vy * damping;
        _vx += ax * dt;
        _vy += ay * dt;
        _x += _vx * dt;
        _y += _vy * dt;

        double speed = Math.Sqrt(_vx * _vx + _vy * _vy);
        if (State == CompanionState.Working && speed > 28.0 && (_time - _lastTrailSpawn) >= 0.03)
        {
            _lastTrailSpawn = _time;
            _trail.Add(new TrailDot(_x, _y, 0.0, Math.Clamp(speed / 90.0, 4.0, 9.0)));
        }

        for (int i = _trail.Count - 1; i >= 0; i--)
        {
            var aged = _trail[i] with { AgeSeconds = _trail[i].AgeSeconds + dt };
            if (aged.AgeSeconds >= 0.45)
                _trail.RemoveAt(i);
            else
                _trail[i] = aged;
        }

        if (_ripple is { } r)
        {
            var next = r with { AgeSeconds = r.AgeSeconds + dt };
            _ripple = next.IsAlive ? next : null;
        }
    }
}
