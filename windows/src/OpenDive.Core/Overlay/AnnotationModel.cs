using System.Text.Json.Serialization;

namespace OpenDive.Core.Overlay;

public sealed class OverlayTheme
{
    [JsonPropertyName("background")] public string Background { get; set; } = "#E6101828";
    [JsonPropertyName("foreground")] public string Foreground { get; set; } = "#FFF8FAFC";
    [JsonPropertyName("accent")] public string Accent { get; set; } = "#FF06B6D4";
    [JsonPropertyName("opacity")] public double Opacity { get; set; } = 0.92;
    [JsonPropertyName("font_size")] public double FontSize { get; set; } = 13.5;

    public OverlayTheme Clone() => new()
    {
        Background = Background,
        Foreground = Foreground,
        Accent = Accent,
        Opacity = Opacity,
        FontSize = FontSize
    };
}

public sealed class ScreenAnnotation
{
    public string Id { get; init; } = Guid.NewGuid().ToString("N")[..8];
    public string Shape { get; init; } = "circle"; // circle | box | arrow | text | spotlight
    public double X { get; init; }
    public double Y { get; init; }
    public double Width { get; init; }
    public double Height { get; init; }
    public string? Text { get; init; }
    public string Color { get; init; } = "#FF06B6D4";
    public int? StepNumber { get; init; }
    public DateTimeOffset ExpiresAt { get; init; }
}
