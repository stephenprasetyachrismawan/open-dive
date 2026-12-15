using System;
using System.Collections.Generic;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OpenDive.Windows.Native;

namespace OpenDive.Windows.UI;

/// <summary>
/// Pure-C# visual Share Window picker showing live PrintWindow thumbnails of open Windows apps.
/// </summary>
public sealed class WindowPickerWindow : Window
{
    public WindowCandidate? SelectedWindow { get; private set; }

    public WindowPickerWindow(IReadOnlyList<(WindowCandidate Window, byte[]? ThumbnailJpeg)> windows)
    {
        Title = "Share Window — Pick an open window";
        Width = 720;
        Height = 480;
        Background = OverlayWindow.ParseBrush("#FF0F172A", Colors.Black);
        Foreground = Brushes.White;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;

        var root = new DockPanel { Margin = new Thickness(14) };
        var header = new TextBlock
        {
            Text = "Select a window to attach as a read-only snapshot to your next question:",
            FontSize = 13.5,
            FontWeight = FontWeights.SemiBold,
            Margin = new Thickness(0, 0, 0, 12)
        };
        DockPanel.SetDock(header, Dock.Top);
        root.Children.Add(header);

        var wrap = new WrapPanel { ItemWidth = 212, ItemHeight = 162 };
        foreach (var (win, thumbBytes) in windows)
        {
            var cardStack = new StackPanel { Margin = new Thickness(8) };
            var img = new Image
            {
                Width = 188,
                Height = 104,
                Stretch = Stretch.Uniform,
                Source = DecodeThumbnail(thumbBytes)
            };
            cardStack.Children.Add(new Border
            {
                Child = img,
                Background = OverlayWindow.ParseBrush("#FF1E293B", Colors.Black),
                CornerRadius = new CornerRadius(6),
                ClipToBounds = true,
                Margin = new Thickness(0, 0, 0, 6)
            });
            cardStack.Children.Add(new TextBlock
            {
                Text = win.Title,
                FontSize = 12,
                FontWeight = FontWeights.SemiBold,
                Foreground = Brushes.White,
                TextTrimming = TextTrimming.CharacterEllipsis
            });
            cardStack.Children.Add(new TextBlock
            {
                Text = $"{win.ProcessName} · {win.Width}×{win.Height}",
                FontSize = 10.5,
                Foreground = Brushes.LightGray,
                TextTrimming = TextTrimming.CharacterEllipsis
            });

            var card = new Border
            {
                Child = cardStack,
                Margin = new Thickness(6),
                CornerRadius = new CornerRadius(10),
                Background = OverlayWindow.ParseBrush("#FF162033", Colors.DarkSlateGray),
                BorderBrush = OverlayWindow.ParseBrush("#FF334155", Colors.SlateGray),
                BorderThickness = new Thickness(1),
                Cursor = Cursors.Hand
            };
            card.MouseEnter += (_, _) => card.BorderBrush = OverlayWindow.ParseBrush("#FF06B6D4", Colors.Cyan);
            card.MouseLeave += (_, _) => card.BorderBrush = OverlayWindow.ParseBrush("#FF334155", Colors.SlateGray);
            card.MouseLeftButtonUp += (_, _) =>
            {
                SelectedWindow = win;
                DialogResult = true;
                Close();
            };
            wrap.Children.Add(card);
        }

        var scroller = new ScrollViewer
        {
            Content = wrap,
            VerticalScrollBarVisibility = ScrollBarVisibility.Auto
        };
        root.Children.Add(scroller);
        Content = root;
    }

    private static BitmapImage? DecodeThumbnail(byte[]? jpeg)
    {
        if (jpeg is null || jpeg.Length == 0)
            return null;
        try
        {
            var bmp = new BitmapImage();
            using var ms = new MemoryStream(jpeg);
            bmp.BeginInit();
            bmp.CacheOption = BitmapCacheOption.OnLoad;
            bmp.StreamSource = ms;
            bmp.EndInit();
            bmp.Freeze();
            return bmp;
        }
        catch
        {
            return null;
        }
    }
}
