"""
screens/matches.py
────────────────────
The show's card: a unified running order of matches AND segments (see
models.get_show_card/next_card_position), a booking panel with optional AI
suggestions for flavor (finisher/duration) and/or outcome (winner/finish),
an "Add Segment" panel, and a recap panel for a selected, already-booked
match. The booking form always resolves through resolve_match(mode=
"manual") -- that's the only seam this screen calls, so a future
weighted_rng mode becomes a one-line change here later (see resolution.py).
AI-suggesting a winner still only fills the form; you still click "Book
Match" yourself.

Every dropdown here (show/title/feud/participants/winner/segment
type/segment participants) resolves to a real database id captured at
selection time via combobox.current(), never by looking up the displayed
text against a name -> id dict -- two wrestlers (or shows, or feuds)
sharing a display string would otherwise silently collapse to whichever
one a dict construction happened to keep.
"""

import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox

import models
import generation
import finishers
from resolution import resolve_match, compute_win_probabilities, MatchResult, RESOLUTION_MODES
from ui_utils import parse_optional_int, make_scrollable
from screens.card_review_dialog import CardReviewDialog
from screens.feud_quick_edit_dialog import FeudQuickEditDialog

MATCH_TYPES = ["singles", "tag", "triple_threat", "fatal4way", "ladder", "other"]
FINISHES = ["pinfall", "submission", "DQ", "countout", "no_contest"]
TITLE_CHANGING_FINISHES = {"pinfall", "submission"}
NONE_LABEL = "(none)"


class MatchesScreen(ttk.Frame):
    def __init__(self, parent, conn: sqlite3.Connection):
        super().__init__(parent)
        self.conn = conn
        self.current_show_id: int | None = None
        self.participant_rows: list[dict] = []
        self._winner_options: list[tuple[str, int]] = []
        self.winner_wrestler_id: int | None = None
        self._show_options: list[tuple[str, int]] = []
        self._title_options: list[tuple[str, int]] = []
        self._feud_options: list[tuple[str, int]] = []
        self._segment_feud_options: list[tuple[str, int]] = []
        self.match_feud_ids: list[int] = []
        self.segment_feud_ids: list[int] = []
        self._segment_wrestler_options: list[tuple[str, int]] = []
        self.segment_participant_ids: list[int] = []
        self._finisher_options: list[tuple[str, str]] = []
        self._manager_options: list[tuple[str, int]] = []
        self.match_manager_ids: list[int] = []
        self._team_a_tag_team_options: list[tuple[str, int]] = []
        self._team_b_tag_team_options: list[tuple[str, int]] = []
        self._feud_file_options: list[tuple[str, int]] = []
        self._last_weighted_result = None
        self._weighted_roll_snapshot = None
        self.selected_match_id: int | None = None
        self.editing_match_id: int | None = None
        self.editing_segment_id: int | None = None
        self.selected_kind: str | None = None
        self.selected_item_id: int | None = None
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        top = ttk.Frame(self)
        top.pack(side="top", fill="x", padx=8, pady=8)
        ttk.Label(top, text="Show:").pack(side="left")
        self.show_var = tk.StringVar()
        self.show_combo = ttk.Combobox(top, textvariable=self.show_var, state="readonly", width=40)
        self.show_combo.pack(side="left", padx=6)
        self.show_combo.bind("<<ComboboxSelected>>", lambda e: self._on_show_change())

        ttk.Label(top, text="Direction:").pack(side="left", padx=(16, 0))
        self.card_direction_var = tk.StringVar()
        ttk.Entry(top, textvariable=self.card_direction_var, width=25).pack(side="left", padx=(4, 6))
        ttk.Button(top, text="Generate Card", command=self._on_generate_card).pack(side="left")

        body = ttk.Frame(self)
        body.pack(side="top", fill="both", expand=True, padx=8, pady=8)

        left = ttk.Frame(body)
        left.pack(side="left", fill="both", expand=True)

        self.tree = ttk.Treeview(
            left, columns=("position", "kind", "detail", "result"), show="headings", height=16
        )
        for col, label, width in [("position", "#", 30), ("kind", "Kind", 70),
                                   ("detail", "Detail", 260), ("result", "Result", 140)]:
            self.tree.heading(col, text=label)
            self.tree.column(col, width=width)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self._on_card_select)

        card_btn_row = ttk.Frame(left)
        card_btn_row.pack(fill="x", pady=(4, 0))
        ttk.Button(card_btn_row, text="Delete Selected", command=self._on_delete_selected).pack(side="left")
        ttk.Button(card_btn_row, text="Move Up", command=lambda: self._on_move_selected("up")).pack(
            side="left", padx=(6, 0)
        )
        ttk.Button(card_btn_row, text="Move Down", command=lambda: self._on_move_selected("down")).pack(
            side="left", padx=(6, 0)
        )

        recap_frame = ttk.LabelFrame(left, text="Recap (selected match)")
        recap_frame.pack(fill="x", pady=(8, 0))
        self.recap_text = tk.Text(recap_frame, height=4, wrap="word")
        self.recap_text.pack(fill="x", padx=4, pady=4)
        recap_btn_row = ttk.Frame(recap_frame)
        recap_btn_row.pack(fill="x", padx=4, pady=(0, 4))
        ttk.Label(recap_btn_row, text="Direction:").pack(side="left")
        self.recap_direction_var = tk.StringVar()
        ttk.Entry(recap_btn_row, textvariable=self.recap_direction_var, width=25).pack(
            side="left", padx=(4, 8)
        )
        ttk.Button(recap_btn_row, text="Generate Recap", command=self._on_generate_recap).pack(side="left")
        ttk.Button(recap_btn_row, text="Save Recap", command=self._on_save_recap).pack(side="left", padx=(6, 0))

        feud_file_frame = ttk.LabelFrame(left, text="Feud File (selected item)")
        feud_file_frame.pack(fill="x", pady=(8, 0))
        self.feud_file_combo_var = tk.StringVar()
        self.feud_file_combo = ttk.Combobox(
            feud_file_frame, textvariable=self.feud_file_combo_var, state="readonly", width=30
        )
        self.feud_file_combo.pack(side="top", anchor="w", padx=4, pady=(4, 0))
        ttk.Button(feud_file_frame, text="Add to Feud File", command=self._on_add_to_feud_file).pack(
            side="top", anchor="w", padx=4, pady=(2, 4)
        )

        right_container, right = make_scrollable(body)
        right_container.pack(side="left", fill="y", padx=(8, 0))

        book_panel = ttk.LabelFrame(right, text="Book New Match")
        book_panel.pack(side="top", fill="x")
        self._build_book_panel(book_panel)

        segment_panel = ttk.LabelFrame(right, text="Add Segment")
        segment_panel.pack(side="top", fill="x", pady=(8, 0))
        self.segment_panel_frame = segment_panel
        self._build_segment_panel(segment_panel)

    def _build_book_panel(self, right):
        self.book_panel_frame = right

        ttk.Label(right, text="Match type").grid(row=0, column=0, sticky="e", padx=4, pady=2)
        self.match_type_var = tk.StringVar(value=MATCH_TYPES[0])
        self.match_type_combo = ttk.Combobox(right, textvariable=self.match_type_var, values=MATCH_TYPES,
                                              state="readonly", width=25)
        self.match_type_combo.grid(row=0, column=1, sticky="w", padx=4, pady=2)
        self.match_type_combo.bind("<<ComboboxSelected>>", lambda e: self._on_match_type_change())

        self.participants_frame = ttk.Frame(right)
        self.participants_frame.grid(row=1, column=0, columnspan=2, sticky="w", padx=4, pady=2)
        self._rebuild_participant_rows(count=2)

        ttk.Button(right, text="Add participant", command=self._add_participant_row).grid(
            row=2, column=0, columnspan=2, sticky="w", padx=4, pady=2
        )

        # Stacked vertically, not packed side-by-side in one wide row --
        # this panel lives inside make_scrollable()'s canvas, which
        # clamps its inner frame's width to the canvas's rendered width
        # and only scrolls vertically (no horizontal scrollbar). Two
        # label+combo pairs packed into one horizontal line is wider than
        # every other single-label-single-combo row here, so it ran off
        # the clamped right edge with no way to reach it.
        self.tag_team_row = ttk.Frame(right)
        self.tag_team_row.grid(row=3, column=0, columnspan=2, sticky="w", padx=4, pady=2)

        team_a_sub = ttk.Frame(self.tag_team_row)
        team_a_sub.pack(side="top", anchor="w")
        ttk.Label(team_a_sub, text="Team A tag team:").pack(side="left")
        self.team_a_tag_team_var = tk.StringVar(value=NONE_LABEL)
        self.team_a_tag_team_combo = ttk.Combobox(team_a_sub, textvariable=self.team_a_tag_team_var,
                                                   state="readonly", width=20)
        self.team_a_tag_team_combo.pack(side="left", padx=(4, 0))

        team_b_sub = ttk.Frame(self.tag_team_row)
        team_b_sub.pack(side="top", anchor="w", pady=(2, 0))
        ttk.Label(team_b_sub, text="Team B tag team:").pack(side="left")
        self.team_b_tag_team_var = tk.StringVar(value=NONE_LABEL)
        self.team_b_tag_team_combo = ttk.Combobox(team_b_sub, textvariable=self.team_b_tag_team_var,
                                                   state="readonly", width=20)
        self.team_b_tag_team_combo.pack(side="left", padx=(4, 0))

        self.team_a_tag_team_combo.bind(
            "<<ComboboxSelected>>",
            lambda e: self._apply_tag_team_autofill(self.team_a_tag_team_combo, self._team_a_tag_team_options, "A"),
        )
        self.team_b_tag_team_combo.bind(
            "<<ComboboxSelected>>",
            lambda e: self._apply_tag_team_autofill(self.team_b_tag_team_combo, self._team_b_tag_team_options, "B"),
        )
        self.tag_team_row.grid_remove()  # only relevant for match_type == "tag"

        ttk.Label(right, text="Title (optional)").grid(row=4, column=0, sticky="e", padx=4, pady=2)
        self.title_var = tk.StringVar(value=NONE_LABEL)
        self.title_combo = ttk.Combobox(right, textvariable=self.title_var, state="readonly", width=25)
        self.title_combo.grid(row=4, column=1, sticky="w", padx=4, pady=2)
        self.title_combo.bind("<<ComboboxSelected>>", lambda e: self._refresh_winner_options())

        ttk.Label(right, text="Feud(s) (optional)").grid(row=5, column=0, sticky="ne", padx=4, pady=2)
        match_feud_wrapper = ttk.Frame(right)
        match_feud_wrapper.grid(row=5, column=1, sticky="w", padx=4, pady=2)
        self.match_feuds_list = tk.Listbox(match_feud_wrapper, height=3, width=25)
        self.match_feuds_list.pack(side="top")
        match_feud_add_row = ttk.Frame(match_feud_wrapper)
        match_feud_add_row.pack(side="top", pady=(2, 0))
        self.match_feud_add_var = tk.StringVar()
        self.match_feud_add_combo = ttk.Combobox(
            match_feud_add_row, textvariable=self.match_feud_add_var, state="readonly", width=16
        )
        self.match_feud_add_combo.pack(side="left")
        ttk.Button(match_feud_add_row, text="Add", command=self._on_add_match_feud).pack(side="left", padx=(4, 0))
        ttk.Button(match_feud_add_row, text="Remove", command=self._on_remove_match_feud).pack(
            side="left", padx=(4, 0)
        )
        ttk.Button(match_feud_add_row, text="Edit", command=self._on_edit_match_feud).pack(side="left", padx=(4, 0))

        ttk.Label(right, text="Winner").grid(row=6, column=0, sticky="e", padx=4, pady=2)
        self.winner_var = tk.StringVar()
        self.winner_combo = ttk.Combobox(right, textvariable=self.winner_var, state="readonly", width=25)
        self.winner_combo.grid(row=6, column=1, sticky="w", padx=4, pady=2)
        self.winner_combo.bind("<<ComboboxSelected>>", lambda e: self._on_winner_selected())

        ttk.Label(right, text="Finish").grid(row=7, column=0, sticky="e", padx=4, pady=2)
        self.finish_var = tk.StringVar(value=FINISHES[0])
        self.finish_combo = ttk.Combobox(right, textvariable=self.finish_var, values=FINISHES,
                                          state="readonly", width=25)
        self.finish_combo.grid(row=7, column=1, sticky="w", padx=4, pady=2)

        ttk.Label(right, text="Finisher move").grid(row=8, column=0, sticky="e", padx=4, pady=2)
        finisher_wrapper = ttk.Frame(right)
        finisher_wrapper.grid(row=8, column=1, sticky="w", padx=4, pady=2)
        self.finisher_var = tk.StringVar()
        self.finisher_entry = ttk.Entry(finisher_wrapper, textvariable=self.finisher_var, width=28)
        self.finisher_entry.pack(side="left")
        self.finisher_random_button = ttk.Button(finisher_wrapper, text="Random", command=self._on_random_finisher)
        self.finisher_random_button.pack(side="left", padx=(4, 0))

        ttk.Label(right, text="Participant finishers").grid(row=9, column=0, sticky="e", padx=4, pady=2)
        self.finisher_pick_var = tk.StringVar()
        self.finisher_pick_combo = ttk.Combobox(
            right, textvariable=self.finisher_pick_var, state="readonly", width=25
        )
        self.finisher_pick_combo.grid(row=9, column=1, sticky="w", padx=4, pady=2)
        self.finisher_pick_combo.bind("<<ComboboxSelected>>", lambda e: self._on_finisher_picked())

        ttk.Label(right, text="Duration (min)").grid(row=10, column=0, sticky="e", padx=4, pady=2)
        self.duration_var = tk.StringVar()
        self.duration_entry = ttk.Entry(right, textvariable=self.duration_var, width=27)
        self.duration_entry.grid(row=10, column=1, sticky="w", padx=4, pady=2)

        ttk.Label(right, text="Resolution mode").grid(row=11, column=0, sticky="e", padx=4, pady=2)
        self.mode_var = tk.StringVar(value="manual")  # internal key: "manual" / "weighted_rng"
        self._mode_keys = list(RESOLUTION_MODES.keys())
        self.mode_display_var = tk.StringVar(value=RESOLUTION_MODES["manual"])
        self.mode_combo = ttk.Combobox(right, textvariable=self.mode_display_var,
                                        values=[RESOLUTION_MODES[k] for k in self._mode_keys],
                                        state="readonly", width=25)
        self.mode_combo.grid(row=11, column=1, sticky="w", padx=4, pady=2)
        self.mode_combo.bind("<<ComboboxSelected>>", lambda e: self._on_mode_change())

        ttk.Label(right, text="Notes").grid(row=12, column=0, sticky="ne", padx=4, pady=2)
        self.notes_text = tk.Text(right, height=3, width=27, wrap="word")
        self.notes_text.grid(row=12, column=1, sticky="w", padx=4, pady=2)

        ttk.Label(right, text="Direction (optional)").grid(row=13, column=0, sticky="e", padx=4, pady=2)
        self.match_direction_var = tk.StringVar()
        ttk.Entry(right, textvariable=self.match_direction_var, width=27).grid(
            row=13, column=1, sticky="w", padx=4, pady=2
        )

        gen_row = ttk.Frame(right)
        gen_row.grid(row=14, column=0, columnspan=2, sticky="w", padx=4, pady=2)
        self.suggest_flavor_var = tk.BooleanVar(value=True)
        self.suggest_outcome_var = tk.BooleanVar(value=False)
        self.suggest_flavor_check = ttk.Checkbutton(gen_row, text="Finisher & duration", variable=self.suggest_flavor_var)
        self.suggest_flavor_check.pack(side="left")
        self.suggest_outcome_check = ttk.Checkbutton(gen_row, text="Winner & finish", variable=self.suggest_outcome_var)
        self.suggest_outcome_check.pack(side="left", padx=(8, 0))

        ai_row = ttk.Frame(right)
        ai_row.grid(row=15, column=1, sticky="w", padx=4, pady=(2, 2))
        self.ai_suggest_button = ttk.Button(ai_row, text="AI Suggest", command=self._on_ai_suggest_match)
        self.ai_suggest_button.pack(side="left")
        self.roll_match_button = ttk.Button(ai_row, text="Roll Match", command=self._on_roll_match,
                                             state="disabled")
        self.roll_match_button.pack(side="left", padx=(6, 0))

        # Its own row, not packed alongside the two buttons above -- a
        # longer odds string (e.g. a 3-way's odds, or long ring names)
        # would otherwise hit the exact same off-screen overflow as the
        # tag-team row above, in this same clamped-width scrollable panel.
        self.odds_label = ttk.Label(right, text="", wraplength=260)
        self.odds_label.grid(row=16, column=0, columnspan=2, sticky="w", padx=4, pady=(0, 6))

        ttk.Label(right, text="Manager(s) (optional)").grid(row=17, column=0, sticky="ne", padx=4, pady=2)
        manager_wrapper = ttk.Frame(right)
        manager_wrapper.grid(row=17, column=1, sticky="w", padx=4, pady=2)
        self.manager_list = tk.Listbox(manager_wrapper, height=3, width=25)
        self.manager_list.pack(side="top")
        manager_add_row = ttk.Frame(manager_wrapper)
        manager_add_row.pack(side="top", pady=(2, 0))
        self.manager_add_var = tk.StringVar()
        self.manager_add_combo = ttk.Combobox(
            manager_add_row, textvariable=self.manager_add_var, state="readonly", width=16
        )
        self.manager_add_combo.pack(side="left")
        ttk.Button(manager_add_row, text="Add", command=self._on_add_manager).pack(side="left", padx=(4, 0))
        ttk.Button(manager_add_row, text="Remove", command=self._on_remove_manager).pack(
            side="left", padx=(4, 0)
        )

        final_row = ttk.Frame(right)
        final_row.grid(row=18, column=1, sticky="w", padx=4, pady=8)
        self.book_button = ttk.Button(final_row, text="Book Match", command=self._on_book_or_save_match)
        self.book_button.pack(side="left")
        ttk.Button(final_row, text="New Match", command=self._on_new_match).pack(side="left", padx=(6, 0))

    def _build_segment_panel(self, panel):
        ttk.Label(panel, text="Type").grid(row=0, column=0, sticky="e", padx=4, pady=2)
        self.segment_type_var = tk.StringVar(value=models.SEGMENT_TYPE_LABELS[models.SEGMENT_TYPES[0]])
        segment_type_combo = ttk.Combobox(
            panel, textvariable=self.segment_type_var,
            values=[models.SEGMENT_TYPE_LABELS[t] for t in models.SEGMENT_TYPES],
            state="readonly", width=22,
        )
        segment_type_combo.grid(row=0, column=1, sticky="w", padx=4, pady=2)
        segment_type_combo.bind("<<ComboboxSelected>>", lambda e: self._on_segment_type_change())

        ttk.Label(panel, text="Custom type").grid(row=1, column=0, sticky="e", padx=4, pady=2)
        self.segment_custom_type_var = tk.StringVar()
        self.segment_custom_type_entry = ttk.Entry(
            panel, textvariable=self.segment_custom_type_var, width=25, state="disabled"
        )
        self.segment_custom_type_entry.grid(row=1, column=1, sticky="w", padx=4, pady=2)

        ttk.Label(panel, text="Feud(s) (optional)").grid(row=2, column=0, sticky="ne", padx=4, pady=2)
        segment_feud_wrapper = ttk.Frame(panel)
        segment_feud_wrapper.grid(row=2, column=1, sticky="w", padx=4, pady=2)
        self.segment_feuds_list = tk.Listbox(segment_feud_wrapper, height=3, width=22)
        self.segment_feuds_list.pack(side="top")
        segment_feud_add_row = ttk.Frame(segment_feud_wrapper)
        segment_feud_add_row.pack(side="top", pady=(2, 0))
        self.segment_feud_add_var = tk.StringVar()
        self.segment_feud_add_combo = ttk.Combobox(
            segment_feud_add_row, textvariable=self.segment_feud_add_var, state="readonly", width=14
        )
        self.segment_feud_add_combo.pack(side="left")
        ttk.Button(segment_feud_add_row, text="Add", command=self._on_add_segment_feud).pack(
            side="left", padx=(4, 0)
        )
        ttk.Button(segment_feud_add_row, text="Remove", command=self._on_remove_segment_feud).pack(
            side="left", padx=(4, 0)
        )
        ttk.Button(segment_feud_add_row, text="Edit", command=self._on_edit_segment_feud).pack(
            side="left", padx=(4, 0)
        )

        ttk.Label(panel, text="Participants").grid(row=3, column=0, sticky="ne", padx=4, pady=2)
        participants_wrapper = ttk.Frame(panel)
        participants_wrapper.grid(row=3, column=1, sticky="w", padx=4, pady=2)
        self.segment_participants_list = tk.Listbox(participants_wrapper, height=3, width=25)
        self.segment_participants_list.pack(side="top")
        add_row = ttk.Frame(participants_wrapper)
        add_row.pack(side="top", pady=(2, 0))
        self.segment_add_wrestler_var = tk.StringVar()
        self.segment_add_wrestler_combo = ttk.Combobox(
            add_row, textvariable=self.segment_add_wrestler_var, state="readonly", width=16
        )
        self.segment_add_wrestler_combo.pack(side="left")
        ttk.Button(add_row, text="Add", command=self._on_add_segment_participant).pack(side="left", padx=(4, 0))
        ttk.Button(add_row, text="Remove", command=self._on_remove_segment_participant).pack(
            side="left", padx=(4, 0)
        )

        ttk.Label(panel, text="Description").grid(row=4, column=0, sticky="ne", padx=4, pady=2)
        self.segment_description_text = tk.Text(panel, height=4, width=25, wrap="word")
        self.segment_description_text.grid(row=4, column=1, sticky="w", padx=4, pady=2)

        ttk.Label(panel, text="Direction (optional)").grid(row=5, column=0, sticky="e", padx=4, pady=2)
        self.segment_direction_var = tk.StringVar()
        ttk.Entry(panel, textvariable=self.segment_direction_var, width=25).grid(
            row=5, column=1, sticky="w", padx=4, pady=2
        )
        ttk.Button(panel, text="Generate Description", command=self._on_generate_segment_description).grid(
            row=6, column=1, sticky="w", padx=4, pady=(0, 4)
        )

        final_row = ttk.Frame(panel)
        final_row.grid(row=7, column=1, sticky="w", padx=4, pady=6)
        self.segment_save_button = ttk.Button(
            final_row, text="Add Segment", command=self._on_add_or_save_segment
        )
        self.segment_save_button.pack(side="left")
        ttk.Button(final_row, text="New Segment", command=self._on_new_segment).pack(
            side="left", padx=(6, 0)
        )

    def _on_random_finisher(self):
        self.finisher_var.set(finishers.random_finisher())

    def _on_segment_type_change(self):
        label = self.segment_type_var.get()
        segment_type = self._segment_type_from_label(label)
        state = "normal" if segment_type == "other" else "disabled"
        self.segment_custom_type_entry.config(state=state)
        if state == "disabled":
            self.segment_custom_type_var.set("")

    def _segment_type_from_label(self, label: str) -> str:
        return next((t for t in models.SEGMENT_TYPES if models.SEGMENT_TYPE_LABELS[t] == label),
                    models.SEGMENT_TYPES[-1])

    # ── Participant row management (matches) ──────────────────────────

    def _rebuild_participant_rows(self, count: int):
        for widget in self.participants_frame.winfo_children():
            widget.destroy()
        self.participant_rows = []
        for i in range(count):
            self._add_participant_row(initial=True)

    def _add_participant_row(self, initial: bool = False):
        idx = len(self.participant_rows)
        var = tk.StringVar()
        row_frame = ttk.Frame(self.participants_frame)
        row_frame.pack(anchor="w")
        ttk.Label(row_frame, text=f"Wrestler {idx + 1}:").pack(side="left")
        combo = ttk.Combobox(row_frame, textvariable=var, state="readonly", width=18)
        combo.pack(side="left")
        team_var = tk.StringVar(value="")
        team_combo = ttk.Combobox(row_frame, textvariable=team_var, values=["", "A", "B"],
                                   state="readonly", width=3)
        team_combo.pack(side="left", padx=(4, 0))
        row = {"var": var, "combo": combo, "options_ids": [], "wrestler_id": None, "team_var": team_var}
        self.participant_rows.append(row)
        self._refresh_participant_row_options(row)
        combo.bind("<<ComboboxSelected>>", lambda e, row=row: self._on_participant_row_selected(row))
        team_combo.bind("<<ComboboxSelected>>", lambda e: self._refresh_winner_options())
        if not initial:
            self._refresh_winner_options()

    def _wrestler_options(self) -> tuple[list[str], list[int]]:
        # Match participants only -- managers/commentators/etc. can't wrestle.
        rows = models.list_wrestlers(self.conn, status="active", role="wrestler")
        return [w["ring_name"] for w in rows], [w["wrestler_id"] for w in rows]

    def _roster_options(self) -> tuple[list[str], list[int]]:
        # Segment participants: any role -- a promo can involve a manager,
        # commentator, or authority figure, not just in-ring competitors.
        rows = models.list_wrestlers(self.conn, status="active")
        return [w["ring_name"] for w in rows], [w["wrestler_id"] for w in rows]

    def _refresh_participant_row_options(self, row: dict):
        labels, ids = self._wrestler_options()
        row["combo"]["values"] = labels
        row["options_ids"] = ids

    def _on_participant_row_selected(self, row: dict):
        idx = row["combo"].current()
        row["wrestler_id"] = row["options_ids"][idx] if idx >= 0 else None
        self._refresh_winner_options()
        self._refresh_finisher_options()

    def _refresh_winner_options(self):
        if self.match_type_var.get() == "tag":
            # Winner becomes a team pick -- every row assigned to that team
            # is credited (their "team" column is written correctly on
            # save), while winner_id still stores one representative (the
            # first team member, in row order) so match history keeps
            # working off a single id.
            teams: dict[str, list[tuple[str, int]]] = {"A": [], "B": []}
            for row in self.participant_rows:
                team = row["team_var"].get()
                if team in teams and row["var"].get() and row["wrestler_id"] is not None:
                    teams[team].append((row["var"].get(), row["wrestler_id"]))
            chosen = [
                (f"Team {team} ({', '.join(name for name, _id in members)})", members[0][1])
                for team, members in teams.items() if members
            ]
        else:
            chosen = [(row["var"].get(), row["wrestler_id"]) for row in self.participant_rows
                      if row["var"].get() and row["wrestler_id"] is not None]
        self._winner_options = chosen
        self.winner_combo["values"] = [label for label, _id in chosen]
        current_idx = self.winner_combo.current()
        if current_idx < 0 or current_idx >= len(chosen):
            if chosen:
                self.winner_var.set(chosen[0][0])
                self.winner_wrestler_id = chosen[0][1]
            else:
                self.winner_var.set("")
                self.winner_wrestler_id = None

        # A lineup/team/match-type/title change silently invalidates the
        # last weighted_rng roll -- Book Match must not commit a preview
        # that no longer matches who's actually in the match.
        if self.mode_var.get() == "weighted_rng" and self._weighted_roll_snapshot != self._current_participant_snapshot():
            self._last_weighted_result = None
            self._weighted_roll_snapshot = None
        self._refresh_odds_label()

    def _on_match_type_change(self):
        if self.match_type_var.get() == "tag":
            self.tag_team_row.grid()
        else:
            self.tag_team_row.grid_remove()
        self._refresh_winner_options()

    def _on_winner_selected(self):
        idx = self.winner_combo.current()
        self.winner_wrestler_id = self._winner_options[idx][1] if 0 <= idx < len(self._winner_options) else None

    def _refresh_finisher_options(self):
        """Offers the actual finisher_name of every currently-selected
        participant -- the fix for "I can't tell what someone's finisher
        is without switching tabs," not a widget-size change."""
        options = []
        for row in self.participant_rows:
            if row["var"].get() and row["wrestler_id"] is not None:
                w = models.get_wrestler(self.conn, row["wrestler_id"])
                if w is not None and w["finisher_name"]:
                    options.append((f"{w['ring_name']} — {w['finisher_name']}", w["finisher_name"]))
        self._finisher_options = options
        self.finisher_pick_combo["values"] = [label for label, _move in options]
        if not options:
            self.finisher_pick_var.set("")

    def _on_finisher_picked(self):
        idx = self.finisher_pick_combo.current()
        if 0 <= idx < len(self._finisher_options):
            self.finisher_var.set(self._finisher_options[idx][1])

    def _manager_wrestler_options(self) -> tuple[list[str], list[int]]:
        rows = models.list_wrestlers(self.conn, status="active", role="manager")
        return [w["ring_name"] for w in rows], [w["wrestler_id"] for w in rows]

    def _on_add_manager(self):
        idx = self.manager_add_combo.current()
        if idx < 0 or idx >= len(self._manager_options):
            return
        label, wrestler_id = self._manager_options[idx]
        if wrestler_id in self.match_manager_ids:
            return
        self.match_manager_ids.append(wrestler_id)
        self.manager_list.insert("end", label)

    def _on_remove_manager(self):
        selection = self.manager_list.curselection()
        if not selection:
            return
        index = selection[0]
        del self.match_manager_ids[index]
        self.manager_list.delete(index)

    # ── Named tag teams (booking-panel autofill) ───────────────────────

    def _find_row_for_wrestler(self, wrestler_id: int) -> dict | None:
        return next((r for r in self.participant_rows if r["wrestler_id"] == wrestler_id), None)

    def _first_empty_row(self) -> dict | None:
        return next((r for r in self.participant_rows if r["wrestler_id"] is None), None)

    def _add_and_return_row(self) -> dict:
        self._add_participant_row()
        return self.participant_rows[-1]

    def _apply_tag_team_autofill(self, combo, options, team_letter):
        """Fast-fill convenience, not a binding -- places the named team's
        members into participant rows and marks them with this side's team
        letter, but the booker can still hand-edit rows afterward."""
        idx = combo.current()
        if idx <= 0:
            return  # "(none)" sentinel -- leave existing rows alone
        tag_team_id = options[idx - 1][1]
        members = models.get_tag_team_members(self.conn, tag_team_id)
        member_ids = {m["wrestler_id"] for m in members}
        active_wrestler_ids = set(self._wrestler_options()[1])

        # Clear this letter off rows that belonged to whatever was
        # previously picked for this side, so switching Team A's
        # selection doesn't leave the old team's members still marked "A"
        # alongside the new team's.
        for row in self.participant_rows:
            if row["team_var"].get() == team_letter and row["wrestler_id"] not in member_ids:
                row["team_var"].set("")

        skipped = []
        for member in members:
            if member["wrestler_id"] not in active_wrestler_ids:
                skipped.append(member["ring_name"])
                continue
            row = (self._find_row_for_wrestler(member["wrestler_id"])
                   or self._first_empty_row()
                   or self._add_and_return_row())
            row["combo"].current(row["options_ids"].index(member["wrestler_id"]))
            row["wrestler_id"] = member["wrestler_id"]
            row["team_var"].set(team_letter)

        self._refresh_winner_options()
        self._refresh_finisher_options()
        if skipped:
            messagebox.showinfo(
                "Some members skipped",
                f"{', '.join(skipped)} couldn't be added (inactive, or not an active wrestler role).",
            )

    def _current_team_tag_team_ids(self) -> dict[str, int | None]:
        a_idx = self.team_a_tag_team_combo.current()
        b_idx = self.team_b_tag_team_combo.current()
        return {
            "A": self._team_a_tag_team_options[a_idx - 1][1] if a_idx > 0 else None,
            "B": self._team_b_tag_team_options[b_idx - 1][1] if b_idx > 0 else None,
        }

    def _select_tag_team_combo(self, combo, options, tag_team_id):
        idx = 0
        if tag_team_id is not None:
            idx = next((i + 1 for i, (_label, tid) in enumerate(options) if tid == tag_team_id), 0)
        combo.current(idx)  # .current() doesn't fire <<ComboboxSelected>> -- no autofill re-run

    # ── Feud staging lists (match + segment panels) ─────────────────────

    def _refresh_feud_options(self):
        """Reloads both add-combos' feud list and both staging Listboxes'
        display text (e.g. after a FeudQuickEditDialog rename) -- unlike
        a plain refresh(), this never touches the booking/segment panels'
        other fields, the card tree, or current_show_id, so an
        in-progress booking survives untouched."""
        feuds = models.list_feuds(self.conn)
        options = [(f["name"], f["feud_id"]) for f in feuds]
        names_by_id = {fid: name for name, fid in options}

        self._feud_options = options
        self._segment_feud_options = options
        self.match_feud_add_combo["values"] = [name for name, _id in options]
        self.segment_feud_add_combo["values"] = [name for name, _id in options]

        self._render_feud_listbox(self.match_feuds_list, self.match_feud_ids, names_by_id)
        self._render_feud_listbox(self.segment_feuds_list, self.segment_feud_ids, names_by_id)

    def _render_feud_listbox(self, listbox, feud_ids: list[int], names_by_id: dict[int, str]):
        listbox.delete(0, "end")
        for feud_id in feud_ids:
            listbox.insert("end", names_by_id.get(feud_id, "(deleted feud)"))

    def _on_add_match_feud(self):
        idx = self.match_feud_add_combo.current()
        if idx < 0 or idx >= len(self._feud_options):
            return
        label, feud_id = self._feud_options[idx]
        if feud_id in self.match_feud_ids:
            return
        self.match_feud_ids.append(feud_id)
        self.match_feuds_list.insert("end", label)

    def _on_remove_match_feud(self):
        selection = self.match_feuds_list.curselection()
        if not selection:
            return
        index = selection[0]
        del self.match_feud_ids[index]
        self.match_feuds_list.delete(index)

    def _on_edit_match_feud(self):
        selection = self.match_feuds_list.curselection()
        if not selection:
            return
        feud_id = self.match_feud_ids[selection[0]]
        FeudQuickEditDialog(self, self.conn, feud_id, on_committed=self._refresh_feud_options)

    def _on_add_segment_feud(self):
        idx = self.segment_feud_add_combo.current()
        if idx < 0 or idx >= len(self._segment_feud_options):
            return
        label, feud_id = self._segment_feud_options[idx]
        if feud_id in self.segment_feud_ids:
            return
        self.segment_feud_ids.append(feud_id)
        self.segment_feuds_list.insert("end", label)

    def _on_remove_segment_feud(self):
        selection = self.segment_feuds_list.curselection()
        if not selection:
            return
        index = selection[0]
        del self.segment_feud_ids[index]
        self.segment_feuds_list.delete(index)

    def _on_edit_segment_feud(self):
        selection = self.segment_feuds_list.curselection()
        if not selection:
            return
        feud_id = self.segment_feud_ids[selection[0]]
        FeudQuickEditDialog(self, self.conn, feud_id, on_committed=self._refresh_feud_options)

    def _current_title_id(self) -> int | None:
        idx = self.title_combo.current()
        return self._title_options[idx - 1][1] if idx > 0 else None

    def _refresh_odds_label(self):
        if self.mode_var.get() != "weighted_rng":
            self.odds_label.config(text="")
            return
        participants = self._participants_with_stats()
        if len(participants) < 2:
            self.odds_label.config(text="")
            return
        sides = compute_win_probabilities(participants)
        parts = []
        for team, ids, prob in sides:
            if team:
                label = f"Team {team}"
            else:
                row = self._find_row_for_wrestler(ids[0])
                label = row["var"].get() if row else "?"
            parts.append(f"{label} {prob:.0%}")
        self.odds_label.config(text=f"{RESOLUTION_MODES['weighted_rng']} odds: " + " · ".join(parts))

    def _selected_participant_facts(self) -> list[dict]:
        """The currently-chosen match participants, with gimmick/alignment
        looked up fresh -- used as the "facts" for match generation calls."""
        facts = []
        for row in self.participant_rows:
            if row["var"].get() and row["wrestler_id"] is not None:
                w = models.get_wrestler(self.conn, row["wrestler_id"])
                if w is not None:
                    facts.append({"ring_name": w["ring_name"], "gimmick": w["gimmick"], "alignment": w["alignment"]})
        return facts

    # ── AI match suggestions ───────────────────────────────────────────

    def _on_ai_suggest_match(self):
        participants = self._selected_participant_facts()
        if len(participants) < 2:
            messagebox.showerror("Not enough participants", "Select at least two wrestlers first.")
            return
        want_flavor = self.suggest_flavor_var.get()
        want_outcome = self.suggest_outcome_var.get()
        if not want_flavor and not want_outcome:
            messagebox.showinfo("Nothing selected", "Check finisher/duration and/or winner/finish first.")
            return
        creative_direction = self.match_direction_var.get().strip()

        if want_flavor:
            try:
                flavor = generation.generate_match_flavor(self.conn, participants, creative_direction)
            except generation.GenerationError as e:
                messagebox.showerror("Generation failed", str(e))
                return
            if flavor.get("finisher_move"):
                self.finisher_var.set(flavor["finisher_move"])
            if flavor.get("duration_min") is not None:
                try:
                    self.duration_var.set(str(int(flavor["duration_min"])))
                except (TypeError, ValueError):
                    pass

        if want_outcome:
            try:
                outcome = generation.generate_match_outcome(self.conn, participants, creative_direction)
            except generation.GenerationError as e:
                messagebox.showerror("Generation failed", str(e))
                return
            winner_name = outcome.get("winner", "")
            matched_row = next((row for row in self.participant_rows if row["var"].get() == winner_name), None)
            if matched_row is None:
                messagebox.showinfo(
                    "Couldn't match winner",
                    f'The model suggested "{winner_name}", which doesn\'t match a selected participant. '
                    "Pick the winner manually.",
                )
            elif self.match_type_var.get() == "tag":
                # The model still just names one wrestler -- resolve that
                # person's team and select the team-based winner option.
                team = matched_row["team_var"].get()
                idx = next(
                    (i for i, label in enumerate(self.winner_combo["values"]) if label.startswith(f"Team {team} ")),
                    -1,
                ) if team else -1
                if idx >= 0:
                    self.winner_combo.current(idx)
                    self._on_winner_selected()
                else:
                    messagebox.showinfo(
                        "Couldn't match team",
                        f'"{winner_name}" doesn\'t have a team (A/B) assigned yet -- assign teams, then pick the winner manually.',
                    )
            else:
                idx = self.winner_combo["values"].index(winner_name) if winner_name in self.winner_combo["values"] else -1
                if idx >= 0:
                    self.winner_combo.current(idx)
                    self._on_winner_selected()
            if outcome.get("finish") in FINISHES:
                self.finish_var.set(outcome["finish"])

    # ── Stat-weighted RNG resolution ────────────────────────────────────

    def _on_mode_change(self):
        """Bound to the combobox's <<ComboboxSelected>> -- resolves the
        selected label back to its internal key by index (never by
        matching display text) and applies it."""
        idx = self.mode_combo.current()
        mode_key = self._mode_keys[idx] if 0 <= idx < len(self._mode_keys) else "manual"
        self._set_resolution_mode(mode_key)

    def _set_resolution_mode(self, mode_key: str):
        """The one place that changes self.mode_var -- keeps the combobox's
        displayed label and the internal key in sync regardless of whether
        the change came from the user picking an item or from code (e.g.
        resetting to manual on New Match/edit-load)."""
        self.mode_var.set(mode_key)
        self.mode_display_var.set(RESOLUTION_MODES.get(mode_key, mode_key))
        self._apply_mode_state()

    def _apply_mode_state(self):
        """Manual: winner/finish/finisher/duration are hand-edited and AI
        Suggest is available. weighted_rng: those same fields become a
        locked, read-only preview of the last roll -- AI Suggest is
        disabled too, so it can't silently desync a field the roll owns."""
        weighted = self.mode_var.get() == "weighted_rng"
        result_state = "disabled" if weighted else "readonly"
        entry_state = "disabled" if weighted else "normal"
        self.winner_combo.config(state=result_state)
        self.finish_combo.config(state=result_state)
        self.finisher_entry.config(state=entry_state)
        self.finisher_random_button.config(state="disabled" if weighted else "normal")
        self.finisher_pick_combo.config(state=result_state)
        self.duration_entry.config(state=entry_state)
        self.ai_suggest_button.config(state="disabled" if weighted else "normal")
        self.suggest_flavor_check.config(state="disabled" if weighted else "normal")
        self.suggest_outcome_check.config(state="disabled" if weighted else "normal")
        self.roll_match_button.config(state="normal" if weighted else "disabled")
        if not weighted:
            self._last_weighted_result = None
            self._weighted_roll_snapshot = None
        self._refresh_odds_label()

    def _participants_with_stats(self) -> list[dict]:
        """Same shape update_match_participants_teams/_create_match already
        build, enriched with the 8 stat fields + finisher_name -- the
        weighting input resolve_match's weighted_rng mode reads."""
        participants = []
        for row in self.participant_rows:
            if row["var"].get() and row["wrestler_id"] is not None:
                w = models.get_wrestler(self.conn, row["wrestler_id"])
                if w is not None:
                    p = {"wrestler_id": row["wrestler_id"], "team": row["team_var"].get() or None,
                         "finisher_name": w["finisher_name"]}
                    p.update({stat: w[stat] for stat in models.WRESTLER_STAT_FIELDS})
                    participants.append(p)
        return participants

    def _current_participant_snapshot(self):
        return (
            self.match_type_var.get(),
            self._current_title_id(),
            tuple(sorted((row["wrestler_id"], row["team_var"].get()) for row in self.participant_rows
                         if row["wrestler_id"] is not None)),
        )

    def _on_roll_match(self):
        chosen = [(row["var"].get(), row["wrestler_id"], row["team_var"].get() or None)
                  for row in self.participant_rows if row["var"].get()]
        if len(chosen) < 2:
            messagebox.showerror("Not enough participants", "Select at least two wrestlers.")
            return
        if any(wid is None for _label, wid, _team in chosen):
            messagebox.showerror("Invalid participant", "One of the selected participants is no longer valid.")
            return
        if self.match_type_var.get() == "tag":
            if any(team is None for _label, _wid, team in chosen):
                messagebox.showerror("Missing team", "Every participant needs a team (A or B) for a tag match.")
                return
            if len({team for _label, _wid, team in chosen}) < 2:
                messagebox.showerror("Missing team", "Assign at least one participant to each of Team A and Team B.")
                return

        result = resolve_match(self._participants_with_stats(), mode="weighted_rng",
                                is_title_match=self._current_title_id() is not None)

        self._select_winner_for_wrestler(result.winner_id)
        self.finish_var.set(result.finish)
        self.finisher_var.set(result.finisher_move or "")
        self.duration_var.set(str(result.duration_min) if result.duration_min is not None else "")

        self._last_weighted_result = result
        self._weighted_roll_snapshot = self._current_participant_snapshot()

    # ── Data flow ────────────────────────────────────────────────────

    def refresh(self):
        shows = models.list_shows(self.conn)
        self._show_options = [(f"{s['name']} ({s['show_date']})", s["show_id"]) for s in shows]
        self.show_combo["values"] = [label for label, _id in self._show_options]

        titles = models.list_titles(self.conn, active_only=True)
        self._title_options = [(t["name"], t["title_id"]) for t in titles]
        self.title_combo["values"] = [NONE_LABEL] + [label for label, _id in self._title_options]
        if self.title_var.get() not in self.title_combo["values"]:
            self.title_var.set(NONE_LABEL)

        self._refresh_feud_options()

        labels, ids = self._roster_options()
        self._segment_wrestler_options = list(zip(labels, ids))
        self.segment_add_wrestler_combo["values"] = labels

        mgr_labels, mgr_ids = self._manager_wrestler_options()
        self._manager_options = list(zip(mgr_labels, mgr_ids))
        self.manager_add_combo["values"] = mgr_labels

        tag_teams = models.list_tag_teams(self.conn, status="active")
        self._team_a_tag_team_options = [(t["name"], t["tag_team_id"]) for t in tag_teams]
        self._team_b_tag_team_options = self._team_a_tag_team_options
        team_values = [NONE_LABEL] + [label for label, _id in self._team_a_tag_team_options]
        self.team_a_tag_team_combo["values"] = team_values
        self.team_b_tag_team_combo["values"] = team_values
        if self.team_a_tag_team_var.get() not in team_values:
            self.team_a_tag_team_var.set(NONE_LABEL)
        if self.team_b_tag_team_var.get() not in team_values:
            self.team_b_tag_team_var.set(NONE_LABEL)

        for row in self.participant_rows:
            self._refresh_participant_row_options(row)
        self._refresh_winner_options()
        self._refresh_finisher_options()

        if self.current_show_id is not None:
            self._load_card_for_show(self.current_show_id)

    def select_show(self, show_id: int):
        self.refresh()
        for idx, (label, sid) in enumerate(self._show_options):
            if sid == show_id:
                self.show_var.set(label)
                self.show_combo.current(idx)
                break
        self.current_show_id = show_id
        self._load_card_for_show(show_id)

    def _on_show_change(self):
        idx = self.show_combo.current()
        if idx < 0 or idx >= len(self._show_options):
            return
        self.current_show_id = self._show_options[idx][1]
        self._load_card_for_show(self.current_show_id)

    def _on_generate_card(self):
        if self.current_show_id is None:
            messagebox.showerror("No show selected", "Select or create a show first.")
            return
        CardReviewDialog(
            self, self.conn, self.current_show_id,
            initial_direction=self.card_direction_var.get().strip(),
            on_committed=lambda: self._load_card_for_show(self.current_show_id),
        )

    def _load_card_for_show(self, show_id: int):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for entry in models.get_show_card(self.conn, show_id):
            if entry["kind"] == "match":
                detail = f"{entry['match_type']}: {entry['participants']}"
                if entry.get("managers"):
                    detail += f" (w/ {entry['managers']})"
                if entry.get("feuds"):
                    detail += f" (Feuds: {entry['feuds']})"
                result = f"{entry['winner']} ({entry['finish']})" if entry["winner"] else entry["finish"]
                iid = f"match-{entry['id']}"
            else:
                detail = f"{entry['segment_type']}: {entry['participants']}" if entry["participants"] \
                    else entry["segment_type"]
                if entry.get("feuds"):
                    detail += f" (Feuds: {entry['feuds']})"
                result = (entry["description"][:40] + "…") if len(entry["description"]) > 40 else entry["description"]
                iid = f"segment-{entry['id']}"
            self.tree.insert(
                "", "end", iid=iid,
                values=(entry["position"], entry["kind"].capitalize(), detail, result),
            )
        self._clear_recap_panel()
        self._reset_booking_panel_to_new()
        self._reset_segment_panel_to_new()
        self.selected_kind = None
        self.selected_item_id = None

    # ── Card selection / recap / edit ────────────────────────────────

    def _on_card_select(self, event):
        selection = self.tree.selection()
        if not selection:
            self.selected_kind = None
            self.selected_item_id = None
            self._clear_recap_panel()
            self._refresh_feud_file_options([])
            return
        iid = selection[0]
        kind, item_id_str = iid.split("-", 1)
        self.selected_kind = kind
        self.selected_item_id = int(item_id_str)

        if kind == "match":
            self.selected_match_id = self.selected_item_id
            match = models.get_match(self.conn, self.selected_match_id)
            self.recap_text.delete("1.0", "end")
            if match is not None:
                self.recap_text.insert("1.0", match["recap"] or "")
            self._load_match_for_edit(self.selected_item_id)
            self._reset_segment_panel_to_new()
            self._refresh_feud_file_options(models.get_match_feuds(self.conn, self.selected_item_id))
        else:
            self._clear_recap_panel()
            self._reset_booking_panel_to_new()
            self._load_segment_for_edit(self.selected_item_id)
            self._refresh_feud_file_options(models.get_segment_feuds(self.conn, self.selected_item_id))

    def _clear_recap_panel(self):
        self.selected_match_id = None
        self.recap_text.delete("1.0", "end")

    def _refresh_feud_file_options(self, feud_rows):
        self._feud_file_options = [(f["name"], f["feud_id"]) for f in feud_rows]
        self.feud_file_combo["values"] = [name for name, _id in self._feud_file_options]
        if self._feud_file_options:
            self.feud_file_combo.current(0)
        else:
            self.feud_file_combo.set("")

    def _on_add_to_feud_file(self):
        if not self._feud_file_options:
            messagebox.showinfo("No feud attached", "This item isn't attached to a feud yet.")
            return
        idx = self.feud_file_combo.current()
        if idx < 0:
            return
        feud_name, feud_id = self._feud_file_options[idx]

        if self.selected_kind == "match":
            source_text = self.recap_text.get("1.0", "end").strip()
        else:
            source_text = self.segment_description_text.get("1.0", "end").strip()
        if not source_text:
            messagebox.showinfo(
                "Nothing to log",
                "Write or generate a recap/description for this item first, then add it to the feud file.",
            )
            return

        show = models.get_show(self.conn, self.current_show_id)
        try:
            result = generation.generate_feud_log_entry(
                self.conn, source_text,
                {"feud_name": feud_name, "show_name": show["name"], "show_date": show["show_date"]},
            )
        except generation.GenerationError as e:
            messagebox.showerror("Generation failed", str(e))
            return

        entry = result.get("entry", "").strip()
        if not entry:
            return
        feud = models.get_feud(self.conn, feud_id)
        existing_notes = (feud["notes"] or "").rstrip()
        new_notes = (existing_notes + "\n\n" if existing_notes else "") + f"[{show['show_date']}] {entry}"
        models.update_feud(self.conn, feud_id, notes=new_notes)
        messagebox.showinfo("Added", f"Logged to {feud_name}'s file.")

    # ── Match editing ────────────────────────────────────────────────

    def _load_match_for_edit(self, match_id: int):
        match = models.get_match(self.conn, match_id)
        if match is None:
            return
        participants = models.get_match_participants(self.conn, match_id)

        self.editing_match_id = match_id
        self.book_panel_frame.config(text=f"Editing Match #{match_id}")

        # Editing an already-booked match is always manual -- re-rolling
        # would compound the existing risk that title-reign effects
        # aren't reconciled on edit (see _save_match_edit).
        self._set_resolution_mode("manual")
        self.mode_combo.config(state="disabled")

        self._rebuild_participant_rows(count=max(len(participants), 1))
        for row, p in zip(self.participant_rows, participants):
            row["var"].set(p["ring_name"])
            row["wrestler_id"] = p["wrestler_id"]
            row["combo"].config(state="disabled")
            row["team_var"].set(p["team"] or "")

        self.match_type_var.set(match["match_type"])
        if match["match_type"] == "tag":
            team_a_tag_team_id = next((p["tag_team_id"] for p in participants
                                        if p["team"] == "A" and p["tag_team_id"]), None)
            team_b_tag_team_id = next((p["tag_team_id"] for p in participants
                                        if p["team"] == "B" and p["tag_team_id"]), None)
            self._select_tag_team_combo(self.team_a_tag_team_combo, self._team_a_tag_team_options, team_a_tag_team_id)
            self._select_tag_team_combo(self.team_b_tag_team_combo, self._team_b_tag_team_options, team_b_tag_team_id)
            self.tag_team_row.grid()
        else:
            self.tag_team_row.grid_remove()

        title_label = NONE_LABEL
        if match["title_id"] is not None:
            title = models.get_title(self.conn, match["title_id"])
            if title is not None:
                title_label = title["name"]
        self.title_var.set(title_label)

        self.match_feud_ids = [f["feud_id"] for f in models.get_match_feuds(self.conn, match_id)]
        self.match_feuds_list.delete(0, "end")
        for f in models.get_match_feuds(self.conn, match_id):
            self.match_feuds_list.insert("end", f["name"])

        self._refresh_winner_options()
        self._select_winner_for_wrestler(match["winner_id"])
        self._refresh_finisher_options()

        self.finish_var.set(match["finish"] or FINISHES[0])
        self.finisher_var.set(match["finisher_move"] or "")
        self.duration_var.set(str(match["duration_min"]) if match["duration_min"] is not None else "")
        self.notes_text.delete("1.0", "end")
        self.notes_text.insert("1.0", match["notes"] or "")

        self.match_manager_ids = [m["wrestler_id"] for m in models.get_match_managers(self.conn, match_id)]
        self.manager_list.delete(0, "end")
        for m in models.get_match_managers(self.conn, match_id):
            self.manager_list.insert("end", m["ring_name"])

        self.book_button.config(text="Save Match")

    def _select_winner_for_wrestler(self, wrestler_id: int | None):
        """Selects whichever winner_combo entry currently resolves to this
        wrestler_id -- an individual entry in non-tag mode, or that
        wrestler's team entry in tag mode (since _winner_options always
        stores (label, representative_wrestler_id) regardless of mode)."""
        if wrestler_id is None:
            # No winner (a no_contest, rolled or loaded for edit) -- clear
            # the field rather than returning early, which would leave the
            # previous pick visible in a locked preview that commits None.
            self.winner_combo.set("")
            self.winner_wrestler_id = None
            return
        idx = next((i for i, (_label, wid) in enumerate(self._winner_options) if wid == wrestler_id), -1)
        if idx >= 0:
            self.winner_combo.current(idx)
            self._on_winner_selected()

    def _reset_booking_panel_to_new(self):
        self.editing_match_id = None
        self.book_panel_frame.config(text="Book New Match")
        self._rebuild_participant_rows(count=2)
        self.match_type_var.set(MATCH_TYPES[0])
        self.tag_team_row.grid_remove()
        self.team_a_tag_team_var.set(NONE_LABEL)
        self.team_b_tag_team_var.set(NONE_LABEL)
        self.title_var.set(NONE_LABEL)
        self.match_feud_ids = []
        self.match_feuds_list.delete(0, "end")
        self._set_resolution_mode("manual")
        self.mode_combo.config(state="readonly")
        self.finish_var.set(FINISHES[0])
        self.finisher_var.set("")
        self.duration_var.set("")
        self.notes_text.delete("1.0", "end")
        self.match_manager_ids = []
        self.manager_list.delete(0, "end")
        self._refresh_winner_options()
        self._refresh_finisher_options()
        self.book_button.config(text="Book Match")

    def _on_new_match(self):
        self.tree.selection_remove(self.tree.selection())
        self._reset_booking_panel_to_new()

    # ── Delete / reorder (matches and segments) ───────────────────────

    def _on_delete_selected(self):
        if self.selected_kind is None or self.selected_item_id is None:
            messagebox.showinfo("Nothing selected", "Select a match or segment in the card first.")
            return
        if self.selected_kind == "match":
            match = models.get_match(self.conn, self.selected_item_id)
            warn = match is not None and match["title_id"] is not None and match["finish"] in TITLE_CHANGING_FINISHES
            message = "Delete this match? This cannot be undone."
            if warn:
                message += (
                    "\n\nThis match changed a title's history. Deleting it won't automatically "
                    "reconcile that -- you may need to fix the reign manually via the Titles tab."
                )
            if not messagebox.askyesno("Delete match", message):
                return
            models.delete_match(self.conn, self.selected_item_id)
        else:
            if not messagebox.askyesno("Delete segment", "Delete this segment? This cannot be undone."):
                return
            models.delete_segment(self.conn, self.selected_item_id)
        self.selected_kind = None
        self.selected_item_id = None
        self._load_card_for_show(self.current_show_id)

    def _on_move_selected(self, direction: str):
        if self.selected_kind is None or self.selected_item_id is None:
            messagebox.showinfo("Nothing selected", "Select a match or segment in the card first.")
            return
        moved = models.move_card_item(self.conn, self.current_show_id, self.selected_kind,
                                       self.selected_item_id, direction)
        if not moved:
            return
        kind, item_id = self.selected_kind, self.selected_item_id
        self._load_card_for_show(self.current_show_id)
        iid = f"{kind}-{item_id}"
        if self.tree.exists(iid):
            self.tree.selection_set(iid)

    def _on_generate_recap(self):
        if self.selected_match_id is None:
            messagebox.showinfo("No match selected", "Select a match in the card view first.")
            return
        match = models.get_match(self.conn, self.selected_match_id)
        if match is None:
            return
        participants = models.get_match_participants(self.conn, self.selected_match_id)
        winner = models.get_wrestler(self.conn, match["winner_id"]) if match["winner_id"] else None
        match_facts = {
            "participants": ", ".join(p["ring_name"] for p in participants),
            "winner": winner["ring_name"] if winner else "",
            "finish": match["finish"],
            "finisher_move": match["finisher_move"],
            "duration_min": match["duration_min"],
        }
        try:
            result = generation.generate_match_recap(
                self.conn, match_facts, self.recap_direction_var.get().strip()
            )
        except generation.GenerationError as e:
            messagebox.showerror("Generation failed", str(e))
            return
        self.recap_text.delete("1.0", "end")
        self.recap_text.insert("1.0", result.get("recap", ""))

    def _on_save_recap(self):
        if self.selected_match_id is None:
            messagebox.showinfo("No match selected", "Select a match in the card view first.")
            return
        recap = self.recap_text.get("1.0", "end").strip() or None
        models.update_match_recap(self.conn, self.selected_match_id, recap)
        self._load_card_for_show(self.current_show_id)

    # ── Segment participants (staged before Add Segment) ──────────────

    def _on_add_segment_participant(self):
        idx = self.segment_add_wrestler_combo.current()
        if idx < 0 or idx >= len(self._segment_wrestler_options):
            return
        label, wrestler_id = self._segment_wrestler_options[idx]
        if wrestler_id in self.segment_participant_ids:
            return
        self.segment_participant_ids.append(wrestler_id)
        self.segment_participants_list.insert("end", label)

    def _on_remove_segment_participant(self):
        selection = self.segment_participants_list.curselection()
        if not selection:
            return
        index = selection[0]
        del self.segment_participant_ids[index]
        self.segment_participants_list.delete(index)

    def _segment_team_facts(self) -> list[dict]:
        """Any active tag team whose *entire* membership is staged for
        this segment -- the same "is this team actually represented
        here" test the booking panel's tag-team autofill implies, needing
        no new schema link on segment_participants."""
        facts = []
        staged_ids = set(self.segment_participant_ids)
        for team in models.list_tag_teams(self.conn, status="active"):
            member_ids = {m["wrestler_id"] for m in models.get_tag_team_members(self.conn, team["tag_team_id"])}
            if member_ids and member_ids <= staged_ids:
                facts.append({"name": team["name"], "backstory": team["backstory"]})
        return facts

    def _on_generate_segment_description(self):
        participants = []
        for wid in self.segment_participant_ids:
            w = models.get_wrestler(self.conn, wid)
            if w is not None:
                participants.append({
                    "ring_name": w["ring_name"], "gimmick": w["gimmick"],
                    "alignment": w["alignment"], "backstory": w["backstory"],
                })

        existing = self.segment_description_text.get("1.0", "end").strip()
        if existing and not messagebox.askyesno(
            "Overwrite existing description?", "This segment already has a description. Regenerate and replace it?"
        ):
            return

        segment_type_label = self.segment_type_var.get()
        try:
            result = generation.generate_segment_description(
                self.conn, segment_type_label, participants,
                team_facts=self._segment_team_facts(),
                creative_direction=self.segment_direction_var.get().strip(),
            )
        except generation.GenerationError as e:
            messagebox.showerror("Generation failed", str(e))
            return
        self.segment_description_text.delete("1.0", "end")
        self.segment_description_text.insert("1.0", result.get("description", ""))

    def _on_add_or_save_segment(self):
        if self.current_show_id is None:
            messagebox.showerror("No show selected", "Select or create a show first.")
            return
        segment_type = self._segment_type_from_label(self.segment_type_var.get())
        custom_type = self.segment_custom_type_var.get().strip() or None
        if segment_type == "other" and not custom_type:
            messagebox.showerror("Missing field", "Enter a custom type, or pick a listed segment type.")
            return

        description = self.segment_description_text.get("1.0", "end").strip() or None

        if self.editing_segment_id is not None:
            models.update_segment(
                self.conn, self.editing_segment_id, segment_type=segment_type, custom_type=custom_type,
                description=description,
            )
            models.update_segment_participants(self.conn, self.editing_segment_id, self.segment_participant_ids)
            models.update_segment_feuds(self.conn, self.editing_segment_id, self.segment_feud_ids)
        else:
            models.create_segment(
                self.conn, show_id=self.current_show_id, segment_type=segment_type, custom_type=custom_type,
                description=description, feud_ids=self.segment_feud_ids,
                participants=[{"wrestler_id": wid} for wid in self.segment_participant_ids],
            )

        self._reset_segment_panel_to_new()
        self._load_card_for_show(self.current_show_id)

    def _load_segment_for_edit(self, segment_id: int):
        segment = models.get_segment(self.conn, segment_id)
        if segment is None:
            return
        participants = models.get_segment_participants(self.conn, segment_id)

        self.editing_segment_id = segment_id
        self.segment_panel_frame.config(text=f"Editing Segment #{segment_id}")

        self.segment_type_var.set(models.SEGMENT_TYPE_LABELS.get(segment["segment_type"], segment["segment_type"]))
        self._on_segment_type_change()
        self.segment_custom_type_var.set(segment["custom_type"] or "")

        self.segment_feud_ids = [f["feud_id"] for f in models.get_segment_feuds(self.conn, segment_id)]
        self.segment_feuds_list.delete(0, "end")
        for f in models.get_segment_feuds(self.conn, segment_id):
            self.segment_feuds_list.insert("end", f["name"])

        self.segment_participant_ids = [p["wrestler_id"] for p in participants]
        self.segment_participants_list.delete(0, "end")
        for p in participants:
            self.segment_participants_list.insert("end", p["ring_name"])

        self.segment_description_text.delete("1.0", "end")
        self.segment_description_text.insert("1.0", segment["description"] or "")

        self.segment_save_button.config(text="Save Segment")

    def _reset_segment_panel_to_new(self):
        self.editing_segment_id = None
        self.segment_panel_frame.config(text="Add Segment")
        self.segment_type_var.set(models.SEGMENT_TYPE_LABELS[models.SEGMENT_TYPES[0]])
        self._on_segment_type_change()
        self.segment_feud_ids = []
        self.segment_feuds_list.delete(0, "end")
        self.segment_participant_ids = []
        self.segment_participants_list.delete(0, "end")
        self.segment_description_text.delete("1.0", "end")
        self.segment_save_button.config(text="Add Segment")

    def _on_new_segment(self):
        self.tree.selection_remove(self.tree.selection())
        self._reset_segment_panel_to_new()

    # ── Booking ──────────────────────────────────────────────────────

    def _on_book_or_save_match(self):
        if self.current_show_id is None:
            messagebox.showerror("No show selected", "Select or create a show first.")
            return

        chosen = [(row["var"].get(), row["wrestler_id"], row["team_var"].get() or None)
                  for row in self.participant_rows if row["var"].get()]
        if len(chosen) < 2:
            messagebox.showerror("Not enough participants", "Select at least two wrestlers.")
            return
        participant_ids = [wid for _label, wid, _team in chosen]
        if any(wid is None for wid in participant_ids):
            messagebox.showerror("Invalid participant", "One of the selected participants is no longer valid.")
            return
        if len(set(participant_ids)) != len(participant_ids):
            messagebox.showerror("Duplicate participants", "Each wrestler can only appear once in a match.")
            return

        match_type = self.match_type_var.get()
        if match_type == "tag":
            if any(team is None for _label, _wid, team in chosen):
                messagebox.showerror("Missing team", "Every participant needs a team (A or B) for a tag match.")
                return
            if len({team for _label, _wid, team in chosen}) < 2:
                messagebox.showerror("Missing team", "Assign at least one participant to each of Team A and Team B.")
                return

        weighted = self.mode_var.get() == "weighted_rng"
        if weighted:
            if (self._last_weighted_result is None
                    or self._weighted_roll_snapshot != self._current_participant_snapshot()):
                messagebox.showerror(
                    "Roll again",
                    "The lineup changed since the last roll -- click Roll Match again before booking.",
                )
                return
            # Committing exactly what was rolled, not re-resolving --
            # what's shown in the (locked) preview is what gets saved.
            winner_id = self._last_weighted_result.winner_id
            finish = self._last_weighted_result.finish
            finisher_move = self._last_weighted_result.finisher_move
            duration_min = self._last_weighted_result.duration_min
        else:
            winner_id = self.winner_wrestler_id
            finish = self.finish_var.get()
            finisher_move = self.finisher_var.get().strip() or None
            try:
                duration_min = parse_optional_int(self.duration_var.get(), "Duration")
            except ValueError as e:
                messagebox.showerror("Invalid input", str(e))
                return

        if winner_id is None:
            # A no_contest is the one finish with nobody to credit -- the
            # record layer (models.get_wrestler_record) documents a NULL
            # winner_id as counting toward neither a win nor a loss, so
            # this has to be bookable rather than rejected as invalid.
            if finish != "no_contest":
                messagebox.showerror(
                    "No winner selected",
                    "Pick a winner, or set the finish to no_contest if the match had no result.",
                )
                return
        elif winner_id not in participant_ids:
            messagebox.showerror("Invalid winner", "Winner must be one of the selected participants.")
            return

        title_id = self._current_title_id()
        team_tag_team_ids = self._current_team_tag_team_ids() if match_type == "tag" else None

        if title_id is not None:
            current_reign = models.get_current_reign(self.conn, title_id)
            if current_reign is not None and current_reign["wrestler_id"] not in participant_ids:
                champion = models.get_wrestler(self.conn, current_reign["wrestler_id"])
                champion_name = champion["ring_name"] if champion else "The current champion"
                messagebox.showerror(
                    "Champion not in match",
                    f"{champion_name} holds this title and isn't one of the selected participants. "
                    "Add them to the match, or remove the title from this booking.",
                )
                return

        notes = self.notes_text.get("1.0", "end").strip() or None

        if self.editing_match_id is not None:
            saved = self._save_match_edit(
                self.editing_match_id, chosen, match_type, title_id, self.match_feud_ids,
                winner_id, finish, finisher_move, duration_min, notes,
                team_tag_team_ids=team_tag_team_ids,
            )
            if not saved:
                return
        else:
            self._create_match(
                chosen, match_type, title_id, self.match_feud_ids, winner_id, finish, finisher_move,
                duration_min, notes, resolution_mode="weighted_rng" if weighted else "manual",
                team_tag_team_ids=team_tag_team_ids,
            )

        self._load_card_for_show(self.current_show_id)

    def _create_match(self, chosen, match_type, title_id, feud_ids, winner_id,
                       finish, finisher_move, duration_min, notes, resolution_mode="manual",
                       team_tag_team_ids=None):
        participants = [{"wrestler_id": wid, "team": team, "tag_team_id": (team_tag_team_ids or {}).get(team)}
                         for _label, wid, team in chosen]
        if resolution_mode == "weighted_rng":
            # Committing the exact previewed roll -- not re-resolving.
            result = MatchResult(winner_id=winner_id, finish=finish, finisher_move=finisher_move,
                                  duration_min=duration_min, resolution_mode="weighted_rng")
        else:
            manual_choice = {
                "winner_id": winner_id, "finish": finish,
                "finisher_move": finisher_move, "duration_min": duration_min,
            }
            result = resolve_match(participants, mode="manual", manual_choice=manual_choice)

        match_id = models.record_match(
            self.conn, show_id=self.current_show_id, participants=participants,
            winner_id=result.winner_id, finish=result.finish, match_type=match_type,
            title_id=title_id, feud_ids=feud_ids, finisher_move=result.finisher_move,
            duration_min=result.duration_min, notes=notes, resolution_mode=result.resolution_mode,
        )
        for wrestler_id in self.match_manager_ids:
            models.add_match_manager(self.conn, match_id, wrestler_id)
        if title_id is not None and finish in TITLE_CHANGING_FINISHES:
            show = models.get_show(self.conn, self.current_show_id)
            models.transfer_title(
                self.conn, title_id=title_id, new_holder_id=result.winner_id,
                won_date=show["show_date"], match_id=match_id,
            )

    def _save_match_edit(self, match_id, chosen, match_type, title_id, feud_ids,
                          winner_id, finish, finisher_move, duration_min, notes,
                          team_tag_team_ids=None) -> bool:
        """Updates the match's own fields and each participant's team.
        Deliberately never calls transfer_title() here -- title_reigns
        isn't reconciled on edit at all (not undone, not reapplied); the
        warning below is the whole mitigation, per direct instruction, and
        avoids double-counting a defense/transfer that already happened
        when you save an edit that didn't actually change the outcome."""
        existing = models.get_match(self.conn, match_id)
        had_title_effect = (
            existing is not None and existing["title_id"] is not None
            and existing["finish"] in TITLE_CHANGING_FINISHES
        )
        will_have_title_effect = title_id is not None and finish in TITLE_CHANGING_FINISHES
        if (had_title_effect or will_have_title_effect) and not messagebox.askyesno(
            "Title history won't be reconciled automatically",
            "This match is (or was) tied to a title-changing finish. Saving these changes will NOT "
            "automatically update title_reigns -- if the outcome changed, fix the reign yourself via "
            "the Titles tab. Continue saving?",
        ):
            return False

        models.update_match(
            self.conn, match_id, match_type=match_type, title_id=title_id,
            winner_id=winner_id, finish=finish, finisher_move=finisher_move,
            duration_min=duration_min, notes=notes,
        )
        models.update_match_feuds(self.conn, match_id, feud_ids)
        team_by_wrestler_id = {wid: team for _label, wid, team in chosen}
        tag_team_by_wrestler_id = {wid: (team_tag_team_ids or {}).get(team) for _label, wid, team in chosen}
        models.update_match_participants_teams(self.conn, match_id, team_by_wrestler_id, tag_team_by_wrestler_id)

        existing_manager_ids = {m["wrestler_id"] for m in models.get_match_managers(self.conn, match_id)}
        for wrestler_id in existing_manager_ids - set(self.match_manager_ids):
            models.remove_match_manager(self.conn, match_id, wrestler_id)
        for wrestler_id in set(self.match_manager_ids) - existing_manager_ids:
            models.add_match_manager(self.conn, match_id, wrestler_id)
        return True
