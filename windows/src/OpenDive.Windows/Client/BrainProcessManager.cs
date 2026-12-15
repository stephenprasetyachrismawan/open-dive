using System;
using System.Diagnostics;
using System.IO;
using System.Net.WebSockets;
using System.Threading;
using System.Threading.Tasks;
using OpenDive.Core.Settings;
using OpenDive.Windows.Native;

namespace OpenDive.Windows.Client;

/// <summary>
/// Manages the local Python Brain process when auto-start is enabled.
/// Passes secrets from Windows Credential Manager exclusively via child environment variables.
/// </summary>
public sealed class BrainProcessManager : IDisposable
{
    private readonly object _logLock = new();
    private Process? _proc;

    public bool IsRunning => _proc is { HasExited: false };

    public async Task<bool> EnsureStartedAsync(AppSettings settings, CancellationToken ct = default)
    {
        if (!Uri.TryCreate(settings.BrainUrl, UriKind.Absolute, out var uri))
            return false;

        if (await ProbePortAsync(uri, ct))
            return true;

        if (!settings.AutoStartBrain)
            return false;

        var active = settings.GetActiveProfile();
        var spec = BrainLaunchResolver.Resolve(
            AppContext.BaseDirectory,
            uri.Port > 0 ? uri.Port : 8765,
            active.ToSpec(),
            settings.Decider);

        if (spec is null)
            return false;

        var dataDir = AppSettings.DefaultDataDir();
        try
        {
            Directory.CreateDirectory(spec.WorkingDirectory);
            Directory.CreateDirectory(dataDir);
        }
        catch
        {
        }

        var psi = new ProcessStartInfo
        {
            FileName = spec.Executable,
            WorkingDirectory = spec.WorkingDirectory,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
        };
        foreach (var arg in spec.Arguments)
            psi.ArgumentList.Add(arg);

        psi.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
        psi.EnvironmentVariables["PYTHONUTF8"] = "1";
        psi.EnvironmentVariables["OPENDIVE_RUNS_DIR"] = Path.Combine(dataDir, "runs");

        // Inject stored API keys from Windows Credential Manager strictly into the child env.
        InjectVaultKey(psi, "OPENAI_API_KEY", "openai");
        InjectVaultKey(psi, "ANTHROPIC_API_KEY", "anthropic");
        InjectVaultKey(psi, "GEMINI_API_KEY", "gemini");
        InjectVaultKey(psi, "OPENROUTER_API_KEY", "openrouter");

        var logPath = Path.Combine(dataDir, "brain.log");
        _proc = new Process
        {
            StartInfo = psi,
            EnableRaisingEvents = true,
        };
        _proc.OutputDataReceived += (_, e) => AppendLog(logPath, "OUT", e.Data);
        _proc.ErrorDataReceived += (_, e) => AppendLog(logPath, "ERR", e.Data);

        if (!_proc.Start())
            return false;

        _proc.BeginOutputReadLine();
        _proc.BeginErrorReadLine();

        for (int i = 0; i < 50 && !ct.IsCancellationRequested; i++)
        {
            if (_proc.HasExited)
                break;
            if (await ProbePortAsync(uri, ct))
                return true;
            await Task.Delay(200, ct);
        }

        return false;
    }

    private void AppendLog(string logPath, string stream, string? line)
    {
        if (string.IsNullOrEmpty(line))
            return;
        try
        {
            lock (_logLock)
            {
                File.AppendAllText(logPath, $"[{DateTimeOffset.Now:HH:mm:ss} {stream}] {line}{Environment.NewLine}");
            }
        }
        catch
        {
        }
    }

    private static void InjectVaultKey(ProcessStartInfo psi, string envName, string vaultKey)
    {
        if (!string.IsNullOrEmpty(Environment.GetEnvironmentVariable(envName)))
            return;
        string? secret = CredentialVault.ReadSecret(vaultKey);
        if (!string.IsNullOrWhiteSpace(secret))
            psi.EnvironmentVariables[envName] = secret;
    }

    private static async Task<bool> ProbePortAsync(Uri uri, CancellationToken ct)
    {
        try
        {
            using var ws = new ClientWebSocket();
            using var timeoutCts = CancellationTokenSource.CreateLinkedTokenSource(ct);
            timeoutCts.CancelAfter(350);
            await ws.ConnectAsync(uri, timeoutCts.Token);
            await ws.CloseAsync(WebSocketCloseStatus.NormalClosure, "probe", CancellationToken.None);
            return true;
        }
        catch
        {
            return false;
        }
    }

    public void Dispose()
    {
        if (_proc is { HasExited: false })
        {
            try { _proc.Kill(entireProcessTree: true); } catch { }
        }
        _proc?.Dispose();
        _proc = null;
    }
}
