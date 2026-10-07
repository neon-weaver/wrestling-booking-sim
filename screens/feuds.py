"""
screens/feuds.py
───────────────────
Feuds tab: list of storylines, a detail pane (participants, status,
angle/notes) and a "Suggest Storyline" button calling
generation.generate_feud_suggestion() once >= 2 wrestlers are attached.
"""

import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox

import models
import generation

STATUSES = ["active", "cooling", "blown_off", "dormant"]
PROMO_BEATS_MARKER = "Suggested promo beats:"
HISTORY_SUMMARY_MARKER = "History summary:"


def _replace_marked_block(text: str, marker: str, new_block: str) -> str:
    """Finds `marker` in text and truncates everything from there on, then
    appends a fresh marker + new_block -- so a repeated generation click
    replaces the previous suggestion/summary instead of stacking a second
    copy underneath it on every click."""
    marker_pos = text.find(marker)
    if marker_pos != -1:
        text = text[:marker_pos].rstrip()
    return (text + "\n\n" if text else "") + f"{marker}\n{new_block}"


class FeudsScreen(ttk.Frame):
    def __init__(self, parent, conn: sqlite3.Connection):
        super().__init__(parent)
        self.conn = conn
        self.selected_id: int | None = None
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        left = ttk.Frame(self)
        left.pack(side="left", fill="y", padx=8, pady=8)

        self.tree = ttk.Treeview(left, columns=("status", "participants"), show="tree headings", height=26)
        self.tree.heading("status", text="Status")
        self.tree.heading("participants", text="Participants")
        self.tree.column("#0", width=140)
        self.tree.column("status", width=80)
        self.tree.column("participants", width=200)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        ttk.Button(left, text="New Feud", command=self._on_new).pack(fill="x", pady=(6, 0))

        right = ttk.Frame(self)
        right.pack(side="left", fill="both", expand=True, padx=8, pady=8)

        form = ttk.Frame(right)
        form.pack(side="top", fill="x")

        ttk.Label(form, text="Name").grid(row=0, column=0, sticky="e", padx=4, pady=2)
        self.name_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.name_var, width=40).grid(row=0, column=1, sticky="w", padx=4, pady=2)

        ttk.Label(form, text="Status").grid(row=1, column=0, sticky="e", padx=4, pady=2)
        self.status_var = tk.StringVar(value=STATUSES[0])
        ttk.Combobox(form, textvariable=self.status_var, values=STATUSES, state="readonly", width=37).grid(
            row=1, column=1, sticky="w", padx=4, pady=2
        )

        participants_frame = ttk.LabelFrame(right, text="Participants")
        participants_frame.pack(side="top", fill="x", pady=(8, 0))

        self.participants_list = tk.Listbox(participants_frame, height=5, width=40)
        self.participants_list.pack(side="left", padx=4, pady=4)

        add_frame = ttk.Frame(participants_frame)
        add_frame.pack(side="left", padx=4, pady=4)
        self.add_wrestler_var = tk.StringVar()
        self.add_wrestler_combo = ttk.Combobox(add_frame, textvariable=self.add_wrestler_var,
                                                state="readonly", width=25)
        self.add_wrestler_combo.pack(side="top")
        ttk.Button(add_frame, text="Add", command=self._on_add_participant).pack(side="top", pady=(4, 0))
        ttk.Button(add_frame, text="Remove selected", command=self._on_remove_participant).pack(
            side="top", pady=(4, 0)
        )

        text_frame = ttk.Frame(right)
        text_frame.pack(side="top", fill="both", expand=True, pady=(8, 0))
        ttk.Label(text_frame, text="Angle").pack(anchor="w")
        self.angle_text = tk.Text(text_frame, height=3, wrap="word")
        self.angle_text.pack(fill="x")

        ttk.Label(text_frame, text="Notes").pack(anchor="w", pady=(6, 0))
        self.notes_text = tk.Text(text_frame, height=8, wrap="word")
        self.notes_text.pack(fill="both", expand=True)

        direction_row = ttk.Frame(right)
        direction_row.pack(side="top", fill="x", pady=(8, 0))
        ttk.Label(direction_row, text="Creative direction (optional):").pack(side="left")
        self.direction_var = tk.StringVar()
        ttk.Entry(direction_row, textvariable=self.direction_var, width=40).pack(
            side="left", padx=(4, 0), fill="x", expand=True
        )

        action_row = ttk.Frame(right)
        action_row.pack(side="top", fill="x", pady=(4, 0))
        ttk.Button(action_row, text="Suggest Storyline", command=self._on_suggest).pack(side="left")
        ttk.Button(action_row, text="Summarize History", command=self._on_summarize_history).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(action_row, text="Save", command=self._on_save).pack(side="right")

    def refresh(self):
        selected = self.selected_id
        for item in self.tree.get_children():
            self.tree.delete(item)
        for f in models.list_feuds(self.conn):
            participants = models.get_feud_participants(self.conn, f["feud_id"])
            names = ", ".join(p["ring_name"] for p in participants)
            self.tree.insert(
                "", "end", iid=str(f["feud_id"]), text=f["name"], values=(f["status"], names)
            )
        self.tree.heading("#0", text="Feud")

        wrestlers = models.list_wrestlers(self.conn)
        self._add_wrestler_ids = [w["wrestler_id"] for w in wrestlers]
        self.add_wrestler_combo["values"] = [w["ring_name"] for w in wrestlers]

        if selected is not None and self.tree.exists(str(selected)):
            self.tree.selection_set(str(selected))
            self._load_feud(selected)

    def _on_select(self, event):
        selection = self.tree.selection()
        if not selection:
            return
        self.selected_id = int(selection[0])
        self._load_feud(self.selected_id)

    def _load_feud(self, feud_id: int):
        f = models.get_feud(self.conn, feud_id)
        if f is None:
            return
        self.name_var.set(f["name"])
        self.status_var.set(f["status"])
        self.angle_text.delete("1.0", "end")
        self.angle_text.insert("1.0", f["angle"] or "")
        self.notes_text.delete("1.0", "end")
        self.notes_text.insert("1.0", f["notes"] or "")
        self._refresh_participant_list()

    def _refresh_participant_list(self):
        self.participants_list.delete(0, "end")
        if self.selected_id is None:
            return
        for p in models.get_feud_participants(self.conn, self.selected_id):
            self.participants_list.insert("end", f"{p['ring_name']} ({p['feud_role'] or 'no role'})")

    def _on_new(self):
        self.selected_id = None
        self.tree.selection_remove(self.tree.selection())
        self.name_var.set("")
        self.status_var.set(STATUSES[0])
        self.angle_text.delete("1.0", "end")
        self.notes_text.delete("1.0", "end")
        self.participants_list.delete(0, "end")

    def _on_save(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showerror("Missing field", "Feud name is required.")
            return
        angle = self.angle_text.get("1.0", "end").strip() or None
        notes = self.notes_text.get("1.0", "end").strip() or None
        status = self.status_var.get()
        if self.selected_id is None:
            self.selected_id = models.create_feud(self.conn, name=name, status=status, angle=angle, notes=notes)
        else:
            models.update_feud(self.conn, self.selected_id, name=name, status=status, angle=angle, notes=notes)
        self.refresh()

    def _on_add_participant(self):
        if self.selected_id is None:
            messagebox.showinfo("No feud selected", "Save the feud before adding participants.")
            return
        idx = self.add_wrestler_combo.current()
        if idx < 0:
            return
        wrestler_id = self._add_wrestler_ids[idx]
        models.add_feud_participant(self.conn, self.selected_id, wrestler_id)
        self._refresh_participant_list()
        self.refresh()

    def _on_remove_participant(self):
        if self.selected_id is None:
            return
        selection = self.participants_list.curselection()
        if not selection:
            return
        participants = models.get_feud_participants(self.conn, self.selected_id)
        wrestler = participants[selection[0]]
        models.remove_feud_participant(self.conn, self.selected_id, wrestler["wrestler_id"])
        self._refresh_participant_list()
        self.refresh()

    def _on_suggest(self):
        if self.selected_id is None:
            messagebox.showinfo("No feud selected", "Save the feud before requesting suggestions.")
            return
        participants = models.get_feud_participants(self.conn, self.selected_id)
        if len(participants) < 2:
            messagebox.showinfo("Not enough participants", "Add at least two wrestlers to this feud first.")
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
            new_notes = _replace_marked_block(current_notes, PROMO_BEATS_MARKER, beats_block)
            self.notes_text.delete("1.0", "end")
            self.notes_text.insert("1.0", new_notes)

    def _on_summarize_history(self):
        if self.selected_id is None:
            messagebox.showinfo("No feud selected", "Save the feud before summarizing its history.")
            return
        history = models.get_feud_card(self.conn, self.selected_id)
        if not history:
            messagebox.showinfo(
                "No history yet", "No matches or segments are attached to this feud yet."
            )
            return

        feud = models.get_feud(self.conn, self.selected_id)
        participants = models.get_feud_participants(self.conn, self.selected_id)
        feud_facts = {
            "name": feud["name"], "angle": feud["angle"],
            "participants": [p["ring_name"] for p in participants],
        }
        creative_direction = self.direction_var.get().strip()
        try:
            result = generation.generate_feud_recap(self.conn, feud_facts, history, creative_direction)
        except generation.GenerationError as e:
            messagebox.showerror("Generation failed", str(e))
            return

        summary = result.get("summary", "").strip()
        if not summary:
            return
        current_notes = self.notes_text.get("1.0", "end").strip()
        new_notes = _replace_marked_block(current_notes, HISTORY_SUMMARY_MARKER, summary)
        self.notes_text.delete("1.0", "end")
        self.notes_text.insert("1.0", new_notes)
