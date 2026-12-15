using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using OpenDive.Core.Settings;
using OpenDive.Windows.Client;
using OpenDive.Windows.Native;

namespace OpenDive.Windows.UI;

/// <summary>
/// Pure-C# 3-tab Settings window:
///   1. Personal AI & Credential Vault (with Test Connection & Ollama Model Discovery)
///   2. Overlay Theme & Cursor Speed
///   3. Windows Safety & Execution Controls
/// </summary>
public sealed class SettingsWindow : Window
{
    private readonly SessionController _controller;

    public event Action? ProfilesChanged;

    public SettingsWindow(SessionController controller)
    {
        _controller = controller;
        Title = "OpenDive Settings";
        Width = 640;
        Height = 520;
        Background = OverlayWindow.ParseBrush("#FF0F172A", Colors.Black);
        Foreground = Brushes.White;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;

        var tabs = new TabControl { Margin = new Thickness(12) };

        // Tab 1: Personal AI & Credential Manager + Test Connection + Discover Models
        var aiStack = new StackPanel { Margin = new Thickness(12) };
        aiStack.Children.Add(HeaderText("Personal AI & API Keys (Stored in Windows Credential Manager)"));

        var profileCombo = new ComboBox { ItemsSource = _controller.Settings.Profiles, DisplayMemberPath = nameof(AiProfileMeta.Name), Margin = new Thickness(0, 6, 0, 8) };
        profileCombo.SelectedItem = _controller.Settings.GetActiveProfile();

        var modelCombo = new ComboBox { IsEditable = true, Margin = new Thickness(0, 4, 0, 8) };
        var endpointBox = new TextBox { Margin = new Thickness(0, 4, 0, 8) };
        var keyBox = new PasswordBox { Margin = new Thickness(0, 4, 0, 8) };
        var testStatusLabel = new TextBlock { FontSize = 11.5, Foreground = Brushes.LightGray, Margin = new Thickness(0, 8, 0, 0), TextWrapping = TextWrapping.Wrap };
        var vaultNote = new TextBlock { FontSize = 11, Foreground = Brushes.LightGray, Margin = new Thickness(0, 4, 0, 8), Text = "CLI subscriptions (cli-claude, cli-codex, cli-agy, cli-opencode, cli-gemini) use your local CLI login." };

        void SyncProfileFields()
        {
            if (profileCombo.SelectedItem is AiProfileMeta p)
            {
                modelCombo.Text = p.Model;
                endpointBox.Text = p.Endpoint ?? string.Empty;
            }
        }
        SyncProfileFields();
        profileCombo.SelectionChanged += (_, _) => SyncProfileFields();

        var actionRow = new StackPanel { Orientation = Orientation.Horizontal, Margin = new Thickness(0, 6, 0, 0) };
        var saveAiBtn = new Button { Content = "Save & Activate", Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0, 0, 8, 0), Background = OverlayWindow.ParseBrush("#FF06B6D4", Colors.Cyan), Foreground = Brushes.Black, FontWeight = FontWeights.SemiBold, BorderThickness = new Thickness(0) };
        var testConnBtn = new Button { Content = "Test Connection", Padding = new Thickness(12, 6, 12, 6), Margin = new Thickness(0, 0, 8, 0) };
        var discoverBtn = new Button { Content = "Discover Models", Padding = new Thickness(12, 6, 12, 6) };

        saveAiBtn.Click += async (_, _) =>
        {
            if (profileCombo.SelectedItem is AiProfileMeta p)
            {
                p.Model = modelCombo.Text.Trim();
                p.Endpoint = string.IsNullOrWhiteSpace(endpointBox.Text) ? null : endpointBox.Text.Trim();
                _controller.Settings.ActiveProfileId = p.Id;
                if (!string.IsNullOrWhiteSpace(keyBox.Password))
                {
                    CredentialVault.WriteSecret(p.Provider, keyBox.Password);
                    keyBox.Clear();
                }
                _controller.Settings.Save();
                await _controller.UpdateClientStateAsync();
                ProfilesChanged?.Invoke();
                testStatusLabel.Foreground = Brushes.LightGreen;
                testStatusLabel.Text = $"Saved & activated {p.Name}.";
            }
        };

        testConnBtn.Click += async (_, _) =>
        {
            if (profileCombo.SelectedItem is AiProfileMeta p)
            {
                string m = modelCombo.Text.Trim();
                string spec = string.IsNullOrWhiteSpace(m) ? p.Provider : $"{p.Provider}:{m}";
                string? ep = string.IsNullOrWhiteSpace(endpointBox.Text) ? p.Endpoint : endpointBox.Text.Trim();
                testStatusLabel.Foreground = Brushes.LightGray;
                testStatusLabel.Text = $"Testing {spec}...";
                await _controller.TestProfileAsync(spec, ep);
            }
        };

        discoverBtn.Click += async (_, _) =>
        {
            string ep = string.IsNullOrWhiteSpace(endpointBox.Text) ? "http://127.0.0.1:11434/v1" : endpointBox.Text.Trim();
            testStatusLabel.Foreground = Brushes.LightGray;
            testStatusLabel.Text = $"Discovering models at {ep}...";
            await _controller.DiscoverModelsAsync(ep);
        };

        _controller.ProfileTestCompleted += (ok, ms, msg) =>
        {
            testStatusLabel.Foreground = ok ? Brushes.LightGreen : Brushes.IndianRed;
            testStatusLabel.Text = ok ? $"OK ({ms:0} ms): {msg}" : $"Failed: {msg}";
        };

        _controller.ModelsDiscovered += (ok, models, err) =>
        {
            if (!ok)
            {
                testStatusLabel.Foreground = Brushes.IndianRed;
                testStatusLabel.Text = $"Discovery failed: {err}";
                return;
            }
            modelCombo.ItemsSource = models;
            if (models.Count > 0)
                modelCombo.Text = models[0];
            testStatusLabel.Foreground = Brushes.LightGreen;
            testStatusLabel.Text = $"Found {models.Count} model(s).";
        };

        actionRow.Children.Add(saveAiBtn);
        actionRow.Children.Add(testConnBtn);
        actionRow.Children.Add(discoverBtn);

        aiStack.Children.Add(new TextBlock { Text = "Active Profile:" });
        aiStack.Children.Add(profileCombo);
        aiStack.Children.Add(new TextBlock { Text = "Model ID:" });
        aiStack.Children.Add(modelCombo);
        aiStack.Children.Add(new TextBlock { Text = "Endpoint URL (Ollama / LM Studio / Custom):" });
        aiStack.Children.Add(endpointBox);
        aiStack.Children.Add(new TextBlock { Text = "API Key (saved securely in Credential Manager):" });
        aiStack.Children.Add(keyBox);
        aiStack.Children.Add(vaultNote);
        aiStack.Children.Add(actionRow);
        aiStack.Children.Add(testStatusLabel);
        tabs.Items.Add(new TabItem { Header = "Personal AI", Content = aiStack });

        // Tab 2: Overlay Colors & Cursor Speed
        var ovStack = new StackPanel { Margin = new Thickness(12) };
        ovStack.Children.Add(HeaderText("Skydive Overlay Style & Cursor Speed"));
        var speedBox = new ComboBox { Margin = new Thickness(0, 6, 0, 8) };
        foreach (var s in new[] { "slow", "normal", "fast", "instant" }) speedBox.Items.Add(s);
        speedBox.SelectedItem = _controller.Settings.CursorSpeed;

        var bgBox = new TextBox { Text = _controller.Settings.OverlayTheme.Background, Margin = new Thickness(0, 4, 0, 8) };
        var fgBox = new TextBox { Text = _controller.Settings.OverlayTheme.Foreground, Margin = new Thickness(0, 4, 0, 8) };
        var accBox = new TextBox { Text = _controller.Settings.OverlayTheme.Accent, Margin = new Thickness(0, 4, 0, 8) };
        var saveOvBtn = new Button { Content = "Apply Overlay & Cursor Settings", Padding = new Thickness(12, 6, 12, 6), HorizontalAlignment = HorizontalAlignment.Left };
        saveOvBtn.Click += async (_, _) =>
        {
            _controller.Settings.CursorSpeed = speedBox.SelectedItem?.ToString() ?? "normal";
            _controller.Settings.OverlayTheme.Background = bgBox.Text.Trim();
            _controller.Settings.OverlayTheme.Foreground = fgBox.Text.Trim();
            _controller.Settings.OverlayTheme.Accent = accBox.Text.Trim();
            _controller.Settings.Save();
            await _controller.UpdateClientStateAsync();
        };
        ovStack.Children.Add(new TextBlock { Text = "Cursor Speed:" });
        ovStack.Children.Add(speedBox);
        ovStack.Children.Add(new TextBlock { Text = "Background Color (#AARRGGBB):" });
        ovStack.Children.Add(bgBox);
        ovStack.Children.Add(new TextBlock { Text = "Text Color (#AARRGGBB):" });
        ovStack.Children.Add(fgBox);
        ovStack.Children.Add(new TextBlock { Text = "Accent Color (#AARRGGBB):" });
        ovStack.Children.Add(accBox);
        ovStack.Children.Add(saveOvBtn);
        tabs.Items.Add(new TabItem { Header = "Overlay & Cursor", Content = ovStack });

        // Tab 3: Safety & Modes
        var safeStack = new StackPanel { Margin = new Thickness(12) };
        safeStack.Children.Add(HeaderText("Windows Safety & Execution Controls"));
        var driveChk = new CheckBox { Content = "Allow Drive mode (move mouse & send Win32 input)", IsChecked = _controller.Settings.DriveConsent, Foreground = Brushes.White, Margin = new Thickness(0, 6, 0, 6) };
        var reviewChk = new CheckBox { Content = "Review every step before acting", IsChecked = _controller.Settings.ReviewEveryStep, Foreground = Brushes.White, Margin = new Thickness(0, 0, 0, 8) };
        var targetBox = new TextBox { Text = _controller.Settings.TargetApp ?? string.Empty, Margin = new Thickness(0, 4, 0, 8) };
        var saveSafeBtn = new Button { Content = "Save Safety Policy", Padding = new Thickness(12, 6, 12, 6), HorizontalAlignment = HorizontalAlignment.Left };
        saveSafeBtn.Click += async (_, _) =>
        {
            _controller.Settings.DriveConsent = driveChk.IsChecked == true;
            _controller.Settings.ReviewEveryStep = reviewChk.IsChecked == true;
            _controller.Settings.TargetApp = string.IsNullOrWhiteSpace(targetBox.Text) ? null : targetBox.Text.Trim();
            _controller.Settings.Save();
            await _controller.UpdateClientStateAsync();
        };
        safeStack.Children.Add(driveChk);
        safeStack.Children.Add(reviewChk);
        safeStack.Children.Add(new TextBlock { Text = "Target App Lock (optional process/window substring):" });
        safeStack.Children.Add(targetBox);
        safeStack.Children.Add(saveSafeBtn);
        tabs.Items.Add(new TabItem { Header = "Safety", Content = safeStack });

        Content = tabs;
    }

    private static TextBlock HeaderText(string text) => new()
    {
        Text = text,
        FontSize = 14,
        FontWeight = FontWeights.SemiBold,
        Margin = new Thickness(0, 0, 0, 6)
    };
}
