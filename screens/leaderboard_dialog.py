"""
screens/leaderboard_dialog.py
───────────────────────────────────
A read-only win-rate leaderboard across every wrestler and every tag team,
opened from the Roster tab. Built entirely from the already-tested
models.get_wrestler_record()/get_tag_team_record() -- including their
optional match_type/show_id/brand_id filters, which this dialog's filter
row drives directly.
"""

import tkinter as tk
from tkinter import ttk

import models
from screens.matches import MATCH_TYPES

NONE_LABEL = "(all)"


class LeaderboardDialog(tk.Toplevel):
    def __init__(self, parent, conn):
        super().__init__(parent)
        self.conn = conn
        self.title("Leaderboard")
        self.geometry("520x650")

        self._show_filter_options = [
            (f"{s['name']} ({s['show_date']})", s["show_id"]) for s in models.list_shows(conn)
        ]
        self._brand_filter_options = [(b["name"], b["brand_id"]) for b in models.list_brands(conn)]

        filter_frame = ttk.Frame(self)
        filter_frame.pack(side="top", fill="x", padx=8, pady=(8, 0))

        ttk.Label(filter_frame, text="Match type:").grid(row=0, column=0, sticky="w")
        self.match_type_filter_var = tk.StringVar(value=NONE_LABEL)
        self.match_type_filter_combo = ttk.Combobox(
            filter_frame, textvariable=self.match_type_filter_var, state="readonly",
            values=[NONE_LABEL] + MATCH_TYPES, width=20,
        )
        self.match_type_filter_combo.grid(row=0, column=1, sticky="w", padx=(4, 0))
        self.match_type_filter_combo.bind("<<ComboboxSelected>>", lambda e: self._load())

        ttk.Label(filter_frame, text="Show:").grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.show_filter_var = tk.StringVar(value=NONE_LABEL)
        self.show_filter_combo = ttk.Combobox(
            filter_frame, textvariable=self.show_filter_var, state="readonly",
            values=[NONE_LABEL] + [label for label, _id in self._show_filter_options], width=30,
        )
        self.show_filter_combo.grid(row=1, column=1, sticky="w", padx=(4, 0), pady=(4, 0))
        self.show_filter_combo.bind("<<ComboboxSelected>>", lambda e: self._load())

        ttk.Label(filter_frame, text="Brand:").grid(row=2, column=0, sticky="w", pady=(4, 0))
        self.brand_filter_var = tk.StringVar(value=NONE_LABEL)
        self.brand_filter_combo = ttk.Combobox(
            filter_frame, textvariable=self.brand_filter_var, state="readonly",
            values=[NONE_LABEL] + [label for label, _id in self._brand_filter_options], width=30,
        )
        self.brand_filter_combo.grid(row=2, column=1, sticky="w", padx=(4, 0), pady=(4, 0))
        self.brand_filter_combo.bind("<<ComboboxSelected>>", lambda e: self._load())

        ttk.Label(self, text="Wrestlers", font=("", 11, "bold")).pack(
            side="top", anchor="w", padx=8, pady=(8, 2)
        )
        self.wrestler_tree = self._build_tree()

        ttk.Label(self, text="Tag Teams", font=("", 11, "bold")).pack(
            side="top", anchor="w", padx=8, pady=(10, 2)
        )
        self.team_tree = self._build_tree()

        ttk.Button(self, text="Close", command=self.destroy).pack(side="bottom", anchor="e", padx=8, pady=8)

        self._load()

    def _current_match_type_filter(self) -> str | None:
        value = self.match_type_filter_var.get()
        return value if value != NONE_LABEL else None

    def _current_show_filter(self) -> int | None:
        idx = self.show_filter_combo.current()
        if idx <= 0:
            return None
        return self._show_filter_options[idx - 1][1]

    def _current_brand_filter(self) -> int | None:
        idx = self.brand_filter_combo.current()
        if idx <= 0:
            return None
        return self._brand_filter_options[idx - 1][1]

    def _build_tree(self) -> ttk.Treeview:
        tree = ttk.Treeview(
            self, columns=("name", "wins", "losses", "winpct"), show="headings", height=8
        )
        for col, label, width in [("name", "Name", 220), ("wins", "Wins", 70),
                                   ("losses", "Losses", 70), ("winpct", "Win %", 70)]:
            tree.heading(col, text=label)
            tree.column(col, width=width)
        tree.pack(side="top", fill="both", expand=True, padx=8, pady=(0, 4))
        return tree

    def _load(self):
        match_type = self._current_match_type_filter()
        show_id = self._current_show_filter()
        brand_id = self._current_brand_filter()

        wrestlers = models.list_wrestlers(self.conn, role="wrestler")
        wrestler_rows = []
        for w in wrestlers:
            record = models.get_wrestler_record(
                self.conn, w["wrestler_id"], match_type=match_type, show_id=show_id, brand_id=brand_id
            )
            wrestler_rows.append((w["ring_name"], record["wins"], record["losses"], record["total"]))
        self._populate(self.wrestler_tree, wrestler_rows)

        teams = models.list_tag_teams(self.conn)
        team_rows = []
        for t in teams:
            record = models.get_tag_team_record(
                self.conn, t["tag_team_id"], match_type=match_type, show_id=show_id, brand_id=brand_id
            )
            team_rows.append((t["name"], record["wins"], record["losses"], record["total"]))
        self._populate(self.team_tree, team_rows)

    def _populate(self, tree: ttk.Treeview, rows: list[tuple]):
        def win_pct(row):
            _, wins, losses, total = row
            return wins / total if total else -1.0

        rows.sort(key=lambda row: (win_pct(row), row[3]), reverse=True)

        for item in tree.get_children():
            tree.delete(item)
        for name, wins, losses, total in rows:
            pct_text = f"{wins / total:.0%}" if total else "—"
            tree.insert("", "end", values=(name, wins, losses, pct_text))
