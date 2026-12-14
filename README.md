# ITFix Pro

Installable Windows IT Auto-Troubleshooter built for IT Executives:

- **Layer 1 (Offline, 0 API Calls):** Quick Full Scan, Network & Wi-Fi (including same-subnet LAN+Wi-Fi conflict detection), Slow PC & Temp Cleanup, Software & App Crashes, Printer/Audio/USB Devices, and Windows Health & Updates.
- **Custom Tools (Plugins):** Add new PowerShell troubleshooters directly inside the app (`%LOCALAPPDATA%\ITFixPro\plugins\`) without rebuilding.
- **Layer 2 (Google Gemini AI):** Token-efficient custom issue troubleshooter (`gemini-3.5-flash-lite` / `gemini-3.5-flash` / `gemini-3.6-flash`) with DPAPI-encrypted API key storage and destructive-command guardrails.
- **Built-in GitHub Auto-Updater:** Checks `https://api.github.com/repos/azlalshah/ITFixPro/releases/latest` and installs new `ITFixPro_Setup.exe` releases in-place.

## Building a New Release

```powershell
.\build_release.ps1 -Version "1.2.0" -Notes "Describe what changed"
```

This runs `pytest`, builds `dist\ITFixPro\ITFixPro.exe`, runs `--self-test`, compiles `installer\output\ITFixPro_Setup.exe` via Inno Setup 6, and generates `installer\output\latest.json` with SHA-256 checksum.

Upload `installer\output\ITFixPro_Setup.exe` to a new GitHub Release tag (e.g. `v1.2.0`) so installed copies can auto-update in 1 click.
