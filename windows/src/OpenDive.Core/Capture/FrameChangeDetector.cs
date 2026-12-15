namespace OpenDive.Core.Capture;

/// <summary>
/// Fast luminance-sampled pixel-difference gate to stream only changed frames + periodic heartbeats.
/// </summary>
public sealed class FrameChangeDetector
{
    private byte[]? _lastSignature;
    private double _lastSentAt = double.NegativeInfinity;

    public double MinDiffRatio { get; }
    public double HeartbeatSeconds { get; }
    public double MinIntervalSeconds { get; }

    public FrameChangeDetector(
        double minDiffRatio = 0.008,
        double heartbeatSeconds = 4.0,
        double minIntervalSeconds = 0.15)
    {
        MinDiffRatio = minDiffRatio;
        HeartbeatSeconds = heartbeatSeconds;
        MinIntervalSeconds = minIntervalSeconds;
    }

    public (bool ShouldSend, double DiffRatio) Evaluate(ReadOnlySpan<byte> lumaSamples, double nowSeconds)
    {
        if (lumaSamples.Length == 0)
            return (false, 0.0);

        if (_lastSignature is null || _lastSignature.Length != lumaSamples.Length)
        {
            _lastSignature = lumaSamples.ToArray();
            _lastSentAt = nowSeconds;
            return (true, 1.0);
        }

        double dt = nowSeconds - _lastSentAt;
        if (dt < MinIntervalSeconds)
            return (false, 0.0);

        int changed = 0;
        for (int i = 0; i < lumaSamples.Length; i++)
        {
            if (Math.Abs(lumaSamples[i] - _lastSignature[i]) > 12)
                changed++;
        }

        double ratio = (double)changed / lumaSamples.Length;
        if (ratio >= MinDiffRatio || dt >= HeartbeatSeconds)
        {
            lumaSamples.CopyTo(_lastSignature);
            _lastSentAt = nowSeconds;
            return (true, ratio);
        }

        return (false, ratio);
    }
}
