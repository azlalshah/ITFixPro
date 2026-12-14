"""Dynamic JSON plugin loader/manager for user-defined troubleshooter tools."""

from __future__ import annotations

import json
import re
from pathlib import Path

from src.config import get_plugins_dir
from src.troubleshooters import TroubleshootCategory


def _slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (title or "").lower()).strip("_")
    return slug or "tool"


def load_plugins() -> dict[str, TroubleshootCategory]:
    """Load all valid *.json custom troubleshooter plugins from %LOCALAPPDATA%\\ITFixPro\\plugins."""
    plugins_dir = get_plugins_dir()
    result: dict[str, TroubleshootCategory] = {}
    if not plugins_dir.exists():
        return result

    for file_path in sorted(plugins_dir.glob("*.json")):
        try:
            raw = json.loads(file_path.read_text(encoding="utf-8"))
            key = str(raw.get("key") or f"custom_{file_path.stem}").strip()
            if not key.startswith("custom_"):
                key = f"custom_{key}"
            title = str(raw.get("title") or file_path.stem).strip()
            subtitle = str(raw.get("subtitle") or "Custom ITFix Pro plugin tool.").strip()
            diag = str(raw.get("diagnose_script") or "Write-Output 'No diagnose script configured.'")
            fix = str(raw.get("fix_script") or "Write-Output 'No auto-fix script configured.'")
            req_admin = bool(raw.get("fix_requires_admin", False))
            timeout = int(raw.get("fix_timeout", 90) or 90)
            result[key] = TroubleshootCategory(
                key=key,
                title=title,
                subtitle=subtitle,
                diagnose_script=diag,
                fix_script=fix,
                fix_requires_admin=req_admin,
                fix_timeout=timeout,
            )
        except Exception:
            continue
    return result


def save_plugin(
    title: str,
    subtitle: str,
    diagnose_script: str,
    fix_script: str,
    fix_requires_admin: bool = False,
    fix_timeout: int = 90,
) -> TroubleshootCategory:
    """Create and persist a new custom troubleshooter plugin JSON file."""
    plugins_dir = get_plugins_dir()
    plugins_dir.mkdir(parents=True, exist_ok=True)

    base_slug = _slugify(title)
    key = f"custom_{base_slug}"
    candidate = plugins_dir / f"{key}.json"
    counter = 2
    while candidate.exists():
        key = f"custom_{base_slug}_{counter}"
        candidate = plugins_dir / f"{key}.json"
        counter += 1

    payload = {
        "key": key,
        "title": title.strip() or "Custom Tool",
        "subtitle": subtitle.strip() or "Custom PowerShell troubleshooter.",
        "diagnose_script": diagnose_script.strip() or "Write-Output 'No diagnose script configured.'",
        "fix_script": fix_script.strip() or "Write-Output 'No auto-fix script configured.'",
        "fix_requires_admin": bool(fix_requires_admin),
        "fix_timeout": int(fix_timeout),
    }
    candidate.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return TroubleshootCategory(
        key=key,
        title=payload["title"],
        subtitle=payload["subtitle"],
        diagnose_script=payload["diagnose_script"],
        fix_script=payload["fix_script"],
        fix_requires_admin=payload["fix_requires_admin"],
        fix_timeout=payload["fix_timeout"],
    )


def delete_plugin(key: str) -> bool:
    """Delete a custom plugin JSON file by its key."""
    if not key.startswith("custom_"):
        return False
    plugins_dir = get_plugins_dir()
    direct = plugins_dir / f"{key}.json"
    if direct.exists():
        direct.unlink()
        return True
    if plugins_dir.exists():
        for file_path in plugins_dir.glob("*.json"):
            try:
                raw = json.loads(file_path.read_text(encoding="utf-8"))
                if raw.get("key") == key:
                    file_path.unlink()
                    return True
            except Exception:
                continue
    return False
