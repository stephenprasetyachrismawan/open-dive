using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Shapes;
using OpenDive.Core.Protocol;
using OpenDive.Core.Settings;
using OpenDive.Windows.Client;

namespace OpenDive.Windows.UI;

/// <summary>
/// Pure-C# floating glass command capsule inspired by OpenAI Skydive / OpenSkydive / Freefall.
/// </summary>
public sealed class FloatingPanelWindow : Window
{
    private readonly SessionController _controller;
    private readonly TextBox _inputBox;
    private readonly ComboBox _modeBox;
    private readonly ComboBox _profileBox;
    private readonly CheckBox _liveToggle;
    private readonly TextBlock _statusLabel;
    private readonly StackPanel _tasksPanel;
    private readonly Ellipse _orbDot;
    private readonly Button _stopBtn;
    private readonly Border _sharedChip;
    private readonly TextBlock _sharedChipLabel;

    private IntPtr _sharedHwnd = IntPtr.Zero;

    public event Action? SettingsRequested;

    public FloatingPanelWindow(SessionController controller)
    {
        _controller = controller;
        Title = "OpenDive";
        Width = 480;
        SizeToContent = SizeToContent.Height;
        WindowStyle = WindowStyle.None;
        AllowsTransparency = true;
        Background = Brushes.Transparent;
        Topmost = true;
        ShowInTaskbar = false;
        WindowStartupLocation = WindowStartupLocation.Manual;
        Left = Math.Max(40, (SystemParameters.PrimaryScreenWidth - Width) / 2);
        Top = 64;

        var outer = new Border
        {
            CornerRadius = new CornerRadius(18),
            Background = OverlayWindow.ParseBrush("#EC0F172A", Colors.Black),
            BorderBrush = OverlayWindow.ParseBrush("#6606B6D4", Colors.Cyan),
            BorderThickness = new Thickness(1.2),
            Padding = new Thickness(14, 12, 14, 12),
            Margin = new Thickness(6)
        };

        var root = new StackPanel { Orientation = Orientation.Vertical };

        // Top bar: draggable header, orb dot, live toggle, window picker, settings, hide
        var header = new DockPanel { LastChildFill = true, Margin = new Thickness(0, 0, 0, 8) };
        header.MouseLeftButtonDown += (_, e) => { if (e.ButtonState == MouseButtonState.Pressed) DragMove(); };

        _orbDot = new Ellipse { Width = 12, Height = 12, Fill = OverlayWindow.ParseBrush("#FF06B6D4", Colors.Cyan), Margin = new Thickness(0, 0, 8, 0), VerticalAlignment = VerticalAlignment.Center };
        var title = new TextBlock { Text = "OpenDive", FontWeight = FontWeights.SemiBold, FontSize = 14, Foreground = Brushes.White, VerticalAlignment = VerticalAlignment.Center };
        _statusLabel = new TextBlock { Text = "Idle · Ctrl+Space", FontSize = 11.5, Foreground = Brushes.LightGray, Margin = new Thickness(8, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };

        var rightControls = new StackPanel { Orientation = Orientation.Horizontal };
        DockPanel.SetDock(rightControls, Dock.Right);

        _liveToggle = new CheckBox { Content = "Live", Foreground = Brushes.White, VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(0, 0, 10, 0) };
        _liveToggle.Checked += (_, _) => _ = _controller.ToggleLiveAsync(true);
        _liveToggle.Unchecked += (_, _) => _ = _controller.ToggleLiveAsync(false);

        _inputBox = new TextBox
        {
            Padding = new Thickness(10, 7, 10, 7),
            FontSize = 13,
            Background = OverlayWindow.ParseBrush("#FF1E293B", Colors.DarkSlateGray),
            Foreground = Brushes.White,
            BorderBrush = OverlayWindow.ParseBrush("#FF334155", Colors.Gray),
            CaretBrush = Brushes.Cyan
        };

        _sharedChipLabel = new TextBlock { FontSize = 11.5, Foreground = Brushes.White, VerticalAlignment = VerticalAlignment.Center };
        var clearShareBtn = new Button
        {
            Content = "×",
            Padding = new Thickness(6, 0, 4, 0),
            Background = Brushes.Transparent,
            Foreground = Brushes.LightGray,
            BorderThickness = new Thickness(0),
            Cursor = Cursors.Hand
        };
        clearShareBtn.Click += (_, _) => ClearSharedWindow();
        var chipRow = new StackPanel { Orientation = Orientation.Horizontal };
        chipRow.Children.Add(_sharedChipLabel);
        chipRow.Children.Add(clearShareBtn);
        _sharedChip = new Border
        {
            Child = chipRow,
            Padding = new Thickness(8, 3, 6, 3),
            Margin = new Thickness(0, 0, 0, 6),
            CornerRadius = new CornerRadius(10),
            Background = OverlayWindow.ParseBrush("#FF1E293B", Colors.DarkSlateGray),
            BorderBrush = OverlayWindow.ParseBrush("#FF06B6D4", Colors.Cyan),
            BorderThickness = new Thickness(1),
            HorizontalAlignment = HorizontalAlignment.Left,
            Visibility = Visibility.Collapsed
        };

        var shareBtn = MakeIconButton("Window", "Pick an open window to attach to your question");
        shareBtn.Click += (_, _) => OpenWindowPicker();

        var settingsBtn = MakeIconButton("⚙", "OpenDive Settings");
        settingsBtn.Click += (_, _) => SettingsRequested?.Invoke();

        var hideBtn = MakeIconButton("✕", "Hide panel (Ctrl+Space to reopen)");
        hideBtn.Click += (_, _) => Hide();

        rightControls.Children.Add(_liveToggle);
        rightControls.Children.Add(shareBtn);
        rightControls.Children.Add(settingsBtn);
        rightControls.Children.Add(hideBtn);

        var leftTitle = new StackPanel { Orientation = Orientation.Horizontal };
        leftTitle.Children.Add(_orbDot);
        leftTitle.Children.Add(title);
        leftTitle.Children.Add(_statusLabel);
        header.Children.Add(rightControls);
        header.Children.Add(leftTitle);
        root.Children.Add(header);
        root.Children.Add(_sharedChip);

        // Prompt input row
        var inputRow = new DockPanel { LastChildFill = true, Margin = new Thickness(0, 0, 0, 8) };
        var sendBtn = new Button
        {
            Content = "Run",
            Padding = new Thickness(12, 6, 12, 6),
            Margin = new Thickness(6, 0, 0, 0),
            Background = OverlayWindow.ParseBrush("#FF06B6D4", Colors.Cyan),
            Foreground = Brushes.Black,
            FontWeight = FontWeights.SemiBold,
            BorderThickness = new Thickness(0)
        };
        DockPanel.SetDock(sendBtn, Dock.Right);

        _stopBtn = new Button
        {
            Content = "Stop",
            Padding = new Thickness(10, 6, 10, 6),
            Margin = new Thickness(6, 0, 0, 0),
            Background = OverlayWindow.ParseBrush("#FFDC2626", Colors.Red),
            Foreground = Brushes.White,
            BorderThickness = new Thickness(0),
            Visibility = Visibility.Collapsed
        };
        DockPanel.SetDock(_stopBtn, Dock.Right);
        _stopBtn.Click += (_, _) => _ = _controller.StopAsync();

        _inputBox.KeyDown += async (_, e) =>
        {
            if (e.Key == Key.Enter && !string.IsNullOrWhiteSpace(_inputBox.Text))
                await SubmitCurrentInputAsync();
        };
        sendBtn.Click += async (_, _) =>
        {
            if (!string.IsNullOrWhiteSpace(_inputBox.Text) || _sharedHwnd != IntPtr.Zero)
                await SubmitCurrentInputAsync();
        };

        inputRow.Children.Add(_stopBtn);
        inputRow.Children.Add(sendBtn);
        inputRow.Children.Add(_inputBox);
        root.Children.Add(inputRow);

        // Mode & Personal AI Profile bar
        var bar = new DockPanel { LastChildFill = false };
        _modeBox = new ComboBox { Width = 115, Margin = new Thickness(0, 0, 8, 0) };
        _modeBox.Items.Add("dry-run");
        _modeBox.Items.Add("background");
        _modeBox.Items.Add("drive");
        _modeBox.SelectedItem = _controller.Settings.Mode;
        _modeBox.SelectionChanged += async (_, _) =>
        {
            if (_modeBox.SelectedItem is string m)
            {
                if (m == "drive" && !_controller.Settings.DriveConsent)
                {
                    MessageBox.Show("Enable Drive Mode consent in Settings first.", "OpenDive Safety", MessageBoxButton.OK, MessageBoxImage.Information);
                    _modeBox.SelectedItem = _controller.Settings.Mode;
                    return;
                }
                _controller.Settings.Mode = m;
                _controller.Settings.Save();
                await _controller.UpdateClientStateAsync();
            }
        };

        _profileBox = new ComboBox { Width = 240 };
        RefreshProfiles();
        _profileBox.SelectionChanged += (_, _) =>
        {
            if (_profileBox.SelectedItem is AiProfileMeta p)
            {
                _controller.Settings.ActiveProfileId = p.Id;
                _controller.Settings.Save();
            }
        };

        bar.Children.Add(_modeBox);
        bar.Children.Add(_profileBox);
        root.Children.Add(bar);

        // Task list
        _tasksPanel = new StackPanel { Orientation = Orientation.Vertical, Margin = new Thickness(0, 8, 0, 0) };
        root.Children.Add(_tasksPanel);

        outer.Child = root;
        Content = outer;

        _controller.StateLabelChanged += label =>
        {
            _statusLabel.Text = label;
            bool active = label is "Thinking" or "Working" or "Listening" or "Waiting";
            _stopBtn.Visibility = active ? Visibility.Visible : Visibility.Collapsed;
            _orbDot.Fill = label switch
            {
                "Paused" or "Waiting" => Brushes.Goldenrod,
                "Error" => Brushes.IndianRed,
                "Done" => Brushes.MediumSeaGreen,
                _ => OverlayWindow.ParseBrush("#FF06B6D4", Colors.Cyan)
            };
        };
        _controller.AgentSaid += msg => _statusLabel.Text = msg.Length > 48 ? msg[..48] + "…" : msg;
        _controller.StatusMessage += msg => _statusLabel.Text = msg;
        _controller.TasksUpdated += RenderTasks;
    }

    private void OpenWindowPicker()
    {
        var candidates = _controller.GetOpenWindowsWithThumbnails();
        if (candidates.Count == 0)
        {
            MessageBox.Show("No visible application windows found.", "OpenDive");
            return;
        }
        var picker = new WindowPickerWindow(candidates) { Owner = this };
        if (picker.ShowDialog() == true && picker.SelectedWindow is { } win)
        {
            _sharedHwnd = win.Hwnd;
            _sharedChipLabel.Text = $"Shared: {win.Title}";
            _sharedChip.Visibility = Visibility.Visible;
        }
    }

    private void ClearSharedWindow()
    {
        _sharedHwnd = IntPtr.Zero;
        _sharedChip.Visibility = Visibility.Collapsed;
    }

    private async Task SubmitCurrentInputAsync()
    {
        string text = string.IsNullOrWhiteSpace(_inputBox.Text)
            ? "What can you see in this window?"
            : _inputBox.Text.Trim();
        _inputBox.Clear();
        var hwnd = _sharedHwnd;
        ClearSharedWindow();
        if (hwnd != IntPtr.Zero)
            await _controller.ShareWindowQuestionAsync(hwnd, text);
        else
            await _controller.SubmitTextAsync(text);
    }

    public void RefreshProfiles()
    {
        _profileBox.ItemsSource = null;
        _profileBox.ItemsSource = _controller.Settings.Profiles;
        _profileBox.DisplayMemberPath = nameof(AiProfileMeta.Name);
        _profileBox.SelectedItem = _controller.Settings.GetActiveProfile();
        _modeBox.SelectedItem = _controller.Settings.Mode;
    }

    private void RenderTasks(List<TaskDto> tasks)
    {
        _tasksPanel.Children.Clear();
        foreach (var t in tasks.TakeLast(4))
        {
            var icon = t.Status == "done" ? "✓" : t.Status == "active" ? "▶" : "•";
            _tasksPanel.Children.Add(new TextBlock
            {
                Text = $"{icon} {t.Title}",
                Foreground = t.Status == "done" ? Brushes.LightGreen : Brushes.WhiteSmoke,
                FontSize = 12,
                Margin = new Thickness(2, 2, 2, 0),
                TextTrimming = TextTrimming.CharacterEllipsis
            });
        }
    }

    private static Button MakeIconButton(string content, string tooltip) => new()
    {
        Content = content,
        ToolTip = tooltip,
        Padding = new Thickness(7, 3, 7, 3),
        Margin = new Thickness(4, 0, 0, 0),
        Background = OverlayWindow.ParseBrush("#FF1E293B", Colors.DarkSlateGray),
        Foreground = Brushes.White,
        BorderThickness = new Thickness(0),
        Cursor = Cursors.Hand
    };
}
