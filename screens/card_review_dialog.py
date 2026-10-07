"""
screens/card_review_dialog.py
────────────────────────────────
A review-and-approve dialog for an AI-generated card proposal. Nothing
here touches the database until "Add Selected to Card" -- and even then,
committing a checked item goes through the exact same primitives manual
booking already uses (resolve_match + record_match + transfer_title for
matches, create_segment for segments), so a generated match is
indistinguishable from a hand-booked one once committed. Items are
pre-selected (multi-select Treeview) so unchecking a few unwanted ones is
less work than picking many wanted ones.
"""

import tkinter as tk
from tkinter import ttk, messagebox

import models
import generation
import card_guidance
from resolution import resolve_match, RESOLUTION_MODES

TITLE_CHANGING_FINISHES = {"pinfall", "submission"}


class CardReviewDialog(tk.Toplevel):
    def __init__(self, parent, conn, show_id: int, initial_direction: str = "", on_committed=None):
        super().__init__(parent)
        self.conn = conn
        self.show_id = show_id
        self.on_committed = on_committed
        self.items: list[dict] = []

        self.title("Review Generated Card")
        self.geometry("760x520")

        self._build_ui()
        self.direction_var.set(initial_direction)
        self._generate()

    def _build_ui(self):
        top = ttk.Frame(self)
        top.pack(side="top", fill="x", padx=8, pady=8)

        direction_row = ttk.Frame(top)
        direction_row.pack(side="top", fill="x")
        ttk.Label(direction_row, text="Direction (optional):").pack(side="left")
        self.direction_var = tk.StringVar()
        ttk.Entry(direction_row, textvariable=self.direction_var, width=40).pack(side="left", padx=(4, 8))
        ttk.Button(direction_row, text="Regenerate", command=self._generate).pack(side="left")

        # Its own row, not packed alongside Direction/Regenerate -- this
        # dialog's fixed-width window is already close to full on that
        # line, and cramming a third control into one horizontal row is
        # exactly the overflow bug this app has hit (and fixed) more than
        # once already.
        mode_row = ttk.Frame(top)
        mode_row.pack(side="top", fill="x", pady=(4, 0))
        ttk.Label(mode_row, text="Resolve match outcomes via:").pack(side="left")
        self.resolution_mode_var = tk.StringVar(value="manual")  # internal key
        self._resolution_mode_keys = list(RESOLUTION_MODES.keys())
        self.resolution_mode_display_var = tk.StringVar(value=RESOLUTION_MODES["manual"])
        self.resolution_mode_combo = ttk.Combobox(
            mode_row, textvariable=self.resolution_mode_display_var,
            values=[RESOLUTION_MODES[k] for k in self._resolution_mode_keys],
            state="readonly", width=25,
        )
        self.resolution_mode_combo.pack(side="left", padx=(4, 0))
        self.resolution_mode_combo.bind("<<ComboboxSelected>>", lambda e: self._on_resolution_mode_change())

        self.tree = ttk.Treeview(
            self, columns=("kind", "detail", "result"), show="headings",
            selectmode="extended", height=18,
        )
        for col, label, width in [("kind", "Kind", 70), ("detail", "Detail", 380), ("result", "Result", 200)]:
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width)
        self.tree.pack(side="top", fill="both", expand=True, padx=8, pady=(0, 4))

        self.status_label = ttk.Label(self, text="", foreground="#666666")
        self.status_label.pack(side="top", anchor="w", padx=8, pady=(0, 4))

        btn_row = ttk.Frame(self)
        btn_row.pack(side="top", fill="x", padx=8, pady=8)
        ttk.Button(btn_row, text="Add Selected to Card", command=self._on_add_selected).pack(side="left")
        ttk.Button(btn_row, text="Cancel", command=self.destroy).pack(side="right")

    # ── Generation ───────────────────────────────────────────────────

    def _generate(self):
        self.status_label.config(text="Generating...")
        self.tree.delete(*self.tree.get_children())
        self.update_idletasks()

        roster_facts = [
            {"ring_name": w["ring_name"], "role": w["role"], "gimmick": w["gimmick"], "alignment": w["alignment"]}
            for w in models.list_wrestlers(self.conn, status="active")
        ]

        feud_facts = []
        for f in models.list_feuds(self.conn):
            if f["status"] not in ("active", "cooling"):
                continue
            participants = models.get_feud_participants(self.conn, f["feud_id"])
            feud_facts.append({
                "name": f["name"], "status": f["status"], "angle": f["angle"],
                "participants": [p["ring_name"] for p in participants],
            })

        title_facts = []
        for t in models.list_titles(self.conn, active_only=True):
            reign = models.get_current_reign(self.conn, t["title_id"])
            holder = models.get_wrestler(self.conn, reign["wrestler_id"]) if reign else None
            title_facts.append({"name": t["name"], "current_holder": holder["ring_name"] if holder else "vacant"})

        tag_team_facts = [
            {"name": team["name"], "members": [m["ring_name"] for m in models.get_tag_team_members(self.conn, team["tag_team_id"])]}
            for team in models.list_tag_teams(self.conn, status="active")
        ]

        show = models.get_show(self.conn, self.show_id)
        card = models.get_show_card(self.conn, self.show_id)
        existing_lines = [
            f"- Match: {entry['participants']}" if entry["kind"] == "match"
            else f"- Segment ({entry['segment_type']}): {entry['participants']}"
            for entry in card
        ]
        existing_card_summary = "\n".join(existing_lines)

        target_guidance = "no specific target -- use judgement"
        if show is not None and show["duration_min"] and show["show_type"]:
            match_range, segment_range = card_guidance.suggest_card_size(show["duration_min"], show["show_type"])
            target_guidance = f"roughly {match_range} matches and {segment_range} segments"

        try:
            raw = generation.generate_card_suggestion(
                self.conn, roster_facts, feud_facts, title_facts, existing_card_summary,
                target_guidance, self.direction_var.get().strip(), tag_team_facts=tag_team_facts,
            )
        except generation.GenerationError as e:
            messagebox.showerror("Generation failed", str(e))
            self.status_label.config(text="Generation failed.")
            return

        self.items = generation.resolve_card_suggestion(self.conn, raw)
        self._populate_tree()

    def _on_resolution_mode_change(self):
        idx = self.resolution_mode_combo.current()
        self.resolution_mode_var.set(self._resolution_mode_keys[idx] if idx >= 0 else "manual")
        # Re-render the preview text without discarding whatever the
        # reviewer has already checked/unchecked.
        previously_selected = self.tree.selection()
        self._populate_tree()
        # Always re-apply, even when empty -- `if previously_selected:` is
        # falsy for an empty tuple, which would silently leave
        # _populate_tree()'s default "select all" in place instead of
        # restoring "the reviewer had unchecked everything."
        self.tree.selection_set(previously_selected)

    def _populate_tree(self):
        self.tree.delete(*self.tree.get_children())
        weighted = self.resolution_mode_var.get() == "weighted_rng"
        for i, item in enumerate(self.items):
            if item["kind"] == "match":
                detail = f"{item['match_type']}: {', '.join(item['participant_names'])}"
                if weighted:
                    result = f"({RESOLUTION_MODES['weighted_rng']} — rolled on commit)"
                else:
                    winner = item["winner_name"] or "(pick manually)"
                    result = f"{winner} ({item['finish']})"
                if item["title_name"]:
                    result += f" -- {item['title_name']}"
            else:
                type_label = item["custom_type"] or models.SEGMENT_TYPE_LABELS.get(
                    item["segment_type"], item["segment_type"]
                )
                participants = ", ".join(item["participant_names"]) or "(no participants)"
                detail = f"{type_label}: {participants}"
                description = item["description"]
                result = (description[:50] + "…") if len(description) > 50 else description
            self.tree.insert("", "end", iid=str(i), values=(item["kind"].capitalize(), detail, result))

        for iid in self.tree.get_children():
            self.tree.selection_add(iid)

        if self.items:
            self.status_label.config(
                text=f"{len(self.items)} proposed, all selected. Uncheck anything you don't want, then Add Selected."
            )
        else:
            self.status_label.config(text="Nothing usable came back -- try Regenerate, or add a direction.")

    # ── Commit ───────────────────────────────────────────────────────

    def _on_add_selected(self):
        selected_indices = sorted(int(iid) for iid in self.tree.selection())
        if not selected_indices:
            messagebox.showinfo("Nothing selected", "Select at least one item to add.")
            return

        weighted = self.resolution_mode_var.get() == "weighted_rng"
        skipped_no_winner = 0
        added = 0
        for i in selected_indices:
            item = self.items[i]
            if item["kind"] == "match":
                # weighted_rng rolls its own winner from the real
                # participants -- it never needed the AI's guess, so a
                # match that would otherwise be skipped here (a common
                # small hallucination: the model's suggested winner name
                # just didn't match a listed participant) still books.
                if not weighted and item["winner_id"] is None:
                    skipped_no_winner += 1
                    continue
                self._commit_match(item, weighted)
            else:
                self._commit_segment(item)
            added += 1

        if skipped_no_winner:
            messagebox.showinfo(
                "Some matches skipped",
                f"{skipped_no_winner} selected match(es) had no resolvable winner and were skipped. "
                "Book those manually instead.",
            )

        if added and self.on_committed:
            self.on_committed()
        self.destroy()

    def _assign_match_teams(self, participant_ids: list[int]) -> tuple[list[int], list[int], int | None, int | None]:
        """Detects whether a real named tag team's *entire* membership is
        among these participants and groups them together on one side,
        rather than naive first-half/second-half alternation -- plain
        alternation could split a real team's members across opposite
        sides even when the model dutifully paired them together,
        defeating detection entirely. Falls back to alternation when no
        team is found. Also checks whether the remainder happens to
        exactly match a second real team, crediting both sides."""
        participant_id_set = set(participant_ids)
        for team in models.list_tag_teams(self.conn, status="active"):
            member_ids = {m["wrestler_id"] for m in models.get_tag_team_members(self.conn, team["tag_team_id"])}
            if not member_ids or not member_ids <= participant_id_set:
                continue
            remainder = [wid for wid in participant_ids if wid not in member_ids]
            if not remainder:
                continue  # the whole match is just this one team -- no second side
            team_a_ids = [wid for wid in participant_ids if wid in member_ids]
            team_b_tag_id = None
            for other in models.list_tag_teams(self.conn, status="active"):
                if other["tag_team_id"] == team["tag_team_id"]:
                    continue
                other_members = {m["wrestler_id"] for m in models.get_tag_team_members(self.conn, other["tag_team_id"])}
                if other_members and other_members == set(remainder):
                    team_b_tag_id = other["tag_team_id"]
                    break
            return team_a_ids, remainder, team["tag_team_id"], team_b_tag_id

        half = (len(participant_ids) + 1) // 2
        return participant_ids[:half], participant_ids[half:], None, None

    def _commit_match(self, item: dict, weighted: bool = False):
        if item["match_type"] == "tag":
            team_a_ids, team_b_ids, team_a_tag_id, team_b_tag_id = self._assign_match_teams(item["participant_ids"])
            team_by_id = {wid: "A" for wid in team_a_ids}
            team_by_id.update({wid: "B" for wid in team_b_ids})
            tag_team_by_id = {wid: team_a_tag_id for wid in team_a_ids}
            tag_team_by_id.update({wid: team_b_tag_id for wid in team_b_ids})
        else:
            team_by_id = {}
            tag_team_by_id = {}

        participants = []
        for wid in item["participant_ids"]:
            p = {"wrestler_id": wid, "team": team_by_id.get(wid), "tag_team_id": tag_team_by_id.get(wid)}
            if weighted:
                # Same stat enrichment screens/matches.py's own Roll Match
                # builds for manual booking -- the weighting input
                # resolve_match's weighted_rng mode reads.
                w = models.get_wrestler(self.conn, wid)
                if w is not None:
                    p["finisher_name"] = w["finisher_name"]
                    p.update({stat: w[stat] for stat in models.WRESTLER_STAT_FIELDS})
            participants.append(p)

        if weighted:
            result = resolve_match(participants, mode="weighted_rng", is_title_match=item["title_id"] is not None)
        else:
            manual_choice = {
                "winner_id": item["winner_id"], "finish": item["finish"],
                "finisher_move": None, "duration_min": None,
            }
            result = resolve_match(participants, mode="manual", manual_choice=manual_choice)

        match_id = models.record_match(
            self.conn, show_id=self.show_id, participants=participants,
            winner_id=result.winner_id, finish=result.finish, match_type=item["match_type"],
            title_id=item["title_id"], feud_ids=item["feud_ids"], resolution_mode=result.resolution_mode,
            finisher_move=result.finisher_move, duration_min=result.duration_min,
        )
        # Checked against the actual recorded finish, not the AI's
        # proposed one -- identical in manual mode (manual_choice is built
        # straight from item["finish"]), but a roll can land on a
        # different finish than what was proposed.
        if item["title_id"] is not None and result.finish in TITLE_CHANGING_FINISHES:
            # Re-validated at commit time, not just at generation time --
            # the roster/titles could have changed between generating the
            # proposal and approving it.
            current_reign = models.get_current_reign(self.conn, item["title_id"])
            if current_reign is None or current_reign["wrestler_id"] in item["participant_ids"]:
                show = models.get_show(self.conn, self.show_id)
                models.transfer_title(
                    self.conn, title_id=item["title_id"], new_holder_id=result.winner_id,
                    won_date=show["show_date"], match_id=match_id,
                )

    def _commit_segment(self, item: dict):
        models.create_segment(
            self.conn, show_id=self.show_id, segment_type=item["segment_type"],
            custom_type=item["custom_type"], description=item["description"] or None,
            feud_ids=item["feud_ids"], participants=[{"wrestler_id": wid} for wid in item["participant_ids"]],
        )
