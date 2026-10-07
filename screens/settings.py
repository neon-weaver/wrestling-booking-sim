"""
screens/settings.py
──────────────────────
Settings tab: pick the active provider, enter its API key/model. Fields
re-populate on provider change so switching providers never wipes another
provider's saved key. Storage is plaintext (provider_settings table),
same accepted norm as the Obsidian plugin's data.json -- disclosed here.
"""

import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox

import config
from providers import PROVIDERS, PROVIDER_LIST


class SettingsScreen(ttk.Frame):
    def __init__(self, parent, conn: sqlite3.Connection):
        super().__init__(parent)
        self.conn = conn
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        form = ttk.Frame(self)
        form.pack(side="top", anchor="nw", padx=16, pady=16)

        ttk.Label(form, text="Active provider").grid(row=0, column=0, sticky="e", padx=4, pady=4)
        self.provider_var = tk.StringVar()
        self.provider_combo = ttk.Combobox(
            form, textvariable=self.provider_var,
            values=[p.label for p in PROVIDER_LIST], state="readonly", width=30,
        )
        self.provider_combo.grid(row=0, column=1, sticky="w", padx=4, pady=4)
        self.provider_combo.bind("<<ComboboxSelected>>", lambda e: self._load_provider_fields())

        ttk.Label(form, text="API key").grid(row=1, column=0, sticky="e", padx=4, pady=4)
        self.api_key_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.api_key_var, width=33, show="*").grid(
            row=1, column=1, sticky="w", padx=4, pady=4
        )

        ttk.Label(form, text="Model").grid(row=2, column=0, sticky="e", padx=4, pady=4)
        self.model_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.model_var, width=33).grid(row=2, column=1, sticky="w", padx=4, pady=4)

        ttk.Button(form, text="Save", command=self._on_save).grid(row=3, column=1, sticky="w", padx=4, pady=8)

        note = (
            "Keys are stored locally in plaintext in wrestling_sim.db, not encrypted.\n"
            "A key saved here takes precedence. If this field is left blank, an\n"
            "environment variable (ANTHROPIC_API_KEY / OPENAI_API_KEY / GEMINI_API_KEY /\n"
            "XAI_API_KEY) is used as a fallback instead."
        )
        ttk.Label(self, text=note, foreground="#666666", justify="left").pack(
            side="top", anchor="nw", padx=16, pady=(0, 16)
        )

    def refresh(self):
        active_id = config.get_active_provider(self.conn)
        provider = PROVIDERS[active_id]
        self.provider_var.set(provider.label)
        self._load_provider_fields()

    def _current_provider_id(self) -> str:
        label = self.provider_var.get()
        for p in PROVIDER_LIST:
            if p.label == label:
                return p.id
        return "anthropic"

    def _load_provider_fields(self):
        provider_id = self._current_provider_id()
        self.api_key_var.set(config.get_api_key(self.conn, provider_id))
        self.model_var.set(config.get_model(self.conn, provider_id))

    def _on_save(self):
        provider_id = self._current_provider_id()
        config.save_provider_settings(
            self.conn, provider_id, self.api_key_var.get().strip(), self.model_var.get().strip()
        )
        config.set_active_provider(self.conn, provider_id)
        messagebox.showinfo("Saved", f"Settings saved for {PROVIDERS[provider_id].label}.")
