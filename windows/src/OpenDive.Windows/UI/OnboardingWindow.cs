using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using OpenDive.Core.Settings;

namespace OpenDive.Windows.UI;

/// <summary>
/// Pure-C# Windows first-run onboarding wizard.
/// </summary>
public sealed class OnboardingWindow : Window
{
    public OnboardingWindow(AppSettings settings)
    {
        Title = "Welcome to OpenDive for Windows";
        Width = 520;
        Height = 360;
        Background = OverlayWindow.ParseBrush("#FF0F172A", Colors.Black);
        Foreground = Brushes.White;
        WindowStartupLocation = WindowStartupLocation.CenterScreen;

        var stack = new StackPanel { Margin = new Thickness(20) };
        stack.Children.Add(new TextBlock
        {
            Text = "OpenDive — Voice + Screen Agent for Windows",
            FontSize = 18,
            FontWeight = FontWeights.Bold,
            Margin = new Thickness(0, 0, 0, 12)
        });
        stack.Children.Add(new TextBlock
        {
            TextWrapping = TextWrapping.Wrap,
            Text = "• Hold Ctrl+Space to push-to-talk (offline Windows speech) or toggle the floating capsule.\n" +
                   "• Press Esc twice within 1 second at any time to stop immediately.\n" +
                   "• Starts safely in Dry-run mode; switch to Background (Windows UI Automation) or opt into Drive mode in Settings.\n" +
                   "• Use your own CLI subscriptions (Claude, Codex, Antigravity, OpenCode, Gemini) or Ollama / API keys.\n" +
                   "• Built-in local OCR and visual Window Picker keep desktop tasks fast and private.",
            FontSize = 13,
            LineHeight = 22,
            Margin = new Thickness(0, 0, 0, 20)
        });

        var startBtn = new Button
        {
            Content = "Get Started",
            Padding = new Thickness(18, 8, 18, 8),
            HorizontalAlignment = HorizontalAlignment.Right,
            Background = OverlayWindow.ParseBrush("#FF06B6D4", Colors.Cyan),
            Foreground = Brushes.Black,
            FontWeight = FontWeights.SemiBold,
            BorderThickness = new Thickness(0)
        };
        startBtn.Click += (_, _) =>
        {
            settings.OnboardingCompleted = true;
            settings.Save();
            Close();
        };
        stack.Children.Add(startBtn);
        Content = stack;
    }
}
