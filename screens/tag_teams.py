"""
screens/tag_teams.py
───────────────────────
Tag Teams tab: list of named tag teams, a detail pane (status, notes,
members), and a read-only record (win/loss) + match history section --
built on models.get_tag_team_matches()/get_tag_team_record(), which mirror
match_history_dialog.py's per-wrestler win/loss logic generalized to a
team's historical tag_team_id stamp on match_participants.
"""

import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox

import models
import generation


class TagTeamsScreen(ttk.Frame):
    def __init__(self, parent, conn: sqlite3.Connection):
        super().__init__(parent)
        self.conn = conn
        self.selected_id: int | None = None
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        left = ttk.Frame(self)
        left.pack(side="left", fill="y", padx=8, pady=8)

        self.tree = ttk.Treeview(left, columns=("status", "members"), show="tree headings", height=20)
        self.tree.heading("status", text="Status")
        self.tree.heading("members", text="Members")
        self.tree.column("#0", width=140)
        self.tree.column("status", width=80)
        self.tree.column("members", width=200)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        ttk.Button(left, text="New Team", command=self._on_new).pack(fill="x", pady=(6, 0))

        right = ttk.Frame(self)
        right.pack(side="left", fill="both", expand=True, padx=8, pady=8)

        form = ttk.Frame(right)
        form.pack(side="top", fill="x")

        ttk.Label(form, text="Name").grid(row=0, column=0, sticky="e", padx=4, pady=2)
        self.name_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.name_var, width=40).grid(row=0, column=1, sticky="w", padx=4, pady=2)

        ttk.Label(form, text="Status").grid(row=1, column=0, sticky="e", padx=4, pady=2)
        self.status_var = tk.StringVar(value=models.TAG_TEAM_STATUSES[0])
        ttk.Combobox(form, textvariable=self.status_var, values=models.TAG_TEAM_STATUSES,
                     state="readonly", width=37).grid(row=1, column=1, sticky="w", padx=4, pady=2)

        ttk.Label(right, text="Notes").pack(anchor="w", pady=(8, 0))
        self.notes_text = tk.Text(right, height=4, wrap="word")
        self.notes_text.pack(fill="x")

        ttk.Label(right, text="Backstory").pack(anchor="w", pady=(8, 0))
        self.backstory_text = tk.Text(right, height=4, wrap="word")
        self.backstory_text.pack(fill="x")

        backstory_gen_row = ttk.Frame(right)
        backstory_gen_row.pack(fill="x", pady=(2, 0))
        ttk.Label(backstory_gen_row, text="Direction:").pack(side="left")
        self.backstory_direction_var = tk.StringVar()
        ttk.Entry(backstory_gen_row, textvariable=self.backstory_direction_var, width=22).pack(
            side="left", padx=(4, 6)
        )
        ttk.Button(backstory_gen_row, text="Suggest Backstory", command=self._on_suggest_backstory).pack(
            side="left"
        )

        ttk.Button(right, text="Save", command=self._on_save).pack(anchor="e", pady=(4, 0))

        members_frame = ttk.LabelFrame(right, text="Members")
        members_frame.pack(side="top", fill="x", pady=(8, 0))

        self.members_list = tk.Listbox(members_frame, height=4, width=40)
        self.members_list.pack(side="left", padx=4, pady=4)

        member_add_frame = ttk.Frame(members_frame)
        member_add_frame.pack(side="left", padx=4, pady=4)
        self.add_member_var = tk.StringVar()
        self.add_member_combo = ttk.Combobox(member_add_frame, textvariable=self.add_member_var,
                                              state="readonly", width=22)
        self.add_member_combo.pack(side="top")
        ttk.Button(member_add_frame, text="Add", command=self._on_add_member).pack(side="top", pady=(4, 0))
        ttk.Button(member_add_frame, text="Remove selected", command=self._on_remove_member).pack(
            side="top", pady=(4, 0)
        )

        record_frame = ttk.LabelFrame(right, text="Record")
        record_frame.pack(side="top", fill="both", expand=True, pady=(8, 0))

        self.record_label = ttk.Label(record_frame, text="", font=("", 11, "bold"))
        self.record_label.pack(side="top", anchor="w", padx=4, pady=4)

        self.match_tree = ttk.Treeview(
            record_frame, columns=("show", "date", "opponents", "result", "finish", "title"),
            show="headings", height=8,
        )
        for col, label, width in [("show", "Show", 130), ("date", "Date", 85),
                                   ("opponents", "Opponent(s)", 150), ("result", "Result", 55),
                                   ("finish", "Finish", 80), ("title", "Title", 90)]:
            self.match_tree.heading(col, text=label)
            self.match_tree.column(col, width=width)
        self.match_tree.pack(side="top", fill="both", expand=True, padx=4, pady=(0, 4))

    def refresh(self):
        selected = self.selected_id
        for item in self.tree.get_children():
            self.tree.delete(item)
        for t in models.list_tag_teams(self.conn):
            members = models.get_tag_team_members(self.conn, t["tag_team_id"])
            names = ", ".join(m["ring_name"] for m in members)
            self.tree.insert(
                "", "end", iid=str(t["tag_team_id"]), text=t["name"], values=(t["status"], names)
            )
        self.tree.heading("#0", text="Team")

        wrestlers = models.list_wrestlers(self.conn, status="active")
        self._add_member_ids = [w["wrestler_id"] for w in wrestlers]
        self.add_member_combo["values"] = [w["ring_name"] for w in wrestlers]

        if selected is not None and self.tree.exists(str(selected)):
            self.tree.selection_set(str(selected))
            self._load_team(selected)

    def _on_select(self, event):
        selection = self.tree.selection()
        if not selection:
            return
        self.selected_id = int(selection[0])
        self._load_team(self.selected_id)

    def _load_team(self, tag_team_id: int):
        team = models.get_tag_team(self.conn, tag_team_id)
        if team is None:
            return
        self.name_var.set(team["name"])
        self.status_var.set(team["status"])
        self.notes_text.delete("1.0", "end")
        self.notes_text.insert("1.0", team["notes"] or "")
        self.backstory_text.delete("1.0", "end")
        self.backstory_text.insert("1.0", team["backstory"] or "")
        self._refresh_member_list()
        self._load_record(tag_team_id)

    def _refresh_member_list(self):
        self.members_list.delete(0, "end")
        if self.selected_id is None:
            return
        for m in models.get_tag_team_members(self.conn, self.selected_id):
            self.members_list.insert("end", m["ring_name"])

    def _load_record(self, tag_team_id: int):
        for item in self.match_tree.get_children():
            self.match_tree.delete(item)

        record = models.get_tag_team_record(self.conn, tag_team_id)
        record_text = f"Record: {record['wins']}-{record['losses']}"
        if record["total"]:
            record_text += f" ({record['wins'] / record['total']:.0%} win rate)"
        else:
            record_text += " (no decisions yet)"
        self.record_label.config(text=record_text)

        rows = []
        for m in models.get_tag_team_matches(self.conn, tag_team_id):
            participants = models.get_match_participants(self.conn, m["match_id"])
            mine = [p for p in participants if p["tag_team_id"] == tag_team_id]
            my_team = mine[0]["team"] if mine else None

            opponents = ", ".join(
                p["ring_name"] for p in participants
                if p["tag_team_id"] != tag_team_id and (not my_team or p["team"] != my_team)
            )
            show = models.get_show(self.conn, m["show_id"])
            title = models.get_title(self.conn, m["title_id"]) if m["title_id"] else None

            if m["winner_id"] is None:
                result = "—"
            else:
                winner_participant = next((p for p in participants if p["wrestler_id"] == m["winner_id"]), None)
                if winner_participant is not None and my_team and winner_participant["team"] == my_team:
                    result = "Win"
                else:
                    result = "Loss"

            rows.append((
                show["name"] if show else "", show["show_date"] if show else "",
                opponents, result, m["finish"] or "", title["name"] if title else "",
            ))

        rows.reverse()  # get_tag_team_matches is oldest-first; show most recent first
        for row in rows:
            self.match_tree.insert("", "end", values=row)

    def _on_new(self):
        self.selected_id = None
        self.tree.selection_remove(self.tree.selection())
        self.name_var.set("")
        self.status_var.set(models.TAG_TEAM_STATUSES[0])
        self.notes_text.delete("1.0", "end")
        self.backstory_text.delete("1.0", "end")
        self.members_list.delete(0, "end")
        for item in self.match_tree.get_children():
            self.match_tree.delete(item)
        self.record_label.config(text="")

    def _on_save(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showerror("Missing field", "Team name is required.")
            return
        notes = self.notes_text.get("1.0", "end").strip() or None
        backstory = self.backstory_text.get("1.0", "end").strip() or None
        status = self.status_var.get()
        if self.selected_id is None:
            self.selected_id = models.create_tag_team(self.conn, name=name, status=status, notes=notes,
                                                        backstory=backstory)
        else:
            models.update_tag_team(self.conn, self.selected_id, name=name, status=status, notes=notes,
                                    backstory=backstory)
        self.refresh()

    def _on_suggest_backstory(self):
        if self.selected_id is None:
            messagebox.showinfo("No team selected", "Save the team before requesting a backstory.")
            return
        members = models.get_tag_team_members(self.conn, self.selected_id)
        if len(members) < 2:
            messagebox.showinfo("Not enough members", "Add at least two members to this team first.")
            return

        existing = self.backstory_text.get("1.0", "end").strip()
        if existing and not messagebox.askyesno(
            "Overwrite existing backstory?", "This team already has a backstory. Regenerate and replace it?"
        ):
            return

        member_facts = [{"ring_name": m["ring_name"], "gimmick": m["gimmick"], "alignment": m["alignment"]}
                         for m in members]
        try:
            result = generation.generate_tag_team_backstory(
                self.conn, self.name_var.get().strip(), member_facts,
                self.backstory_direction_var.get().strip(),
            )
        except generation.GenerationError as e:
            messagebox.showerror("Generation failed", str(e))
            return
        self.backstory_text.delete("1.0", "end")
        self.backstory_text.insert("1.0", result.get("backstory", ""))

    def _on_add_member(self):
        if self.selected_id is None:
            messagebox.showinfo("No team selected", "Save the team before adding members.")
            return
        idx = self.add_member_combo.current()
        if idx < 0:
            return
        wrestler_id = self._add_member_ids[idx]
        models.add_tag_team_member(self.conn, self.selected_id, wrestler_id)
        self._refresh_member_list()
        self.refresh()

    def _on_remove_member(self):
        if self.selected_id is None:
            return
        selection = self.members_list.curselection()
        if not selection:
            return
        members = models.get_tag_team_members(self.conn, self.selected_id)
        wrestler = members[selection[0]]
        models.remove_tag_team_member(self.conn, self.selected_id, wrestler["wrestler_id"])
        self._refresh_member_list()
        self.refresh()
