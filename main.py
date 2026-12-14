"""Entrypoint for ITFix Pro."""

from __future__ import annotations

import sys


def run_self_test() -> int:
    """Verify core imports, DPAPI round-trip, and PowerShell runner."""
    from src.ai_engine import parse_ai_plan_json  # noqa: F401
    from src.config import protect_secret, unprotect_secret
    from src.runner import is_dangerous_command, run_powershell
    from src.troubleshooters import CATEGORIES

    token = protect_secret("itfix-self-test-key")
    if unprotect_secret(token) != "itfix-self-test-key":
        print("DPAPI round-trip failed", file=sys.stderr)
        return 1

    dangerous, _ = is_dangerous_command("format C: /q")
    if not dangerous:
        print("Safety check failed", file=sys.stderr)
        return 1

    res = run_powershell("Write-Output 'self-test-ok'", timeout=15)
    if res.returncode != 0 or "self-test-ok" not in res.stdout:
        print(f"PowerShell runner failed: {res}", file=sys.stderr)
        return 1

    if len(CATEGORIES) < 6:
        print("Missing troubleshooter categories", file=sys.stderr)
        return 1

    print("ITFixPro self-test passed.")
    return 0


def main() -> int:
    if "--self-test" in sys.argv:
        return run_self_test()
    from src.app import launch_gui

    launch_gui()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
