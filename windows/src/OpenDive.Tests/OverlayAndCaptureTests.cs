using OpenDive.Core.Capture;
using OpenDive.Core.Overlay;
using Xunit;

namespace OpenDive.Tests;

public class OverlayAndCaptureTests
{
    [Fact]
    public void CompanionAnimator_ConvergesMovesAndSpawnsTrail()
    {
        var anim = new CompanionAnimator();
        anim.SetImmediate(0, 0);
        anim.State = CompanionState.Working;
        anim.MoveTo(300, 200);
        anim.TriggerRipple(300, 200);

        bool sawTrailMidFlight = false;
        for (int i = 0; i < 60; i++)
        {
            anim.Step(0.016);
            if (i == 12)
                sawTrailMidFlight = anim.Trail.Count > 0;
        }

        Assert.True(sawTrailMidFlight);
        Assert.InRange(anim.X, 270, 330);
        Assert.InRange(anim.Y, 180, 220);
        Assert.Null(anim.Ripple); // > 0.6s elapsed, ripple finished
    }

    [Fact]
    public void FrameChangeDetector_GatesIdenticalFramesUntilHeartbeat()
    {
        var gate = new FrameChangeDetector(minDiffRatio: 0.05, heartbeatSeconds: 4.0, minIntervalSeconds: 0.1);
        byte[] a = new byte[100];
        byte[] b = new byte[100];
        Array.Fill(a, (byte)40);
        Array.Fill(b, (byte)40);

        Assert.True(gate.Evaluate(a, 0.0).ShouldSend);
        Assert.False(gate.Evaluate(b, 0.5).ShouldSend);
        Assert.True(gate.Evaluate(b, 4.5).ShouldSend); // heartbeat fired

        b[0] = 200;
        b[1] = 200;
        b[2] = 200;
        b[3] = 200;
        b[4] = 200;
        b[5] = 200;
        Assert.True(gate.Evaluate(b, 5.0).ShouldSend); // 6% > 5% diff
    }
}
