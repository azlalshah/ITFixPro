"""Built-in self-updater supporting latest.json manifests and GitHub Releases API."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import urllib.request

from src.version import APP_VERSION


@dataclass
class UpdateInfo:
    """Update check result."""

    current_version: str
    latest_version: str
    update_available: bool
    download_url: str = ""
    sha256: str = ""
    notes: str = ""


def parse_version(version_str: str) -> tuple[int, ...]:
    """Parse a semantic version string (e.g. 'v1.2.0') into an integer tuple."""
    cleaned = (version_str or "").strip().lstrip("vV")
    parts = [int(p) for p in re.findall(r"\d+", cleaned)]
    return tuple(parts) if parts else (0,)


def is_newer_version(latest: str, current: str = APP_VERSION) -> bool:
    """Return True if latest > current."""
    lat_t = parse_version(latest)
    cur_t = parse_version(current)
    max_len = max(len(lat_t), len(cur_t))
    lat_padded = lat_t + (0,) * (max_len - len(lat_t))
    cur_padded = cur_t + (0,) * (max_len - len(cur_t))
    return lat_padded > cur_padded


def verify_sha256(file_path: Path, expected_sha256: str) -> bool:
    """Verify SHA-256 hex digest of a downloaded file."""
    expected = (expected_sha256 or "").strip().lower()
    if not expected:
        return True
    h = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().lower() == expected


def check_for_updates(manifest_url: str, current_version: str = APP_VERSION) -> UpdateInfo:
    """Fetch latest.json or GitHub Releases API JSON and compare versions."""
    url = (manifest_url or "").strip()
    if not url:
        raise ValueError("Update URL is empty. Enter a latest.json or GitHub Releases API URL.")

    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "ITFixPro-Updater",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    if "tag_name" in data:
        latest_ver = str(data.get("tag_name", "")).strip().lstrip("vV")
        notes = str(data.get("body") or "").strip()
        download_url = ""
        for asset in data.get("assets", []):
            name = str(asset.get("name", "")).lower()
            if name.endswith(".exe"):
                download_url = str(asset.get("browser_download_url", "")).strip()
                break
        sha256 = ""
    else:
        latest_ver = str(data.get("version", "")).strip().lstrip("vV")
        download_url = str(data.get("download_url", "")).strip()
        sha256 = str(data.get("sha256", "")).strip()
        notes = str(data.get("notes", "")).strip()

    if not latest_ver:
        raise ValueError("Invalid update manifest: missing version/tag_name.")

    return UpdateInfo(
        current_version=current_version,
        latest_version=latest_ver,
        update_available=is_newer_version(latest_ver, current_version),
        download_url=download_url,
        sha256=sha256,
        notes=notes,
    )


def download_and_launch_installer(download_url: str, expected_sha256: str = "") -> Path:
    """Download ITFixPro_Setup.exe to %TEMP%, verify SHA-256, and launch silent upgrade."""
    url = (download_url or "").strip()
    if not url:
        raise ValueError("No download URL provided in update manifest.")

    temp_dir = Path(os.environ.get("TEMP") or tempfile.gettempdir())
    dest = temp_dir / "ITFixPro_Setup_update.exe"

    req = urllib.request.Request(url, headers={"User-Agent": "ITFixPro-Updater"})
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as out_fh:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            out_fh.write(chunk)

    if expected_sha256 and not verify_sha256(dest, expected_sha256):
        dest.unlink(missing_ok=True)
        raise ValueError("Downloaded installer failed SHA-256 checksum verification.")

    subprocess.Popen(
        [str(dest), "/SILENT", "/CLOSEAPPLICATIONS", "/RESTARTAPPLICATIONS"],
        close_fds=True,
    )
    return dest
