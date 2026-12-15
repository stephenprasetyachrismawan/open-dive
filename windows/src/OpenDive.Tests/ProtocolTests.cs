using System.Text.Json;
using OpenDive.Core.Protocol;
using Xunit;

namespace OpenDive.Tests;

public class ProtocolTests
{
    [Fact]
    public void MediaFrame_BigEndianRoundTrip()
    {
        byte[] payload = [0xFF, 0xD8, 0x01, 0x02, 0x03];
        var frame = new MediaFrame(MediaKind.JpegFrame, 12.345, 42u, payload);

        byte[] encoded = frame.Encode();
        Assert.Equal(MediaFrame.HeaderSize + payload.Length, encoded.Length);
        Assert.Equal((byte)1, encoded[0]);
        // Sequence 42 in big-endian bytes 9..12 => 0,0,0,42
        Assert.Equal(42, encoded[12]);

        var decoded = MediaFrame.Decode(encoded);
        Assert.Equal(MediaKind.JpegFrame, decoded.Kind);
        Assert.Equal(12.345, decoded.TimestampSeconds, 6);
        Assert.Equal(42u, decoded.Sequence);
        Assert.Equal(payload, decoded.Payload);
    }

    [Fact]
    public void MediaFrame_RejectsShortHeader()
    {
        Assert.Throws<ArgumentException>(() => MediaFrame.Decode(new byte[8]));
    }

    [Fact]
    public void Envelope_EncodeDecodePayload()
    {
        var create = new SessionCreatePayload
        {
            Mode = "background",
            DriveConsent = true,
            TargetApp = "notepad.exe",
            Displays = [new DisplayPayload { Id = 0, WidthPt = 1920, HeightPt = 1080, Scale = 1.25, Origin = [0, 0] }]
        };

        var env = Envelope.Create("session.create", create, "s_abc", 1.5);
        string wire = env.Encode();

        var parsed = Envelope.Decode(wire);
        Assert.Equal("session.create", parsed.Type);
        Assert.Equal("s_abc", parsed.Session);
        var roundTrip = parsed.Payload<SessionCreatePayload>();
        Assert.NotNull(roundTrip);
        Assert.Equal("background", roundTrip!.Mode);
        Assert.True(roundTrip.DriveConsent);
        Assert.Single(roundTrip.Displays);
        Assert.Equal(1.25, roundTrip.Displays[0].Scale);
    }

    [Fact]
    public void InputMode_WireConversion()
    {
        Assert.Equal("dry-run", InputMode.DryRun.ToWire());
        Assert.Equal("background", InputMode.Background.ToWire());
        Assert.Equal("drive", InputMode.Drive.ToWire());
        Assert.Equal(InputMode.Drive, InputModeExtensions.ParseWire("DRIVE"));
        Assert.Equal(InputMode.DryRun, InputModeExtensions.ParseWire("unknown"));
    }
}
