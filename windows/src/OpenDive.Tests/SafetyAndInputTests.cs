using OpenDive.Core.Input;
using Xunit;

namespace OpenDive.Tests;

public class SafetyAndInputTests
{
    [Fact]
    public void KeyMap_ResolvesChordsAndFunctionKeys()
    {
        var chord = KeyMap.ResolveChord(["ctrl", "shift", "f12"]);
        Assert.Equal(new ushort[] { KeyMap.VkControl, KeyMap.VkShift, 0x7B }, chord);

        Assert.True(KeyMap.TryResolveVirtualKey("win", out var vkWin));
        Assert.Equal(KeyMap.VkLWin, vkWin);
        Assert.True(KeyMap.IsModifier(vkWin));
        Assert.Throws<ArgumentException>(() => KeyMap.ResolveChord(["nonexistent_key_xyz"]));
    }

    [Fact]
    public void CursorSpeed_GeneratesSmoothEaseOutAndInstant()
    {
        var instant = CursorSpeed.BuildTrajectory(10, 10, 500, 300, CursorSpeedMode.Instant);
        Assert.Single(instant);
        Assert.Equal((500.0, 300.0, 0), instant[0]);

        var slow = CursorSpeed.BuildTrajectory(0, 0, 400, 400, CursorSpeedMode.Slow);
        var fast = CursorSpeed.BuildTrajectory(0, 0, 400, 400, CursorSpeedMode.Fast);
        Assert.True(slow.Count > fast.Count);
        Assert.Equal(400.0, slow[^1].X, 2);
        Assert.Equal(400.0, slow[^1].Y, 2);
        Assert.Equal(0, slow[^1].StepDelayMs);
    }

    [Fact]
    public void SafetyMonitor_EscTwiceWithinWindowTriggersKill()
    {
        var monitor = new SafetyMonitor(escapeWindowSeconds: 1.0);
        Assert.Null(monitor.OnKeyDown(KeyMap.VkEscape, UIntPtr.Zero, 10.0));
        Assert.False(monitor.Preempted);

        Assert.Equal("escape_twice", monitor.OnKeyDown(KeyMap.VkEscape, UIntPtr.Zero, 10.4));
        Assert.True(monitor.Preempted);

        monitor.Reset();
        Assert.Null(monitor.OnKeyDown(KeyMap.VkEscape, UIntPtr.Zero, 20.0));
        Assert.Null(monitor.OnKeyDown(KeyMap.VkEscape, UIntPtr.Zero, 21.6));
        Assert.False(monitor.Preempted);
    }

    [Fact]
    public void SafetyMonitor_IgnoresSyntheticEventsAndPreemptsOnHumanInput()
    {
        var monitor = new SafetyMonitor(mouseMoveThresholdPx: 6.0);
        monitor.AgentActing = true;
        var synth = new UIntPtr(SafetyMonitor.OpenDiveExtraInfo);

        Assert.Null(monitor.OnMouseEvent(100, 100, false, synth));
        Assert.Null(monitor.OnMouseEvent(500, 500, true, synth));
        Assert.Null(monitor.OnKeyDown((ushort)'A', synth, 1.0));
        Assert.False(monitor.Preempted);

        // Human micro-jitter (< 6 px) does not trip
        Assert.Null(monitor.OnMouseEvent(502, 502, false, UIntPtr.Zero));
        Assert.False(monitor.Preempted);

        // Deliberate human move preempts
        Assert.Equal("user_input", monitor.OnMouseEvent(540, 540, false, UIntPtr.Zero));
        Assert.True(monitor.Preempted);
    }
}
