using System;
using System.Collections.Generic;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Interop;
using System.Windows.Media;
using System.Windows.Threading;
using OpenDive.Core.Coordinates;
using OpenDive.Core.Overlay;
using OpenDive.Core.Protocol;
using OpenDive.Windows.Native;

namespace OpenDive.Windows.UI;

/// <summary>
/// Full-virtual-desktop transparent click-through WPF overlay excluded from capture (WDA_EXCLUDEFROMCAPTURE).
/// Renders the 7-state Skydive orb/companion, trail, click ripples, spotlight dimming,
/// numbered step badges, screen annotations, and a live countdown confirmation pill.
/// </summary>
public sealed class OverlayWindow : Window
{
    private readonly CompanionAnimator _animator = new();
    private readonly OverlayCanvas _canvas;
    private readonly StackPanel _pillHost;
    private readonly Border _stopPill;
    private readonly Border _confirmPill;
    private readonly Border _confirmProgressFill;
    private readonly TextBlock _confirmTitle;
    private readonly TextBlock _confirmReason;
    private readonly Button _cancelBtn;
    private readonly TextBlock _bubbleText;
    private readonly Border _bubbleCard;
    private readonly DispatcherTimer _hitTestTimer;
    private readonly List<ScreenAnnotation> _annotations = [];

    private OverlayTheme _theme = new();
    private ConfirmationCountdown? _countdown;
    private DateTimeOffset _lastTick = DateTimeOffset.UtcNow;
    private DateTimeOffset _bubbleExpiresAt = DateTimeOffset.MinValue;
    private VirtualDesktopBounds _virtualDesktop;
    private double _dpiScale = 1.0;
    private bool _clickThrough = true;

    public CompanionAnimator Animator => _animator;
    public event Action? StopClicked;
    public event Action<string, bool>? ConfirmResponded;

    public OverlayWindow()
    {
        Title = "OpenDive Overlay";
        WindowStyle = WindowStyle.None;
        AllowsTransparency = true;
        Background = Brushes.Transparent;
        Topmost = true;
        ShowInTaskbar = false;
        ShowActivated = false;
        ResizeMode = ResizeMode.NoResize;

        UpdateDesktopGeometry();

        var root = new Grid();
        _canvas = new OverlayCanvas(_animator, _annotations, () => _theme, () => new Size(Width, Height));
        root.Children.Add(_canvas);

        // Floating speech bubble near companion
        _bubbleText = new TextBlock
        {
            TextWrapping = TextWrapping.Wrap,
            MaxWidth = 260,
            FontSize = 13,
            Foreground = Brushes.White
        };
        _bubbleCard = new Border
        {
            Child = _bubbleText,
            Padding = new Thickness(12, 8, 12, 8),
            CornerRadius = new CornerRadius(12),
            Background = ParseBrush("#E6101828", Colors.MidnightBlue),
            BorderBrush = ParseBrush("#8006B6D4", Colors.Cyan),
            BorderThickness = new Thickness(1),
            HorizontalAlignment = HorizontalAlignment.Left,
            VerticalAlignment = VerticalAlignment.Top,
            Visibility = Visibility.Collapsed,
            IsHitTestVisible = false
        };
        root.Children.Add(_bubbleCard);

        // Interactive pill container (hit-tested dynamically)
        _pillHost = new StackPanel
        {
            Orientation = Orientation.Vertical,
            HorizontalAlignment = HorizontalAlignment.Center,
            VerticalAlignment = VerticalAlignment.Bottom,
            Margin = new Thickness(0, 0, 0, 36)
        };

        var stopBtn = new Button
        {
            Content = "■ Stop (Esc×2)",
            Padding = new Thickness(12, 5, 12, 5),
            Background = ParseBrush("#E6DC2626", Colors.Crimson),
            Foreground = Brushes.White,
            BorderThickness = new Thickness(0),
            Cursor = System.Windows.Input.Cursors.Hand
        };
        stopBtn.Click += (_, _) => StopClicked?.Invoke();
        _stopPill = new Border
        {
            Child = stopBtn,
            CornerRadius = new CornerRadius(16),
            ClipToBounds = true,
            HorizontalAlignment = HorizontalAlignment.Center,
            Visibility = Visibility.Collapsed
        };

        _confirmTitle = new TextBlock { FontWeight = FontWeights.SemiBold, FontSize = 13, Foreground = Brushes.White };
        _confirmReason = new TextBlock { FontSize = 11.5, Foreground = Brushes.LightGray, Margin = new Thickness(0, 2, 0, 8), TextWrapping = TextWrapping.Wrap, MaxWidth = 340 };

        _confirmProgressFill = new Border
        {
            Height = 3,
            CornerRadius = new CornerRadius(2),
            Background = ParseBrush("#FFF59E0B", Colors.Orange),
            HorizontalAlignment = HorizontalAlignment.Left,
            Width = 320,
            Margin = new Thickness(0, 0, 0, 8)
        };

        _cancelBtn = new Button { Content = "Cancel (30s)", Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(0, 0, 8, 0), Background = ParseBrush("#FF334155", Colors.SlateGray), Foreground = Brushes.White, BorderThickness = new Thickness(0) };
        var allowBtn = new Button { Content = "Allow once", Padding = new Thickness(10, 4, 10, 4), Margin = new Thickness(0, 0, 6, 0), Background = ParseBrush("#FF06B6D4", Colors.Cyan), Foreground = Brushes.Black, FontWeight = FontWeights.SemiBold, BorderThickness = new Thickness(0) };
        var nowBtn = new Button { Content = "Now", Padding = new Thickness(10, 4, 10, 4), Background = ParseBrush("#FF10B981", Colors.MediumSeaGreen), Foreground = Brushes.Black, FontWeight = FontWeights.SemiBold, BorderThickness = new Thickness(0) };
        _cancelBtn.Click += (_, _) => RespondConfirm(false);
        allowBtn.Click += (_, _) => RespondConfirm(true);
        nowBtn.Click += (_, _) => RespondConfirm(true);

        var btnRow = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right };
        btnRow.Children.Add(_cancelBtn);
        btnRow.Children.Add(allowBtn);
        btnRow.Children.Add(nowBtn);

        var confirmStack = new StackPanel();
        confirmStack.Children.Add(_confirmProgressFill);
        confirmStack.Children.Add(_confirmTitle);
        confirmStack.Children.Add(_confirmReason);
        confirmStack.Children.Add(btnRow);

        _confirmPill = new Border
        {
            Child = confirmStack,
            Padding = new Thickness(14, 10, 14, 10),
            CornerRadius = new CornerRadius(14),
            Background = ParseBrush("#F20F172A", Colors.Black),
            BorderBrush = ParseBrush("#FFF59E0B", Colors.Orange),
            BorderThickness = new Thickness(1.5),
            Margin = new Thickness(0, 0, 0, 10),
            Visibility = Visibility.Collapsed
        };

        _pillHost.Children.Add(_confirmPill);
        _pillHost.Children.Add(_stopPill);
        root.Children.Add(_pillHost);

        Content = root;

        CompositionTarget.Rendering += OnRenderTick;
        _hitTestTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(40) };
        _hitTestTimer.Tick += (_, _) => UpdateClickThroughHitTest();
        _hitTestTimer.Start();
    }

    public void UpdateDesktopGeometry()
    {
        _virtualDesktop = Win32Interop.GetVirtualDesktop();
        Left = _virtualDesktop.LeftPx / _dpiScale;
        Top = _virtualDesktop.TopPx / _dpiScale;
        Width = _virtualDesktop.WidthPx / _dpiScale;
        Height = _virtualDesktop.HeightPx / _dpiScale;
        _animator.SetImmediate(Width * 0.5, Height * 0.5);
    }

    protected override void OnSourceInitialized(EventArgs e)
    {
        base.OnSourceInitialized(e);
        IntPtr hwnd = new WindowInteropHelper(this).Handle;
        var src = HwndSource.FromHwnd(hwnd);
        if (src?.CompositionTarget is not null)
        {
            _dpiScale = src.CompositionTarget.TransformToDevice.M11;
            UpdateDesktopGeometry();
        }
        int exStyle = Win32Interop.GetWindowLongW(hwnd, Win32Interop.GWL_EXSTYLE);
        exStyle |= Win32Interop.WS_EX_LAYERED | Win32Interop.WS_EX_TRANSPARENT | Win32Interop.WS_EX_TOOLWINDOW | Win32Interop.WS_EX_NOACTIVATE;
        Win32Interop.SetWindowLongW(hwnd, Win32Interop.GWL_EXSTYLE, exStyle);
        Win32Interop.SetWindowDisplayAffinity(hwnd, Win32Interop.WDA_EXCLUDEFROMCAPTURE);
    }

    public void ApplyTheme(OverlayTheme theme)
    {
        _theme = theme.Clone();
        _bubbleCard.Background = ParseBrush(_theme.Background, Colors.MidnightBlue);
        _bubbleCard.BorderBrush = ParseBrush(_theme.Accent, Colors.Cyan);
        _bubbleText.Foreground = ParseBrush(_theme.Foreground, Colors.White);
        _bubbleText.FontSize = _theme.FontSize;
        _bubbleCard.Opacity = _theme.Opacity;
        _canvas.InvalidateVisual();
    }

    public void SetStateLabel(string label)
    {
        var st = CompanionStateExtensions.ParseLabel(label);
        _animator.State = st;
        bool busy = st is CompanionState.Thinking or CompanionState.Working or CompanionState.Waiting or CompanionState.Listening;
        _stopPill.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
    }

    public void ShowBubble(string text, int durationMs = 5000)
    {
        if (string.IsNullOrWhiteSpace(text))
        {
            _bubbleCard.Visibility = Visibility.Collapsed;
            return;
        }
        _bubbleText.Text = text;
        _bubbleExpiresAt = DateTimeOffset.UtcNow.AddMilliseconds(durationMs);
        _bubbleCard.Visibility = Visibility.Visible;
    }

    public void AddAnnotation(AnnotatePayload payload)
    {
        double lx = payload.X - _virtualDesktop.LeftPx;
        double ly = payload.Y - _virtualDesktop.TopPx;
        _annotations.Add(new ScreenAnnotation
        {
            Id = payload.Id,
            Shape = payload.Shape,
            X = lx / _dpiScale,
            Y = ly / _dpiScale,
            Width = payload.Width / _dpiScale,
            Height = payload.Height / _dpiScale,
            Text = payload.Text,
            Color = payload.Color ?? _theme.Accent,
            StepNumber = payload.Step,
            ExpiresAt = DateTimeOffset.UtcNow.AddMilliseconds(payload.TtlMs <= 0 ? 8000 : payload.TtlMs)
        });
        _canvas.InvalidateVisual();
    }

    public void ClearAnnotations()
    {
        _annotations.Clear();
        _canvas.InvalidateVisual();
    }

    public void ShowConfirmation(ConfirmRequestPayload req)
    {
        _countdown = new ConfirmationCountdown(req.ConfirmId, req.TimeoutS > 0 ? req.TimeoutS : 30.0);
        _confirmTitle.Text = $"Confirm: {req.Command}";
        _confirmReason.Text = req.Reason;
        _cancelBtn.Content = $"Cancel ({_countdown.RemainingWholeSeconds}s)";
        _confirmProgressFill.Width = 320;
        _confirmPill.Visibility = Visibility.Visible;
        if (req.X.HasValue && req.Y.HasValue)
            _animator.MoveTo((req.X.Value - _virtualDesktop.LeftPx) / _dpiScale, (req.Y.Value - _virtualDesktop.TopPx) / _dpiScale);
    }

    private void RespondConfirm(bool approved)
    {
        var id = _countdown?.ConfirmId;
        _countdown = null;
        _confirmPill.Visibility = Visibility.Collapsed;
        if (!string.IsNullOrEmpty(id))
            ConfirmResponded?.Invoke(id, approved);
    }

    private void OnRenderTick(object? sender, EventArgs e)
    {
        var now = DateTimeOffset.UtcNow;
        double dt = (now - _lastTick).TotalSeconds;
        _lastTick = now;

        _animator.Step(dt);
        _annotations.RemoveAll(a => a.ExpiresAt <= now);

        if (_countdown is not null)
        {
            bool expired = _countdown.Tick(dt);
            _confirmProgressFill.Width = Math.Max(0.0, 320.0 * _countdown.Progress);
            _cancelBtn.Content = $"Cancel ({_countdown.RemainingWholeSeconds}s)";
            if (expired)
                RespondConfirm(false);
        }

        if (_bubbleCard.Visibility == Visibility.Visible)
        {
            if (now >= _bubbleExpiresAt)
            {
                _bubbleCard.Visibility = Visibility.Collapsed;
            }
            else
            {
                double bx = Math.Clamp(_animator.X + 24, 16, Math.Max(16, Width - 290));
                double by = Math.Clamp(_animator.Y - 12, 16, Math.Max(16, Height - 100));
                _bubbleCard.Margin = new Thickness(bx, by, 0, 0);
            }
        }
        _canvas.InvalidateVisual();
    }

    private void UpdateClickThroughHitTest()
    {
        bool anyPillVisible = _stopPill.Visibility == Visibility.Visible || _confirmPill.Visibility == Visibility.Visible;
        if (!anyPillVisible)
        {
            SetClickThrough(true);
            return;
        }
        if (!Win32Interop.GetCursorPos(out var pt))
            return;

        var screenPt = new Point(pt.X, pt.Y);
        bool overPill = IsPointOverElement(_stopPill, screenPt) || IsPointOverElement(_confirmPill, screenPt);
        SetClickThrough(!overPill);
    }

    private static bool IsPointOverElement(FrameworkElement el, Point screenPt)
    {
        if (el.Visibility != Visibility.Visible || el.ActualWidth <= 0)
            return false;
        try
        {
            var topLeft = el.PointToScreen(new Point(0, 0));
            var botRight = el.PointToScreen(new Point(el.ActualWidth, el.ActualHeight));
            return screenPt.X >= topLeft.X && screenPt.X <= botRight.X &&
                   screenPt.Y >= topLeft.Y && screenPt.Y <= botRight.Y;
        }
        catch
        {
            return false;
        }
    }

    private void SetClickThrough(bool transparent)
    {
        if (_clickThrough == transparent)
            return;
        _clickThrough = transparent;
        IntPtr hwnd = new WindowInteropHelper(this).Handle;
        if (hwnd == IntPtr.Zero) return;
        int exStyle = Win32Interop.GetWindowLongW(hwnd, Win32Interop.GWL_EXSTYLE);
        if (transparent)
            exStyle |= Win32Interop.WS_EX_TRANSPARENT;
        else
            exStyle &= ~Win32Interop.WS_EX_TRANSPARENT;
        Win32Interop.SetWindowLongW(hwnd, Win32Interop.GWL_EXSTYLE, exStyle);
    }

    internal static SolidColorBrush ParseBrush(string? hex, Color fallback)
    {
        if (!string.IsNullOrWhiteSpace(hex) && hex.StartsWith('#'))
        {
            try
            {
                string raw = hex[1..];
                if (raw.Length == 6 && uint.TryParse(raw, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out uint rgb))
                {
                    return new SolidColorBrush(Color.FromRgb((byte)((rgb >> 16) & 0xFF), (byte)((rgb >> 8) & 0xFF), (byte)(rgb & 0xFF)));
                }
                if (raw.Length == 8 && uint.TryParse(raw, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out uint argb))
                {
                    return new SolidColorBrush(Color.FromArgb((byte)((argb >> 24) & 0xFF), (byte)((argb >> 16) & 0xFF), (byte)((argb >> 8) & 0xFF), (byte)(argb & 0xFF)));
                }
            }
            catch { }
        }
        return new SolidColorBrush(fallback);
    }

    protected override void OnClosed(EventArgs e)
    {
        CompositionTarget.Rendering -= OnRenderTick;
        _hitTestTimer.Stop();
        base.OnClosed(e);
    }

    private sealed class OverlayCanvas : FrameworkElement
    {
        private readonly CompanionAnimator _anim;
        private readonly List<ScreenAnnotation> _anns;
        private readonly Func<OverlayTheme> _themeGetter;
        private readonly Func<Size> _sizeGetter;

        public OverlayCanvas(
            CompanionAnimator anim,
            List<ScreenAnnotation> anns,
            Func<OverlayTheme> themeGetter,
            Func<Size> sizeGetter)
        {
            _anim = anim;
            _anns = anns;
            _themeGetter = themeGetter;
            _sizeGetter = sizeGetter;
            IsHitTestVisible = false;
        }

        protected override void OnRender(DrawingContext dc)
        {
            var theme = _themeGetter();
            var canvasSize = _sizeGetter();

            // 1. Annotations (spotlight, circle, box, arrow, text) + numbered teaching badges
            foreach (var ann in _anns)
            {
                var brush = ParseBrush(ann.Color, Colors.Cyan);
                var pen = new Pen(brush, 2.5);
                var rect = new Rect(ann.X, ann.Y, Math.Max(12, ann.Width), Math.Max(12, ann.Height));

                if (ann.Shape == "spotlight")
                {
                    var outer = new RectangleGeometry(new Rect(0, 0, Math.Max(1, canvasSize.Width), Math.Max(1, canvasSize.Height)));
                    var cutout = new RectangleGeometry(rect, 10, 10);
                    var dimmed = new CombinedGeometry(GeometryCombineMode.Exclude, outer, cutout);
                    dc.DrawGeometry(ParseBrush("#88080E1A", Color.FromArgb(136, 8, 14, 26)), null, dimmed);
                    dc.DrawRoundedRectangle(null, new Pen(brush, 3.0), rect, 10, 10);
                }
                else if (ann.Shape == "circle")
                {
                    dc.DrawEllipse(null, pen, new Point(rect.X + rect.Width / 2, rect.Y + rect.Height / 2), rect.Width / 2, rect.Height / 2);
                }
                else if (ann.Shape == "box")
                {
                    dc.DrawRoundedRectangle(null, pen, rect, 6, 6);
                }
                else if (ann.Shape == "arrow")
                {
                    dc.DrawLine(pen, new Point(rect.X, rect.Y), new Point(rect.Right, rect.Bottom));
                    dc.DrawEllipse(brush, null, new Point(rect.Right, rect.Bottom), 5, 5);
                }

                if (ann.StepNumber is int step && step > 0)
                {
                    var badgeCenter = new Point(Math.Max(14, rect.X - 6), Math.Max(14, rect.Y - 6));
                    dc.DrawEllipse(brush, new Pen(Brushes.White, 1.5), badgeCenter, 12, 12);
                    var stepText = new FormattedText(
                        step.ToString(CultureInfo.InvariantCulture),
                        CultureInfo.CurrentUICulture,
                        FlowDirection.LeftToRight,
                        new Typeface("Segoe UI Bold"),
                        12,
                        Brushes.Black,
                        1.0);
                    dc.DrawText(stepText, new Point(badgeCenter.X - stepText.Width / 2, badgeCenter.Y - stepText.Height / 2));
                }

                if (!string.IsNullOrWhiteSpace(ann.Text))
                {
                    var ft = new FormattedText(
                        ann.Text,
                        CultureInfo.CurrentUICulture,
                        FlowDirection.LeftToRight,
                        new Typeface("Segoe UI"),
                        theme.FontSize,
                        ParseBrush(theme.Foreground, Colors.White),
                        1.0);
                    double labelX = ann.StepNumber is > 0 ? rect.X + 14 : rect.X;
                    var pill = new Rect(labelX, Math.Max(4, rect.Y - ft.Height - 10), ft.Width + 12, ft.Height + 6);
                    dc.DrawRoundedRectangle(ParseBrush(theme.Background, Colors.MidnightBlue), new Pen(brush, 1), pill, 6, 6);
                    dc.DrawText(ft, new Point(pill.X + 6, pill.Y + 3));
                }
            }

            // 2. Trail dots
            foreach (var dot in _anim.Trail)
            {
                var c = ParseBrush(theme.Accent, Colors.Cyan).Color;
                var b = new SolidColorBrush(Color.FromArgb((byte)(dot.Alpha * 255), c.R, c.G, c.B));
                dc.DrawEllipse(b, null, new Point(dot.X, dot.Y), dot.Size / 2, dot.Size / 2);
            }

            // 3. Click ripple
            if (_anim.Ripple is { } r)
            {
                var c = ParseBrush(theme.Accent, Colors.Cyan).Color;
                var pen = new Pen(new SolidColorBrush(Color.FromArgb((byte)(r.Opacity * 255), c.R, c.G, c.B)), 2.0);
                dc.DrawEllipse(null, pen, new Point(r.X, r.Y), 14 * r.Scale, 14 * r.Scale);
            }

            // 4. 7-state Skydive orb companion
            var orbColor = _anim.State switch
            {
                CompanionState.Paused or CompanionState.Waiting => Color.FromRgb(245, 158, 11),
                CompanionState.Error => Color.FromRgb(239, 68, 68),
                CompanionState.Done => Color.FromRgb(16, 185, 129),
                _ => ParseBrush(theme.Accent, Colors.Cyan).Color
            };

            double radius = 13.0 + _anim.Breath * 1.1;
            if (_anim.State == CompanionState.Listening)
            {
                double ringR = radius + 6 + _anim.MicLevel * 22;
                dc.DrawEllipse(null, new Pen(new SolidColorBrush(Color.FromArgb(110, orbColor.R, orbColor.G, orbColor.B)), 2),
                    new Point(_anim.X, _anim.Y), ringR, ringR);
            }

            var fill = new RadialGradientBrush(Colors.White, orbColor);
            dc.DrawEllipse(fill, new Pen(Brushes.White, 1.5), new Point(_anim.X, _anim.Y), radius, radius);
        }
    }
}
