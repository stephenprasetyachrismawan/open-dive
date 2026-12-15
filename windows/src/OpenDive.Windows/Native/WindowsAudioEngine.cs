using System;
using System.Collections.Concurrent;
using System.Runtime.InteropServices;
using System.Threading;

namespace OpenDive.Windows.Native;

/// <summary>
/// WinMM PCM16 16kHz microphone capture (active only while PTT or Live is active)
/// and PCM16 24kHz playback for agent voice responses.
/// </summary>
public sealed class WindowsAudioEngine : IDisposable
{
    private const int CALLBACK_FUNCTION = 0x00030000;
    private const int MM_WIM_DATA = 0x3C0;
    private const int MM_WOM_DONE = 0x3BD;
    private const uint WAVE_FORMAT_PCM = 1;

    private delegate void WaveInProc(IntPtr hwi, uint uMsg, IntPtr dwInstance, IntPtr dwParam1, IntPtr dwParam2);
    private delegate void WaveOutProc(IntPtr hwo, uint uMsg, IntPtr dwInstance, IntPtr dwParam1, IntPtr dwParam2);

    [StructLayout(LayoutKind.Sequential)]
    private struct WAVEFORMATEX
    {
        public ushort wFormatTag;
        public ushort nChannels;
        public uint nSamplesPerSec;
        public uint nAvgBytesPerSec;
        public ushort nBlockAlign;
        public ushort wBitsPerSample;
        public ushort cbSize;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct WAVEHDR
    {
        public IntPtr lpData;
        public uint dwBufferLength;
        public uint dwBytesRecorded;
        public IntPtr dwUser;
        public uint dwFlags;
        public uint dwLoops;
        public IntPtr lpNext;
        public IntPtr reserved;
    }

    [DllImport("winmm.dll")]
    private static extern int waveInOpen(out IntPtr phwi, uint uDeviceID, ref WAVEFORMATEX pwfx, WaveInProc dwCallback, IntPtr dwInstance, uint fdwOpen);
    [DllImport("winmm.dll")]
    private static extern int waveInPrepareHeader(IntPtr hwi, IntPtr pwh, int cbwh);
    [DllImport("winmm.dll")]
    private static extern int waveInUnprepareHeader(IntPtr hwi, IntPtr pwh, int cbwh);
    [DllImport("winmm.dll")]
    private static extern int waveInAddBuffer(IntPtr hwi, IntPtr pwh, int cbwh);
    [DllImport("winmm.dll")]
    private static extern int waveInStart(IntPtr hwi);
    [DllImport("winmm.dll")]
    private static extern int waveInStop(IntPtr hwi);
    [DllImport("winmm.dll")]
    private static extern int waveInReset(IntPtr hwi);
    [DllImport("winmm.dll")]
    private static extern int waveInClose(IntPtr hwi);

    [DllImport("winmm.dll")]
    private static extern int waveOutOpen(out IntPtr phwo, uint uDeviceID, ref WAVEFORMATEX pwfx, WaveOutProc dwCallback, IntPtr dwInstance, uint fdwOpen);
    [DllImport("winmm.dll")]
    private static extern int waveOutPrepareHeader(IntPtr hwo, IntPtr pwh, int cbwh);
    [DllImport("winmm.dll")]
    private static extern int waveOutUnprepareHeader(IntPtr hwo, IntPtr pwh, int cbwh);
    [DllImport("winmm.dll")]
    private static extern int waveOutWrite(IntPtr hwo, IntPtr pwh, int cbwh);
    [DllImport("winmm.dll")]
    private static extern int waveOutReset(IntPtr hwo);
    [DllImport("winmm.dll")]
    private static extern int waveOutClose(IntPtr hwo);

    private readonly WaveInProc _inCallback;
    private readonly WaveOutProc _outCallback;
    private IntPtr _hWaveIn = IntPtr.Zero;
    private IntPtr _hWaveOut = IntPtr.Zero;
    private readonly (IntPtr Hdr, IntPtr Buf, int Size)[] _inBuffers = new (IntPtr, IntPtr, int)[4];
    private readonly ConcurrentQueue<IntPtr> _outCleanups = new();
    private volatile bool _capturing;
    private int _activePlaybackBuffers;

    public bool IsPlaying => Volatile.Read(ref _activePlaybackBuffers) > 0;
    public event Action<byte[], double>? AudioCaptured;

    public WindowsAudioEngine()
    {
        _inCallback = OnWaveIn;
        _outCallback = OnWaveOut;
    }

    public bool StartCapture()
    {
        if (_capturing)
            return true;

        var fmt = new WAVEFORMATEX
        {
            wFormatTag = (ushort)WAVE_FORMAT_PCM,
            nChannels = 1,
            nSamplesPerSec = 16000,
            wBitsPerSample = 16,
            nBlockAlign = 2,
            nAvgBytesPerSec = 32000,
            cbSize = 0
        };

        if (waveInOpen(out _hWaveIn, 0xFFFFFFFF, ref fmt, _inCallback, IntPtr.Zero, CALLBACK_FUNCTION) != 0)
            return false;

        int bufBytes = 3200; // 100ms at 16kHz 16-bit mono
        int hdrSize = Marshal.SizeOf<WAVEHDR>();
        for (int i = 0; i < _inBuffers.Length; i++)
        {
            IntPtr buf = Marshal.AllocHGlobal(bufBytes);
            IntPtr hdr = Marshal.AllocHGlobal(hdrSize);
            var wh = new WAVEHDR { lpData = buf, dwBufferLength = (uint)bufBytes };
            Marshal.StructureToPtr(wh, hdr, false);
            waveInPrepareHeader(_hWaveIn, hdr, hdrSize);
            waveInAddBuffer(_hWaveIn, hdr, hdrSize);
            _inBuffers[i] = (hdr, buf, bufBytes);
        }

        _capturing = true;
        waveInStart(_hWaveIn);
        return true;
    }

    public void StopCapture()
    {
        if (!_capturing)
            return;
        _capturing = false;

        if (_hWaveIn != IntPtr.Zero)
        {
            waveInStop(_hWaveIn);
            waveInReset(_hWaveIn);
            int hdrSize = Marshal.SizeOf<WAVEHDR>();
            for (int i = 0; i < _inBuffers.Length; i++)
            {
                var (hdr, buf, _) = _inBuffers[i];
                if (hdr != IntPtr.Zero)
                {
                    waveInUnprepareHeader(_hWaveIn, hdr, hdrSize);
                    Marshal.FreeHGlobal(hdr);
                }
                if (buf != IntPtr.Zero)
                    Marshal.FreeHGlobal(buf);
                _inBuffers[i] = default;
            }
            waveInClose(_hWaveIn);
            _hWaveIn = IntPtr.Zero;
        }
    }

    private void OnWaveIn(IntPtr hwi, uint uMsg, IntPtr dwInstance, IntPtr dwParam1, IntPtr dwParam2)
    {
        if (uMsg != MM_WIM_DATA || !_capturing || dwParam1 == IntPtr.Zero)
            return;

        var hdr = Marshal.PtrToStructure<WAVEHDR>(dwParam1);
        if (hdr.dwBytesRecorded > 0 && hdr.lpData != IntPtr.Zero)
        {
            byte[] pcm = new byte[hdr.dwBytesRecorded];
            Marshal.Copy(hdr.lpData, pcm, 0, pcm.Length);
            double rms = ComputeRms(pcm);
            AudioCaptured?.Invoke(pcm, rms);
        }
        if (_capturing && _hWaveIn != IntPtr.Zero)
            waveInAddBuffer(_hWaveIn, dwParam1, Marshal.SizeOf<WAVEHDR>());
    }

    public void PlayPcm24k(byte[] pcm)
    {
        if (pcm.Length == 0)
            return;
        DrainPlaybackCleanups();
        if (_hWaveOut == IntPtr.Zero)
        {
            var fmt = new WAVEFORMATEX
            {
                wFormatTag = (ushort)WAVE_FORMAT_PCM,
                nChannels = 1,
                nSamplesPerSec = 24000,
                wBitsPerSample = 16,
                nBlockAlign = 2,
                nAvgBytesPerSec = 48000,
                cbSize = 0
            };
            if (waveOutOpen(out _hWaveOut, 0xFFFFFFFF, ref fmt, _outCallback, IntPtr.Zero, CALLBACK_FUNCTION) != 0)
                return;
        }

        int hdrSize = Marshal.SizeOf<WAVEHDR>();
        IntPtr buf = Marshal.AllocHGlobal(pcm.Length);
        Marshal.Copy(pcm, 0, buf, pcm.Length);
        IntPtr hdr = Marshal.AllocHGlobal(hdrSize);
        var wh = new WAVEHDR { lpData = buf, dwBufferLength = (uint)pcm.Length };
        Marshal.StructureToPtr(wh, hdr, false);
        waveOutPrepareHeader(_hWaveOut, hdr, hdrSize);
        Interlocked.Increment(ref _activePlaybackBuffers);
        int rc = waveOutWrite(_hWaveOut, hdr, hdrSize);
        if (rc != 0)
            Interlocked.Decrement(ref _activePlaybackBuffers);
    }

    public void StopPlayback()
    {
        if (_hWaveOut != IntPtr.Zero)
        {
            waveOutReset(_hWaveOut);
            DrainPlaybackCleanups();
        }
        Interlocked.Exchange(ref _activePlaybackBuffers, 0);
    }

    private void OnWaveOut(IntPtr hwo, uint uMsg, IntPtr dwInstance, IntPtr dwParam1, IntPtr dwParam2)
    {
        if (uMsg == MM_WOM_DONE && dwParam1 != IntPtr.Zero)
        {
            _outCleanups.Enqueue(dwParam1);
            int val = Interlocked.Decrement(ref _activePlaybackBuffers);
            if (val < 0)
                Interlocked.Exchange(ref _activePlaybackBuffers, 0);
        }
    }

    private void DrainPlaybackCleanups()
    {
        int hdrSize = Marshal.SizeOf<WAVEHDR>();
        while (_outCleanups.TryDequeue(out var hdr))
        {
            var wh = Marshal.PtrToStructure<WAVEHDR>(hdr);
            if (_hWaveOut != IntPtr.Zero)
                waveOutUnprepareHeader(_hWaveOut, hdr, hdrSize);
            if (wh.lpData != IntPtr.Zero)
                Marshal.FreeHGlobal(wh.lpData);
            Marshal.FreeHGlobal(hdr);
        }
    }

    private static double ComputeRms(byte[] pcm)
    {
        int count = pcm.Length / 2;
        if (count == 0) return 0.0;
        double sum = 0.0;
        for (int i = 0; i < count * 2; i += 2)
        {
            short sample = BitConverter.ToInt16(pcm, i);
            sum += sample * (double)sample;
        }
        return Math.Sqrt(sum / count) / 32768.0;
    }

    public void Dispose()
    {
        StopCapture();
        if (_hWaveOut != IntPtr.Zero)
        {
            StopPlayback();
            waveOutClose(_hWaveOut);
            _hWaveOut = IntPtr.Zero;
        }
    }
}
