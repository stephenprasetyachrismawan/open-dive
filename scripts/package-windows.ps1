$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$OutDir = Join-Path $Root "dist\OpenDive-win-x64"
if (Test-Path $OutDir) {
    Remove-Item -Recurse -Force $OutDir
}
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

Write-Host "Publishing OpenDive.Windows (win-x64 Release)..." -ForegroundColor Cyan
dotnet publish windows\src\OpenDive.Windows\OpenDive.Windows.csproj `
    -c Release `
    -r win-x64 `
    --self-contained false `
    -o $OutDir

Write-Host "Staging Python Brain & companion scripts..." -ForegroundColor Cyan
Copy-Item -Recurse -Force "brain" (Join-Path $OutDir "brain")
Copy-Item -Force "pyproject.toml", "opendive.toml.example", "README.md", "LICENSE" $OutDir
New-Item -ItemType Directory -Force -Path (Join-Path $OutDir "scripts") | Out-Null
Copy-Item -Force "scripts\setup-windows.ps1", "scripts\run-dev.ps1" (Join-Path $OutDir "scripts")

Write-Host "Portable bundle ready at $OutDir" -ForegroundColor Green
