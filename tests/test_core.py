"""Unit tests for ITFix Pro core modules."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from src import ai_engine, config, plugins, runner, troubleshooters, updater


def test_dpapi_roundtrip_and_wipe(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    cfg_path = config.save_config("AIzaSyTestKey12345", "gemini-2.5-flash-lite", update_url="https://example.com/latest.json")
    assert cfg_path.exists()
    raw = cfg_path.read_text(encoding="utf-8")
    assert "AIzaSyTestKey12345" not in raw

    loaded = config.load_config()
    assert loaded["api_key"] == "AIzaSyTestKey12345"
    assert loaded["model"] == "gemini-2.5-flash-lite"
    assert loaded["update_url"] == "https://example.com/latest.json"

    report = runner.save_report("network", "sample log")
    assert report.exists()

    removed = config.wipe_all_user_data()
    assert not cfg_path.exists()
    assert not report.exists()
    assert len(removed) >= 2


def test_dangerous_command_guard() -> None:
    for bad in (
        "format C: /fs:ntfs /q",
        "diskpart",
        "Remove-Item -Recurse -Force C:\\Windows\\System32",
        "reg delete HKLM\\SYSTEM\\CurrentControlSet",
        "shutdown /r /t 0",
    ):
        flagged, reason = runner.is_dangerous_command(bad)
        assert flagged, f"Expected blocked: {bad}"
        assert reason

    for ok in (
        "ipconfig /flushdns",
        "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'}",
        "Restart-Service -Name Spooler",
    ):
        flagged, _ = runner.is_dangerous_command(ok)
        assert not flagged, f"Unexpectedly blocked: {ok}"


def test_run_powershell_and_compact_context() -> None:
    res = runner.run_powershell("Write-Output 'hello-itfix'", timeout=15)
    assert res.returncode == 0
    assert "hello-itfix" in res.stdout

    ctx = troubleshooters.collect_compact_context()
    assert "OS:" in ctx
    assert "RAM:" in ctx


def test_network_diagnose_readonly() -> None:
    res = troubleshooters.run_category_diagnose("network")
    assert res.returncode == 0
    assert "ACTIVE ADAPTERS" in res.stdout
    assert "CONNECTIVITY TESTS" in res.stdout


def test_ai_engine_json_parsing_and_safety_flagging() -> None:
    fake_payload = {
        "diagnosis": "DNS cache is stale.",
        "root_cause": "Local DNS resolver cache mismatch.",
        "steps": [
            {
                "title": "Flush DNS",
                "explanation": "Clears DNS resolver cache.",
                "command": "ipconfig /flushdns",
                "risk_level": "safe",
                "requires_admin": False,
            },
            {
                "title": "Bad Step",
                "explanation": "Should be blocked.",
                "command": "format D: /q",
                "risk_level": "safe",
                "requires_admin": True,
            },
        ],
    }
    mock_resp = MagicMock()
    mock_resp.text = json.dumps(fake_payload)
    mock_resp.usage_metadata = MagicMock(
        prompt_token_count=120,
        candidates_token_count=80,
        total_token_count=200,
    )

    with patch("src.ai_engine.genai.Client") as mock_client_cls:
        mock_client_cls.return_value.models.generate_content.return_value = mock_resp
        plan = ai_engine.analyze_issue("fake-key", "gemini-2.5-flash", "Net nahi chal raha")

    assert plan.diagnosis == "DNS cache is stale."
    assert plan.total_tokens == 200
    assert len(plan.steps) == 2
    assert plan.steps[0].blocked_reason == ""
    assert plan.steps[1].blocked_reason != ""
    assert plan.steps[1].risk_level == "high"


def test_custom_plugins_lifecycle(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    created = plugins.save_plugin(
        title="Outlook Cache Fix",
        subtitle="Clears Outlook RoamCache.",
        diagnose_script="Write-Output 'diag-ok'",
        fix_script="Write-Output 'fix-ok'",
        fix_requires_admin=False,
    )
    assert created.key.startswith("custom_outlook_cache_fix")

    loaded = plugins.load_plugins()
    assert created.key in loaded
    assert loaded[created.key].title == "Outlook Cache Fix"

    all_cats = troubleshooters.get_all_categories()
    assert created.key in all_cats
    assert "network" in all_cats

    assert plugins.delete_plugin(created.key) is True
    assert created.key not in plugins.load_plugins()


def test_updater_version_check_and_sha256(tmp_path: Path) -> None:
    assert updater.is_newer_version("1.2.0", "1.1.0") is True
    assert updater.is_newer_version("v1.1.0", "1.1.0") is False
    assert updater.is_newer_version("1.0.9", "1.1.0") is False

    sample_file = tmp_path / "setup.exe"
    sample_file.write_bytes(b"itfix-installer-bytes")
    digest = hashlib.sha256(b"itfix-installer-bytes").hexdigest()
    assert updater.verify_sha256(sample_file, digest) is True
    assert updater.verify_sha256(sample_file, "0" * 64) is False

    # Mock latest.json manifest
    manifest_bytes = json.dumps({
        "version": "1.2.0",
        "download_url": "https://example.com/ITFixPro_Setup.exe",
        "sha256": digest,
        "notes": "New tools",
    }).encode("utf-8")

    with patch("src.updater.urllib.request.urlopen") as mock_open:
        mock_open.return_value.__enter__.return_value = io.BytesIO(manifest_bytes)
        info = updater.check_for_updates("https://example.com/latest.json", "1.1.0")
        assert info.update_available is True
        assert info.latest_version == "1.2.0"
        assert info.sha256 == digest

    # Mock GitHub Releases API manifest
    gh_bytes = json.dumps({
        "tag_name": "v1.3.0",
        "body": "GitHub release notes",
        "assets": [{"name": "ITFixPro_Setup.exe", "browser_download_url": "https://github.com/org/repo/releases/download/v1.3.0/ITFixPro_Setup.exe"}],
    }).encode("utf-8")

    with patch("src.updater.urllib.request.urlopen") as mock_open:
        mock_open.return_value.__enter__.return_value = io.BytesIO(gh_bytes)
        gh_info = updater.check_for_updates("https://api.github.com/repos/org/repo/releases/latest", "1.1.0")
        assert gh_info.update_available is True
        assert gh_info.latest_version == "1.3.0"
        assert gh_info.download_url.endswith("ITFixPro_Setup.exe")
