"""Configuration, DPAPI API-key protection, and data cleanup for ITFix Pro."""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import shutil

AVAILABLE_MODELS = ("gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.6-flash")
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_UPDATE_URL = "https://api.github.com/repos/azlalshah/ITFixPro/releases/latest"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def get_app_data_dir() -> Path:
    """Return the per-user ITFixPro data directory under %LOCALAPPDATA%."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "ITFixPro"
    return Path.home() / "AppData" / "Local" / "ITFixPro"


def get_config_path() -> Path:
    """Return path to config.json."""
    return get_app_data_dir() / "config.json"


def get_logs_dir() -> Path:
    """Return path to the logs directory."""
    return get_app_data_dir() / "logs"


def get_plugins_dir() -> Path:
    """Return path to the user custom plugins directory."""
    return get_app_data_dir() / "plugins"


def protect_secret(plaintext: str) -> str:
    """Encrypt a secret string using Windows DPAPI and return base64 text."""
    if not plaintext:
        return ""
    raw = plaintext.encode("utf-8")
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        in_buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        in_blob = _DATA_BLOB(len(raw), in_buf)
        out_blob = _DATA_BLOB()
        if crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "ITFixPro",
            None,
            None,
            None,
            0,
            ctypes.byref(out_blob),
        ):
            try:
                encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
                return "dpapi:" + base64.b64encode(encrypted).decode("ascii")
            finally:
                kernel32.LocalFree(out_blob.pbData)
    except Exception:
        pass
    return "b64:" + base64.b64encode(raw).decode("ascii")


def unprotect_secret(token: str) -> str:
    """Decrypt a DPAPI-protected or base64-encoded secret string."""
    if not token:
        return ""
    if token.startswith("dpapi:"):
        payload = base64.b64decode(token[len("dpapi:") :].encode("ascii"))
        try:
            crypt32 = ctypes.windll.crypt32
            kernel32 = ctypes.windll.kernel32
            in_buf = (ctypes.c_ubyte * len(payload)).from_buffer_copy(payload)
            in_blob = _DATA_BLOB(len(payload), in_buf)
            out_blob = _DATA_BLOB()
            if crypt32.CryptUnprotectData(
                ctypes.byref(in_blob),
                None,
                None,
                None,
                None,
                0,
                ctypes.byref(out_blob),
            ):
                try:
                    decrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
                    return decrypted.decode("utf-8")
                finally:
                    kernel32.LocalFree(out_blob.pbData)
        except Exception:
            return ""
    if token.startswith("b64:"):
        try:
            return base64.b64decode(token[len("b64:") :].encode("ascii")).decode("utf-8")
        except Exception:
            return ""
    return token


def load_config() -> dict:
    """Load configuration dict with decrypted api_key, validated model, and update_url."""
    cfg_path = get_config_path()
    data: dict = {"api_key": "", "model": DEFAULT_MODEL, "update_url": DEFAULT_UPDATE_URL}
    if not cfg_path.exists():
        return data
    try:
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        model = raw.get("model", DEFAULT_MODEL)
        if model not in AVAILABLE_MODELS:
            model = DEFAULT_MODEL
        data["model"] = model
        data["api_key"] = unprotect_secret(raw.get("api_key_enc", ""))
        upd = str(raw.get("update_url", "") or "").strip()
        data["update_url"] = upd or DEFAULT_UPDATE_URL
    except Exception:
        pass
    return data


def save_config(api_key: str, model: str = DEFAULT_MODEL, update_url: str | None = None) -> Path:
    """Save configuration with DPAPI-encrypted API key."""
    if model not in AVAILABLE_MODELS:
        model = DEFAULT_MODEL
    if update_url is None:
        update_url = load_config().get("update_url", "")
    cfg_path = get_config_path()
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "model": model,
        "api_key_enc": protect_secret(api_key.strip()),
        "update_url": (update_url or "").strip(),
    }
    cfg_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return cfg_path


def wipe_all_user_data() -> list[str]:
    """Delete stored config (API key) and all diagnostic logs."""
    removed: list[str] = []
    cfg_path = get_config_path()
    if cfg_path.exists():
        cfg_path.unlink()
        removed.append(str(cfg_path))
    logs_dir = get_logs_dir()
    if logs_dir.exists():
        shutil.rmtree(logs_dir, ignore_errors=True)
        removed.append(str(logs_dir))
    return removed
