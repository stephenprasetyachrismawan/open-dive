$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$AppExe = Get-ChildItem -Path "windows\src\OpenDive.Windows\bin\Release" -Filter "OpenDive.exe" -Recurse | Select-Object -First 1
if (-not $AppExe) {
    Write-Host "OpenDive.exe not built yet; running setup first..."
    & "$PSScriptRoot\setup-windows.ps1"
    $AppExe = Get-ChildItem -Path "windows\src\OpenDive.Windows\bin\Release" -Filter "OpenDive.exe" -Recurse | Select-Object -First 1
}

Write-Host "Starting OpenDive for Windows ($($AppExe.FullName))..." -ForegroundColor Cyan
Start-Process -FilePath $AppExe.FullName
