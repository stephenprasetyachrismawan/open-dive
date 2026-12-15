using System;
using System.IO;
using System.Net.WebSockets;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using OpenDive.Core.Protocol;

namespace OpenDive.Windows.Client;

public sealed class BrainConnection : IAsyncDisposable
{
    private ClientWebSocket? _ws;
    private readonly SemaphoreSlim _sendLock = new(1, 1);
    private CancellationTokenSource? _cts;
    private Task? _recvTask;

    public bool IsConnected => _ws?.State == WebSocketState.Open;

    public event Action<Envelope>? EnvelopeReceived;
    public event Action<MediaFrame>? MediaReceived;
    public event Action<string>? Disconnected;

    public async Task ConnectAsync(Uri uri, CancellationToken ct = default)
    {
        await DisconnectAsync();
        _ws = new ClientWebSocket();
        await _ws.ConnectAsync(uri, ct);
        _cts = new CancellationTokenSource();
        _recvTask = Task.Run(() => ReceiveLoopAsync(_cts.Token));
    }

    public async Task SendEnvelopeAsync(Envelope env, CancellationToken ct = default)
    {
        if (_ws is null || _ws.State != WebSocketState.Open)
            return;
        byte[] bytes = Encoding.UTF8.GetBytes(env.Encode());
        await _sendLock.WaitAsync(ct);
        try
        {
            await _ws.SendAsync(bytes, WebSocketMessageType.Text, endOfMessage: true, ct);
        }
        finally
        {
            _sendLock.Release();
        }
    }

    public async Task SendMediaAsync(MediaFrame frame, CancellationToken ct = default)
    {
        if (_ws is null || _ws.State != WebSocketState.Open)
            return;
        byte[] bytes = frame.Encode();
        await _sendLock.WaitAsync(ct);
        try
        {
            await _ws.SendAsync(bytes, WebSocketMessageType.Binary, endOfMessage: true, ct);
        }
        finally
        {
            _sendLock.Release();
        }
    }

    private async Task ReceiveLoopAsync(CancellationToken ct)
    {
        var buffer = new byte[65536];
        using var ms = new MemoryStream();
        try
        {
            while (_ws is { State: WebSocketState.Open } && !ct.IsCancellationRequested)
            {
                ms.SetLength(0);
                WebSocketReceiveResult res;
                do
                {
                    res = await _ws.ReceiveAsync(buffer, ct);
                    if (res.MessageType == WebSocketMessageType.Close)
                    {
                        Disconnected?.Invoke("Closed by brain");
                        return;
                    }
                    ms.Write(buffer, 0, res.Count);
                } while (!res.EndOfMessage);

                if (res.MessageType == WebSocketMessageType.Text)
                {
                    string json = Encoding.UTF8.GetString(ms.GetBuffer(), 0, (int)ms.Length);
                    var env = Envelope.Decode(json);
                    EnvelopeReceived?.Invoke(env);
                }
                else if (res.MessageType == WebSocketMessageType.Binary)
                {
                    DecodeAndDispatchBinary(ms.GetBuffer(), (int)ms.Length);
                }
            }
        }
        catch (OperationCanceledException)
        {
        }
        catch (Exception ex)
        {
            Disconnected?.Invoke(ex.Message);
        }
    }

    private void DecodeAndDispatchBinary(byte[] buffer, int length)
    {
        var frame = MediaFrame.Decode(buffer.AsSpan(0, length));
        MediaReceived?.Invoke(frame);
    }

    public async Task DisconnectAsync()
    {
        _cts?.Cancel();
        if (_ws is { State: WebSocketState.Open })
        {
            try { await _ws.CloseAsync(WebSocketCloseStatus.NormalClosure, "bye", CancellationToken.None); }
            catch { }
        }
        if (_recvTask is not null)
        {
            try { await _recvTask; } catch { }
            _recvTask = null;
        }
        _ws?.Dispose();
        _ws = null;
        _cts?.Dispose();
        _cts = null;
    }

    public async ValueTask DisposeAsync()
    {
        await DisconnectAsync();
        _sendLock.Dispose();
    }
}
