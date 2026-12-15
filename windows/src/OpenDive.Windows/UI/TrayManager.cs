using System;
using WinForms = System.Windows.Forms;
using Drawing = System.Drawing;

namespace OpenDive.Windows.UI;

/// <summary>
/// Windows System Tray (Notification Area) icon & context menu.
/// </summary>
public sealed class TrayManager : IDisposable
{
    private readonly WinForms.NotifyIcon _icon;

    public TrayManager(
        Action togglePanel,
        Action openSettings,
        Action stopAgent,
        Action quitApp)
    {
        var menu = new WinForms.ContextMenuStrip();
        menu.Items.Add("Show / Hide OpenDive (Ctrl+Space)", null, (_, _) => togglePanel());
        menu.Items.Add("Settings & REA Inspector...", null, (_, _) => openSettings());
        menu.Items.Add("Stop Agent (Esc×2)", null, (_, _) => stopAgent());
        menu.Items.Add(new WinForms.ToolStripSeparator());
        menu.Items.Add("Quit OpenDive", null, (_, _) => quitApp());

        _icon = new WinForms.NotifyIcon
        {
            Icon = Drawing.SystemIcons.Application,
            Text = "OpenDive for Windows",
            Visible = true,
            ContextMenuStrip = menu
        };
        _icon.DoubleClick += (_, _) => togglePanel();
    }

    public void Dispose()
    {
        _icon.Visible = false;
        _icon.Dispose();
    }
}
