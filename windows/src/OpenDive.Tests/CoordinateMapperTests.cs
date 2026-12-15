using OpenDive.Core.Coordinates;
using Xunit;

namespace OpenDive.Tests;

public class CoordinateMapperTests
{
    [Fact]
    public void PrimaryDisplay_MapsEdgesCleanly()
    {
        var primary = new DisplayBounds(0, 0, 0, 1920, 1080, 1.0, true);
        var vd = new VirtualDesktopBounds(0, 0, 1920, 1080);
        var mapper = new CoordinateMapper(primary, vd, 1280, 720);

        Assert.Equal((0, 0), mapper.FrameToScreenPixels(0, 0));
        Assert.Equal((1919, 1079), mapper.FrameToScreenPixels(1280, 720));
        Assert.Equal((0, 0), mapper.FrameToSendInputAbsolute(0, 0));
        Assert.Equal((65535, 65535), mapper.FrameToSendInputAbsolute(1280, 720));
    }

    [Fact]
    public void MultiMonitor_NegativeLeftOrigin_MapsToVirtualDesktop()
    {
        // Left secondary monitor [-1920..0), primary [0..2560) => total width 4480
        var secondary = new DisplayBounds(1, -1920, 0, 1920, 1080, 1.5, false);
        var vd = new VirtualDesktopBounds(-1920, 0, 4480, 1440);
        var mapper = new CoordinateMapper(secondary, vd, 1280, 720);

        var (sx, sy) = mapper.FrameToScreenPixels(0, 0);
        Assert.Equal(-1920, sx);
        Assert.Equal(0, sy);

        var (ax, ay) = mapper.ScreenPixelsToSendInputAbsolute(-1920, 0);
        Assert.Equal(0, ax);
        Assert.Equal(0, ay);

        var (centerSx, _) = mapper.FrameToScreenPixels(640, 360);
        Assert.Equal(-960, centerSx);
    }

    [Fact]
    public void OverlayDip_AccountsForDpiScale()
    {
        var primary = new DisplayBounds(0, 0, 0, 3840, 2160, 2.0, true);
        var vd = new VirtualDesktopBounds(0, 0, 3840, 2160);
        var mapper = new CoordinateMapper(primary, vd, 1920, 1080);

        var (dx, dy) = mapper.FrameToOverlayDip(960, 540, 2.0);
        Assert.Equal(960.0, dx, 1);
        Assert.Equal(540.0, dy, 1);
    }
}
