using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Text;
using System.Windows;
using System.Windows.Automation;
using OpenDive.Core.Protocol;

namespace OpenDive.Windows.Native;

/// <summary>
/// Windows UI Automation tree reader, non-password visible-text extractor,
/// and Background action executor.
/// </summary>
public sealed class WindowsUiAutomation
{
    public (string WindowTitle, string VisibleText, List<UiNodeDto> Nodes, List<UiBoundsDto> TargetRects) SnapshotForeground(
        string? targetAppName = null,
        int maxNodes = 220)
    {
        var nodes = new List<UiNodeDto>();
        var targetRects = new List<UiBoundsDto>();
        var textLines = new List<string>();
        var seenText = new HashSet<string>(StringComparer.Ordinal);
        string title = string.Empty;

        try
        {
            IntPtr hwnd = FindTargetWindow(targetAppName);
            if (hwnd == IntPtr.Zero)
                return (title, string.Empty, nodes, targetRects);

            title = Win32Interop.ReadWindowTitle(hwnd);
            if (Win32Interop.GetWindowRect(hwnd, out var wr))
            {
                targetRects.Add(new UiBoundsDto
                {
                    X = wr.Left,
                    Y = wr.Top,
                    Width = Math.Max(0, wr.Right - wr.Left),
                    Height = Math.Max(0, wr.Bottom - wr.Top)
                });
            }

            var root = AutomationElement.FromHandle(hwnd);
            if (root is null)
                return (title, string.Empty, nodes, targetRects);

            WalkElement(root, [0], nodes, textLines, seenText, maxNodes);
        }
        catch
        {
            // Keep UIA queries strictly non-fatal on hung or disappearing windows.
        }

        var sb = new StringBuilder();
        foreach (var line in textLines)
        {
            if (sb.Length + line.Length + 1 > 3000)
                break;
            if (sb.Length > 0) sb.Append('\n');
            sb.Append(line);
        }
        return (title, sb.ToString(), nodes, targetRects);
    }

    public static IntPtr FindTargetWindow(string? targetAppName)
    {
        if (string.IsNullOrWhiteSpace(targetAppName))
            return Win32Interop.GetForegroundWindow();

        string needle = targetAppName.Trim().ToLowerInvariant();
        IntPtr found = IntPtr.Zero;
        Win32Interop.EnumWindows((hwnd, _) =>
        {
            if (!Win32Interop.IsWindowVisible(hwnd) || Win32Interop.IsIconic(hwnd))
                return true;
            string winTitle = Win32Interop.ReadWindowTitle(hwnd);
            Win32Interop.GetWindowThreadProcessId(hwnd, out uint pid);
            string procName = string.Empty;
            try
            {
                using var p = Process.GetProcessById((int)pid);
                procName = p.ProcessName;
            }
            catch { }

            if (procName.Contains(needle, StringComparison.OrdinalIgnoreCase) ||
                winTitle.Contains(needle, StringComparison.OrdinalIgnoreCase))
            {
                found = hwnd;
                return false;
            }
            return true;
        }, IntPtr.Zero);

        return found != IntPtr.Zero ? found : Win32Interop.GetForegroundWindow();
    }

    private static void WalkElement(
        AutomationElement element,
        List<int> path,
        List<UiNodeDto> outNodes,
        List<string> textLines,
        HashSet<string> seenText,
        int maxNodes)
    {
        if (outNodes.Count >= maxNodes)
            return;

        AutomationElement.AutomationElementInformation cur;
        try
        {
            cur = element.Current;
        }
        catch
        {
            return;
        }

        // Redact password fields unconditionally.
        object? value = null;
        if (!cur.IsPassword && element.TryGetCurrentPattern(ValuePattern.Pattern, out var vpObj) && vpObj is ValuePattern vp)
        {
            try { value = vp.Current.Value; } catch { }
        }

        if (!cur.IsPassword)
        {
            if (!string.IsNullOrWhiteSpace(cur.Name))
                AddUniqueText(cur.Name, textLines, seenText);
            if (value is string sVal && !string.IsNullOrWhiteSpace(sVal))
                AddUniqueText(sVal, textLines, seenText);
            else if (element.TryGetCurrentPattern(TextPattern.Pattern, out var tpObj) && tpObj is TextPattern tp)
            {
                try
                {
                    string docText = tp.DocumentRange.GetText(600);
                    if (!string.IsNullOrWhiteSpace(docText))
                        AddUniqueText(docText, textLines, seenText);
                }
                catch { }
            }
        }

        var actions = new List<string>();
        foreach (var pat in element.GetSupportedPatterns())
        {
            if (pat == InvokePattern.Pattern) actions.Add("Invoke");
            else if (pat == TogglePattern.Pattern) actions.Add("Toggle");
            else if (pat == SelectionItemPattern.Pattern) actions.Add("Select");
            else if (pat == ValuePattern.Pattern) actions.Add("SetValue");
            else if (pat == ScrollPattern.Pattern) actions.Add("Scroll");
            else if (pat == ExpandCollapsePattern.Pattern) actions.Add("ExpandCollapse");
        }

        Rect rect = cur.BoundingRectangle;
        UiBoundsDto? bounds = rect.IsEmpty || double.IsInfinity(rect.Width) || double.IsInfinity(rect.Height)
            ? null
            : new UiBoundsDto { X = rect.X, Y = rect.Y, Width = rect.Width, Height = rect.Height };

        outNodes.Add(new UiNodeDto
        {
            Path = new List<int>(path),
            Role = cur.ControlType?.ProgrammaticName.Replace("ControlType.", ""),
            Title = cur.Name,
            Value = value,
            Actions = actions,
            AutomationId = string.IsNullOrEmpty(cur.AutomationId) ? null : cur.AutomationId,
            ClassName = string.IsNullOrEmpty(cur.ClassName) ? null : cur.ClassName,
            IsEnabled = cur.IsEnabled,
            Bounds = bounds
        });

        var children = TreeWalker.ControlViewWalker.GetFirstChild(element);
        int childIdx = 0;
        while (children is not null && outNodes.Count < maxNodes)
        {
            var nextPath = new List<int>(path) { childIdx++ };
            WalkElement(children, nextPath, outNodes, textLines, seenText, maxNodes);
            try { children = TreeWalker.ControlViewWalker.GetNextSibling(children); }
            catch { break; }
        }
    }

    private static void AddUniqueText(string raw, List<string> lines, HashSet<string> seen)
    {
        string trimmed = raw.Trim();
        if (trimmed.Length == 0 || trimmed.Length > 400)
            return;
        if (seen.Add(trimmed))
            lines.Add(trimmed);
    }

    public (bool Ok, string? Error) ClickAtPoint(double screenX, double screenY, string? targetAppName = null)
    {
        try
        {
            var el = AutomationElement.FromPoint(new Point(screenX, screenY));
            if (el is null)
                return (false, "No UI Automation element at point");

            if (!string.IsNullOrWhiteSpace(targetAppName))
            {
                IntPtr targetHwnd = FindTargetWindow(targetAppName);
                Win32Interop.GetWindowThreadProcessId(targetHwnd, out uint targetPid);
                if (targetPid != 0 && el.Current.ProcessId != targetPid)
                    return (false, "Element belongs to a different process than locked target app");
            }

            if (el.TryGetCurrentPattern(InvokePattern.Pattern, out var inv) && inv is InvokePattern invoke)
            {
                invoke.Invoke();
                return (true, null);
            }
            if (el.TryGetCurrentPattern(TogglePattern.Pattern, out var tog) && tog is TogglePattern toggle)
            {
                toggle.Toggle();
                return (true, null);
            }
            if (el.TryGetCurrentPattern(SelectionItemPattern.Pattern, out var sel) && sel is SelectionItemPattern select)
            {
                select.Select();
                return (true, null);
            }
            if (el.TryGetCurrentPattern(ExpandCollapsePattern.Pattern, out var exp) && exp is ExpandCollapsePattern expand)
            {
                if (expand.Current.ExpandCollapseState == ExpandCollapseState.Collapsed)
                    expand.Expand();
                else
                    expand.Collapse();
                return (true, null);
            }
            return (false, "Element does not support Invoke, Toggle, SelectionItem, or ExpandCollapse");
        }
        catch (Exception ex)
        {
            return (false, ex.Message);
        }
    }

    public (bool Ok, string? Error) SetFocusedValue(string text, string? targetAppName = null)
    {
        try
        {
            var el = AutomationElement.FocusedElement;
            if (el is null && !string.IsNullOrWhiteSpace(targetAppName))
            {
                var win = AutomationElement.FromHandle(FindTargetWindow(targetAppName));
                el = win?.FindFirst(TreeScope.Descendants, new PropertyCondition(AutomationElement.IsKeyboardFocusableProperty, true));
            }
            if (el is null)
                return (false, "No focused UI Automation element");
            if (el.Current.IsPassword)
                return (false, "Refusing to automate password field");
            if (el.TryGetCurrentPattern(ValuePattern.Pattern, out var vpObj) && vpObj is ValuePattern vp)
            {
                if (vp.Current.IsReadOnly)
                    return (false, "Focused control is read-only");
                vp.SetValue(text);
                return (true, null);
            }
            return (false, "Focused control does not support UIA ValuePattern");
        }
        catch (Exception ex)
        {
            return (false, ex.Message);
        }
    }
}
