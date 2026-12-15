namespace OpenDive.Core.Coordinates;

/// <summary>
/// Maps captured image coordinates (0..frameWidth, 0..frameHeight) across single or multi-monitor
/// Windows virtual desktops (including negative left/top coordinates and per-monitor DPI)
/// into physical screen pixels and Win32 SendInput MOUSEEVENTF_VIRTUALDESK (0..65535) units.
/// </summary>
public sealed class CoordinateMapper
{
    public DisplayBounds CaptureDisplay { get; }
    public VirtualDesktopBounds VirtualDesktop { get; }
    public int FrameWidth { get; }
    public int FrameHeight { get; }

    public CoordinateMapper(
        DisplayBounds captureDisplay,
        VirtualDesktopBounds virtualDesktop,
        int frameWidth,
        int frameHeight)
    {
        if (frameWidth <= 0 || frameHeight <= 0)
            throw new ArgumentOutOfRangeException(nameof(frameWidth), "Frame dimensions must be positive");
        if (virtualDesktop.WidthPx <= 0 || virtualDesktop.HeightPx <= 0)
            throw new ArgumentOutOfRangeException(nameof(virtualDesktop), "Virtual desktop dimensions must be positive");

        CaptureDisplay = captureDisplay;
        VirtualDesktop = virtualDesktop;
        FrameWidth = frameWidth;
        FrameHeight = frameHeight;
    }

    public (int ScreenX, int ScreenY) FrameToScreenPixels(double frameX, double frameY)
    {
        double clampedX = Math.Clamp(frameX, 0.0, FrameWidth);
        double clampedY = Math.Clamp(frameY, 0.0, FrameHeight);

        double sx = CaptureDisplay.LeftPx + (clampedX / FrameWidth) * CaptureDisplay.WidthPx;
        double sy = CaptureDisplay.TopPx + (clampedY / FrameHeight) * CaptureDisplay.HeightPx;

        int maxX = CaptureDisplay.RightPx - 1;
        int maxY = CaptureDisplay.BottomPx - 1;
        return (
            Math.Clamp((int)Math.Round(sx), CaptureDisplay.LeftPx, Math.Max(CaptureDisplay.LeftPx, maxX)),
            Math.Clamp((int)Math.Round(sy), CaptureDisplay.TopPx, Math.Max(CaptureDisplay.TopPx, maxY))
        );
    }

    /// <summary>
    /// Converts physical screen pixels into Win32 normalized virtual desktop coordinates (0..65535)
    /// for SendInput with MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK.
    /// </summary>
    public (int AbsX, int AbsY) ScreenPixelsToSendInputAbsolute(int screenX, int screenY)
    {
        double relX = (screenX - VirtualDesktop.LeftPx) * 65535.0 / Math.Max(1, VirtualDesktop.WidthPx - 1);
        double relY = (screenY - VirtualDesktop.TopPx) * 65535.0 / Math.Max(1, VirtualDesktop.HeightPx - 1);
        return (
            Math.Clamp((int)Math.Round(relX), 0, 65535),
            Math.Clamp((int)Math.Round(relY), 0, 65535)
        );
    }

    public (int AbsX, int AbsY) FrameToSendInputAbsolute(double frameX, double frameY)
    {
        var (sx, sy) = FrameToScreenPixels(frameX, frameY);
        return ScreenPixelsToSendInputAbsolute(sx, sy);
    }

    public (double DipX, double DipY) FrameToOverlayDip(double frameX, double frameY, double overlayDpiScale = 1.0)
    {
        var (sx, sy) = FrameToScreenPixels(frameX, frameY);
        double scale = Math.Max(0.25, overlayDpiScale);
        return ((sx - VirtualDesktop.LeftPx) / scale, (sy - VirtualDesktop.TopPx) / scale);
    }
}
