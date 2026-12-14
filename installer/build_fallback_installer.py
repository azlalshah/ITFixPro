"""Fallback standalone GUI Windows installer builder for ITFix Pro."""

from __future__ import annotations

from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parent.parent
DIST_APP = ROOT / "dist" / "ITFixPro"
INSTALLER_DIR = ROOT / "installer"
OUTPUT_DIR = INSTALLER_DIR / "output"
PAYLOAD_ZIP = INSTALLER_DIR / "ITFixPro_payload.zip"
SETUP_SCRIPT = INSTALLER_DIR / "setup_gui.py"

SETUP_GUI_CODE = r'''"""ITFix Pro Windows Setup Wizard."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, ttk
import winreg
import zipfile

APP_NAME = "ITFix Pro"
APP_VERSION = "1.0.0"
UNINSTALL_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\ITFixPro"


def get_payload_zip() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "ITFixPro_payload.zip"


def get_install_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(local) / "ITFixPro"


def create_shortcut(lnk_path: Path, target: Path, work_dir: Path) -> None:
    lnk_path.parent.mkdir(parents=True, exist_ok=True)
    ps = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$sc = $ws.CreateShortcut("{lnk_path}"); '
        f'$sc.TargetPath = "{target}"; '
        f'$sc.WorkingDirectory = "{work_dir}"; '
        f'$sc.Save()'
    )
    subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        check=True,
        creationflags=0x08000000,
    )


def write_uninstaller(install_dir: Path, start_menu_dir: Path, desktop_lnk: Path) -> Path:
    uninst = install_dir / "uninstall.bat"
    bat = f"""@echo off
title Uninstall {APP_NAME}
echo Removing {APP_NAME}, saved API key, logs, and shortcuts...
taskkill /F /IM ITFixPro.exe >nul 2>&1
timeout /t 1 /nobreak >nul
rmdir /S /Q "{start_menu_dir}" >nul 2>&1
del /F /Q "{desktop_lnk}" >nul 2>&1
reg delete "HKCU\\{UNINSTALL_REG_PATH}" /f >nul 2>&1
start "" /min cmd /c "timeout /t 2 /nobreak >nul & rmdir /S /Q \\"{install_dir}\\""
echo {APP_NAME} has been uninstalled.
"""
    uninst.write_text(bat, encoding="utf-8")
    return uninst


def register_uninstall_entry(install_dir: Path, uninst_bat: Path) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_REG_PATH) as key:
        winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(key, "Publisher", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "InstallLocation", 0, winreg.REG_SZ, str(install_dir))
        winreg.SetValueEx(key, "DisplayIcon", 0, winreg.REG_SZ, str(install_dir / "ITFixPro.exe"))
        winreg.SetValueEx(key, "UninstallString", 0, winreg.REG_SZ, f'cmd.exe /c "{uninst_bat}"')
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


class SetupWizard(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_NAME} Setup")
        self.geometry("460x260")
        self.resizable(False, False)
        self.configure(bg="#0f172a")

        self.install_dir = get_install_dir()
        self.desktop_var = tk.BooleanVar(value=True)
        self.launch_var = tk.BooleanVar(value=True)

        tk.Label(
            self,
            text=f"Install {APP_NAME} v{APP_VERSION}",
            font=("Segoe UI", 15, "bold"),
            fg="#f8fafc",
            bg="#0f172a",
        ).pack(anchor="w", padx=20, pady=(18, 4))

        tk.Label(
            self,
            text=f"Install location:\n{self.install_dir}",
            font=("Segoe UI", 9),
            fg="#94a3b8",
            bg="#0f172a",
            justify="left",
        ).pack(anchor="w", padx=20, pady=(0, 10))

        tk.Checkbutton(
            self,
            text="Create Desktop Shortcut",
            variable=self.desktop_var,
            fg="#e2e8f0",
            bg="#0f172a",
            selectcolor="#1e293b",
            activebackground="#0f172a",
            activeforeground="#f8fafc",
        ).pack(anchor="w", padx=20)

        tk.Checkbutton(
            self,
            text="Launch ITFix Pro after installation",
            variable=self.launch_var,
            fg="#e2e8f0",
            bg="#0f172a",
            selectcolor="#1e293b",
            activebackground="#0f172a",
            activeforeground="#f8fafc",
        ).pack(anchor="w", padx=20, pady=(0, 12))

        self.progress = ttk.Progressbar(self, mode="indeterminate", length=420)
        self.progress.pack(padx=20, pady=(0, 8))

        self.status_lbl = tk.Label(self, text="Ready to install.", fg="#cbd5e1", bg="#0f172a", font=("Segoe UI", 9))
        self.status_lbl.pack(anchor="w", padx=20)

        self.install_btn = tk.Button(
            self,
            text="Install",
            command=self._start_install,
            bg="#2563eb",
            fg="#ffffff",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            padx=22,
            pady=6,
        )
        self.install_btn.pack(side="right", padx=20, pady=12)

    def _start_install(self) -> None:
        self.install_btn.configure(state="disabled")
        self.progress.start(10)
        self.status_lbl.configure(text="Installing files...")
        threading.Thread(target=self._do_install, daemon=True).start()

    def _do_install(self) -> None:
        try:
            self.install_dir.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(get_payload_zip(), "r") as zf:
                zf.extractall(self.install_dir)

            exe_path = self.install_dir / "ITFixPro.exe"
            appdata = Path(os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming"))
            start_menu_dir = appdata / "Microsoft" / "Windows" / "Start Menu" / "Programs" / APP_NAME
            desktop_lnk = Path.home() / "Desktop" / f"{APP_NAME}.lnk"

            uninst_bat = write_uninstaller(self.install_dir, start_menu_dir, desktop_lnk)
            create_shortcut(start_menu_dir / f"{APP_NAME}.lnk", exe_path, self.install_dir)
            create_shortcut(start_menu_dir / f"Uninstall {APP_NAME}.lnk", uninst_bat, self.install_dir)
            if self.desktop_var.get():
                create_shortcut(desktop_lnk, exe_path, self.install_dir)
            register_uninstall_entry(self.install_dir, uninst_bat)

            def done() -> None:
                self.progress.stop()
                self.status_lbl.configure(text="Installation complete!")
                if self.launch_var.get() and exe_path.exists():
                    subprocess.Popen([str(exe_path)], cwd=str(self.install_dir))
                messagebox.showinfo("Success", f"{APP_NAME} installed successfully!")
                self.destroy()

            self.after(0, done)
        except Exception as exc:
            self.after(0, lambda e=exc: self._on_error(str(e)))

    def _on_error(self, msg: str) -> None:
        self.progress.stop()
        self.install_btn.configure(state="normal")
        self.status_lbl.configure(text="Installation failed.")
        messagebox.showerror("Error", msg)


if __name__ == "__main__":
    SetupWizard().mainloop()
'''


def main() -> None:
    if not (DIST_APP / "ITFixPro.exe").exists():
        raise FileNotFoundError(f"Missing built app at {DIST_APP}")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(PAYLOAD_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in DIST_APP.rglob("*"):
            if file_path.is_file():
                zf.write(file_path, file_path.relative_to(DIST_APP))

    SETUP_SCRIPT.write_text(SETUP_GUI_CODE, encoding="utf-8")

    pyinstaller = ROOT / ".venv" / "Scripts" / "pyinstaller.exe"
    subprocess.run(
        [
            str(pyinstaller),
            "--noconfirm",
            "--onefile",
            "--windowed",
            "--name",
            "ITFixPro_Setup",
            "--distpath",
            str(OUTPUT_DIR),
            "--add-data",
            f"{PAYLOAD_ZIP};.",
            str(SETUP_SCRIPT),
        ],
        cwd=str(ROOT),
        check=True,
    )
    print(f"Built fallback installer: {OUTPUT_DIR / 'ITFixPro_Setup.exe'}")


if __name__ == "__main__":
    main()
