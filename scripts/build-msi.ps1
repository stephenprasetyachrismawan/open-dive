param(
    [string]$Version = "0.1.0",
    [string]$PythonVersion = "3.12.10",
    [switch]$SkipPackage
)

$ErrorActionPreference = "Stop"

$Version = $Version.TrimStart('v', 'V')
if ($Version -notmatch '^\d+\.\d+\.\d+(\.\d+)?$') {
    throw "Invalid Windows/MSI version '$Version'. Expected numeric X.Y.Z or X.Y.Z.W."
}

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

if (-not $SkipPackage) {
    & "$PSScriptRoot\package-windows.ps1" -Version $Version -PythonVersion $PythonVersion
}

$PayloadRel = Join-Path $Root "dist\OpenDive-win-x64"
if (-not (Test-Path (Join-Path $PayloadRel "OpenDive.exe"))) {
    throw "OpenDive.exe not found in $PayloadRel. Run package-windows.ps1 first."
}
$PayloadDir = (Resolve-Path $PayloadRel).Path.TrimEnd('\')

Write-Host "Building WiX v5 MSI installer (v$Version) from $PayloadDir..." -ForegroundColor Cyan
dotnet build windows\installer\OpenDive.Installer.wixproj `
    -c Release `
    -p:Version=$Version `
    -p:PayloadDir="$PayloadDir"
if ($LASTEXITCODE -ne 0) {
    throw "WiX MSI build failed with exit code $LASTEXITCODE"
}

$BuiltMsi = Get-ChildItem -Path "windows\installer\bin" -Filter "OpenDive-$Version-win-x64.msi" -Recurse |
    Select-Object -First 1
if (-not $BuiltMsi) {
    $BuiltMsi = Get-ChildItem -Path "windows\installer\bin" -Filter "*.msi" -Recurse | Select-Object -First 1
}
if (-not $BuiltMsi) {
    throw "No .msi file produced under windows\installer\bin"
}

$DistDir = Join-Path $Root "dist"
New-Item -ItemType Directory -Force -Path $DistDir | Out-Null

$MsiName = "OpenDive-$Version-win-x64.msi"
$MsiDest = Join-Path $DistDir $MsiName
Copy-Item -Force $BuiltMsi.FullName $MsiDest

$ZipName = "OpenDive-$Version-win-x64-portable.zip"
$ZipDest = Join-Path $DistDir $ZipName
if (Test-Path $ZipDest) {
    Remove-Item -Force $ZipDest
}
Write-Host "Creating portable zip archive ($ZipDest)..." -ForegroundColor Cyan
Compress-Archive -Path "$PayloadDir\*" -DestinationPath $ZipDest -Force

$SumsPath = Join-Path $DistDir "SHA256SUMS.txt"
$Lines = @()
foreach ($ArtifactName in @($MsiName, $ZipName)) {
    $Hash = (Get-FileHash -Path (Join-Path $DistDir $ArtifactName) -Algorithm SHA256).Hash.ToLowerInvariant()
    $Lines += "$Hash  $ArtifactName"
}
$Utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines($SumsPath, $Lines, $Utf8NoBom)

Write-Host "MSI ready        : $MsiDest" -ForegroundColor Green
Write-Host "Portable ZIP ready: $ZipDest" -ForegroundColor Green
Write-Host "SHA256SUMS ready  : $SumsPath" -ForegroundColor Green
