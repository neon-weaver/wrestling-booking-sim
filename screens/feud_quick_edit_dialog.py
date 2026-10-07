"""
screens/feud_quick_edit_dialog.py
──────────────────────────────────
A quick-access edit for a feud that's attached to a match or segment being
booked on the Card tab -- the same name/status/angle/notes/Suggest
Storyline form screens/feuds.py already has, minus participant add/remove
(which stays Feuds-tab-only). Saving here doesn't touch the caller's own
in-progress booking state -- see MatchesScreen._refresh_feud_options().
"""

import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox

import models
import generation
from screens.feuds import STATUSES, PROMO_BEATS_MARKER


class FeudQuickEditDialog(tk.Toplevel):
    def __init__(self, parent, conn: sqlite3.Connection, feud_id: int, on_committed=None):
        super().__init__(parent)
        self.conn = conn
        self.feud_id = feud_id
        self.on_committed = on_committed

        feud = models.get_feud(conn, feud_id)
        if feud is None:
            messagebox.showerror("Feud not found", "This feud no longer exists.")
            self.destroy()
            return

        self.title(f"Edit Feud — {feud['name']}")
        self.geometry("480x480")
        self._build_ui()
        self._load(feud)

    def _build_ui(self):
        form = ttk.Frame(self)
        form.pack(side="top", fill="x", padx=8, pady=8)

        ttk.Label(form, text="Name").grid(row=0, column=0, sticky="e", padx=4, pady=2)
        self.name_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.name_var, width=40).grid(row=0, column=1, sticky="w", padx=4, pady=2)

        ttk.Label(form, text="Status").grid(row=1, column=0, sticky="e", padx=4, pady=2)
        self.status_var = tk.StringVar(value=STATUSES[0])
        ttk.Combobox(form, textvariable=self.status_var, values=STATUSES, state="readonly", width=37).grid(
            row=1, column=1, sticky="w", padx=4, pady=2
        )

        text_frame = ttk.Frame(self)
        text_frame.pack(side="top", fill="both", expand=True, padx=8)
        ttk.Label(text_frame, text="Angle").pack(anchor="w")
        self.angle_text = tk.Text(text_frame, height=3, wrap="word")
        self.angle_text.pack(fill="x")

        ttk.Label(text_frame, text="Notes").pack(anchor="w", pady=(6, 0))
        self.notes_text = tk.Text(text_frame, height=8, wrap="word")
        self.notes_text.pack(fill="both", expand=True)

        direction_row = ttk.Frame(self)
        direction_row.pack(side="top", fill="x", padx=8, pady=(8, 0))
        ttk.Label(direction_row, text="Creative direction (optional):").pack(side="left")
        self.direction_var = tk.StringVar()
        ttk.Entry(direction_row, textvariable=self.direction_var, width=40).pack(
            side="left", padx=(4, 0), fill="x", expand=True
        )

        action_row = ttk.Frame(self)
        action_row.pack(side="top", fill="x", padx=8, pady=8)
        ttk.Button(action_row, text="Suggest Storyline", command=self._on_suggest).pack(side="left")
        ttk.Button(action_row, text="Cancel", command=self.destroy).pack(side="right")
        ttk.Button(action_row, text="Save", command=self._on_save).pack(side="right", padx=(0, 6))

    def _load(self, feud):
        self.name_var.set(feud["name"])
        self.status_var.set(feud["status"])
        self.angle_text.delete("1.0", "end")
        self.angle_text.insert("1.0", feud["angle"] or "")
        self.notes_text.delete("1.0", "end")
        self.notes_text.insert("1.0", feud["notes"] or "")

    def _on_save(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showerror("Missing field", "Feud name is required.")
            return
        models.update_feud(
            self.conn, self.feud_id, name=name, status=self.status_var.get(),
            angle=self.angle_text.get("1.0", "end").strip() or None,
            notes=self.notes_text.get("1.0", "end").strip() or None,
        )
        if self.on_committed:
            self.on_committed()
        self.destroy()

    def _on_suggest(self):
        participants = models.get_feud_participants(self.conn, self.feud_id)
        if len(participants) < 2:
            messagebox.showinfo("Not enough participants", "This feud needs at least two wrestlers first.")
            return

        existing_angle = self.angle_text.get("1.0", "end").strip()
        if existing_angle and not messagebox.askyesno(
            "Overwrite existing angle?", "This feud already has an angle. Regenerate and replace it?"
        ):
            return

        wrestlers = [{"ring_name": p["ring_name"], "gimmick": p["gimmick"], "alignment": p["alignment"]}
                     for p in participants]
        existing_notes = self.notes_text.get("1.0", "end").strip()
        creative_direction = self.direction_var.get().strip()
        try:
            result = generation.generate_feud_suggestion(
                self.conn, wrestlers, existing_notes, existing_angle, creative_direction
            )
        except generation.GenerationError as e:
            messagebox.showerror("Generation failed", str(e))
            return
        self.angle_text.delete("1.0", "end")
        self.angle_text.insert("1.0", result.get("angle", ""))
        beats = result.get("promo_beats", [])
        if beats:
            beats_block = "\n".join(f"- {b}" for b in beats)
            current_notes = self.notes_text.get("1.0", "end").strip()
            marker_pos = current_notes.find(PROMO_BEATS_MARKER)
            if marker_pos != -1:
                current_notes = current_notes[:marker_pos].rstrip()
            self.notes_text.delete("1.0", "end")
            self.notes_text.insert("1.0", (current_notes + "\n\n" if current_notes else "") +
                                    f"{PROMO_BEATS_MARKER}\n" + beats_block)
