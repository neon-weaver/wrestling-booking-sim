"""
screens/titles.py
────────────────────
Titles tab: list of championships with their current holder, a reign
history Treeview for the selected title, and a manual Award/Vacate form
for reign changes not tied to a recorded match.
"""

import sqlite3
import tkinter as tk
from datetime import date
from tkinter import ttk, messagebox

import models


class TitlesScreen(ttk.Frame):
    def __init__(self, parent, conn: sqlite3.Connection):
        super().__init__(parent)
        self.conn = conn
        self.selected_id: int | None = None
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        left = ttk.Frame(self)
        left.pack(side="left", fill="y", padx=8, pady=8)

        self.tree = ttk.Treeview(left, columns=("division", "holder"), show="tree headings", height=14)
        self.tree.heading("division", text="Division")
        self.tree.heading("holder", text="Current Holder")
        self.tree.column("#0", width=140)
        self.tree.column("division", width=100)
        self.tree.column("holder", width=150)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        new_form = ttk.LabelFrame(left, text="Title Details")
        new_form.pack(fill="x", pady=(8, 0))
        self.new_name_var = tk.StringVar()
        self.new_division_var = tk.StringVar()
        ttk.Label(new_form, text="Name").grid(row=0, column=0, sticky="e", padx=4, pady=2)
        ttk.Entry(new_form, textvariable=self.new_name_var, width=25).grid(row=0, column=1, padx=4, pady=2)
        ttk.Label(new_form, text="Division").grid(row=1, column=0, sticky="e", padx=4, pady=2)
        ttk.Entry(new_form, textvariable=self.new_division_var, width=25).grid(row=1, column=1, padx=4, pady=2)
        title_btn_row = ttk.Frame(new_form)
        title_btn_row.grid(row=2, column=1, sticky="w", padx=4, pady=4)
        ttk.Button(title_btn_row, text="New", command=self._on_new_title).pack(side="left")
        ttk.Button(title_btn_row, text="Save", command=self._on_save_title).pack(side="left", padx=(6, 0))

        right = ttk.Frame(self)
        right.pack(side="left", fill="both", expand=True, padx=8, pady=8)

        ttk.Label(right, text="Reign history").pack(anchor="w")
        self.reign_tree = ttk.Treeview(
            right, columns=("holder", "won", "lost", "defenses"), show="headings", height=10
        )
        for col, label, width in [("holder", "Holder", 150), ("won", "Won", 100),
                                   ("lost", "Lost", 100), ("defenses", "Defenses", 80)]:
            self.reign_tree.heading(col, text=label)
            self.reign_tree.column(col, width=width)
        self.reign_tree.pack(fill="both", expand=True)
        self.reign_tree.bind("<<TreeviewSelect>>", self._on_reign_select)

        ttk.Label(right, text="Defenses (selected reign)").pack(anchor="w", pady=(8, 0))
        self.defense_tree = ttk.Treeview(
            right, columns=("date", "opponents", "finish"), show="headings", height=6
        )
        for col, label, width in [("date", "Date", 100), ("opponents", "Opponent(s)", 220),
                                   ("finish", "Finish", 90)]:
            self.defense_tree.heading(col, text=label)
            self.defense_tree.column(col, width=width)
        self.defense_tree.pack(fill="both", expand=True)

        award_form = ttk.LabelFrame(right, text="Award / Vacate (manual, no match)")
        award_form.pack(fill="x", pady=(8, 0))

        ttk.Label(award_form, text="New holder").grid(row=0, column=0, sticky="e", padx=4, pady=2)
        self.holder_var = tk.StringVar()
        self.holder_combo = ttk.Combobox(award_form, textvariable=self.holder_var, state="readonly", width=25)
        self.holder_combo.grid(row=0, column=1, padx=4, pady=2)

        ttk.Label(award_form, text="Date (YYYY-MM-DD)").grid(row=1, column=0, sticky="e", padx=4, pady=2)
        self.award_date_var = tk.StringVar(value=date.today().isoformat())
        ttk.Entry(award_form, textvariable=self.award_date_var, width=25).grid(row=1, column=1, padx=4, pady=2)

        btn_row = ttk.Frame(award_form)
        btn_row.grid(row=2, column=1, sticky="w", padx=4, pady=4)
        ttk.Button(btn_row, text="Award to selected", command=self._on_award).pack(side="left")
        ttk.Button(btn_row, text="Vacate", command=self._on_vacate).pack(side="left", padx=(6, 0))

    def refresh(self):
        selected = self.selected_id
        for item in self.tree.get_children():
            self.tree.delete(item)
        for t in models.list_titles(self.conn):
            reign = models.get_current_reign(self.conn, t["title_id"])
            holder_name = ""
            if reign is not None:
                w = models.get_wrestler(self.conn, reign["wrestler_id"])
                holder_name = w["ring_name"] if w else ""
            self.tree.insert(
                "", "end", iid=str(t["title_id"]), text=t["name"],
                values=(t["division"] or "", holder_name),
            )
        self.tree.heading("#0", text="Title")

        active_wrestlers = models.list_wrestlers(self.conn, status="active", role="wrestler")
        self._holder_ids = [w["wrestler_id"] for w in active_wrestlers]
        self.holder_combo["values"] = [w["ring_name"] for w in active_wrestlers]

        if selected is not None and self.tree.exists(str(selected)):
            self.tree.selection_set(str(selected))
            self._load_reigns(selected)

    def _on_select(self, event):
        selection = self.tree.selection()
        if not selection:
            return
        self.selected_id = int(selection[0])
        title = models.get_title(self.conn, self.selected_id)
        if title is not None:
            self.new_name_var.set(title["name"])
            self.new_division_var.set(title["division"] or "")
        self._load_reigns(self.selected_id)

    def _load_reigns(self, title_id: int):
        for item in self.reign_tree.get_children():
            self.reign_tree.delete(item)
        for item in self.defense_tree.get_children():
            self.defense_tree.delete(item)
        for r in models.get_title_reigns(self.conn, title_id):
            w = models.get_wrestler(self.conn, r["wrestler_id"])
            self.reign_tree.insert(
                "", "end", iid=str(r["reign_id"]),
                values=(w["ring_name"] if w else "", r["won_date"], r["lost_date"] or "current",
                         r["defense_count"]),
            )

    def _on_reign_select(self, event):
        selection = self.reign_tree.selection()
        for item in self.defense_tree.get_children():
            self.defense_tree.delete(item)
        if not selection:
            return
        reign_id = int(selection[0])
        for d in models.get_title_defenses(self.conn, reign_id):
            self.defense_tree.insert(
                "", "end", values=(d["defended_date"], d["opponents"], d["finish"] or "")
            )

    def _on_new_title(self):
        self.selected_id = None
        self.tree.selection_remove(self.tree.selection())
        self.new_name_var.set("")
        self.new_division_var.set("")
        for item in self.reign_tree.get_children():
            self.reign_tree.delete(item)
        for item in self.defense_tree.get_children():
            self.defense_tree.delete(item)

    def _on_save_title(self):
        name = self.new_name_var.get().strip()
        if not name:
            messagebox.showerror("Missing field", "Title name is required.")
            return
        division = self.new_division_var.get().strip() or None
        if self.selected_id is None:
            # Select the newly-created title so a second Save click updates
            # it instead of colliding with titles.name's UNIQUE constraint
            # by trying to create a duplicate.
            self.selected_id = models.create_title(self.conn, name=name, division=division)
        else:
            models.update_title(self.conn, self.selected_id, name=name, division=division)
        self.refresh()

    def _on_award(self):
        if self.selected_id is None:
            messagebox.showinfo("No title selected", "Select a title first.")
            return
        idx = self.holder_combo.current()
        if idx < 0:
            messagebox.showerror("Missing field", "Select a wrestler to award the title to.")
            return
        wrestler_id = self._holder_ids[idx]
        won_date = self.award_date_var.get().strip() or date.today().isoformat()
        current = models.get_current_reign(self.conn, self.selected_id)
        if current is None:
            models.award_title(self.conn, title_id=self.selected_id, wrestler_id=wrestler_id,
                                won_date=won_date)
        else:
            models.transfer_title(self.conn, title_id=self.selected_id, new_holder_id=wrestler_id,
                                   won_date=won_date)
        self.refresh()

    def _on_vacate(self):
        if self.selected_id is None:
            return
        lost_date = self.award_date_var.get().strip() or date.today().isoformat()
        models.vacate_title(self.conn, self.selected_id, lost_date)
        self.refresh()
