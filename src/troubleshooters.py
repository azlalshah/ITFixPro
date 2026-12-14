"""Built-in Layer 1 offline PowerShell troubleshooters (0 Gemini API calls)."""

from __future__ import annotations

from dataclasses import dataclass

from src.runner import is_admin, run_powershell


@dataclass(frozen=True)
class TroubleshootCategory:
    """Definition of a built-in diagnostic and auto-fix category."""

    key: str
    title: str
    subtitle: str
    diagnose_script: str
    fix_script: str
    fix_requires_admin: bool = False
    fix_timeout: int = 90


CATEGORIES: dict[str, TroubleshootCategory] = {
    "full_scan": TroubleshootCategory(
        key="full_scan",
        title="Quick Full Health Scan",
        subtitle="Fast read-only check of Network, CPU/RAM/Disk, App Crashes, Devices, and Windows Services.",
        diagnose_script=r"""
Write-Output "=== SYSTEM SUMMARY ==="
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$ramTotal = [math]::Round($cs.TotalPhysicalMemory / 1GB, 1)
$ramFree = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
Write-Output ("OS: {0} ({1})" -f $os.Caption, $os.Version)
Write-Output ("RAM: {0} GB free / {1} GB total" -f $ramFree, $ramTotal)
Write-Output ("Uptime: {0}" -f ((Get-Date) - $os.LastBootUpTime).ToString("dd\.hh\:mm"))

Write-Output "`n=== DISK SPACE ==="
Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
    $free = [math]::Round($_.FreeSpace / 1GB, 1)
    $size = [math]::Round($_.Size / 1GB, 1)
    Write-Output ("Drive {0} -> {1} GB free / {2} GB total" -f $_.DeviceID, $free, $size)
}

Write-Output "`n=== NETWORK ==="
Get-NetAdapter | Where-Object { $_.Status -eq 'Up' } | ForEach-Object {
    Write-Output ("{0}: {1} ({2})" -f $_.Name, $_.InterfaceDescription, $_.LinkSpeed)
}
$pingOk = Test-Connection -ComputerName 1.1.1.1 -Count 1 -Quiet -ErrorAction SilentlyContinue
Write-Output ("Internet Ping (1.1.1.1): {0}" -f ($(if ($pingOk) { "OK" } else { "FAILED" })))

Write-Output "`n=== RECENT APP CRASHES (24h) ==="
$since = (Get-Date).AddHours(-24)
$errs = Get-WinEvent -FilterHashtable @{LogName='Application'; Level=2; StartTime=$since} -MaxEvents 5 -ErrorAction SilentlyContinue
if ($errs) {
    $errs | ForEach-Object { Write-Output ("[{0:HH:mm}] {1}: {2}" -f $_.TimeCreated, $_.ProviderName, ($_.Message -split "`n")[0]) }
} else {
    Write-Output "No application error events in last 24h."
}

Write-Output "`n=== DEVICE ERRORS ==="
$bad = Get-PnpDevice -Status Error -ErrorAction SilentlyContinue
if ($bad) {
    $bad | ForEach-Object { Write-Output ("ERROR: {0} ({1})" -f $_.FriendlyName, $_.InstanceId) }
} else {
    Write-Output "No PnP device errors."
}

Write-Output "`n=== KEY SERVICES ==="
@('Dnscache','Dhcp','Spooler','wuauserv','Audiosrv') | ForEach-Object {
    $svc = Get-Service -Name $_ -ErrorAction SilentlyContinue
    if ($svc) { Write-Output ("{0}: {1}" -f $svc.Name, $svc.Status) }
}
""",
        fix_script=r"""
Write-Output "Quick Full Health Scan is read-only. Select a specific category (Network, Performance, Software, Printer, or Windows) to run Auto-Fix."
""",
        fix_requires_admin=False,
        fix_timeout=45,
    ),
    "network": TroubleshootCategory(
        key="network",
        title="Network, Wi-Fi & LAN",
        subtitle="Checks Wi-Fi/LAN adapters, IP/Gateway/DNS, same-subnet LAN+Wi-Fi conflicts, proxy, and resets DNS/Winsock.",
        diagnose_script=r"""
Write-Output "=== ACTIVE ADAPTERS ==="
Get-NetAdapter | Where-Object { $_.Status -eq 'Up' } | Format-Table Name, InterfaceDescription, LinkSpeed -AutoSize | Out-String

Write-Output "=== WI-FI INTERFACE ==="
netsh wlan show interfaces

Write-Output "=== IPv4 CONFIGURATION ==="
$configs = Get-NetIPConfiguration | Where-Object { $_.NetAdapter.Status -eq 'Up' }
$gateways = @()
foreach ($c in $configs) {
    $ip = ($c.IPv4Address | Select-Object -First 1).IPAddress
    $gw = ($c.IPv4DefaultGateway | Select-Object -First 1).NextHop
    $dns = ($c.DNSServer | Where-Object { $_.AddressFamily -eq 2 } | Select-Object -First 1).ServerAddresses -join ", "
    Write-Output ("[{0}] IP: {1} | Gateway: {2} | DNS: {3}" -f $c.InterfaceAlias, $ip, $gw, $dns)
    if ($gw) { $gateways += "$($c.InterfaceAlias)=$gw" }
}

if ($configs.Count -gt 1) {
    $gwIps = $configs | ForEach-Object { ($_.IPv4DefaultGateway | Select-Object -First 1).NextHop } | Where-Object { $_ }
    if (($gwIps | Select-Object -Unique).Count -lt $gwIps.Count) {
        Write-Output "`n[WARNING] Multiple active interfaces share the SAME gateway IP! Windows will route traffic through Ethernet (lower metric) instead of Wi-Fi."
    }
}

Write-Output "`n=== CONNECTIVITY TESTS ==="
$firstGw = ($configs | ForEach-Object { ($_.IPv4DefaultGateway | Select-Object -First 1).NextHop } | Where-Object { $_ } | Select-Object -First 1)
if ($firstGw) {
    $gwPing = Test-Connection -ComputerName $firstGw -Count 2 -Quiet -ErrorAction SilentlyContinue
    Write-Output ("Gateway ({0}) Ping: {1}" -f $firstGw, ($(if ($gwPing) { "OK" } else { "FAILED" })))
}
$ipPing = Test-Connection -ComputerName 1.1.1.1 -Count 2 -Quiet -ErrorAction SilentlyContinue
Write-Output ("Internet IP (1.1.1.1) Ping: {0}" -f ($(if ($ipPing) { "OK" } else { "FAILED" })))
try {
    $dnsRes = Resolve-DnsName google.com -QuickTimeout -ErrorAction Stop | Select-Object -First 1
    Write-Output ("DNS Lookup (google.com): OK -> {0}" -f $dnsRes.IPAddress)
} catch {
    Write-Output ("DNS Lookup (google.com): FAILED ({0})" -f $_.Exception.Message)
}

Write-Output "`n=== PROXY STATUS ==="
$inet = Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings" -ErrorAction SilentlyContinue
Write-Output ("ProxyEnable: {0} | ProxyServer: {1}" -f $inet.ProxyEnable, $inet.ProxyServer)
""",
        fix_script=r"""
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
Write-Output "=== NETWORK AUTO-FIX ==="
Write-Output (ipconfig /flushdns)
Write-Output (ipconfig /registerdns)

$inet = Get-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings" -ErrorAction SilentlyContinue
if ($inet.ProxyEnable -eq 1 -and $inet.ProxyServer -match "127\.0\.0\.1|localhost") {
    Set-ItemProperty -Path "HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings" -Name ProxyEnable -Value 0
    Write-Output "Disabled stuck localhost WinINET proxy ($($inet.ProxyServer))."
}

if ($isAdmin) {
    Write-Output "`n--- Resetting Winsock & TCP/IP ---"
    netsh winsock reset
    netsh int ip reset
    Restart-Service -Name Dnscache -Force -ErrorAction SilentlyContinue
    Write-Output "Restarted DNS Client service."
    Write-Output "`n[NOTE] Winsock/IP reset completed. A reboot is recommended if internet is still down."
} else {
    Write-Output "`n[INFO] Running in Standard Mode: Winsock/IP reset skipped (relaunch as Admin for full TCP/IP reset)."
}
""",
        fix_requires_admin=True,
        fix_timeout=60,
    ),
    "performance": TroubleshootCategory(
        key="performance",
        title="Slow PC & Performance",
        subtitle="Inspects CPU/RAM load, top heavy processes, disk free space, startup apps, and cleans temp files safely.",
        diagnose_script=r"""
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$cpu = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
$ramTotal = [math]::Round($cs.TotalPhysicalMemory / 1GB, 2)
$ramFree = [math]::Round($os.FreePhysicalMemory / 1MB, 2)
$ramUsedPct = [math]::Round((($ramTotal - $ramFree) / $ramTotal) * 100, 1)

Write-Output ("CPU Load: {0}% | RAM Used: {1}% ({2} GB free / {3} GB total)" -f $cpu, $ramUsedPct, $ramFree, $ramTotal)
Write-Output ("Uptime: {0}" -f ((Get-Date) - $os.LastBootUpTime).ToString("dd\.hh\:mm"))

Write-Output "`n=== TOP 5 RAM PROCESSES ==="
Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First 5 | ForEach-Object {
    Write-Output ("{0,-25} {1,8} MB" -f $_.ProcessName, [math]::Round($_.WorkingSet64 / 1MB, 1))
}

Write-Output "`n=== TOP 5 CPU PROCESSES (Total CPU s) ==="
Get-Process | Sort-Object CPU -Descending | Select-Object -First 5 | ForEach-Object {
    Write-Output ("{0,-25} {1,8} s" -f $_.ProcessName, [math]::Round($_.CPU, 1))
}

Write-Output "`n=== DISK SPACE ==="
Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
    Write-Output ("{0} -> {1} GB free / {2} GB" -f $_.DeviceID, [math]::Round($_.FreeSpace/1GB, 1), [math]::Round($_.Size/1GB, 1))
}

Write-Output "`n=== STARTUP ITEMS (HKCU/HKLM Run) ==="
@("HKCU:\Software\Microsoft\Windows\CurrentVersion\Run","HKLM:\Software\Microsoft\Windows\CurrentVersion\Run") | ForEach-Object {
    $props = Get-ItemProperty $_ -ErrorAction SilentlyContinue
    if ($props) {
        $props.PSObject.Properties | Where-Object { $_.Name -notmatch "^PS" } | ForEach-Object {
            Write-Output ("[{0}] {1}" -f $_, $_.Name)
        }
    }
}
""",
        fix_script=r"""
Write-Output "=== SAFE TEMP & CACHE CLEANUP ==="
$freedBytes = 0
$targets = @($env:TEMP, "C:\Windows\Temp")
foreach ($dir in $targets) {
    if (Test-Path $dir) {
        Get-ChildItem -Path $dir -Force -ErrorAction SilentlyContinue | ForEach-Object {
            try {
                $size = if ($_.PSIsContainer) {
                    (Get-ChildItem $_.FullName -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
                } else { $_.Length }
                Remove-Item $_.FullName -Recurse -Force -ErrorAction Stop
                if ($size) { $freedBytes += $size }
            } catch {
                # Skip locked files in use
            }
        }
    }
}
Write-Output ("Freed approx {0} MB from temp folders (locked files safely skipped)." -f [math]::Round($freedBytes / 1MB, 2))
ipconfig /flushdns | Out-Null
Write-Output "Flushed DNS cache."
""",
        fix_requires_admin=False,
        fix_timeout=60,
    ),
    "software": TroubleshootCategory(
        key="software",
        title="Software & App Crashes",
        subtitle="Reads recent Application crash/hang events, checks Windows Installer & reboot flags, repairs Installer service.",
        diagnose_script=r"""
Write-Output "=== RECENT APPLICATION CRASHES / HANGS (24h) ==="
$since = (Get-Date).AddHours(-24)
$events = Get-WinEvent -FilterHashtable @{LogName='Application'; Id=@(1000,1001,1002); StartTime=$since} -MaxEvents 10 -ErrorAction SilentlyContinue
if ($events) {
    foreach ($e in $events) {
        $line = ($e.Message -split "`r?`n" | Select-Object -First 3) -join " | "
        Write-Output ("[{0:yyyy-MM-dd HH:mm}] ID:{1} | {2}" -f $e.TimeCreated, $e.Id, $line)
    }
} else {
    Write-Output "No crash/hang events (ID 1000/1001/1002) found in the last 24 hours."
}

Write-Output "`n=== WINDOWS INSTALLER SERVICE ==="
$msi = Get-Service -Name msiserver -ErrorAction SilentlyContinue
Write-Output ("msiserver: {0} (StartType: {1})" -f $msi.Status, $msi.StartType)

Write-Output "`n=== PENDING REBOOT CHECK ==="
$cbs = Test-Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending"
$wu = Test-Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired"
Write-Output ("Reboot Pending: {0}" -f ($cbs -or $wu))
""",
        fix_script=r"""
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
Write-Output "=== SOFTWARE & INSTALLER AUTO-FIX ==="
if ($isAdmin) {
    Stop-Service -Name msiserver -Force -ErrorAction SilentlyContinue
    msiexec /unreg
    msiexec /regserver
    Start-Service -Name msiserver -ErrorAction SilentlyContinue
    Write-Output "Re-registered and restarted Windows Installer (msiserver)."
} else {
    Write-Output "[INFO] Standard Mode: msiserver re-registration requires Administrator."
}

$werPaths = @("$env:LOCALAPPDATA\Microsoft\Windows\WER\ReportQueue", "$env:ProgramData\Microsoft\Windows\WER\ReportQueue")
foreach ($p in $werPaths) {
    if (Test-Path $p) {
        Get-ChildItem $p -Force -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    }
}
Write-Output "Cleared Windows Error Reporting temp queues."
""",
        fix_requires_admin=True,
        fix_timeout=60,
    ),
    "printer": TroubleshootCategory(
        key="printer",
        title="Printer, Audio & USB Devices",
        subtitle="Checks Print Spooler, queued print jobs, Audio/Bluetooth services, and Device Manager errors; clears stuck jobs.",
        diagnose_script=r"""
Write-Output "=== SERVICES ==="
@('Spooler','Audiosrv','AudioEndpointBuilder','bthserv') | ForEach-Object {
    $s = Get-Service -Name $_ -ErrorAction SilentlyContinue
    if ($s) { Write-Output ("{0,-22}: {1}" -f $s.Name, $s.Status) }
}

Write-Output "`n=== PRINTERS & QUEUE ==="
Get-Printer -ErrorAction SilentlyContinue | Format-Table Name, PrinterStatus, JobCount -AutoSize | Out-String

Write-Output "=== DEVICES IN ERROR STATE ==="
$errs = Get-PnpDevice -Status Error -ErrorAction SilentlyContinue
if ($errs) {
    $errs | Format-Table Class, FriendlyName, Status -AutoSize | Out-String
} else {
    Write-Output "No devices in Error state."
}
""",
        fix_script=r"""
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
Write-Output "=== PRINTER & AUDIO AUTO-FIX ==="
if (-not $isAdmin) {
    Write-Output "[INFO] Relaunch as Administrator to restart Spooler/Audio services and clear stuck print jobs."
    exit 0
}
Stop-Service -Name Spooler -Force -ErrorAction SilentlyContinue
$spoolDir = "C:\Windows\System32\spool\PRINTERS"
if (Test-Path $spoolDir) {
    Get-ChildItem -Path $spoolDir -Force -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
    Write-Output "Cleared stuck print queue files."
}
Start-Service -Name Spooler -ErrorAction SilentlyContinue
Write-Output "Print Spooler restarted."

Restart-Service -Name AudioEndpointBuilder -Force -ErrorAction SilentlyContinue
Restart-Service -Name Audiosrv -Force -ErrorAction SilentlyContinue
Write-Output "Windows Audio services restarted."
""",
        fix_requires_admin=True,
        fix_timeout=60,
    ),
    "windows": TroubleshootCategory(
        key="windows",
        title="Windows Health & Updates",
        subtitle="Checks Windows Update services, disk health, update errors, and repairs Update cache / system files.",
        diagnose_script=r"""
Write-Output "=== WINDOWS UPDATE SERVICES ==="
@('wuauserv','bits','cryptsvc','TrustedInstaller') | ForEach-Object {
    $s = Get-Service -Name $_ -ErrorAction SilentlyContinue
    if ($s) { Write-Output ("{0,-18}: {1}" -f $s.Name, $s.Status) }
}

Write-Output "`n=== PHYSICAL DISK HEALTH ==="
Get-PhysicalDisk -ErrorAction SilentlyContinue | Format-Table FriendlyName, MediaType, HealthStatus, OperationalStatus -AutoSize | Out-String

Write-Output "=== RECENT WINDOWS UPDATE ERRORS ==="
$since = (Get-Date).AddDays(-3)
$wuErr = Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-WindowsUpdateClient'; Level=2; StartTime=$since} -MaxEvents 5 -ErrorAction SilentlyContinue
if ($wuErr) {
    $wuErr | ForEach-Object { Write-Output ("[{0:MM-dd HH:mm}] {1}" -f $_.TimeCreated, ($_.Message -split "`n")[0]) }
} else {
    Write-Output "No recent WindowsUpdateClient error events."
}
""",
        fix_script=r"""
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
Write-Output "=== WINDOWS HEALTH AUTO-FIX ==="
if (-not $isAdmin) {
    Write-Output "[INFO] Relaunch as Administrator to reset Windows Update cache and run SFC."
    exit 0
}
Stop-Service -Name wuauserv -Force -ErrorAction SilentlyContinue
Stop-Service -Name bits -Force -ErrorAction SilentlyContinue
$dl = "C:\Windows\SoftwareDistribution\Download"
if (Test-Path $dl) {
    Get-ChildItem -Path $dl -Force -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Write-Output "Cleared SoftwareDistribution\Download cache."
}
Start-Service -Name bits -ErrorAction SilentlyContinue
Start-Service -Name wuauserv -ErrorAction SilentlyContinue
Write-Output "Restarted BITS and Windows Update services."

Write-Output "`n--- Running System File Checker (sfc /scannow) ---"
sfc /scannow
""",
        fix_requires_admin=True,
        fix_timeout=240,
    ),
}


def get_all_categories() -> dict[str, TroubleshootCategory]:
    """Return built-in categories merged with user-defined JSON plugins."""
    from src.plugins import load_plugins

    merged = dict(CATEGORIES)
    merged.update(load_plugins())
    return merged


def run_category_diagnose(category_key: str):
    """Run the read-only diagnostic script for a built-in or custom category."""
    cat = get_all_categories()[category_key]
    return run_powershell(cat.diagnose_script, timeout=45)


def run_category_fix(category_key: str):
    """Run the auto-fix script for a built-in or custom category."""
    cat = get_all_categories()[category_key]
    return run_powershell(cat.fix_script, timeout=cat.fix_timeout)


def collect_compact_context() -> str:
    """Collect a small ~25-line system snapshot for token-efficient Gemini prompts."""
    script = r"""
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
Write-Output ("OS: {0} | Build: {1} | Admin: {2}" -f $os.Caption, $os.BuildNumber, $isAdmin)
$ramFree = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
$ramTotal = [math]::Round($cs.TotalPhysicalMemory / 1GB, 1)
Write-Output ("RAM: {0}GB free / {1}GB" -f $ramFree, $ramTotal)
Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
    Write-Output ("Disk {0}: {1}GB free / {2}GB" -f $_.DeviceID, [math]::Round($_.FreeSpace/1GB, 1), [math]::Round($_.Size/1GB, 1))
}
Get-NetAdapter | Where-Object { $_.Status -eq 'Up' } | ForEach-Object {
    Write-Output ("NetUp: {0} ({1})" -f $_.Name, $_.LinkSpeed)
}
$since = (Get-Date).AddHours(-24)
$errs = Get-WinEvent -FilterHashtable @{LogName='Application'; Level=2; StartTime=$since} -MaxEvents 4 -ErrorAction SilentlyContinue
if ($errs) {
    $errs | ForEach-Object { Write-Output ("AppErr: {0} - {1}" -f $_.ProviderName, (($_.Message -split "`r?`n")[0])) }
}
"""
    res = run_powershell(script, timeout=20)
    header = f"AdminMode={is_admin()}\n"
    if res.stdout:
        return (header + res.stdout)[:2500]
    return header + (res.stderr[:500] if res.stderr else "Context unavailable.")
