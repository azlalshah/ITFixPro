"""CustomTkinter desktop GUI for ITFix Pro."""

from __future__ import annotations

import threading
import tkinter as tk
from tkinter import messagebox
import customtkinter as ctk

from src.ai_engine import AIPlan, AIStep, analyze_issue, test_api_key
from src.config import (
    AVAILABLE_MODELS,
    DEFAULT_MODEL,
    load_config,
    save_config,
    wipe_all_user_data,
)
from src.plugins import delete_plugin, load_plugins, save_plugin
from src.runner import is_admin, relaunch_as_admin, run_powershell, save_report
from src.troubleshooters import (
    CATEGORIES,
    TroubleshootCategory,
    collect_compact_context,
    get_all_categories,
    run_category_diagnose,
    run_category_fix,
)
from src.updater import UpdateInfo, check_for_updates, download_and_launch_installer
from src.version import APP_VERSION

NAV_LABELS = {
    "full_scan": "Quick Full Scan",
    "network": "Network & Wi-Fi",
    "performance": "Slow PC & Temp",
    "software": "Software & Crashes",
    "printer": "Printer & Audio",
    "windows": "Windows Health",
}


class ITFixApp(ctk.CTk):
    """Main desktop window for ITFix Pro."""

    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.title(f"ITFix Pro v{APP_VERSION} — IT Executive Auto-Troubleshooter")
        self.geometry("1160x760")
        self.minsize(960, 620)

        self.config_data = load_config()
        self.api_calls = 0
        self.total_tokens = 0
        self.current_plan: AIPlan | None = None
        self.pending_update: UpdateInfo | None = None
        self.last_ai_step_output = ""
        self.last_category_outputs: dict[str, str] = {}
        self.active_view = "full_scan"
        self.nav_buttons: dict[str, ctk.CTkButton] = {}
        self.custom_nav_buttons: dict[str, ctk.CTkButton] = {}
        self._busy = False

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_sidebar()
        self._build_main_container()
        self._refresh_custom_nav()
        self.show_view("full_scan")

    def _build_sidebar(self) -> None:
        sidebar = ctk.CTkFrame(self, width=250, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        ctk.CTkLabel(
            sidebar,
            text="ITFix Pro",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).pack(padx=16, pady=(16, 2), anchor="w")
        ctk.CTkLabel(
            sidebar,
            text=f"v{APP_VERSION} • IT Executive Toolkit",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
        ).pack(padx=16, pady=(0, 10), anchor="w")

        if is_admin():
            ctk.CTkLabel(
                sidebar,
                text="  Administrator Mode  ",
                fg_color="#166534",
                text_color="#dcfce7",
                corner_radius=6,
                font=ctk.CTkFont(size=12, weight="bold"),
                height=28,
            ).pack(padx=16, pady=(0, 12), fill="x")
        else:
            ctk.CTkButton(
                sidebar,
                text="Standard Mode — Relaunch as Admin",
                fg_color="#92400e",
                hover_color="#b45309",
                text_color="#fef3c7",
                font=ctk.CTkFont(size=11, weight="bold"),
                height=30,
                command=self._on_relaunch_admin,
            ).pack(padx=16, pady=(0, 12), fill="x")

        ctk.CTkLabel(
            sidebar,
            text="OFFLINE TROUBLESHOOTERS (0 API)",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
        ).pack(padx=16, pady=(2, 4), anchor="w")

        for key, label in NAV_LABELS.items():
            btn = ctk.CTkButton(
                sidebar,
                text=label,
                anchor="w",
                height=32,
                fg_color="transparent",
                hover_color="#1e293b",
                command=lambda k=key: self.show_view(k),
            )
            btn.pack(padx=12, pady=1, fill="x")
            self.nav_buttons[key] = btn

        ctk.CTkLabel(
            sidebar,
            text="CUSTOM TOOLS (PLUGINS)",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
        ).pack(padx=16, pady=(12, 4), anchor="w")

        self.custom_nav_frame = ctk.CTkFrame(sidebar, fg_color="transparent")
        self.custom_nav_frame.pack(padx=0, pady=0, fill="x")

        add_btn = ctk.CTkButton(
            sidebar,
            text="+ Add New Tool",
            anchor="w",
            height=30,
            fg_color="#1e293b",
            hover_color="#334155",
            text_color="#38bdf8",
            command=lambda: self.show_view("add_tool"),
        )
        add_btn.pack(padx=12, pady=(4, 0), fill="x")
        self.nav_buttons["add_tool"] = add_btn

        ctk.CTkLabel(
            sidebar,
            text="AI & SETTINGS",
            font=ctk.CTkFont(size=10, weight="bold"),
            text_color="#64748b",
        ).pack(padx=16, pady=(12, 4), anchor="w")

        for key, label in (("ai_custom", "Custom AI Fix (Gemini)"), ("settings", "Settings & Updates")):
            btn = ctk.CTkButton(
                sidebar,
                text=label,
                anchor="w",
                height=32,
                fg_color="transparent",
                hover_color="#1e293b",
                command=lambda k=key: self.show_view(k),
            )
            btn.pack(padx=12, pady=1, fill="x")
            self.nav_buttons[key] = btn

    def _refresh_custom_nav(self) -> None:
        for child in self.custom_nav_frame.winfo_children():
            child.destroy()
        self.custom_nav_buttons.clear()
        plugins = load_plugins()
        for key, cat in plugins.items():
            if key not in self.views:
                self.views[key] = self._create_category_view(key, cat)
            btn = ctk.CTkButton(
                self.custom_nav_frame,
                text=cat.title,
                anchor="w",
                height=30,
                fg_color="transparent",
                hover_color="#1e293b",
                command=lambda k=key: self.show_view(k),
            )
            btn.pack(padx=12, pady=1, fill="x")
            self.custom_nav_buttons[key] = btn

    def _build_main_container(self) -> None:
        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.grid(row=0, column=1, sticky="nsew", padx=18, pady=16)
        self.main_container.grid_columnconfigure(0, weight=1)
        self.main_container.grid_rowconfigure(0, weight=1)

        self.views: dict[str, ctk.CTkFrame] = {}
        for key, cat in get_all_categories().items():
            self.views[key] = self._create_category_view(key, cat)
        self.views["add_tool"] = self._create_add_tool_view()
        self.views["ai_custom"] = self._create_ai_view()
        self.views["settings"] = self._create_settings_view()

    def _create_category_view(self, key: str, cat: TroubleshootCategory) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(2, weight=1)

        header = ctk.CTkFrame(frame, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ctk.CTkLabel(header, text=cat.title, font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(header, text=cat.subtitle, font=ctk.CTkFont(size=13), text_color="#94a3b8").pack(
            anchor="w", pady=(2, 0)
        )

        btn_bar = ctk.CTkFrame(frame, fg_color="transparent")
        btn_bar.grid(row=1, column=0, sticky="ew", pady=(0, 10))

        ctk.CTkButton(
            btn_bar,
            text="Diagnose (Read-Only)",
            command=lambda k=key: self._run_category_action(k, "diagnose"),
        ).pack(side="left", padx=(0, 8))

        if key != "full_scan":
            ctk.CTkButton(
                btn_bar,
                text="Auto-Fix",
                fg_color="#15803d",
                hover_color="#166534",
                command=lambda k=key: self._run_category_action(k, "fix"),
            ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btn_bar,
            text="Ask Gemini AI",
            fg_color="#6d28d9",
            hover_color="#5b21b6",
            command=lambda k=key: self._send_category_to_ai(k),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btn_bar,
            text="Save Report (.txt)",
            fg_color="#334155",
            hover_color="#475569",
            command=lambda k=key: self._save_category_report(k),
        ).pack(side="left", padx=(0, 8))

        ctk.CTkButton(
            btn_bar,
            text="Clear Output",
            fg_color="#334155",
            hover_color="#475569",
            command=lambda k=key: self._clear_category_log(k),
        ).pack(side="left", padx=(0, 8))

        if key.startswith("custom_"):
            ctk.CTkButton(
                btn_bar,
                text="Delete Tool",
                fg_color="#b91c1c",
                hover_color="#991b1b",
                command=lambda k=key: self._on_delete_plugin(k),
            ).pack(side="left")

        status_lbl = ctk.CTkLabel(btn_bar, text="Ready", text_color="#94a3b8", font=ctk.CTkFont(size=12))
        status_lbl.pack(side="right", padx=6)

        log_box = ctk.CTkTextbox(frame, font=ctk.CTkFont(family="Consolas", size=12), wrap="word")
        log_box.grid(row=2, column=0, sticky="nsew")
        log_box.insert("end", f"Click 'Diagnose (Read-Only)' to inspect {cat.title}.\n")
        log_box.configure(state="disabled")

        frame._status_lbl = status_lbl  # type: ignore[attr-defined]
        frame._log_box = log_box  # type: ignore[attr-defined]
        return frame

    def _create_add_tool_view(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(frame, text="Add New Custom Tool (Plugin)", font=ctk.CTkFont(size=22, weight="bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 4)
        )
        ctk.CTkLabel(
            frame,
            text="Saved locally in %LOCALAPPDATA%\\ITFixPro\\plugins as JSON. Runs offline with 0 API calls.",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
        ).grid(row=1, column=0, sticky="w", pady=(0, 12))

        form = ctk.CTkFrame(frame)
        form.grid(row=2, column=0, sticky="nsew")
        form.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(form, text="Tool Name:", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, padx=14, pady=(14, 8), sticky="w"
        )
        self.new_tool_title = ctk.CTkEntry(form, placeholder_text="e.g. Outlook Cache Fix")
        self.new_tool_title.grid(row=0, column=1, padx=14, pady=(14, 8), sticky="ew")

        ctk.CTkLabel(form, text="Description:", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=1, column=0, padx=14, pady=8, sticky="w"
        )
        self.new_tool_desc = ctk.CTkEntry(form, placeholder_text="Short description of what this tool checks/fixes")
        self.new_tool_desc.grid(row=1, column=1, padx=14, pady=8, sticky="ew")

        ctk.CTkLabel(form, text="Diagnose PowerShell:", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=2, column=0, padx=14, pady=8, sticky="nw"
        )
        self.new_tool_diag = ctk.CTkTextbox(form, height=110, font=ctk.CTkFont(family="Consolas", size=12))
        self.new_tool_diag.grid(row=2, column=1, padx=14, pady=8, sticky="ew")
        self.new_tool_diag.insert("end", "Get-Process outlook -ErrorAction SilentlyContinue | Format-Table Name, CPU, WorkingSet64")

        ctk.CTkLabel(form, text="Auto-Fix PowerShell:", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=3, column=0, padx=14, pady=8, sticky="nw"
        )
        self.new_tool_fix = ctk.CTkTextbox(form, height=110, font=ctk.CTkFont(family="Consolas", size=12))
        self.new_tool_fix.grid(row=3, column=1, padx=14, pady=8, sticky="ew")
        self.new_tool_fix.insert("end", "Write-Output 'Add your auto-fix PowerShell commands here.'")

        self.new_tool_admin_var = tk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            form,
            text="Requires Administrator privileges for Auto-Fix",
            variable=self.new_tool_admin_var,
        ).grid(row=4, column=1, padx=14, pady=(4, 12), sticky="w")

        ctk.CTkButton(
            form,
            text="Save Tool to Sidebar",
            fg_color="#15803d",
            hover_color="#166534",
            command=self._on_save_new_tool,
        ).grid(row=5, column=1, padx=14, pady=(0, 14), sticky="e")

        return frame

    def _create_ai_view(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)
        frame.grid_rowconfigure(4, weight=1)

        top = ctk.CTkFrame(frame, fg_color="transparent")
        top.grid(row=0, column=0, sticky="ew")
        top.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(top, text="Custom AI Fix (Gemini)", font=ctk.CTkFont(size=22, weight="bold")).grid(
            row=0, column=0, sticky="w"
        )
        self.quota_lbl = ctk.CTkLabel(
            top,
            text="API Calls: 0 | Tokens: 0",
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="#38bdf8",
        )
        self.quota_lbl.grid(row=0, column=1, sticky="e")

        ctk.CTkLabel(
            top,
            text="Describe any issue in English or Roman Urdu. Gemini returns safe PowerShell steps for your approval.",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(2, 8))

        self.ai_issue_box = ctk.CTkTextbox(frame, height=82, font=ctk.CTkFont(size=13), wrap="word")
        self.ai_issue_box.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        controls = ctk.CTkFrame(frame, fg_color="transparent")
        controls.grid(row=2, column=0, sticky="ew", pady=(0, 8))

        self.attach_ctx_var = tk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            controls,
            text="Attach compact PC diagnostic snapshot (saves tokens, better accuracy)",
            variable=self.attach_ctx_var,
        ).pack(side="left")

        self.ai_analyze_btn = ctk.CTkButton(
            controls,
            text="Analyze with Gemini",
            fg_color="#6d28d9",
            hover_color="#5b21b6",
            command=self._on_analyze_ai,
        )
        self.ai_analyze_btn.pack(side="right")

        self.ai_reanalyze_btn = ctk.CTkButton(
            controls,
            text="Re-analyze with Last Output",
            fg_color="#334155",
            hover_color="#475569",
            command=self._on_reanalyze_ai,
            state="disabled",
        )
        self.ai_reanalyze_btn.pack(side="right", padx=(0, 8))

        self.ai_run_safe_btn = ctk.CTkButton(
            controls,
            text="Run All Safe Steps",
            fg_color="#15803d",
            hover_color="#166534",
            command=self._on_run_all_safe_steps,
            state="disabled",
        )
        self.ai_run_safe_btn.pack(side="right", padx=(0, 8))

        self.ai_summary_box = ctk.CTkTextbox(frame, height=78, font=ctk.CTkFont(size=12), wrap="word")
        self.ai_summary_box.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        self.ai_summary_box.insert("end", "Diagnosis & root cause will appear here after analysis.")
        self.ai_summary_box.configure(state="disabled")

        pane = ctk.CTkFrame(frame, fg_color="transparent")
        pane.grid(row=4, column=0, sticky="nsew")
        pane.grid_columnconfigure(0, weight=3)
        pane.grid_columnconfigure(1, weight=2)
        pane.grid_rowconfigure(0, weight=1)

        self.ai_steps_scroll = ctk.CTkScrollableFrame(pane, label_text="AI Proposed Steps (Review Before Running)")
        self.ai_steps_scroll.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self.ai_steps_scroll.grid_columnconfigure(0, weight=1)

        self.ai_exec_log = ctk.CTkTextbox(pane, font=ctk.CTkFont(family="Consolas", size=12), wrap="word")
        self.ai_exec_log.grid(row=0, column=1, sticky="nsew")
        self.ai_exec_log.insert("end", "Step execution output will appear here.\n")
        self.ai_exec_log.configure(state="disabled")

        return frame

    def _create_settings_view(self) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self.main_container, fg_color="transparent")
        frame.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(frame, text="Settings, Updates & Cleanup", font=ctk.CTkFont(size=22, weight="bold")).grid(
            row=0, column=0, sticky="w", pady=(0, 4)
        )
        ctk.CTkLabel(
            frame,
            text="API key is encrypted using Windows DPAPI. Always wipe data before uninstalling from a client laptop.",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
        ).grid(row=1, column=0, sticky="w", pady=(0, 12))

        card = ctk.CTkFrame(frame)
        card.grid(row=2, column=0, sticky="ew", pady=(0, 12))
        card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(card, text="Gemini API Key:", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=0, column=0, padx=14, pady=12, sticky="w"
        )
        self.api_key_var = tk.StringVar(value=self.config_data.get("api_key", ""))
        self.api_key_entry = ctk.CTkEntry(card, textvariable=self.api_key_var, show="*", width=360)
        self.api_key_entry.grid(row=0, column=1, padx=8, pady=12, sticky="ew")

        self._show_key = False
        self.toggle_key_btn = ctk.CTkButton(card, text="Show", width=70, command=self._toggle_api_key_visibility)
        self.toggle_key_btn.grid(row=0, column=2, padx=(4, 14), pady=12)

        ctk.CTkLabel(card, text="Gemini Model:", font=ctk.CTkFont(size=13, weight="bold")).grid(
            row=1, column=0, padx=14, pady=(0, 12), sticky="w"
        )
        self.model_var = tk.StringVar(value=self.config_data.get("model", DEFAULT_MODEL))
        self.model_menu = ctk.CTkOptionMenu(card, values=list(AVAILABLE_MODELS), variable=self.model_var)
        self.model_menu.grid(row=1, column=1, padx=8, pady=(0, 12), sticky="w")

        btn_row = ctk.CTkFrame(card, fg_color="transparent")
        btn_row.grid(row=2, column=0, columnspan=3, padx=14, pady=(0, 10), sticky="w")
        ctk.CTkButton(btn_row, text="Save Key & Model", command=self._on_save_settings).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            btn_row,
            text="Test Connection",
            fg_color="#0f766e",
            hover_color="#115e59",
            command=self._on_test_api_key,
        ).pack(side="left")

        self.settings_status = ctk.CTkLabel(card, text="", font=ctk.CTkFont(size=12))
        self.settings_status.grid(row=3, column=0, columnspan=3, padx=14, pady=(0, 10), sticky="w")

        # App Updates card
        upd_card = ctk.CTkFrame(frame)
        upd_card.grid(row=3, column=0, sticky="ew", pady=(0, 12))
        upd_card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            upd_card,
            text=f"App Updates (Current Version: v{APP_VERSION})",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).grid(row=0, column=0, columnspan=3, padx=14, pady=(12, 6), sticky="w")

        ctk.CTkLabel(upd_card, text="Update URL:", font=ctk.CTkFont(size=12, weight="bold")).grid(
            row=1, column=0, padx=14, pady=6, sticky="w"
        )
        self.update_url_var = tk.StringVar(value=self.config_data.get("update_url", ""))
        ctk.CTkEntry(
            upd_card,
            textvariable=self.update_url_var,
            placeholder_text="https://.../latest.json or GitHub Releases API URL",
        ).grid(row=1, column=1, padx=8, pady=6, sticky="ew")

        ctk.CTkButton(upd_card, text="Save URL", width=90, command=self._on_save_update_url).grid(
            row=1, column=2, padx=(4, 14), pady=6
        )

        upd_btns = ctk.CTkFrame(upd_card, fg_color="transparent")
        upd_btns.grid(row=2, column=0, columnspan=3, padx=14, pady=(4, 8), sticky="w")
        self.check_upd_btn = ctk.CTkButton(upd_btns, text="Check for Updates", command=self._on_check_updates)
        self.check_upd_btn.pack(side="left", padx=(0, 8))
        self.install_upd_btn = ctk.CTkButton(
            upd_btns,
            text="Download & Install Update",
            fg_color="#15803d",
            hover_color="#166534",
            state="disabled",
            command=self._on_install_update,
        )
        self.install_upd_btn.pack(side="left")

        self.update_status_lbl = ctk.CTkLabel(upd_card, text="", font=ctk.CTkFont(size=12), justify="left")
        self.update_status_lbl.grid(row=3, column=0, columnspan=3, padx=14, pady=(0, 10), sticky="w")

        # Wipe card
        wipe_card = ctk.CTkFrame(frame)
        wipe_card.grid(row=4, column=0, sticky="ew")
        ctk.CTkLabel(
            wipe_card,
            text="Client Laptop Handoff / Pre-Uninstall Cleanup",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(padx=14, pady=(12, 4), anchor="w")
        ctk.CTkLabel(
            wipe_card,
            text="Removes your saved Gemini API key and all local troubleshooting logs from %LOCALAPPDATA%\\ITFixPro.",
            font=ctk.CTkFont(size=12),
            text_color="#94a3b8",
        ).pack(padx=14, pady=(0, 10), anchor="w")
        ctk.CTkButton(
            wipe_card,
            text="Wipe API Key & All Logs",
            fg_color="#b91c1c",
            hover_color="#991b1b",
            command=self._on_wipe_data,
        ).pack(padx=14, pady=(0, 14), anchor="w")

        return frame

    def show_view(self, key: str) -> None:
        self.active_view = key
        for k, btn in self.nav_buttons.items():
            if k == "add_tool":
                btn.configure(fg_color="#1d4ed8" if k == key else "#1e293b")
            else:
                btn.configure(fg_color="#1d4ed8" if k == key else "transparent")
        for k, btn in self.custom_nav_buttons.items():
            btn.configure(fg_color="#1d4ed8" if k == key else "transparent")
        for k, view in self.views.items():
            if k == key:
                view.grid(row=0, column=0, sticky="nsew")
            else:
                view.grid_forget()

    def _on_relaunch_admin(self) -> None:
        if relaunch_as_admin():
            self.destroy()
        else:
            messagebox.showwarning("UAC Cancelled", "Administrator elevation was cancelled or failed.")

    def _on_save_new_tool(self) -> None:
        title = self.new_tool_title.get().strip()
        if not title:
            messagebox.showinfo("Name Required", "Please enter a Tool Name.")
            return
        cat = save_plugin(
            title=title,
            subtitle=self.new_tool_desc.get().strip(),
            diagnose_script=self.new_tool_diag.get("1.0", "end").strip(),
            fix_script=self.new_tool_fix.get("1.0", "end").strip(),
            fix_requires_admin=self.new_tool_admin_var.get(),
        )
        self.views[cat.key] = self._create_category_view(cat.key, cat)
        self._refresh_custom_nav()
        self.new_tool_title.delete(0, "end")
        self.new_tool_desc.delete(0, "end")
        self.show_view(cat.key)

    def _on_delete_plugin(self, key: str) -> None:
        if not messagebox.askyesno("Delete Tool", "Remove this custom tool from ITFix Pro?"):
            return
        delete_plugin(key)
        view = self.views.pop(key, None)
        if view is not None:
            view.destroy()
        self._refresh_custom_nav()
        self.show_view("full_scan")

    def _append_category_log(self, key: str, text: str) -> None:
        view = self.views[key]
        box: ctk.CTkTextbox = view._log_box  # type: ignore[attr-defined]
        box.configure(state="normal")
        box.insert("end", text + "\n")
        box.see("end")
        box.configure(state="disabled")
        self.last_category_outputs[key] = box.get("1.0", "end").strip()

    def _clear_category_log(self, key: str) -> None:
        view = self.views[key]
        box: ctk.CTkTextbox = view._log_box  # type: ignore[attr-defined]
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.configure(state="disabled")
        self.last_category_outputs[key] = ""

    def _run_category_action(self, key: str, mode: str) -> None:
        if self._busy:
            messagebox.showinfo("Busy", "Another task is currently running. Please wait.")
            return
        self._busy = True
        view = self.views[key]
        status_lbl: ctk.CTkLabel = view._status_lbl  # type: ignore[attr-defined]
        status_lbl.configure(text=f"Running {mode}...", text_color="#fbbf24")
        self._append_category_log(key, f"\n--- Running {mode.upper()} ---")

        def worker() -> None:
            res = run_category_diagnose(key) if mode == "diagnose" else run_category_fix(key)

            def finish() -> None:
                self._busy = False
                if res.stdout:
                    self._append_category_log(key, res.stdout)
                if res.stderr:
                    self._append_category_log(key, f"[STDERR]\n{res.stderr}")
                self._append_category_log(key, f"[Done in {res.duration_s}s | Exit code: {res.returncode}]")
                ok = res.returncode == 0 and not res.timed_out
                status_lbl.configure(
                    text="Completed" if ok else "Completed with warnings",
                    text_color="#4ade80" if ok else "#f87171",
                )

            self.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def _save_category_report(self, key: str) -> None:
        content = self.last_category_outputs.get(key, "").strip()
        if not content:
            messagebox.showinfo("Empty", "Run Diagnose or Auto-Fix first before saving a report.")
            return
        path = save_report(key, content)
        messagebox.showinfo("Report Saved", f"Report saved to:\n{path}")

    def _send_category_to_ai(self, key: str) -> None:
        cat = get_all_categories()[key]
        out = self.last_category_outputs.get(key, "").strip()
        snippet = out[-1800:] if out else ""
        self.show_view("ai_custom")
        self.ai_issue_box.delete("1.0", "end")
        self.ai_issue_box.insert(
            "end",
            f"Issue in {cat.title}. Diagnostic output:\n{snippet}" if snippet else f"Troubleshoot issue in {cat.title}.",
        )

    def _toggle_api_key_visibility(self) -> None:
        self._show_key = not self._show_key
        self.api_key_entry.configure(show="" if self._show_key else "*")
        self.toggle_key_btn.configure(text="Hide" if self._show_key else "Show")

    def _on_save_settings(self) -> None:
        key = self.api_key_var.get().strip()
        model = self.model_var.get().strip()
        upd_url = self.update_url_var.get().strip()
        path = save_config(key, model, update_url=upd_url)
        self.config_data = {"api_key": key, "model": model, "update_url": upd_url}
        self.settings_status.configure(text=f"Saved encrypted config to {path}", text_color="#4ade80")

    def _on_save_update_url(self) -> None:
        upd_url = self.update_url_var.get().strip()
        save_config(
            self.config_data.get("api_key", ""),
            self.config_data.get("model", DEFAULT_MODEL),
            update_url=upd_url,
        )
        self.config_data["update_url"] = upd_url
        self.update_status_lbl.configure(text="Update URL saved.", text_color="#4ade80")

    def _on_check_updates(self) -> None:
        url = self.update_url_var.get().strip()
        if not url:
            messagebox.showinfo("Update URL Needed", "Enter your latest.json or GitHub Releases API URL first.")
            return
        self.check_upd_btn.configure(state="disabled")
        self.update_status_lbl.configure(text="Checking for updates...", text_color="#fbbf24")

        def worker() -> None:
            try:
                info = check_for_updates(url, APP_VERSION)

                def ok_ui() -> None:
                    self.check_upd_btn.configure(state="normal")
                    self.pending_update = info if info.update_available else None
                    if info.update_available:
                        self.install_upd_btn.configure(state="normal" if info.download_url else "disabled")
                        notes = f"\nNotes: {info.notes[:200]}" if info.notes else ""
                        self.update_status_lbl.configure(
                            text=f"Update available: v{info.latest_version} (current v{info.current_version}){notes}",
                            text_color="#4ade80",
                        )
                    else:
                        self.install_upd_btn.configure(state="disabled")
                        self.update_status_lbl.configure(
                            text=f"You are on the latest version (v{info.current_version}).",
                            text_color="#38bdf8",
                        )

                self.after(0, ok_ui)
            except Exception as exc:
                self.after(0, lambda e=exc: self._on_update_err(str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_err(self, msg: str) -> None:
        self.check_upd_btn.configure(state="normal")
        self.update_status_lbl.configure(text=f"Update check failed: {msg}", text_color="#f87171")

    def _on_install_update(self) -> None:
        if not self.pending_update or not self.pending_update.download_url:
            return
        self.install_upd_btn.configure(state="disabled")
        self.update_status_lbl.configure(text="Downloading installer...", text_color="#fbbf24")
        upd = self.pending_update

        def worker() -> None:
            try:
                download_and_launch_installer(upd.download_url, upd.sha256)
                self.after(0, self.destroy)
            except Exception as exc:
                self.after(
                    0,
                    lambda e=exc: (
                        self.install_upd_btn.configure(state="normal"),
                        self.update_status_lbl.configure(text=f"Install failed: {e}", text_color="#f87171"),
                    ),
                )

        threading.Thread(target=worker, daemon=True).start()

    def _on_test_api_key(self) -> None:
        key = self.api_key_var.get().strip()
        model = self.model_var.get().strip()
        self.settings_status.configure(text="Testing connection...", text_color="#fbbf24")

        def worker() -> None:
            ok, msg = test_api_key(key, model)
            self.after(
                0,
                lambda: self.settings_status.configure(
                    text=msg,
                    text_color="#4ade80" if ok else "#f87171",
                ),
            )

        threading.Thread(target=worker, daemon=True).start()

    def _on_wipe_data(self) -> None:
        if not messagebox.askyesno(
            "Confirm Wipe",
            "Delete your saved Gemini API key and all local troubleshooting logs?",
        ):
            return
        removed = wipe_all_user_data()
        self.api_key_var.set("")
        self.config_data["api_key"] = ""
        self.settings_status.configure(
            text=f"Wiped {len(removed)} item(s). Safe to uninstall.",
            text_color="#4ade80",
        )

    def _on_analyze_ai(self) -> None:
        self._run_ai_analysis(previous_output="")

    def _on_reanalyze_ai(self) -> None:
        self._run_ai_analysis(previous_output=self.last_ai_step_output)

    def _run_ai_analysis(self, previous_output: str) -> None:
        issue = self.ai_issue_box.get("1.0", "end").strip()
        if not issue:
            messagebox.showinfo("Input Needed", "Please describe the laptop/PC issue first.")
            return
        api_key = self.config_data.get("api_key", "").strip()
        if not api_key:
            messagebox.showwarning("API Key Missing", "Please add your Gemini API key in Settings & Updates first.")
            self.show_view("settings")
            return
        if self._busy:
            messagebox.showinfo("Busy", "Another task is currently running.")
            return

        self._busy = True
        self.ai_analyze_btn.configure(state="disabled", text="Analyzing...")
        model = self.config_data.get("model", DEFAULT_MODEL)
        include_ctx = self.attach_ctx_var.get()

        def worker() -> None:
            try:
                ctx = collect_compact_context() if include_ctx else ""
                plan = analyze_issue(api_key, model, issue, system_context=ctx, previous_output=previous_output)
                self.after(0, lambda: self._render_ai_plan(plan))
            except Exception as exc:
                self.after(0, lambda e=exc: self._on_ai_error(str(e)))

        threading.Thread(target=worker, daemon=True).start()

    def _on_ai_error(self, err_msg: str) -> None:
        self._busy = False
        self.ai_analyze_btn.configure(state="normal", text="Analyze with Gemini")
        messagebox.showerror("Gemini Error", err_msg)

    def _render_ai_plan(self, plan: AIPlan) -> None:
        self._busy = False
        self.ai_analyze_btn.configure(state="normal", text="Analyze with Gemini")
        self.current_plan = plan
        self.api_calls += 1
        self.total_tokens += plan.total_tokens
        self.quota_lbl.configure(text=f"API Calls: {self.api_calls} | Tokens: {self.total_tokens}")

        self.ai_summary_box.configure(state="normal")
        self.ai_summary_box.delete("1.0", "end")
        self.ai_summary_box.insert("end", f"Diagnosis: {plan.diagnosis}\nRoot Cause: {plan.root_cause}")
        self.ai_summary_box.configure(state="disabled")

        for child in self.ai_steps_scroll.winfo_children():
            child.destroy()

        has_safe = any(s.risk_level == "safe" and not s.blocked_reason for s in plan.steps)
        self.ai_run_safe_btn.configure(state="normal" if has_safe else "disabled")

        for idx, step in enumerate(plan.steps, start=1):
            self._build_step_card(idx, step)

    def _build_step_card(self, idx: int, step: AIStep) -> None:
        card = ctk.CTkFrame(self.ai_steps_scroll)
        card.grid(row=idx - 1, column=0, sticky="ew", pady=(0, 8), padx=4)
        card.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(card, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=10, pady=(8, 2))
        ctk.CTkLabel(
            header,
            text=f"Step {idx}: {step.title}",
            font=ctk.CTkFont(size=13, weight="bold"),
        ).pack(side="left")

        risk_colors = {"safe": "#166534", "moderate": "#92400e", "high": "#991b1b"}
        ctk.CTkLabel(
            header,
            text=f" {step.risk_level.upper()} ",
            fg_color=risk_colors.get(step.risk_level, "#334155"),
            corner_radius=4,
            font=ctk.CTkFont(size=10, weight="bold"),
        ).pack(side="right", padx=(4, 0))

        if step.requires_admin:
            ctk.CTkLabel(
                header,
                text=" ADMIN ",
                fg_color="#1e40af",
                corner_radius=4,
                font=ctk.CTkFont(size=10, weight="bold"),
            ).pack(side="right", padx=(4, 0))

        ctk.CTkLabel(
            card,
            text=step.explanation,
            font=ctk.CTkFont(size=12),
            text_color="#cbd5e1",
            justify="left",
            wraplength=460,
        ).grid(row=1, column=0, sticky="w", padx=10, pady=(0, 6))

        cmd_box = ctk.CTkTextbox(card, height=54, font=ctk.CTkFont(family="Consolas", size=11), wrap="word")
        cmd_box.grid(row=2, column=0, sticky="ew", padx=10, pady=(0, 6))
        cmd_box.insert("end", step.command)
        cmd_box.configure(state="disabled")

        if step.blocked_reason:
            ctk.CTkLabel(
                card,
                text=f"BLOCKED BY SAFETY GUARD: {step.blocked_reason}",
                text_color="#f87171",
                font=ctk.CTkFont(size=11, weight="bold"),
            ).grid(row=3, column=0, sticky="w", padx=10, pady=(0, 8))
        else:
            ctk.CTkButton(
                card,
                text=f"Run Step {idx}",
                height=28,
                command=lambda s=step, i=idx: self._run_single_ai_step(i, s),
            ).grid(row=3, column=0, sticky="e", padx=10, pady=(0, 8))

    def _append_ai_exec_log(self, text: str) -> None:
        self.ai_exec_log.configure(state="normal")
        self.ai_exec_log.insert("end", text + "\n")
        self.ai_exec_log.see("end")
        self.ai_exec_log.configure(state="disabled")

    def _run_single_ai_step(self, idx: int, step: AIStep) -> None:
        if self._busy:
            messagebox.showinfo("Busy", "Another task is currently running.")
            return
        self._busy = True
        self._append_ai_exec_log(f"\n--- Running Step {idx}: {step.title} ---")

        def worker() -> None:
            res = run_powershell(step.command, timeout=60)

            def finish() -> None:
                self._busy = False
                out = res.stdout or "(no stdout)"
                self._append_ai_exec_log(out)
                if res.stderr:
                    self._append_ai_exec_log(f"[STDERR]\n{res.stderr}")
                self._append_ai_exec_log(f"[Exit: {res.returncode} | {res.duration_s}s]")
                self.last_ai_step_output = f"Step {idx} ({step.title}) exit={res.returncode}\n{out}\n{res.stderr}".strip()
                self.ai_reanalyze_btn.configure(state="normal")

            self.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()

    def _on_run_all_safe_steps(self) -> None:
        if not self.current_plan or self._busy:
            return
        safe_steps = [
            (i, s)
            for i, s in enumerate(self.current_plan.steps, start=1)
            if s.risk_level == "safe" and not s.blocked_reason
        ]
        if not safe_steps:
            return
        self._busy = True
        self._append_ai_exec_log("\n=== Running All Safe Steps ===")

        def worker() -> None:
            collected: list[str] = []
            for idx, step in safe_steps:
                self.after(0, lambda i=idx, st=step: self._append_ai_exec_log(f"\n--- Step {i}: {st.title} ---"))
                res = run_powershell(step.command, timeout=60)
                msg = f"Step {idx} exit={res.returncode}\n{res.stdout}\n{res.stderr}".strip()
                collected.append(msg)
                self.after(0, lambda m=msg: self._append_ai_exec_log(m))

            def finish() -> None:
                self._busy = False
                self.last_ai_step_output = "\n---\n".join(collected)[-2000:]
                self.ai_reanalyze_btn.configure(state="normal")
                self._append_ai_exec_log("\n=== All Safe Steps Finished ===")

            self.after(0, finish)

        threading.Thread(target=worker, daemon=True).start()


def launch_gui() -> None:
    """Start the ITFix Pro desktop application."""
    app = ITFixApp()
    app.mainloop()
