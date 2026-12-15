using OpenDive.Core.Settings;
using Xunit;

namespace OpenDive.Tests;

public class SettingsTests
{
    [Fact]
    public void AppSettings_RoundTripsWithoutSecrets()
    {
        string tmp = Path.Combine(Path.GetTempPath(), $"opendive-test-{Guid.NewGuid():N}.json");
        try
        {
            var s = new AppSettings
            {
                ActiveProfileId = "codex-sub",
                Mode = "background",
                CursorSpeed = "fast",
                DriveConsent = true,
                ReviewEveryStep = true,
                OnboardingCompleted = true
            };
            s.OverlayTheme.Accent = "#FF10B981";
            s.Save(tmp);

            var loaded = AppSettings.Load(tmp);
            Assert.Equal("codex-sub", loaded.ActiveProfileId);
            Assert.Equal("background", loaded.Mode);
            Assert.Equal("fast", loaded.CursorSpeed);
            Assert.True(loaded.DriveConsent);
            Assert.True(loaded.ReviewEveryStep);
            Assert.Equal("#FF10B981", loaded.OverlayTheme.Accent);
            Assert.Equal("cli-codex", loaded.GetActiveProfile().Provider);
        }
        finally
        {
            if (File.Exists(tmp)) File.Delete(tmp);
        }
    }

    [Fact]
    public void BrainLaunchResolver_FindsWindowsOrUnixVenv()
    {
        string root = Path.Combine(Path.GetTempPath(), "opendive-root");
        string sub = Path.Combine(root, "windows", "bin");
        string expected = Path.Combine(root, ".venv", "Scripts", "opendive.exe");

        var spec = BrainLaunchResolver.Resolve(
            sub,
            port: 8765,
            providerSpec: "cli-claude",
            deciderSpec: "local",
            fileExists: p => string.Equals(p, expected, StringComparison.OrdinalIgnoreCase));

        Assert.NotNull(spec);
        Assert.Equal(expected, spec!.Executable);
        Assert.Contains("--provider", spec.Arguments);
        Assert.Contains("cli-claude", spec.Arguments);
    }

    [Fact]
    public void BrainLaunchResolver_PrefersBundledEmbeddedPythonWithWritableWorkDir()
    {
        string installDir = Path.Combine(Path.GetTempPath(), "opendive-installed");
        string customDataDir = Path.Combine(Path.GetTempPath(), "opendive-userdata");
        string bundledExe = Path.Combine(installDir, "python", "python.exe");
        string bundledPkg = Path.Combine(installDir, "python", "Lib", "site-packages", "opendive", "__init__.py");
        string devVenv = Path.Combine(installDir, ".venv", "Scripts", "opendive.exe");

        var existing = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { bundledExe, bundledPkg, devVenv };
        var spec = BrainLaunchResolver.Resolve(
            installDir,
            port: 8765,
            providerSpec: "cli-claude",
            deciderSpec: "local",
            fileExists: existing.Contains,
            dataDir: customDataDir);

        Assert.NotNull(spec);
        Assert.Equal(bundledExe, spec!.Executable);
        Assert.Equal(customDataDir, spec.WorkingDirectory);
        Assert.Equal("-m", spec.Arguments[0]);
        Assert.Equal("opendive", spec.Arguments[1]);
        Assert.Equal("serve", spec.Arguments[2]);
    }
}
