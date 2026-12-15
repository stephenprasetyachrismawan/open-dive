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

    [Fact]
    public void ConfirmationCountdown_TicksProgressAndExpiresCleanly()
    {
        var cd = new ConfirmationCountdown("c_123", totalSeconds: 10.0);
        Assert.Equal(1.0, cd.Progress, 3);
        Assert.Equal(10, cd.RemainingWholeSeconds);
        Assert.False(cd.IsExpired);

        Assert.False(cd.Tick(4.2));
        Assert.Equal(0.58, cd.Progress, 2);
        Assert.Equal(6, cd.RemainingWholeSeconds);

        Assert.True(cd.Tick(6.0));
        Assert.True(cd.IsExpired);
        Assert.Equal(0.0, cd.Progress, 3);
        Assert.Equal(0, cd.RemainingWholeSeconds);
    }

    [Fact]
    public void ScreenAnnotation_SupportsSpotlightAndStepBadge()
    {
        var ann = new ScreenAnnotation
        {
            Shape = "spotlight",
            X = 100,
            Y = 200,
            Width = 140,
            Height = 48,
            Text = "Click Layer Mask",
            StepNumber = 2
        };
        Assert.Equal("spotlight", ann.Shape);
        Assert.Equal(2, ann.StepNumber);
    }
}
