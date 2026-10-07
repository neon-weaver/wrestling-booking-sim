"""
screens/match_history_dialog.py
───────────────────────────────────
A read-only match history + win/loss record view for one wrestler, opened
from the Roster tab. Built entirely from the already-tested
models.get_match_history()/get_match_participants() -- no new data-layer
function needed for this.
"""

import tkinter as tk
from tkinter import ttk

import models


class MatchHistoryDialog(tk.Toplevel):
    def __init__(self, parent, conn, wrestler_id: int):
        super().__init__(parent)
        self.conn = conn
        self.wrestler_id = wrestler_id

        wrestler = models.get_wrestler(conn, wrestler_id)
        name = wrestler["ring_name"] if wrestler else "Wrestler"
        self.title(f"Match History — {name}")
        self.geometry("660x420")

        self.record_label = ttk.Label(self, text="", font=("", 11, "bold"))
        self.record_label.pack(side="top", anchor="w", padx=8, pady=8)

        self.tree = ttk.Treeview(
            self, columns=("show", "date", "opponents", "result", "finish", "title"),
            show="headings", height=16,
        )
        for col, label, width in [("show", "Show", 150), ("date", "Date", 90),
                                   ("opponents", "Opponent(s)", 170), ("result", "Result", 60),
                                   ("finish", "Finish", 90), ("title", "Title", 100)]:
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width)
        self.tree.pack(side="top", fill="both", expand=True, padx=8, pady=(0, 8))

        ttk.Button(self, text="Close", command=self.destroy).pack(side="bottom", anchor="e", padx=8, pady=8)

        self._load()

    def _load(self):
        matches = models.get_match_history(self.conn, self.wrestler_id)
        rows = []
        for m in matches:
            participants = models.get_match_participants(self.conn, m["match_id"])
            me = next((p for p in participants if p["wrestler_id"] == self.wrestler_id), None)
            my_team = me["team"] if me else None

            # A tag partner isn't an "opponent" -- exclude same-team members too.
            opponents = ", ".join(
                p["ring_name"] for p in participants
                if p["wrestler_id"] != self.wrestler_id and (not my_team or p["team"] != my_team)
            )
            show = models.get_show(self.conn, m["show_id"])
            title = models.get_title(self.conn, m["title_id"]) if m["title_id"] else None

            winner_participant = None
            if m["winner_id"] is not None:
                winner_participant = next((p for p in participants if p["wrestler_id"] == m["winner_id"]), None)

            if m["winner_id"] == self.wrestler_id:
                result = "Win"
            elif (m["winner_id"] is not None and my_team and winner_participant is not None
                  and winner_participant["team"] == my_team):
                # A teammate got the pin/submission, but this wrestler's team won.
                result = "Win"
            elif m["winner_id"] is not None:
                result = "Loss"
            else:
                result = "—"

            rows.append((
                show["name"] if show else "", show["show_date"] if show else "",
                opponents, result, m["finish"] or "", title["name"] if title else "",
            ))

        rows.reverse()  # get_match_history is oldest-first; show most recent first
        for item in self.tree.get_children():
            self.tree.delete(item)
        for row in rows:
            self.tree.insert("", "end", values=row)

        record = models.get_wrestler_record(self.conn, self.wrestler_id)
        wins, losses, total = record["wins"], record["losses"], record["total"]
        record_text = f"Record: {wins}-{losses}"
        if total:
            record_text += f" ({wins / total:.0%} win rate)"
        else:
            record_text += " (no decisions yet)"
        self.record_label.config(text=record_text)
