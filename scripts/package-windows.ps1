param(
    [string]$Version = "0.1.0",
    [string]$PythonVersion = "3.12.10",
    [string]$OutputDir = "",
    [switch]$SkipPythonEmbed
)

$ErrorActionPreference = "Stop"

$Version = $Version.TrimStart('v', 'V')
if ($Version -notmatch '^\d+\.\d+\.\d+(\.\d+)?$') {
    throw "Invalid Windows/MSI version '$Version'. Expected numeric X.Y.Z or X.Y.Z.W."
}

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$OutDir = if ([string]::IsNullOrWhiteSpace($OutputDir)) {
    Join-Path $Root "dist\OpenDive-win-x64"
} else {
    $OutputDir
}

if (Test-Path $OutDir) {
    Remove-Item -Recurse -Force $OutDir
}
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

Write-Host "Publishing self-contained OpenDive.Windows (win-x64 Release, v$Version)..." -ForegroundColor Cyan
dotnet publish windows\src\OpenDive.Windows\OpenDive.Windows.csproj `
    -c Release `
    -r win-x64 `
    --self-contained true `
    -p:PublishSingleFile=false `
    -p:DebugType=none `
    -p:DebugSymbols=false `
    -p:Version=$Version `
    -o $OutDir
if ($LASTEXITCODE -ne 0) {
    throw "dotnet publish failed with exit code $LASTEXITCODE"
}

$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)

if (-not $SkipPythonEmbed) {
    $CacheDir = Join-Path $Root "dist\.cache"
    New-Item -ItemType Directory -Force -Path $CacheDir | Out-Null

    $EmbedZipName = "python-$PythonVersion-embed-amd64.zip"
    $EmbedZipPath = Join-Path $CacheDir $EmbedZipName
    $EmbedUrl = "https://www.python.org/ftp/python/$PythonVersion/$EmbedZipName"

    if (-not (Test-Path $EmbedZipPath)) {
        Write-Host "Downloading official Python embeddable runtime ($EmbedUrl)..." -ForegroundColor Cyan
        Invoke-WebRequest -Uri $EmbedUrl -OutFile $EmbedZipPath -UseBasicParsing
    } else {
        Write-Host "Using cached Python embeddable archive ($EmbedZipPath)..." -ForegroundColor Cyan
    }

    $PythonDir = Join-Path $OutDir "python"
    New-Item -ItemType Directory -Force -Path $PythonDir | Out-Null
    Expand-Archive -Path $EmbedZipPath -DestinationPath $PythonDir -Force

    $PyParts = $PythonVersion.Split('.')
    $PyTag = "$($PyParts[0])$($PyParts[1])"
    $PthFile = Join-Path $PythonDir "python$PyTag._pth"
    [System.IO.File]::WriteAllLines(
        $PthFile,
        @(
            "python$PyTag.zip",
            ".",
            "Lib\site-packages",
            "import site"
        ),
        $Utf8NoBom
    )

    $SitePackages = Join-Path $PythonDir "Lib\site-packages"
    New-Item -ItemType Directory -Force -Path $SitePackages | Out-Null

    Write-Host "Installing OpenDive Python Brain & runtime dependencies into bundled site-packages..." -ForegroundColor Cyan
    python -m pip install --no-compile --upgrade --target $SitePackages .
    if ($LASTEXITCODE -ne 0) {
        throw "pip install into bundled site-packages failed with exit code $LASTEXITCODE"
    }

    Get-ChildItem -Path $SitePackages -Directory -Filter "__pycache__" -Recurse -Force -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

    $BundledPyExe = Join-Path $PythonDir "python.exe"
    Write-Host "Running isolated smoke checks with bundled Python ($BundledPyExe)..." -ForegroundColor Cyan
    $PrevNoUserSite = $env:PYTHONNOUSERSITE
    $PrevUtf8 = $env:PYTHONUTF8
    try {
        $env:PYTHONNOUSERSITE = "1"
        $env:PYTHONUTF8 = "1"

        & $BundledPyExe -m opendive --version
        if ($LASTEXITCODE -ne 0) { throw "Bundled python --version failed ($LASTEXITCODE)" }

        & $BundledPyExe -m opendive doctor --json-out | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Bundled python doctor failed ($LASTEXITCODE)" }

        & $BundledPyExe -m opendive run --provider fake:demo --dry-run --text "bundle smoke test"
        if ($LASTEXITCODE -ne 0) { throw "Bundled python smoke run failed ($LASTEXITCODE)" }
    } finally {
        $env:PYTHONNOUSERSITE = $PrevNoUserSite
        $env:PYTHONUTF8 = $PrevUtf8
    }
}

$CmdShimPath = Join-Path $OutDir "opendive.cmd"
$CmdContent = @(
    "@echo off",
    "setlocal",
    "set PYTHONNOUSERSITE=1",
    "set PYTHONUTF8=1",
    "`"%~dp0python\python.exe`" -m opendive %*"
) -join "`r`n"
[System.IO.File]::WriteAllText($CmdShimPath, $CmdContent + "`r`n", $Utf8NoBom)

Write-Host "Copying config example, README, and LICENSE..." -ForegroundColor Cyan
Copy-Item -Force "opendive.toml.example", "README.md", "LICENSE" $OutDir

Write-Host "Self-contained portable bundle ready at $OutDir" -ForegroundColor Green
