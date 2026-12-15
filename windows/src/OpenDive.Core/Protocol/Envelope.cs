using System.Text.Json;
using System.Text.Json.Serialization;

namespace OpenDive.Core.Protocol;

public sealed class Envelope
{
    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull
    };

    [JsonPropertyName("type")]
    public string Type { get; set; } = string.Empty;

    [JsonPropertyName("id")]
    public string Id { get; set; } = NewId();

    [JsonPropertyName("session")]
    public string Session { get; set; } = string.Empty;

    [JsonPropertyName("ts")]
    public double Ts { get; set; }

    [JsonPropertyName("data")]
    public JsonElement Data { get; set; }

    public static string NewId() => "evt_" + Guid.NewGuid().ToString("N")[..16];

    public static Envelope Create(string type, object data, string session = "", double ts = 0.0)
    {
        var element = JsonSerializer.SerializeToElement(data, JsonOpts);
        return new Envelope
        {
            Type = type,
            Id = NewId(),
            Session = session,
            Ts = ts,
            Data = element
        };
    }

    public string Encode() => JsonSerializer.Serialize(this, JsonOpts);

    public static Envelope Decode(string json)
    {
        return JsonSerializer.Deserialize<Envelope>(json, JsonOpts)
            ?? throw new JsonException("Null envelope");
    }

    public T? Payload<T>() => Data.ValueKind == JsonValueKind.Undefined
        ? default
        : Data.Deserialize<T>(JsonOpts);
}

public enum InputMode
{
    DryRun,
    Background,
    Drive
}

public static class InputModeExtensions
{
    public static string ToWire(this InputMode mode) => mode switch
    {
        InputMode.DryRun => "dry-run",
        InputMode.Background => "background",
        InputMode.Drive => "drive",
        _ => "dry-run"
    };

    public static InputMode ParseWire(string? value) => value?.Trim().ToLowerInvariant() switch
    {
        "background" => InputMode.Background,
        "drive" => InputMode.Drive,
        _ => InputMode.DryRun
    };
}

public sealed class DisplayPayload
{
    [JsonPropertyName("id")] public uint Id { get; set; }
    [JsonPropertyName("width_pt")] public double WidthPt { get; set; }
    [JsonPropertyName("height_pt")] public double HeightPt { get; set; }
    [JsonPropertyName("scale")] public double Scale { get; set; } = 1.0;
    [JsonPropertyName("origin")] public double[] Origin { get; set; } = [0.0, 0.0];
}

public sealed class SessionCreatePayload
{
    [JsonPropertyName("client")] public string Client { get; set; } = "OpenDive.Windows/0.1.0";
    [JsonPropertyName("displays")] public List<DisplayPayload> Displays { get; set; } = [];
    [JsonPropertyName("modes")] public List<string> Modes { get; set; } = ["dry-run", "background", "drive"];
    [JsonPropertyName("mode")] public string Mode { get; set; } = "dry-run";
    [JsonPropertyName("drive_consent")] public bool DriveConsent { get; set; }
    [JsonPropertyName("input_backend")] public string InputBackend { get; set; } = "win32-uia-sendinput";
    [JsonPropertyName("target_app")] public string? TargetApp { get; set; }
    [JsonPropertyName("capabilities")] public List<string> Capabilities { get; set; } = ["ax.query", "live", "voice.out", "overlay.annotate"];
}

public sealed class CommandDto
{
    [JsonPropertyName("index")] public int Index { get; set; }
    [JsonPropertyName("verb")] public string Verb { get; set; } = string.Empty;
    [JsonPropertyName("args")] public Dictionary<string, JsonElement> Args { get; set; } = new();
    [JsonPropertyName("raw")] public string Raw { get; set; } = string.Empty;
}

public sealed class CommandBatchPayload
{
    [JsonPropertyName("batch_id")] public string BatchId { get; set; } = string.Empty;
    [JsonPropertyName("mode")] public string Mode { get; set; } = "dry-run";
    [JsonPropertyName("cursor_speed")] public string CursorSpeed { get; set; } = "normal";
    [JsonPropertyName("commands")] public List<CommandDto> Commands { get; set; } = [];
}

public sealed class CommandResultItem
{
    [JsonPropertyName("index")] public int Index { get; set; }
    [JsonPropertyName("verb")] public string Verb { get; set; } = string.Empty;
    [JsonPropertyName("ok")] public bool Ok { get; set; }
    [JsonPropertyName("error")] public string? Error { get; set; }
}

public sealed class ConfirmRequestPayload
{
    [JsonPropertyName("confirm_id")] public string ConfirmId { get; set; } = string.Empty;
    [JsonPropertyName("command")] public string Command { get; set; } = string.Empty;
    [JsonPropertyName("reason")] public string Reason { get; set; } = string.Empty;
    [JsonPropertyName("timeout_s")] public double TimeoutS { get; set; } = 30.0;
    [JsonPropertyName("x")] public double? X { get; set; }
    [JsonPropertyName("y")] public double? Y { get; set; }
}

public sealed class AnnotatePayload
{
    [JsonPropertyName("id")] public string Id { get; set; } = string.Empty;
    [JsonPropertyName("shape")] public string Shape { get; set; } = "circle";
    [JsonPropertyName("x")] public double X { get; set; }
    [JsonPropertyName("y")] public double Y { get; set; }
    [JsonPropertyName("width")] public double Width { get; set; }
    [JsonPropertyName("height")] public double Height { get; set; }
    [JsonPropertyName("text")] public string? Text { get; set; }
    [JsonPropertyName("color")] public string? Color { get; set; }
    [JsonPropertyName("step")] public int? Step { get; set; }
    [JsonPropertyName("ttl_ms")] public int TtlMs { get; set; } = 8000;
}

public sealed class TaskDto
{
    [JsonPropertyName("id")] public string Id { get; set; } = string.Empty;
    [JsonPropertyName("title")] public string Title { get; set; } = string.Empty;
    [JsonPropertyName("status")] public string Status { get; set; } = "pending";
    [JsonPropertyName("steps")] public List<string> Steps { get; set; } = [];
}

public sealed class UiBoundsDto
{
    [JsonPropertyName("x")] public double X { get; set; }
    [JsonPropertyName("y")] public double Y { get; set; }
    [JsonPropertyName("width")] public double Width { get; set; }
    [JsonPropertyName("height")] public double Height { get; set; }
}

public sealed class UiNodeDto
{
    [JsonPropertyName("path")] public List<int> Path { get; set; } = [];
    [JsonPropertyName("role")] public string? Role { get; set; }
    [JsonPropertyName("title")] public string? Title { get; set; }
    [JsonPropertyName("value")] public object? Value { get; set; }
    [JsonPropertyName("actions")] public List<string> Actions { get; set; } = [];
    [JsonPropertyName("automation_id")] public string? AutomationId { get; set; }
    [JsonPropertyName("class_name")] public string? ClassName { get; set; }
    [JsonPropertyName("is_enabled")] public bool? IsEnabled { get; set; }
    [JsonPropertyName("bounds")] public UiBoundsDto? Bounds { get; set; }
}
