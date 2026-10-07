"""
screens/shows.py
──────────────────
Brands (RAW/SmackDown/NXT-style) + shows under them. A brand carries
default show type and default length in minutes, auto-filled onto new
shows created under it (still editable per show). Weekly/monthly shows
get a "Suggest date" button that fills in +7 days / +1 month from that
brand's most recent same-type show. Also the shows list + new-show form,
and a "View Card" button that jumps to the Matches tab pre-filtered to
the selected show.
"""

import sqlite3
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import ttk, messagebox, filedialog

import models
import generation
import card_guidance
import results_export
from date_utils import add_months
from ui_utils import parse_optional_int

NONE_LABEL = "(none)"


class ShowsScreen(ttk.Frame):
    def __init__(self, parent, conn: sqlite3.Connection, app=None):
        super().__init__(parent)
        self.conn = conn
        self.app = app
        self.selected_id: int | None = None
        self.selected_brand_id: int | None = None
        self._brand_options: list[tuple[str, int]] = []
        self._build_ui()
        self.refresh()

    def _build_ui(self):
        brands_panel = ttk.Frame(self)
        brands_panel.pack(side="left", fill="y", padx=8, pady=8)

        ttk.Label(brands_panel, text="Brands").pack(anchor="w")
        self.brand_tree = ttk.Treeview(brands_panel, columns=("type",), show="tree headings", height=10)
        self.brand_tree.heading("type", text="Default type")
        self.brand_tree.column("#0", width=120)
        self.brand_tree.column("type", width=90)
        self.brand_tree.pack(side="top", fill="both", expand=True)
        self.brand_tree.bind("<<TreeviewSelect>>", self._on_brand_select)

        ttk.Button(brands_panel, text="Show All Brands", command=self._on_clear_brand_filter).pack(
            fill="x", pady=(4, 0)
        )

        new_brand_form = ttk.LabelFrame(brands_panel, text="New Brand")
        new_brand_form.pack(fill="x", pady=(8, 0))
        self.new_brand_name_var = tk.StringVar()
        self.new_brand_type_var = tk.StringVar(value=models.SHOW_TYPES[0])
        self.new_brand_duration_var = tk.StringVar()
        ttk.Label(new_brand_form, text="Name").grid(row=0, column=0, sticky="e", padx=4, pady=2)
        ttk.Entry(new_brand_form, textvariable=self.new_brand_name_var, width=20).grid(
            row=0, column=1, padx=4, pady=2
        )
        ttk.Label(new_brand_form, text="Default type").grid(row=1, column=0, sticky="e", padx=4, pady=2)
        ttk.Combobox(
            new_brand_form, textvariable=self.new_brand_type_var,
            values=[models.SHOW_TYPE_LABELS[t] for t in models.SHOW_TYPES], state="readonly", width=17,
        ).grid(row=1, column=1, padx=4, pady=2)
        ttk.Label(new_brand_form, text="Default length (min)").grid(row=2, column=0, sticky="e", padx=4, pady=2)
        ttk.Entry(new_brand_form, textvariable=self.new_brand_duration_var, width=20).grid(
            row=2, column=1, padx=4, pady=2
        )
        ttk.Button(new_brand_form, text="Create Brand", command=self._on_create_brand).grid(
            row=3, column=1, sticky="w", padx=4, pady=4
        )

        left = ttk.Frame(self)
        left.pack(side="left", fill="y", padx=8, pady=8)

        self.tree = ttk.Treeview(left, columns=("date", "type"), show="tree headings", height=28)
        self.tree.heading("date", text="Date")
        self.tree.heading("type", text="Type")
        self.tree.column("#0", width=140)
        self.tree.column("date", width=90)
        self.tree.column("type", width=90)
        self.tree.pack(side="top", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        ttk.Button(left, text="View Card", command=self._on_view_card).pack(fill="x", pady=(6, 0))
        ttk.Button(left, text="Export Results", command=self._on_export_results).pack(fill="x", pady=(6, 0))

        right = ttk.Frame(self)
        right.pack(side="left", fill="both", expand=True, padx=8, pady=8)

        form = ttk.LabelFrame(right, text="New Show")
        form.pack(side="top", fill="x")

        self.vars = {}
        row = 0
        for key, label in [("name", "Name"), ("show_date", "Date (YYYY-MM-DD)"), ("venue", "Venue")]:
            ttk.Label(form, text=label).grid(row=row, column=0, sticky="e", padx=4, pady=2)
            var = tk.StringVar()
            self.vars[key] = var
            ttk.Entry(form, textvariable=var, width=30).grid(row=row, column=1, sticky="w", padx=4, pady=2)
            row += 1

        ttk.Label(form, text="Brand").grid(row=row, column=0, sticky="e", padx=4, pady=2)
        self.form_brand_var = tk.StringVar(value=NONE_LABEL)
        self.form_brand_combo = ttk.Combobox(form, textvariable=self.form_brand_var, state="readonly", width=27)
        self.form_brand_combo.grid(row=row, column=1, sticky="w", padx=4, pady=2)
        self.form_brand_combo.bind("<<ComboboxSelected>>", lambda e: self._on_form_brand_change())
        row += 1

        ttk.Label(form, text="Show type").grid(row=row, column=0, sticky="e", padx=4, pady=2)
        self.show_type_var = tk.StringVar()
        self.show_type_combo = ttk.Combobox(
            form, textvariable=self.show_type_var,
            values=[models.SHOW_TYPE_LABELS[t] for t in models.SHOW_TYPES], state="readonly", width=27,
        )
        self.show_type_combo.grid(row=row, column=1, sticky="w", padx=4, pady=2)
        self.show_type_combo.bind("<<ComboboxSelected>>", lambda e: self._on_guidance_inputs_changed())
        row += 1

        ttk.Label(form, text="Length (min)").grid(row=row, column=0, sticky="e", padx=4, pady=2)
        self.duration_var = tk.StringVar()
        duration_entry = ttk.Entry(form, textvariable=self.duration_var, width=10)
        duration_entry.grid(row=row, column=1, sticky="w", padx=4, pady=2)
        duration_entry.bind("<KeyRelease>", lambda e: self._on_guidance_inputs_changed())
        row += 1

        self.guidance_label = ttk.Label(form, text="", foreground="#666666")
        self.guidance_label.grid(row=row, column=1, sticky="w", padx=4, pady=(0, 4))
        row += 1

        ttk.Button(form, text="Suggest date", command=self._on_suggest_date).grid(
            row=row, column=1, sticky="w", padx=4, pady=2
        )
        row += 1

        ttk.Label(form, text="Notes").grid(row=row, column=0, sticky="ne", padx=4, pady=2)
        self.notes_text = tk.Text(form, height=4, width=30, wrap="word")
        self.notes_text.grid(row=row, column=1, sticky="w", padx=4, pady=2)
        row += 1

        ttk.Button(form, text="Create Show", command=self._on_create).grid(
            row=row, column=1, sticky="w", padx=4, pady=6
        )

        overview_frame = ttk.LabelFrame(right, text="Show Overview (selected show)")
        overview_frame.pack(side="top", fill="both", expand=True, pady=(8, 0))
        self.overview_text = tk.Text(overview_frame, height=8, wrap="word")
        self.overview_text.pack(fill="both", expand=True, padx=4, pady=4)

        overview_direction_row = ttk.Frame(overview_frame)
        overview_direction_row.pack(fill="x", padx=4, pady=(0, 2))
        ttk.Label(overview_direction_row, text="Direction:").pack(side="left")
        self.overview_direction_var = tk.StringVar()
        ttk.Entry(overview_direction_row, textvariable=self.overview_direction_var).pack(
            side="left", padx=(4, 0), fill="x", expand=True
        )

        overview_action_row = ttk.Frame(overview_frame)
        overview_action_row.pack(fill="x", padx=4, pady=(0, 4))
        ttk.Button(overview_action_row, text="Generate Overview", command=self._on_generate_overview).pack(
            side="left"
        )
        ttk.Button(overview_action_row, text="Save Overview", command=self._on_save_overview).pack(
            side="left", padx=(6, 0)
        )

    # ── Brands ───────────────────────────────────────────────────────

    def _on_create_brand(self):
        name = self.new_brand_name_var.get().strip()
        if not name:
            messagebox.showerror("Missing field", "Brand name is required.")
            return
        type_label = self.new_brand_type_var.get()
        show_type = next((t for t in models.SHOW_TYPES if models.SHOW_TYPE_LABELS[t] == type_label), None)
        try:
            duration = parse_optional_int(self.new_brand_duration_var.get(), "Default length")
        except ValueError as e:
            messagebox.showerror("Invalid input", str(e))
            return
        models.create_brand(self.conn, name=name, default_show_type=show_type, default_duration_min=duration)
        self.new_brand_name_var.set("")
        self.new_brand_duration_var.set("")
        self.refresh()

    def _on_brand_select(self, event):
        selection = self.brand_tree.selection()
        if not selection:
            return
        self.selected_brand_id = int(selection[0])
        self._load_shows_list()

    def _on_clear_brand_filter(self):
        self.selected_brand_id = None
        self.brand_tree.selection_remove(self.brand_tree.selection())
        self._load_shows_list()

    def _on_form_brand_change(self):
        idx = self.form_brand_combo.current()
        if idx <= 0:  # index 0 is NONE_LABEL
            return
        brand_id = self._brand_options[idx - 1][1]
        brand = models.get_brand(self.conn, brand_id)
        if brand is None:
            return
        if brand["default_show_type"]:
            self.show_type_var.set(models.SHOW_TYPE_LABELS[brand["default_show_type"]])
        if brand["default_duration_min"] is not None:
            self.duration_var.set(str(brand["default_duration_min"]))
        self._on_guidance_inputs_changed()

    def _selected_form_brand_id(self) -> int | None:
        idx = self.form_brand_combo.current()
        return self._brand_options[idx - 1][1] if idx > 0 else None

    def _selected_form_show_type(self) -> str | None:
        label = self.show_type_var.get()
        return next((t for t in models.SHOW_TYPES if models.SHOW_TYPE_LABELS[t] == label), None)

    # ── Guidance + date suggestion ────────────────────────────────────

    def _on_guidance_inputs_changed(self):
        show_type = self._selected_form_show_type()
        raw = self.duration_var.get().strip()
        duration = int(raw) if raw.isdigit() else None
        if not show_type or not duration:
            self.guidance_label.config(text="")
            return
        match_range, segment_range = card_guidance.suggest_card_size(duration, show_type)
        self.guidance_label.config(
            text=f"Typical for {duration} min: ~{match_range} matches, ~{segment_range} segments"
        )

    def _on_suggest_date(self):
        brand_id = self._selected_form_brand_id()
        show_type = self._selected_form_show_type()
        if brand_id is None or show_type is None:
            messagebox.showinfo("Pick a brand and type first", "Select a brand and show type to suggest a date.")
            return
        if show_type not in models.DATE_AUTOFILL_TYPES:
            messagebox.showinfo(
                "Not on a fixed cadence",
                f"{models.SHOW_TYPE_LABELS[show_type]} shows aren't on a regular schedule, "
                "so there's no date to suggest.",
            )
            return
        last_show = models.get_last_show_for_brand(self.conn, brand_id, show_type)
        if last_show is None:
            messagebox.showinfo("No previous show", "This brand has no previous show of this type yet.")
            return
        last_date = datetime.strptime(last_show["show_date"], "%Y-%m-%d").date()
        next_date = (last_date + timedelta(days=7)) if show_type == "weekly" else add_months(last_date, 1)
        self.vars["show_date"].set(next_date.isoformat())

    # ── Shows ────────────────────────────────────────────────────────

    def refresh(self):
        selected_brand = self.selected_brand_id
        for item in self.brand_tree.get_children():
            self.brand_tree.delete(item)
        brands = models.list_brands(self.conn)
        for b in brands:
            type_label = models.SHOW_TYPE_LABELS.get(b["default_show_type"], "") if b["default_show_type"] else ""
            self.brand_tree.insert("", "end", iid=str(b["brand_id"]), text=b["name"], values=(type_label,))
        if selected_brand is not None and self.brand_tree.exists(str(selected_brand)):
            self.brand_tree.selection_set(str(selected_brand))

        self._brand_options = [(b["name"], b["brand_id"]) for b in brands]
        self.form_brand_combo["values"] = [NONE_LABEL] + [name for name, _id in self._brand_options]
        if self.form_brand_var.get() not in self.form_brand_combo["values"]:
            self.form_brand_var.set(NONE_LABEL)

        self._load_shows_list()

    def _load_shows_list(self):
        selected = self.selected_id
        for item in self.tree.get_children():
            self.tree.delete(item)
        shows = models.list_shows(self.conn, brand_id=self.selected_brand_id)
        for s in shows:
            type_label = models.SHOW_TYPE_LABELS.get(s["show_type"], "") if s["show_type"] else ""
            self.tree.insert(
                "", "end", iid=str(s["show_id"]), text=s["name"],
                values=(s["show_date"], type_label),
            )
        self.tree.heading("#0", text="Show")
        if selected is not None and self.tree.exists(str(selected)):
            self.tree.selection_set(str(selected))

    def _on_select(self, event):
        selection = self.tree.selection()
        if selection:
            self.selected_id = int(selection[0])
            show = models.get_show(self.conn, self.selected_id)
            self.overview_text.delete("1.0", "end")
            if show is not None:
                self.overview_text.insert("1.0", show["overview"] or "")

    def _on_create(self):
        name = self.vars["name"].get().strip()
        show_date = self.vars["show_date"].get().strip()
        if not name or not show_date:
            messagebox.showerror("Missing field", "Name and date are required.")
            return
        try:
            duration = parse_optional_int(self.duration_var.get(), "Length")
        except ValueError as e:
            messagebox.showerror("Invalid input", str(e))
            return
        models.create_show(
            self.conn, name=name, show_date=show_date,
            venue=self.vars["venue"].get().strip() or None,
            notes=self.notes_text.get("1.0", "end").strip() or None,
            brand_id=self._selected_form_brand_id(),
            show_type=self._selected_form_show_type(),
            duration_min=duration,
        )
        self.vars["name"].set("")
        self.vars["show_date"].set("")
        self.vars["venue"].set("")
        self.notes_text.delete("1.0", "end")
        self.refresh()

    def _on_view_card(self):
        if self.selected_id is None:
            messagebox.showinfo("No show selected", "Select a show first.")
            return
        if self.app is not None:
            self.app.show_matches_for(self.selected_id)

    def _on_export_results(self):
        if self.selected_id is None:
            messagebox.showinfo("No show selected", "Select a show first.")
            return
        show = models.get_show(self.conn, self.selected_id)
        if show is None:
            return
        card = models.get_show_card(self.conn, self.selected_id)

        show_dict = dict(show)
        if show["brand_id"]:
            brand = models.get_brand(self.conn, show["brand_id"])
            show_dict["brand_name"] = brand["name"] if brand else None
        else:
            show_dict["brand_name"] = None

        text = results_export.format_show_results(show_dict, card)

        path = filedialog.asksaveasfilename(
            defaultextension=".md",
            filetypes=[("Markdown", "*.md"), ("Text", "*.txt")],
            initialfile=f"{show['name']}.md",
        )
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    # ── Show overview generation ───────────────────────────────────────

    def _on_generate_overview(self):
        if self.selected_id is None:
            messagebox.showinfo("No show selected", "Select a show first.")
            return
        show = models.get_show(self.conn, self.selected_id)
        if show is None:
            return
        card = models.get_show_card(self.conn, self.selected_id)
        if not card:
            messagebox.showinfo("Empty card", "This show has no matches or segments booked yet.")
            return

        existing = self.overview_text.get("1.0", "end").strip()
        if existing and not messagebox.askyesno(
            "Overwrite existing overview?", "This show already has an overview. Regenerate and replace it?"
        ):
            return

        show_facts = {
            "name": show["name"], "show_date": show["show_date"], "venue": show["venue"],
            "show_type": models.SHOW_TYPE_LABELS.get(show["show_type"], "") if show["show_type"] else "",
        }
        try:
            result = generation.generate_show_overview(
                self.conn, show_facts, card, self.overview_direction_var.get().strip()
            )
        except generation.GenerationError as e:
            messagebox.showerror("Generation failed", str(e))
            return
        self.overview_text.delete("1.0", "end")
        self.overview_text.insert("1.0", result.get("overview", ""))

    def _on_save_overview(self):
        if self.selected_id is None:
            messagebox.showinfo("No show selected", "Select a show first.")
            return
        overview = self.overview_text.get("1.0", "end").strip() or None
        models.update_show(self.conn, self.selected_id, overview=overview)
