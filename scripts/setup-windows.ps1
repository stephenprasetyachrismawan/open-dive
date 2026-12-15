$ErrorActionPreference = "Stop"

Write-Host "=== OpenDive for Windows Setup ===" -ForegroundColor Cyan

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

# 1. Python Brain virtual environment
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python 3.11+ is required on PATH."
}

if (-not (Test-Path ".venv")) {
    Write-Host "Creating Python virtual environment (.venv)..."
    python -m venv .venv
}

Write-Host "Installing OpenDive Python Brain + voice + dev dependencies..."
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\pip.exe" install -e ".[voice,dev]"

# 2. Check .NET 8+ SDK and build WPF shell
if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    throw ".NET 8 SDK (or newer) is required to build OpenDive.Windows."
}

Write-Host "Building OpenDive Windows C# / WPF solution (Release)..."
dotnet test windows\OpenDive.sln
dotnet build windows\OpenDive.sln -c Release

# 3. Check morluto/rea (rea-agents) and CLI AI tools
Write-Host "`nRunning OpenDive Doctor..."
& ".\.venv\Scripts\opendive.exe" doctor

Write-Host "`nSetup complete! Run .\scripts\run-dev.ps1 to start OpenDive." -ForegroundColor Green
