param(
    [string]$Version = "1.1.0",
    [string]$Notes = "Bug fixes and improvements",
    [string]$DownloadBaseUrl = ""
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "=== Building ITFix Pro v$Version ===" -ForegroundColor Cyan

# 1. Update src/version.py and installer/ITFixPro.iss
$versionPy = Join-Path $Root "src\version.py"
@"
"""Application version metadata for ITFix Pro."""

APP_VERSION = "$Version"
"@ | Set-Content -Path $versionPy -Encoding UTF8

$issPath = Join-Path $Root "installer\ITFixPro.iss"
$issContent = Get-Content -Path $issPath -Raw -Encoding UTF8
$issContent = [regex]::Replace($issContent, "(?m)^AppVersion=.*$", "AppVersion=$Version")
Set-Content -Path $issPath -Value $issContent -Encoding UTF8 -NoNewline

# 2. Run pytest
Write-Host "`n--- Running pytest ---" -ForegroundColor Yellow
& ".\.venv\Scripts\pytest.exe" -v
if ($LASTEXITCODE -ne 0) {
    throw "Pytest failed! Release build aborted."
}

# 3. Build ITFixPro.exe with PyInstaller
Write-Host "`n--- Building ITFixPro.exe ---" -ForegroundColor Yellow
& ".\.venv\Scripts\pyinstaller.exe" --noconfirm --onedir --windowed --name ITFixPro --collect-data customtkinter main.py
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed! Release build aborted."
}

# 4. Smoke test built executable
Write-Host "`n--- Running ITFixPro.exe --self-test ---" -ForegroundColor Yellow
$p = Start-Process -FilePath ".\dist\ITFixPro\ITFixPro.exe" -ArgumentList "--self-test" -Wait -PassThru -NoNewWindow
if ($p.ExitCode -ne 0) {
    throw "Self-test failed with exit code $($p.ExitCode)! Release build aborted."
}

# 5. Compile Inno Setup Installer
$isccCandidates = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
    "C:\Program Files\Inno Setup 6\ISCC.exe"
)
$iscc = $isccCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) {
    throw "Inno Setup 6 (ISCC.exe) not found!"
}

Write-Host "`n--- Compiling ITFixPro_Setup.exe ---" -ForegroundColor Yellow
& $iscc $issPath
if ($LASTEXITCODE -ne 0) {
    throw "ISCC.exe failed! Release build aborted."
}

# 6. Compute SHA-256 and write installer/output/latest.json
$setupExe = Join-Path $Root "installer\output\ITFixPro_Setup.exe"
$hash = (Get-FileHash -Path $setupExe -Algorithm SHA256).Hash.ToLower()
$downloadUrl = if ($DownloadBaseUrl) {
    "$($DownloadBaseUrl.TrimEnd('/'))/ITFixPro_Setup.exe"
} else {
    "https://github.com/azlalshah/ITFixPro/releases/download/v$Version/ITFixPro_Setup.exe"
}

$manifest = [ordered]@{
    version      = $Version
    download_url = $downloadUrl
    sha256       = $hash
    notes        = $Notes
} | ConvertTo-Json -Depth 3

$latestJson = Join-Path $Root "installer\output\latest.json"
Set-Content -Path $latestJson -Value $manifest -Encoding UTF8

Write-Host "`n=== Release Build Complete ===" -ForegroundColor Green
Write-Host "Installer : $setupExe"
Write-Host "Manifest  : $latestJson"
Write-Host "SHA-256   : $hash"
