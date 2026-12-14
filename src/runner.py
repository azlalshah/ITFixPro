"""PowerShell execution, UAC elevation, safety guardrails, and report logging."""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re
import subprocess
import sys
import time

from src.config import get_logs_dir

CREATE_NO_WINDOW = 0x08000000

_DANGEROUS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bformat(\.com|\.exe)?\s+[a-z]:", re.I), "Disk format command"),
    (re.compile(r"\bformat-volume\b", re.I), "Format-Volume command"),
    (re.compile(r"\bdiskpart\b", re.I), "DiskPart partition utility"),
    (re.compile(r"\bbcdedit\s+/delete", re.I), "Boot configuration deletion"),
    (re.compile(r"\bcipher\s+/w", re.I), "Cipher free-space wipe"),
    (re.compile(r"\b(rd|rmdir)\s+.*(/s|/q).*[a-z]:\\", re.I), "Recursive root directory delete"),
    (re.compile(r"\bremove-item\b.*(-recurse|-r).*([a-z]:\\windows|[a-z]:\\users|[a-z]:\\$)", re.I), "Recursive system/user path deletion"),
    (re.compile(r"\bdel\s+.*(/f|/s|/q).*[a-z]:\\(windows|users)", re.I), "Forced system/user file deletion"),
    (re.compile(r"\breg\s+delete\s+hklm\\(system|software\\microsoft\\windows nt)", re.I), "Critical HKLM registry deletion"),
    (re.compile(r"\bclear-disk\b|\binitialize-disk\b", re.I), "Disk wipe/initialization"),
    (re.compile(r"\bstop-computer\b|\bshutdown\s+/(s|r|p)\b", re.I), "Unattended shutdown/reboot"),
]


@dataclass
class CommandResult:
    """Result from executing a PowerShell command."""

    returncode: int
    stdout: str
    stderr: str
    duration_s: float
    timed_out: bool = False


def is_admin() -> bool:
    """Return True if the current process has Administrator privileges."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin() -> bool:
    """Relaunch the current executable/script with UAC elevation."""
    try:
        if getattr(sys, "frozen", False):
            exe = sys.executable
            params = " ".join(f'"{arg}"' for arg in sys.argv[1:])
        else:
            exe = sys.executable
            script = str(Path(sys.argv[0]).resolve())
            extra = " ".join(f'"{arg}"' for arg in sys.argv[1:])
            params = f'"{script}" {extra}'.strip()
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
        return int(rc) > 32
    except Exception:
        return False


def is_dangerous_command(cmd: str) -> tuple[bool, str]:
    """Check whether a PowerShell/shell command matches known destructive patterns."""
    text = (cmd or "").strip()
    if not text:
        return False, ""
    for pattern, reason in _DANGEROUS_PATTERNS:
        if pattern.search(text):
            return True, reason
    return False, ""


def run_powershell(script: str, timeout: int = 60) -> CommandResult:
    """Execute a PowerShell script safely with timeout and no visible console window."""
    start = time.monotonic()
    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
        script,
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=CREATE_NO_WINDOW,
        )
        elapsed = round(time.monotonic() - start, 2)
        return CommandResult(
            returncode=proc.returncode,
            stdout=proc.stdout.strip(),
            stderr=proc.stderr.strip(),
            duration_s=elapsed,
            timed_out=False,
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = round(time.monotonic() - start, 2)
        out = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        err = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return CommandResult(
            returncode=-1,
            stdout=out.strip(),
            stderr=(err + f"\n[Timed out after {timeout}s]").strip(),
            duration_s=elapsed,
            timed_out=True,
        )
    except Exception as exc:
        elapsed = round(time.monotonic() - start, 2)
        return CommandResult(
            returncode=-1,
            stdout="",
            stderr=str(exc),
            duration_s=elapsed,
            timed_out=False,
        )


def save_report(category: str, content: str) -> Path:
    """Save a timestamped diagnostic/fix report under %LOCALAPPDATA%\\ITFixPro\\logs."""
    logs_dir = get_logs_dir()
    logs_dir.mkdir(parents=True, exist_ok=True)
    safe_cat = re.sub(r"[^a-zA-Z0-9_-]+", "_", category).strip("_") or "report"
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = logs_dir / f"{safe_cat}_{stamp}.txt"
    out_path.write_text(content, encoding="utf-8")
    return out_path
