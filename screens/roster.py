"""
screens/roster.py
──────────────────
Roster tab: a Treeview list of wrestlers on the left, a detail/edit form
on the right. The form scrolls (it's taller than the window at default
size), but Save/Delete/AI-Generate are pinned in a footer that's always
visible regardless of scroll position or window height.

AI generation covers, via two independent checkboxes so you can generate
some or all of it: narrative fields (backstory/gimmick/entrance, plus
real_name/hometown/finisher_name if those are still blank) and/or the
numeric stat block -- both via generation.py, one API call each.
"""

import sqlite3
import tkinter as tk
from tkinter import ttk, messagebox

import models
import generation
import finishers
from ui_utils import parse_optional_int, make_scrollable
from screens.match_history_dialog import MatchHistoryDialog
from screens.leaderboard_dialog import LeaderboardDialog

ALIGNMENTS = ["face", "heel", "tweener"]
STATUSES = ["active", "injured", "inactive", "retired"]
ROLES = models.ROSTER_ROLES
GENDERS = ["", "male", "female"]
GENDER_LABELS = {"": "(unspecified)", "male": "Male", "female": "Female"}
STAT_FIELDS = models.WRESTLER_STAT_FIELDS


class RosterScreen(ttk.Frame):
    def __init__(self, parent, conn: sqlite3.Connection):
        super().__init__(parent)
        self.conn = conn
        self.selected_id: int | None = None
        self._generated_since_load = False
        self._build_ui()
        self.refresh()

    # ── UI construction ──────────────────────────────────────────────

    def _build_ui(self):
        left = ttk.Frame(self)
        left.pack(side="left", fill="y", padx=8, pady=8)

        self.tree = ttk.Treeview(
            left, columns=("role", "alignment", "status"), show="tree headings", height=28
        )
        self.tree.heading("role", text="Role")
        self.tree.heading("alignment", text="Alignment")
        self.tree.heading("status", text="Status")
        self.tree.column("#0", width=130)
        self.tree.column("role", width=90)
        self.tree.column("alignment", width=70)
        self.tree.column("status", width=70)
        self.tree.pack(side="top", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        btn_row = ttk.Frame(left)
        btn_row.pack(side="top", fill="x", pady=(6, 0))
        ttk.Button(btn_row, text="New", command=self._on_new).pack(side="left", expand=True, fill="x")
        ttk.Button(btn_row, text="Delete", command=self._on_delete).pack(side="left", expand=True, fill="x")

        ttk.Button(left, text="Match History", command=self._on_show_match_history).pack(
            side="top", fill="x", pady=(4, 0)
        )
        ttk.Button(left, text="View Leaderboard", command=self._on_show_leaderboard).pack(
            side="top", fill="x", pady=(4, 0)
        )

        right = ttk.Frame(self)
        right.pack(side="left", fill="both", expand=True, padx=8, pady=8)

        # Footer packed FIRST (side="bottom") so it always keeps its space
        # and is never pushed off-window by however tall the form above
        # grows -- Save/Delete-adjacent actions and AI generation live here.
        footer = ttk.Frame(right)
        footer.pack(side="bottom", fill="x", pady=(6, 0))
        self._build_footer(footer)

        scroll_area, self.scroll_inner = make_scrollable(right)
        scroll_area.pack(side="top", fill="both", expand=True)

        self._build_form(self.scroll_inner)

    def _build_form(self, form_parent):
        form = ttk.Frame(form_parent)
        form.pack(side="top", fill="x")

        self.vars = {}
        row = 0
        row = self._add_entry(form, row, "ring_name", "Ring name")
        row = self._add_entry(form, row, "real_name", "Real name")
        row = self._add_entry(form, row, "age", "Age")
        row = self._add_combo(form, row, "role", "Role", ROLES)
        row = self._add_gender_row(form, row)
        row = self._add_combo(form, row, "alignment", "Alignment", ALIGNMENTS)
        row = self._add_combo(form, row, "status", "Status", STATUSES)
        row = self._add_height_row(form, row)
        row = self._add_entry(form, row, "weight_lb", "Weight (lb)")
        row = self._add_entry(form, row, "hometown", "Hometown")
        row = self._add_finisher_row(form, row)
        row = self._add_entry(form, row, "debut_date", "Debut date (YYYY-MM-DD)")

        stats_frame = ttk.LabelFrame(form_parent, text="Stats (1-100)")
        stats_frame.pack(side="top", fill="x", pady=(8, 0))
        for i, stat in enumerate(STAT_FIELDS):
            r, c = divmod(i, 4)
            ttk.Label(stats_frame, text=stat.capitalize()).grid(row=r, column=c * 2, sticky="e", padx=4, pady=2)
            var = tk.StringVar(value="50")
            self.vars[stat] = var
            ttk.Spinbox(stats_frame, from_=1, to=100, textvariable=var, width=6).grid(
                row=r, column=c * 2 + 1, sticky="w", padx=4, pady=2
            )

        text_frame = ttk.Frame(form_parent)
        text_frame.pack(side="top", fill="both", expand=True, pady=(8, 0))

        ttk.Label(text_frame, text="Gimmick").pack(anchor="w")
        self.gimmick_text = tk.Text(text_frame, height=3, wrap="word")
        self.gimmick_text.pack(fill="x")

        ttk.Label(text_frame, text="Entrance").pack(anchor="w", pady=(6, 0))
        self.entrance_text = tk.Text(text_frame, height=3, wrap="word")
        self.entrance_text.pack(fill="x")

        ttk.Label(text_frame, text="Backstory").pack(anchor="w", pady=(6, 0))
        self.backstory_text = tk.Text(text_frame, height=10, wrap="word")
        self.backstory_text.pack(fill="both", expand=True)

    def _build_footer(self, footer):
        direction_row = ttk.Frame(footer)
        direction_row.pack(side="top", fill="x")
        ttk.Label(direction_row, text="Creative direction (optional):").pack(side="left")
        self.direction_var = tk.StringVar()
        ttk.Entry(direction_row, textvariable=self.direction_var, width=40).pack(
            side="left", padx=(4, 0), fill="x", expand=True
        )
        ttk.Label(
            footer, text="e.g. high-flying hero, dimwitted powerhouse, conniving heel",
            foreground="#666666",
        ).pack(side="top", anchor="w")

        gen_options = ttk.Frame(footer)
        gen_options.pack(side="top", fill="x", pady=(4, 0))

        self.gen_narrative_var = tk.BooleanVar(value=True)
        self.gen_stats_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(gen_options, text="Backstory / gimmick / entrance",
                        variable=self.gen_narrative_var).pack(side="left")
        ttk.Checkbutton(gen_options, text="Stats", variable=self.gen_stats_var).pack(side="left", padx=(12, 0))

        action_row = ttk.Frame(footer)
        action_row.pack(side="top", fill="x", pady=(4, 0))
        ttk.Button(action_row, text="AI Generate Selected", command=self._on_generate).pack(side="left")
        ttk.Button(action_row, text="Save", command=self._on_save).pack(side="right")

    def _add_entry(self, form, row, key, label):
        ttk.Label(form, text=label).grid(row=row, column=0, sticky="e", padx=4, pady=2)
        var = tk.StringVar()
        self.vars[key] = var
        ttk.Entry(form, textvariable=var, width=30).grid(row=row, column=1, sticky="w", padx=4, pady=2)
        return row + 1

    def _add_combo(self, form, row, key, label, values):
        ttk.Label(form, text=label).grid(row=row, column=0, sticky="e", padx=4, pady=2)
        var = tk.StringVar(value=values[0])
        self.vars[key] = var
        ttk.Combobox(form, textvariable=var, values=values, state="readonly", width=27).grid(
            row=row, column=1, sticky="w", padx=4, pady=2
        )
        return row + 1

    def _add_height_row(self, form, row):
        """Height is stored as total inches (height_in), but entered/shown
        as feet + inches -- more natural to read and type than a raw
        inches count. These two vars are UI-only, not in self.vars."""
        ttk.Label(form, text="Height").grid(row=row, column=0, sticky="e", padx=4, pady=2)
        wrapper = ttk.Frame(form)
        wrapper.grid(row=row, column=1, sticky="w", padx=4, pady=2)
        self.height_ft_var = tk.StringVar()
        self.height_in_var = tk.StringVar()
        ttk.Spinbox(wrapper, from_=0, to=8, textvariable=self.height_ft_var, width=3).pack(side="left")
        ttk.Label(wrapper, text="ft").pack(side="left", padx=(2, 8))
        ttk.Spinbox(wrapper, from_=0, to=11, textvariable=self.height_in_var, width=3).pack(side="left")
        ttk.Label(wrapper, text="in").pack(side="left", padx=(2, 0))
        return row + 1

    def _add_gender_row(self, form, row):
        """Displayed as a friendly label ("(unspecified)"/"Male"/"Female")
        but stored as the raw value (""/"male"/"female") -- unlike
        Alignment/Status, a bare "" option in the dropdown would look like
        an empty, unclickable row, so this one gets a label round-trip."""
        ttk.Label(form, text="Gender").grid(row=row, column=0, sticky="e", padx=4, pady=2)
        self.gender_var = tk.StringVar(value=GENDER_LABELS[""])
        ttk.Combobox(
            form, textvariable=self.gender_var, values=[GENDER_LABELS[g] for g in GENDERS],
            state="readonly", width=27,
        ).grid(row=row, column=1, sticky="w", padx=4, pady=2)
        return row + 1

    def _add_finisher_row(self, form, row):
        ttk.Label(form, text="Finisher name").grid(row=row, column=0, sticky="e", padx=4, pady=2)
        wrapper = ttk.Frame(form)
        wrapper.grid(row=row, column=1, sticky="w", padx=4, pady=2)
        var = tk.StringVar()
        self.vars["finisher_name"] = var
        ttk.Entry(wrapper, textvariable=var, width=22).pack(side="left")
        ttk.Button(wrapper, text="Random", command=self._on_random_finisher).pack(side="left", padx=(4, 0))
        return row + 1

    def _on_random_finisher(self):
        self.vars["finisher_name"].set(finishers.random_finisher())

    # ── Data flow ────────────────────────────────────────────────────

    def refresh(self):
        selected = self.selected_id
        for item in self.tree.get_children():
            self.tree.delete(item)
        for w in models.list_wrestlers(self.conn):
            self.tree.insert(
                "", "end", iid=str(w["wrestler_id"]), text=w["ring_name"],
                values=(models.ROSTER_ROLE_LABELS.get(w["role"], w["role"]), w["alignment"], w["status"]),
            )
        self.tree.heading("#0", text="Ring name")
        if selected is not None and self.tree.exists(str(selected)):
            self.tree.selection_set(str(selected))

    def _confirm_discard_if_dirty(self) -> bool:
        """Returns True if it's OK to proceed (nothing unsaved, or the user
        confirmed discarding it). Generated-but-unsaved content is the
        specific loss scenario this guards -- typed-but-unsaved edits
        without a generation involved aren't tracked here."""
        if not self._generated_since_load:
            return True
        return messagebox.askyesno(
            "Unsaved generated content",
            "Generated content hasn't been saved yet. Discard it and continue?",
        )

    def _on_select(self, event):
        selection = self.tree.selection()
        if not selection:
            return
        new_id = int(selection[0])
        if new_id == self.selected_id:
            return
        if not self._confirm_discard_if_dirty():
            # Revert the tree's visual selection back to the wrestler
            # actually still loaded in the form.
            self.tree.selection_remove(self.tree.selection())
            if self.selected_id is not None:
                self.tree.selection_set(str(self.selected_id))
            return
        self._generated_since_load = False
        self.selected_id = new_id
        w = models.get_wrestler(self.conn, self.selected_id)
        if w is None:
            return
        for key in ["ring_name", "real_name", "role", "alignment", "status", "age", "weight_lb",
                    "hometown", "finisher_name", "debut_date"] + STAT_FIELDS:
            value = w[key]
            self.vars[key].set("" if value is None else str(value))
        self.gender_var.set(GENDER_LABELS.get(w["gender"] or "", GENDER_LABELS[""]))
        if w["height_in"] is None:
            self.height_ft_var.set("")
            self.height_in_var.set("")
        else:
            feet, inches = divmod(w["height_in"], 12)
            self.height_ft_var.set(str(feet))
            self.height_in_var.set(str(inches))
        self.gimmick_text.delete("1.0", "end")
        self.gimmick_text.insert("1.0", w["gimmick"] or "")
        self.entrance_text.delete("1.0", "end")
        self.entrance_text.insert("1.0", w["entrance_music"] or "")
        self.backstory_text.delete("1.0", "end")
        self.backstory_text.insert("1.0", w["backstory"] or "")

    def _on_new(self):
        if not self._confirm_discard_if_dirty():
            return
        self._generated_since_load = False
        self.selected_id = None
        self.tree.selection_remove(self.tree.selection())
        for key in ["ring_name", "real_name", "hometown", "finisher_name", "debut_date", "age", "weight_lb"]:
            self.vars[key].set("")
        self.height_ft_var.set("")
        self.height_in_var.set("")
        self.vars["role"].set(ROLES[0])
        self.gender_var.set(GENDER_LABELS[""])
        self.vars["alignment"].set(ALIGNMENTS[0])
        self.vars["status"].set(STATUSES[0])
        for stat in STAT_FIELDS:
            self.vars[stat].set("50")
        self.gimmick_text.delete("1.0", "end")
        self.entrance_text.delete("1.0", "end")
        self.backstory_text.delete("1.0", "end")

    def _collect_fields(self) -> dict:
        fields = {}
        for key in ["ring_name", "real_name", "role", "alignment", "status", "hometown",
                    "finisher_name", "debut_date"]:
            value = self.vars[key].get().strip()
            fields[key] = value or None
        gender_label = self.gender_var.get()
        fields["gender"] = next((g for g in GENDERS if GENDER_LABELS[g] == gender_label), "") or None
        for key in ["age", "weight_lb"] + STAT_FIELDS:
            raw = self.vars[key].get().strip()
            fields[key] = parse_optional_int(raw, key.replace("_", " ").capitalize())
        feet_raw = self.height_ft_var.get().strip()
        inches_raw = self.height_in_var.get().strip()
        if feet_raw or inches_raw:
            feet = parse_optional_int(feet_raw, "Height (ft)") or 0
            inches = parse_optional_int(inches_raw, "Height (in)") or 0
            fields["height_in"] = feet * 12 + inches
        else:
            fields["height_in"] = None
        fields["gimmick"] = self.gimmick_text.get("1.0", "end").strip() or None
        fields["entrance_music"] = self.entrance_text.get("1.0", "end").strip() or None
        fields["backstory"] = self.backstory_text.get("1.0", "end").strip() or None
        return fields

    def _on_save(self):
        try:
            fields = self._collect_fields()
        except ValueError as e:
            messagebox.showerror("Invalid input", str(e))
            return
        if not fields.get("ring_name"):
            messagebox.showerror("Missing field", "Ring name is required.")
            return
        if self.selected_id is None:
            self.selected_id = models.create_wrestler(self.conn, **fields)
        else:
            models.update_wrestler(self.conn, self.selected_id, **fields)
        self._generated_since_load = False
        self.refresh()

    def _on_delete(self):
        if self.selected_id is None:
            return
        if not messagebox.askyesno("Delete wrestler", "Delete this wrestler? This cannot be undone."):
            return
        ring_name = self.vars["ring_name"].get().strip() or "This wrestler"
        try:
            models.delete_wrestler(self.conn, self.selected_id)
        except sqlite3.IntegrityError:
            messagebox.showerror(
                "Can't delete",
                f"{ring_name} has title history on record and can't be deleted. "
                "Set their status to 'retired' instead, or remove their title reigns first.",
            )
            return
        self.selected_id = None
        self._generated_since_load = False
        self._on_new()
        self.refresh()

    def _on_show_match_history(self):
        if self.selected_id is None:
            messagebox.showinfo("No wrestler selected", "Select a wrestler first.")
            return
        MatchHistoryDialog(self, self.conn, self.selected_id)

    def _on_show_leaderboard(self):
        LeaderboardDialog(self, self.conn)

    # ── AI generation ────────────────────────────────────────────────

    def _known_facts(self) -> dict:
        return {
            "ring_name": self.vars["ring_name"].get().strip(),
            "real_name": self.vars["real_name"].get().strip(),
            "alignment": self.vars["alignment"].get().strip(),
            "hometown": self.vars["hometown"].get().strip(),
            "finisher_name": self.vars["finisher_name"].get().strip(),
            "gimmick": self.gimmick_text.get("1.0", "end").strip(),
        }

    def _narrative_has_content(self) -> bool:
        return bool(
            self.gimmick_text.get("1.0", "end").strip()
            or self.entrance_text.get("1.0", "end").strip()
            or self.backstory_text.get("1.0", "end").strip()
        )

    def _stats_have_content(self) -> bool:
        return any(self.vars[stat].get().strip() != "50" for stat in STAT_FIELDS)

    def _on_generate(self):
        if not self.vars["ring_name"].get().strip():
            messagebox.showerror("Missing field", "Enter a ring name before generating.")
            return

        want_narrative = self.gen_narrative_var.get()
        want_stats = self.gen_stats_var.get()
        if not want_narrative and not want_stats:
            messagebox.showinfo("Nothing selected", "Check at least one box (narrative and/or stats) first.")
            return

        if want_narrative and self._narrative_has_content():
            want_narrative = messagebox.askyesno(
                "Overwrite existing content?",
                "Gimmick, entrance, and backstory already have content. Regenerate and replace them?",
            )
        if want_stats and self._stats_have_content():
            want_stats = messagebox.askyesno(
                "Overwrite existing stats?",
                "Stats have already been set. Regenerate and replace them?",
            )
        if not want_narrative and not want_stats:
            return

        creative_direction = self.direction_var.get().strip()

        if want_narrative:
            # Read fresh, not the snapshot from before this method ran --
            # matters when both boxes are checked, so stats (below) rate
            # off whatever narrative generation just wrote, not stale facts.
            try:
                result = generation.generate_backstory(self.conn, self._known_facts(), creative_direction)
            except generation.GenerationError as e:
                messagebox.showerror("Generation failed", str(e))
                return
            self.gimmick_text.delete("1.0", "end")
            self.gimmick_text.insert("1.0", result.get("gimmick", ""))
            self.entrance_text.delete("1.0", "end")
            self.entrance_text.insert("1.0", result.get("entrance", ""))
            self.backstory_text.delete("1.0", "end")
            self.backstory_text.insert("1.0", result.get("backstory", ""))
            for key in ("real_name", "hometown", "finisher_name"):
                if not self.vars[key].get().strip() and result.get(key):
                    self.vars[key].set(result[key])
            # Flag immediately, not after the stats branch too -- if stats
            # generation fails next, this narrative content must still be
            # protected from a silent, unwarned loss on switching wrestlers.
            self._generated_since_load = True

        if want_stats:
            try:
                stats = generation.generate_stat_block(self.conn, self._known_facts(), creative_direction)
            except generation.GenerationError as e:
                messagebox.showerror("Generation failed", str(e))
                return
            for stat in STAT_FIELDS:
                value = stats.get(stat)
                if value is not None:
                    try:
                        clamped = max(1, min(100, int(value)))
                    except (TypeError, ValueError):
                        continue
                    self.vars[stat].set(str(clamped))
            self._generated_since_load = True
