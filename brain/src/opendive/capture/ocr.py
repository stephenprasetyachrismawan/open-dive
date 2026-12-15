"""Local OCR fallback engine: Windows WinRT OcrEngine or Tesseract CLI."""
from __future__ import annotations

import asyncio
import shutil
import sys
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path

OcrRunner = Callable[[list[str], float], Awaitable[tuple[int, str, str]]]


async def _default_ocr_runner(cmd: list[str], timeout_s: float) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out_b, err_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        return 124, "", f"OCR timed out after {timeout_s:.1f}s"
    return (
        proc.returncode if proc.returncode is not None else 1,
        out_b.decode("utf-8", errors="replace"),
        err_b.decode("utf-8", errors="replace"),
    )


class LocalOcrEngine:
    """Extracts visible window text locally when UI Automation exposes few controls."""

    def __init__(
        self,
        *,
        backend: str = "auto",
        runner: OcrRunner | None = None,
        which: Callable[[str], str | None] | None = None,
        platform: str | None = None,
    ) -> None:
        self.backend = (backend or "auto").lower()
        self._runner = runner or _default_ocr_runner
        self._which = which or shutil.which
        self._platform = platform or sys.platform

    async def extract_text(self, jpeg: bytes, *, max_chars: int = 4000) -> str:
        if not jpeg or self.backend == "none":
            return ""

        use_winrt = self.backend == "winrt" or (self.backend == "auto" and self._platform == "win32")
        if use_winrt:
            ps = self._which("powershell.exe") or self._which("powershell")
            if ps:
                text = await self._run_winrt_ocr(ps, jpeg)
                if text:
                    return text[:max_chars]

        use_tess = self.backend == "tesseract" or self.backend == "auto"
        if use_tess:
            tess = self._which("tesseract")
            if tess:
                text = await self._run_tesseract_ocr(tess, jpeg)
                if text:
                    return text[:max_chars]

        return ""

    async def _run_winrt_ocr(self, powershell_exe: str, jpeg: bytes) -> str:
        with tempfile.TemporaryDirectory(prefix="opendive-ocr-") as tmpdir:
            img_path = Path(tmpdir) / "frame.jpg"
            img_path.write_bytes(jpeg)
            escaped = str(img_path).replace("'", "''")
            script = (
                "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
                "[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime] | Out-Null; "
                "[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime] | Out-Null; "
                "[Windows.Media.Ocr.OcrEngine,Windows.Media.Ocr,ContentType=WindowsRuntime] | Out-Null; "
                "$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.IsGenericMethod })[0]; "
                "Function Await($WinRtTask, $ResultType) { $m = $asTaskGeneric.MakeGenericMethod($ResultType); $t = $m.Invoke($null, @($WinRtTask)); $t.Wait(-1) | Out-Null; $t.Result }; "
                f"$file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync('{escaped}')) ([Windows.Storage.StorageFile]); "
                "$stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream]); "
                "$decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder]); "
                "$bmp = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap]); "
                "$ocr = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages(); "
                "$res = Await ($ocr.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult]); "
                "$stream.Dispose(); "
                "Write-Output $res.Text"
            )
            code, stdout, _ = await self._runner(
                [powershell_exe, "-NoProfile", "-NonInteractive", "-Command", script],
                10.0,
            )
            return stdout.strip() if code == 0 else ""

    async def _run_tesseract_ocr(self, tess_exe: str, jpeg: bytes) -> str:
        with tempfile.TemporaryDirectory(prefix="opendive-tess-") as tmpdir:
            img_path = Path(tmpdir) / "frame.jpg"
            img_path.write_bytes(jpeg)
            code, stdout, _ = await self._runner(
                [tess_exe, str(img_path), "stdout", "--psm", "6"],
                10.0,
            )
            return stdout.strip() if code == 0 else ""


def detect_ocr_backend(
    *,
    which: Callable[[str], str | None] | None = None,
    platform: str | None = None,
) -> str:
    finder = which or shutil.which
    plat = platform or sys.platform
    if plat == "win32" and (finder("powershell.exe") or finder("powershell")):
        return "windows-winrt-ocr (offline)"
    if finder("tesseract"):
        return "tesseract CLI (offline)"
    return "unavailable (WinRT OCR on Windows or install tesseract)"
