using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using OpenDive.Core.Capture;
using OpenDive.Core.Coordinates;

namespace OpenDive.Windows.Native;

public sealed class CapturedFrame
{
    public required byte[] JpegBytes { get; init; }
    public required int Width { get; init; }
    public required int Height { get; init; }
    public required uint DisplayId { get; init; }
    public required double Scale { get; init; }
    public required byte[] LumaSample { get; init; }
}

/// <summary>
/// Captures desktop monitors or specific windows strictly in memory (zero disk writes).
/// </summary>
public sealed class WindowsScreenCapturer
{
    private static readonly ImageCodecInfo? JpegCodec = ImageCodecInfo
        .GetImageEncoders()
        .FirstOrDefault(c => c.FormatID == ImageFormat.Jpeg.Guid);

    public CapturedFrame? CaptureDisplay(DisplayBounds display, int maxWidth = 1440, long jpegQuality = 78L)
    {
        if (display.WidthPx <= 0 || display.HeightPx <= 0)
            return null;

        using var rawBmp = new Bitmap(display.WidthPx, display.HeightPx, PixelFormat.Format24bppRgb);
        using (var g = Graphics.FromImage(rawBmp))
        {
            g.CopyFromScreen(display.LeftPx, display.TopPx, 0, 0, new Size(display.WidthPx, display.HeightPx), CopyPixelOperation.SourceCopy);
        }

        return EncodeScaled(rawBmp, display.Id, display.Scale, maxWidth, jpegQuality);
    }

    public CapturedFrame? CaptureWindow(IntPtr hwnd, int maxWidth = 1440, long jpegQuality = 82L)
    {
        if (hwnd == IntPtr.Zero || Win32Interop.IsIconic(hwnd))
            return null;
        if (!Win32Interop.GetWindowRect(hwnd, out var rect))
            return null;
        int w = rect.Right - rect.Left;
        int h = rect.Bottom - rect.Top;
        if (w <= 0 || h <= 0)
            return null;

        using var bmp = new Bitmap(w, h, PixelFormat.Format32bppArgb);
        using (var g = Graphics.FromImage(bmp))
        {
            IntPtr hdc = g.GetHdc();
            try
            {
                if (!Win32Interop.PrintWindow(hwnd, hdc, Win32Interop.PW_RENDERFULLCONTENT))
                {
                    IntPtr screenDc = Win32Interop.GetDC(IntPtr.Zero);
                    try
                    {
                        Win32Interop.BitBlt(hdc, 0, 0, w, h, screenDc, rect.Left, rect.Top, Win32Interop.SRCCOPY | Win32Interop.CAPTUREBLT);
                    }
                    finally
                    {
                        Win32Interop.ReleaseDC(IntPtr.Zero, screenDc);
                    }
                }
            }
            finally
            {
                g.ReleaseHdc(hdc);
            }
        }

        return EncodeScaled(bmp, 0, 1.0, maxWidth, jpegQuality);
    }

    private static CapturedFrame EncodeScaled(Bitmap src, uint displayId, double scale, int maxWidth, long jpegQuality)
    {
        int outW = src.Width;
        int outH = src.Height;
        Bitmap target = src;
        Bitmap? resized = null;

        if (src.Width > maxWidth)
        {
            outW = maxWidth;
            outH = Math.Max(1, (int)Math.Round(src.Height * (double)maxWidth / src.Width));
            resized = new Bitmap(outW, outH, PixelFormat.Format24bppRgb);
            using var g = Graphics.FromImage(resized);
            g.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.Bilinear;
            g.DrawImage(src, 0, 0, outW, outH);
            target = resized;
        }

        try
        {
            byte[] luma = ComputeLumaSignature(target, 32, 18);
            using var ms = new MemoryStream(65536);
            if (JpegCodec is not null)
            {
                using var eps = new EncoderParameters(1);
                eps.Param[0] = new EncoderParameter(Encoder.Quality, jpegQuality);
                target.Save(ms, JpegCodec, eps);
            }
            else
            {
                target.Save(ms, ImageFormat.Jpeg);
            }

            return new CapturedFrame
            {
                JpegBytes = ms.ToArray(),
                Width = outW,
                Height = outH,
                DisplayId = displayId,
                Scale = scale,
                LumaSample = luma
            };
        }
        finally
        {
            resized?.Dispose();
        }
    }

    private static byte[] ComputeLumaSignature(Bitmap bmp, int cols, int rows)
    {
        var sig = new byte[cols * rows];
        int stepX = Math.Max(1, bmp.Width / cols);
        int stepY = Math.Max(1, bmp.Height / rows);
        int idx = 0;
        for (int r = 0; r < rows; r++)
        {
            int py = Math.Min(bmp.Height - 1, r * stepY);
            for (int c = 0; c < cols; c++)
            {
                int px = Math.Min(bmp.Width - 1, c * stepX);
                Color p = bmp.GetPixel(px, py);
                sig[idx++] = (byte)((p.R * 30 + p.G * 59 + p.B * 11) / 100);
            }
        }
        return sig;
    }
}
