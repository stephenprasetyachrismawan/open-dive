using System.Buffers.Binary;

namespace OpenDive.Core.Protocol;

public enum MediaKind : byte
{
    JpegFrame = 1,
    MicPcm16_16k = 2,
    AgentPcm16_24k = 3
}

/// <summary>
/// Big-endian binary frame header (>BdI = 13 bytes) matching the Python Brain protocol.
/// </summary>
public readonly record struct MediaFrame(MediaKind Kind, double TimestampSeconds, uint Sequence, byte[] Payload)
{
    public const int HeaderSize = 13;

    public byte[] Encode()
    {
        var buffer = new byte[HeaderSize + Payload.Length];
        buffer[0] = (byte)Kind;
        BinaryPrimitives.WriteDoubleBigEndian(buffer.AsSpan(1, 8), TimestampSeconds);
        BinaryPrimitives.WriteUInt32BigEndian(buffer.AsSpan(9, 4), Sequence);
        Payload.CopyTo(buffer.AsSpan(HeaderSize));
        return buffer;
    }

    public static MediaFrame Decode(ReadOnlySpan<byte> data)
    {
        if (data.Length < HeaderSize)
            throw new ArgumentException($"MediaFrame requires at least {HeaderSize} bytes, got {data.Length}");
        var kind = (MediaKind)data[0];
        var ts = BinaryPrimitives.ReadDoubleBigEndian(data.Slice(1, 8));
        var seq = BinaryPrimitives.ReadUInt32BigEndian(data.Slice(9, 4));
        var payload = data.Slice(HeaderSize).ToArray();
        return new MediaFrame(kind, ts, seq, payload);
    }
}
