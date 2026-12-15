using System.Text.Json;
using System.Text.Json.Serialization;
using OpenDive.Core.Input;
using OpenDive.Core.Overlay;
using OpenDive.Core.Protocol;

namespace OpenDive.Core.Settings;

public sealed class AiProfileMeta
{
    [JsonPropertyName("id")] public string Id { get; set; } = "demo";
    [JsonPropertyName("name")] public string Name { get; set; } = "Offline Demo";
    [JsonPropertyName("provider")] public string Provider { get; set; } = "fake";
    [JsonPropertyName("model")] public string Model { get; set; } = "demo";
    [JsonPropertyName("endpoint")] public string? Endpoint { get; set; }
    [JsonPropertyName("vision")] public bool Vision { get; set; } = true;

    public string ToSpec() => string.IsNullOrWhiteSpace(Model) ? Provider : $"{Provider}:{Model}";
}

public sealed class AppSettings
{
    private static readonly JsonSerializerOptions JsonOpts = new() { WriteIndented = true };

    [JsonPropertyName("brain_url")] public string BrainUrl { get; set; } = "ws://127.0.0.1:8765/v1/session";
    [JsonPropertyName("auto_start_brain")] public bool AutoStartBrain { get; set; } = true;
    [JsonPropertyName("active_profile_id")] public string ActiveProfileId { get; set; } = "claude-sub";
    [JsonPropertyName("live_provider")] public string LiveProvider { get; set; } = "gemini-live:gemini-2.5-flash-native-audio-preview";
    [JsonPropertyName("decider")] public string Decider { get; set; } = "local";
    [JsonPropertyName("mode")] public string Mode { get; set; } = "dry-run";
    [JsonPropertyName("drive_consent")] public bool DriveConsent { get; set; }
    [JsonPropertyName("review_every_step")] public bool ReviewEveryStep { get; set; }
    [JsonPropertyName("cursor_speed")] public string CursorSpeed { get; set; } = "normal";
    [JsonPropertyName("target_app")] public string? TargetApp { get; set; }
    [JsonPropertyName("onboarding_completed")] public bool OnboardingCompleted { get; set; }
    [JsonPropertyName("overlay_theme")] public OverlayTheme OverlayTheme { get; set; } = new();
    [JsonPropertyName("profiles")] public List<AiProfileMeta> Profiles { get; set; } = DefaultProfiles();

    public static List<AiProfileMeta> DefaultProfiles() =>
    [
        new() { Id = "claude-sub", Name = "Claude Subscription (CLI)", Provider = "cli-claude", Model = "" },
        new() { Id = "codex-sub", Name = "ChatGPT · Codex (CLI)", Provider = "cli-codex", Model = "" },
        new() { Id = "agy-sub", Name = "Antigravity (CLI)", Provider = "cli-agy", Model = "" },
        new() { Id = "opencode-sub", Name = "OpenCode (CLI)", Provider = "cli-opencode", Model = "" },
        new() { Id = "gemini-sub", Name = "Gemini CLI (Sub)", Provider = "cli-gemini", Model = "" },
        new() { Id = "ollama-local", Name = "Ollama Local", Provider = "ollama", Model = "qwen2.5vl:7b", Endpoint = "http://127.0.0.1:11434/v1" },
        new() { Id = "openai-api", Name = "OpenAI API", Provider = "openai", Model = "gpt-5" },
        new() { Id = "anthropic-api", Name = "Anthropic API", Provider = "anthropic", Model = "claude-sonnet-4-5" },
        new() { Id = "gemini-api", Name = "Google Gemini API", Provider = "gemini", Model = "gemini-2.5-flash" },
        new() { Id = "openrouter-api", Name = "OpenRouter API", Provider = "openrouter", Model = "anthropic/claude-sonnet-4" },
        new() { Id = "demo", Name = "Offline Demo", Provider = "fake", Model = "demo" }
    ];

    public AiProfileMeta GetActiveProfile() =>
        Profiles.FirstOrDefault(p => p.Id == ActiveProfileId) ?? Profiles.First();

    public InputMode GetInputMode() => InputModeExtensions.ParseWire(Mode);

    public CursorSpeedMode GetCursorSpeed() => Input.CursorSpeed.Parse(CursorSpeed);

    public static string DefaultDataDir()
    {
        var baseDir = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (string.IsNullOrWhiteSpace(baseDir))
            baseDir = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        return Path.Combine(baseDir, "OpenDive");
    }

    public static string DefaultSettingsPath() =>
        Path.Combine(DefaultDataDir(), "settings.json");

    public static AppSettings Load(string? path = null)
    {
        var file = path ?? DefaultSettingsPath();
        if (!File.Exists(file))
            return new AppSettings();
        var json = File.ReadAllText(file);
        return JsonSerializer.Deserialize<AppSettings>(json, JsonOpts) ?? new AppSettings();
    }

    public void Save(string? path = null)
    {
        var file = path ?? DefaultSettingsPath();
        var dir = Path.GetDirectoryName(file);
        if (!string.IsNullOrWhiteSpace(dir))
            Directory.CreateDirectory(dir);
        File.WriteAllText(file, JsonSerializer.Serialize(this, JsonOpts));
    }
}
