using System;
using System.Threading;
using System.Windows;
using OpenDive.Core.Settings;
using OpenDive.Windows.Client;
using OpenDive.Windows.Native;
using OpenDive.Windows.UI;

namespace OpenDive.Windows;

public static class Program
{
    [STAThread]
    public static void Main(string[] args)
    {
        Win32Interop.TryEnablePerMonitorDpiAwareness();

        using var mutex = new Mutex(true, @"Local\OpenDive.Windows.SingleInstance", out bool createdNew);
        if (!createdNew)
            return;

        var settings = AppSettings.Load();
        var app = new Application
        {
            ShutdownMode = ShutdownMode.OnExplicitShutdown
        };

        var overlay = new OverlayWindow();
        overlay.Show();

        var controller = new SessionController(settings, overlay, app.Dispatcher);
        var panel = new FloatingPanelWindow(controller);
        SettingsWindow? settingsWin = null;

        void TogglePanel()
        {
            if (panel.IsVisible)
            {
                panel.Hide();
            }
            else
            {
                panel.Show();
                panel.Activate();
            }
        }

        void OpenSettings()
        {
            if (settingsWin is null || !settingsWin.IsLoaded)
            {
                settingsWin = new SettingsWindow(controller);
                settingsWin.ProfilesChanged += () => panel.RefreshProfiles();
            }
            settingsWin.Show();
            settingsWin.Activate();
        }

        controller.PanelToggleRequested += TogglePanel;
        panel.SettingsRequested += OpenSettings;

        using var tray = new TrayManager(
            togglePanel: TogglePanel,
            openSettings: OpenSettings,
            stopAgent: () => _ = controller.StopAsync(),
            quitApp: async () =>
            {
                await controller.DisposeAsync();
                app.Shutdown();
            });

        app.Exit += async (_, _) => await controller.DisposeAsync();

        if (!settings.OnboardingCompleted)
        {
            var onboarding = new OnboardingWindow(settings);
            onboarding.ShowDialog();
        }

        panel.Show();
        _ = controller.StartAsync();

        app.Run();
    }
}
