"""
tests/test_ui_flow.py
────────────────────────
Drives the real screen widgets (not just constructing them) through the
golden path: create two wrestlers, create a title, create a show, book a
title match, check the reign transferred, create a feud with both
wrestlers. Runs against a temp DB, never calls mainloop(), and monkeypatches
tkinter.messagebox so no dialog can block the run.
"""

import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db
import models
from screens.app import App


def run():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "ui_flow_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        errors = []
        with patch("tkinter.messagebox.showerror", side_effect=lambda title, msg: errors.append((title, msg))), \
             patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()

                # Roster: create two wrestlers through the real form + Save button.
                roster = app.roster_tab
                roster._on_new()
                roster.vars["ring_name"].set("The Vanguard")
                roster.vars["alignment"].set("face")
                roster._on_save()
                assert roster.selected_id is not None, "wrestler A was not created"
                wrestler_a_id = roster.selected_id

                roster._on_new()
                roster.vars["ring_name"].set("Iron Marrow")
                roster.vars["alignment"].set("heel")
                roster._on_save()
                wrestler_b_id = roster.selected_id
                assert wrestler_b_id != wrestler_a_id

                assert len(models.list_wrestlers(app.conn)) == 2, "roster does not show 2 wrestlers"

                # Titles: create a title.
                titles_screen = app.titles_tab
                titles_screen.new_name_var.set("Test Championship")
                titles_screen._on_save_title()
                assert len(models.list_titles(app.conn)) == 1, "title was not created"
                title_id = models.list_titles(app.conn)[0]["title_id"]

                # Shows: create a show through the real form.
                shows_screen = app.shows_tab
                shows_screen.vars["name"].set("Test Show #1")
                shows_screen.vars["show_date"].set("2026-01-01")
                shows_screen._on_create()
                assert len(models.list_shows(app.conn)) == 1, "show was not created"

                # Matches: book a title match through the real form. Selections
                # go through the same combobox.current()-index path a real click
                # would take, not by setting display text directly.
                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(models.list_shows(app.conn)[0]["show_id"])

                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(wrestler_a_id))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(wrestler_b_id))
                matches_screen._on_participant_row_selected(row_b)

                matches_screen.winner_combo.current(0)
                matches_screen._on_winner_selected()
                assert matches_screen.winner_wrestler_id == wrestler_a_id

                matches_screen.finish_var.set("pinfall")
                title_idx = matches_screen.title_combo["values"].index("Test Championship")
                matches_screen.title_combo.current(title_idx)
                matches_screen._on_book_or_save_match()

                match_history = models.get_match_history(app.conn, wrestler_a_id)
                assert len(match_history) == 1, "match was not recorded for the winner"

                reign = models.get_current_reign(app.conn, title_id)
                assert reign is not None and reign["wrestler_id"] == wrestler_a_id, \
                    "title did not transfer to the match winner"

                # Feuds: create a feud and attach both wrestlers.
                feuds_screen = app.feuds_tab
                feuds_screen._on_new()
                feuds_screen.name_var.set("Test Feud")
                feuds_screen._on_save()
                feuds_screen.add_wrestler_var.set("The Vanguard")
                feuds_screen._on_add_participant()
                feuds_screen.add_wrestler_var.set("Iron Marrow")
                feuds_screen._on_add_participant()
                feud_id = feuds_screen.selected_id
                assert len(models.get_feud_participants(app.conn, feud_id)) == 2, \
                    "feud does not have both participants"

                # No unexpected error dialogs should have fired during any of the above.
                assert errors == [], f"unexpected error dialogs: {errors}"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("UI flow test passed: roster -> title -> show -> title match -> feud, end to end.")


def run_title_validation_check():
    """Booking a title match where the current champion isn't a participant
    must be blocked -- the champion can't be crowned out of a match they
    weren't in."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "title_validation_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        errors = []
        with patch("tkinter.messagebox.showerror", side_effect=lambda title, msg: errors.append((title, msg))), \
             patch("tkinter.messagebox.showinfo"), patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                champion_id = models.create_wrestler(app.conn, ring_name="The Champ")
                challenger_id = models.create_wrestler(app.conn, ring_name="Challenger A")
                bystander_id = models.create_wrestler(app.conn, ring_name="Bystander B")
                title_id = models.create_title(app.conn, name="Undisputed Title")
                models.award_title(app.conn, title_id=title_id, wrestler_id=champion_id, won_date="2026-01-01")
                show_id = models.create_show(app.conn, name="Show Without The Champ", show_date="2026-01-02")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(challenger_id))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(bystander_id))
                matches_screen._on_participant_row_selected(row_b)
                matches_screen.winner_combo.current(0)
                matches_screen._on_winner_selected()
                matches_screen.finish_var.set("pinfall")
                title_idx = matches_screen.title_combo["values"].index("Undisputed Title")
                matches_screen.title_combo.current(title_idx)

                match_count_before = len(models.list_matches_for_show(app.conn, show_id))
                matches_screen._on_book_or_save_match()

                assert len(errors) == 1, f"expected exactly one blocking error, got {errors}"
                assert "Champion not in match" in errors[0][0]
                assert len(models.list_matches_for_show(app.conn, show_id)) == match_count_before, \
                    "match was recorded despite failing champion validation"
                reign = models.get_current_reign(app.conn, title_id)
                assert reign["wrestler_id"] == champion_id, "title changed hands despite blocked booking"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Title-match validation check passed.")


def run_defense_history_check():
    """A successful title defense (same champion retains) must be
    recorded in title_defenses, linked to the actual match."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "defense_history_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                champion_id = models.create_wrestler(app.conn, ring_name="Iron Reign")
                challenger_id = models.create_wrestler(app.conn, ring_name="First Challenger")
                title_id = models.create_title(app.conn, name="Grand Title")
                models.award_title(app.conn, title_id=title_id, wrestler_id=champion_id, won_date="2026-01-01")
                show_id = models.create_show(app.conn, name="Defense Night", show_date="2026-01-05")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)
                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(champion_id))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(challenger_id))
                matches_screen._on_participant_row_selected(row_b)
                matches_screen.winner_combo.current(0)
                matches_screen._on_winner_selected()
                assert matches_screen.winner_wrestler_id == champion_id
                matches_screen.finish_var.set("submission")
                title_idx = matches_screen.title_combo["values"].index("Grand Title")
                matches_screen.title_combo.current(title_idx)
                matches_screen._on_book_or_save_match()

                reign = models.get_current_reign(app.conn, title_id)
                assert reign["wrestler_id"] == champion_id
                assert reign["defense_count"] == 1, f"expected 1 defense, got {reign['defense_count']}"

                defenses = models.get_title_defenses(app.conn, reign["reign_id"])
                assert len(defenses) == 1, f"expected 1 defense row, got {len(defenses)}"
                assert defenses[0]["opponents"] == "First Challenger"
                assert defenses[0]["finish"] == "submission"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Defense-history check passed.")


def run_duplicate_name_check():
    """Two wrestlers sharing a ring name must resolve to their own distinct
    ids in the booking form, not collapse to whichever one a name lookup
    happened to keep."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "duplicate_name_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                solo_1_id = models.create_wrestler(app.conn, ring_name="Solo")
                solo_2_id = models.create_wrestler(app.conn, ring_name="Solo")
                assert solo_1_id != solo_2_id
                show_id = models.create_show(app.conn, name="Mirror Match Night", show_date="2026-01-10")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)
                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                # Both rows display "Solo" -- deliberately pick the SECOND
                # occurrence for row_a to prove resolution isn't just always
                # grabbing the first/last match for a given display string.
                solo_indices = [i for i, label in enumerate(row_a["combo"]["values"]) if label == "Solo"]
                assert len(solo_indices) == 2
                row_a["combo"].current(solo_indices[1])
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(solo_indices[0])
                matches_screen._on_participant_row_selected(row_b)

                assert {row_a["wrestler_id"], row_b["wrestler_id"]} == {solo_1_id, solo_2_id}, \
                    "duplicate-named participants collapsed to the same id"

                matches_screen.winner_combo.current(0)
                matches_screen._on_winner_selected()
                matches_screen.finish_var.set("pinfall")
                matches_screen._on_book_or_save_match()

                matches = models.list_matches_for_show(app.conn, show_id)
                assert len(matches) == 1
                participant_ids = {p["wrestler_id"] for p in models.get_match_participants(app.conn, matches[0]["match_id"])}
                assert participant_ids == {solo_1_id, solo_2_id}, \
                    f"expected both distinct Solo ids in match_participants, got {participant_ids}"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Duplicate-name resolution check passed.")


def run_delete_titled_wrestler_check():
    """Deleting a wrestler with title history must show a clean error
    dialog (ON DELETE RESTRICT), not raise an uncaught IntegrityError."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "delete_titled_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        errors = []
        with patch("tkinter.messagebox.showerror", side_effect=lambda title, msg: errors.append((title, msg))), \
             patch("tkinter.messagebox.showinfo"), patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wrestler_id = models.create_wrestler(app.conn, ring_name="Legendary Champ")
                title_id = models.create_title(app.conn, name="Hall of Fame Title")
                models.award_title(app.conn, title_id=title_id, wrestler_id=wrestler_id, won_date="2026-01-01")

                roster = app.roster_tab
                roster.refresh()
                roster.selected_id = wrestler_id
                roster.tree.selection_set(str(wrestler_id))
                roster.vars["ring_name"].set("Legendary Champ")

                roster._on_delete()  # exercises the try/except around delete_wrestler directly

                assert len(errors) == 1, f"expected exactly one blocking error, got {errors}"
                assert "Can't delete" in errors[0][0]
                assert models.get_wrestler(app.conn, wrestler_id) is not None, \
                    "wrestler was deleted despite having title history"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Delete-titled-wrestler check passed.")


def run_brand_date_suggestion_check():
    """A brand set to weekly cadence: selecting it and its show type in the
    New Show form pre-fills the brand's default length, and "Suggest date"
    fills in exactly 7 days after the most recent same-brand, same-type
    show."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "brand_date_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                shows_screen = app.shows_tab

                shows_screen.new_brand_name_var.set("RAW")
                shows_screen.new_brand_type_var.set(models.SHOW_TYPE_LABELS["weekly"])
                shows_screen.new_brand_duration_var.set("180")
                shows_screen._on_create_brand()
                brands = models.list_brands(app.conn)
                assert len(brands) == 1
                brand_id = brands[0]["brand_id"]

                models.create_show(app.conn, name="RAW Ep 1", show_date="2026-01-05",
                                    brand_id=brand_id, show_type="weekly")
                models.create_show(app.conn, name="RAW Ep 2", show_date="2026-01-12",
                                    brand_id=brand_id, show_type="weekly")

                shows_screen.refresh()
                brand_idx = shows_screen.form_brand_combo["values"].index("RAW")
                shows_screen.form_brand_combo.current(brand_idx)
                shows_screen._on_form_brand_change()
                assert shows_screen.show_type_var.get() == models.SHOW_TYPE_LABELS["weekly"]
                assert shows_screen.duration_var.get() == "180"

                shows_screen._on_suggest_date()
                assert shows_screen.vars["show_date"].get() == "2026-01-19", \
                    f"expected 2026-01-19 (7 days after Ep 2), got {shows_screen.vars['show_date'].get()}"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Brand date-suggestion check passed.")


def run_unified_card_order_check():
    """Adding a segment, then booking a match, then adding another segment
    on the same show (through the real widgets) must come back from
    get_show_card -- and from the card Treeview itself -- in exactly that
    order: one shared position sequence, not matches-then-segments."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "card_order_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wrestler_a = models.create_wrestler(app.conn, ring_name="Card Order A")
                wrestler_b = models.create_wrestler(app.conn, ring_name="Card Order B")
                show_id = models.create_show(app.conn, name="Order Test Show", show_date="2026-02-01")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                matches_screen.segment_type_var.set(models.SEGMENT_TYPE_LABELS["backstage_interview"])
                matches_screen._on_segment_type_change()
                matches_screen.segment_description_text.delete("1.0", "end")
                matches_screen.segment_description_text.insert("1.0", "Opening interview.")
                matches_screen._on_add_or_save_segment()

                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(wrestler_a))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(wrestler_b))
                matches_screen._on_participant_row_selected(row_b)
                matches_screen.winner_combo.current(0)
                matches_screen._on_winner_selected()
                matches_screen.finish_var.set("pinfall")
                matches_screen._on_book_or_save_match()

                matches_screen.segment_type_var.set(models.SEGMENT_TYPE_LABELS["other"])
                matches_screen._on_segment_type_change()
                matches_screen.segment_custom_type_var.set("Post-match ambush")
                matches_screen.segment_description_text.delete("1.0", "end")
                matches_screen.segment_description_text.insert("1.0", "Chaos ensues.")
                matches_screen._on_add_or_save_segment()

                card = models.get_show_card(app.conn, show_id)
                assert [entry["kind"] for entry in card] == ["segment", "match", "segment"], \
                    f"card order not preserved: {[(e['kind'], e['position']) for e in card]}"

                tree_iids = matches_screen.tree.get_children()
                assert len(tree_iids) == 3
                assert tree_iids[0].startswith("segment-")
                assert tree_iids[1].startswith("match-")
                assert tree_iids[2].startswith("segment-")

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Unified card-order check passed.")


def run_ai_match_suggestion_check():
    """AI Suggest for finisher/duration and winner/finish fills the real
    form fields without requiring a save -- it's still just a form-prefill,
    resolve_match(mode="manual") + clicking Book Match is what commits it."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "ai_match_suggestion_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wrestler_a = models.create_wrestler(app.conn, ring_name="Suggest A", gimmick="Speedster",
                                                     alignment="face")
                wrestler_b = models.create_wrestler(app.conn, ring_name="Suggest B", gimmick="Brawler",
                                                     alignment="heel")
                show_id = models.create_show(app.conn, name="Suggestion Show", show_date="2026-02-10")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)
                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(wrestler_a))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(wrestler_b))
                matches_screen._on_participant_row_selected(row_b)

                matches_screen.suggest_flavor_var.set(True)
                matches_screen.suggest_outcome_var.set(True)

                import config
                from providers import PROVIDERS
                config.save_provider_settings(app.conn, "anthropic", "fake-key", "claude-sonnet-5")
                anthropic_provider = PROVIDERS["anthropic"]

                responses = iter([
                    '{"finisher_move": "Speed Blitz", "duration_min": 9}',
                    '{"winner": "Suggest A", "finish": "submission"}',
                ])
                with patch.object(anthropic_provider, "complete", side_effect=lambda opts: next(responses)):
                    matches_screen._on_ai_suggest_match()

                assert matches_screen.finisher_var.get() == "Speed Blitz"
                assert matches_screen.duration_var.get() == "9"
                assert matches_screen.winner_wrestler_id == wrestler_a
                assert matches_screen.finish_var.get() == "submission"

                assert len(models.list_matches_for_show(app.conn, show_id)) == 0, \
                    "AI Suggest must not book anything itself"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("AI match-suggestion check passed.")


def run_role_filtering_check():
    """A manager doesn't show up as a possible match participant (Card
    tab), but does show up as a possible feud participant -- managers
    can't wrestle, but they can absolutely be part of a storyline."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "role_filtering_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                models.create_wrestler(app.conn, ring_name="Ring Competitor", role="wrestler")
                models.create_wrestler(app.conn, ring_name="Suit Manager", role="manager")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                match_labels, _ids = matches_screen._wrestler_options()
                assert "Ring Competitor" in match_labels
                assert "Suit Manager" not in match_labels, "a manager shouldn't be bookable as a match participant"

                feuds_screen = app.feuds_tab
                feuds_screen.refresh()
                assert "Suit Manager" in feuds_screen.add_wrestler_combo["values"], \
                    "a manager should still be pickable as a feud participant"
                assert "Ring Competitor" in feuds_screen.add_wrestler_combo["values"]

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Role-filtering check passed.")


def run_title_edit_check():
    """Editing an existing title's name/division through the real form
    persists, and a second Save on a freshly-created title updates it
    rather than colliding with the name's UNIQUE constraint."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "title_edit_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                titles_screen = app.titles_tab

                titles_screen._on_new_title()
                titles_screen.new_name_var.set("Original Title")
                titles_screen.new_division_var.set("Men's")
                titles_screen._on_save_title()
                title_id = titles_screen.selected_id
                assert title_id is not None

                # A second Save with the same (now-selected) title must update, not duplicate.
                titles_screen._on_save_title()
                assert len(models.list_titles(app.conn)) == 1, "second Save duplicated the title"

                titles_screen.tree.selection_set(str(title_id))
                titles_screen._on_select(None)
                assert titles_screen.new_name_var.get() == "Original Title"

                titles_screen.new_name_var.set("Renamed Title")
                titles_screen.new_division_var.set("Women's")
                titles_screen._on_save_title()

                updated = models.get_title(app.conn, title_id)
                assert updated["name"] == "Renamed Title"
                assert updated["division"] == "Women's"
                assert len(models.list_titles(app.conn)) == 1

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Title-edit check passed.")


def run_card_review_dialog_check():
    """End to end through the real CardReviewDialog against a mocked
    provider whose canned response includes one hallucinated participant:
    only the valid, checked items should land on the real card."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "card_review_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wrestler_a = models.create_wrestler(app.conn, ring_name="Card Review A", role="wrestler")
                wrestler_b = models.create_wrestler(app.conn, ring_name="Card Review B", role="wrestler")
                show_id = models.create_show(app.conn, name="Review Show", show_date="2026-03-01")

                import config
                from providers import PROVIDERS
                config.save_provider_settings(app.conn, "anthropic", "fake-key", "claude-sonnet-5")
                anthropic_provider = PROVIDERS["anthropic"]

                import json as json_module
                canned = json_module.dumps({"card": [
                    {"kind": "match", "participants": ["Card Review A", "Card Review B"],
                     "match_type": "singles", "title": None, "feud": None,
                     "winner": "Card Review A", "finish": "pinfall"},
                    {"kind": "match", "participants": ["Card Review A", "Made Up Wrestler"],
                     "match_type": "singles", "title": None, "feud": None,
                     "winner": "Card Review A", "finish": "pinfall"},
                    {"kind": "segment", "segment_type": "in_ring_promo",
                     "participants": ["Card Review B"], "feud": None, "description": "A promo."},
                ]})

                from screens.card_review_dialog import CardReviewDialog
                with patch.object(anthropic_provider, "complete", return_value=canned):
                    dialog = CardReviewDialog(app, app.conn, show_id)

                # The hallucinated-participant match must never even appear.
                assert len(dialog.items) == 2, f"expected 2 valid items, got {len(dialog.items)}"

                # Everything starts pre-selected; commit as-is.
                dialog._on_add_selected()

                card = models.get_show_card(app.conn, show_id)
                assert len(card) == 2
                assert {entry["kind"] for entry in card} == {"match", "segment"}
                match_entry = next(e for e in card if e["kind"] == "match")
                assert match_entry["winner"] == "Card Review A"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Card-review-dialog check passed.")


def run_card_review_weighted_rng_check():
    """A generated title match whose suggested winner name doesn't match
    a real participant (a common small hallucination -- valid
    participants, unresolvable winner_id) is skipped in manual mode, same
    as today, but committed with a real rolled outcome once the dialog's
    mode is switched to weighted_rng -- including the title actually
    transferring to whichever participant the roll picked, finisher_move/
    duration_min coming back populated, and mid-review mode switches not
    discarding an already-unchecked item."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "card_review_weighted_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wrestler_a = models.create_wrestler(app.conn, ring_name="Weighted Review A", role="wrestler")
                wrestler_b = models.create_wrestler(app.conn, ring_name="Weighted Review B", role="wrestler")
                show_id = models.create_show(app.conn, name="Weighted Review Show", show_date="2026-07-01")
                title_id = models.create_title(app.conn, name="Weighted Review Title")
                models.award_title(app.conn, title_id=title_id, wrestler_id=wrestler_a, won_date="2026-06-01")

                import config
                from providers import PROVIDERS
                config.save_provider_settings(app.conn, "anthropic", "fake-key", "claude-sonnet-5")
                anthropic_provider = PROVIDERS["anthropic"]

                import json as json_module
                canned = json_module.dumps({"card": [
                    {"kind": "match", "participants": ["Weighted Review A", "Weighted Review B"],
                     "match_type": "singles", "title": "Weighted Review Title", "feud": None,
                     "winner": "Made Up Winner", "finish": "submission"},
                ]})

                from screens.card_review_dialog import CardReviewDialog
                with patch.object(anthropic_provider, "complete", return_value=canned):
                    manual_dialog = CardReviewDialog(app, app.conn, show_id)
                assert len(manual_dialog.items) == 1
                assert manual_dialog.items[0]["winner_id"] is None, \
                    "the hallucinated winner name shouldn't resolve to a real participant"

                # Default mode is manual -- still skipped, same as today.
                manual_dialog._on_add_selected()
                assert models.get_show_card(app.conn, show_id) == [], \
                    "a match with no resolvable winner must still be skipped in manual mode"

                # A fresh dialog on the same canned response, switched to weighted_rng.
                with patch.object(anthropic_provider, "complete", return_value=canned):
                    dialog = CardReviewDialog(app, app.conn, show_id)

                from resolution import RESOLUTION_MODES
                mode_idx = dialog.resolution_mode_combo["values"].index(RESOLUTION_MODES["weighted_rng"])
                dialog.resolution_mode_combo.current(mode_idx)
                dialog._on_resolution_mode_change()
                assert dialog.resolution_mode_var.get() == "weighted_rng"

                # Preview text no longer shows the (discarded) AI winner.
                result_text = dialog.tree.item("0", "values")[2]
                assert "rolled on commit" in result_text

                # Uncheck the item, switch mode again, confirm the
                # unchecked state survives the mode-change re-render.
                dialog.tree.selection_remove("0")
                dialog._on_resolution_mode_change()
                assert dialog.tree.selection() == (), "mode switch must not silently re-check an unchecked item"
                dialog.tree.selection_set("0")  # re-check for the actual commit below

                dialog._on_add_selected()

                card = models.get_show_card(app.conn, show_id)
                assert len(card) == 1
                match_entry = card[0]
                assert match_entry["winner"] in ("Weighted Review A", "Weighted Review B")

                booked = models.list_matches_for_show(app.conn, show_id)[0]
                assert booked["resolution_mode"] == "weighted_rng"
                assert booked["finisher_move"] is not None or booked["finish"] in ("countout", "no_contest"), \
                    "weighted_rng should fill in a finisher_move unless the roll landed on countout/no_contest"
                assert booked["duration_min"] is not None

                reign = models.get_current_reign(app.conn, title_id)
                if booked["finish"] in ("pinfall", "submission"):
                    assert reign["wrestler_id"] == booked["winner_id"], \
                        "the title should transfer to whoever the roll actually picked, not the hallucinated name"
                else:
                    assert reign["wrestler_id"] == wrestler_a, \
                        "a non-title-changing finish (DQ/countout/no_contest) must not transfer the title"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Card-review weighted-rng check passed.")


def run_tag_match_check():
    """Booking a tag match through the real form: every participant's team
    column lands correctly, and the single winner_id represents whichever
    team was picked (the app's stated one-representative-per-team rule)."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "tag_match_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Tag A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Tag B", role="wrestler")
                wc = models.create_wrestler(app.conn, ring_name="Tag C", role="wrestler")
                wd = models.create_wrestler(app.conn, ring_name="Tag D", role="wrestler")
                show_id = models.create_show(app.conn, name="Tag Show", show_date="2026-04-01")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)  # resets participant rows to 2 -- add 2 more
                matches_screen._add_participant_row()
                matches_screen._add_participant_row()

                matches_screen.match_type_var.set("tag")

                assignments = [(wa, "A"), (wb, "B"), (wc, "A"), (wd, "B")]
                for row, (wid, team) in zip(matches_screen.participant_rows, assignments):
                    row["combo"].current(row["options_ids"].index(wid))
                    matches_screen._on_participant_row_selected(row)
                    row["team_var"].set(team)
                matches_screen._refresh_winner_options()

                team_a_idx = next(
                    i for i, label in enumerate(matches_screen.winner_combo["values"])
                    if label.startswith("Team A ")
                )
                matches_screen.winner_combo.current(team_a_idx)
                matches_screen._on_winner_selected()
                assert matches_screen.winner_wrestler_id in (wa, wc)

                matches_screen.finish_var.set("pinfall")
                matches_screen._on_book_or_save_match()

                booked = models.list_matches_for_show(app.conn, show_id)
                assert len(booked) == 1
                match_id = booked[0]["match_id"]
                team_by_id = {p["wrestler_id"]: p["team"] for p in models.get_match_participants(app.conn, match_id)}
                assert team_by_id == {wa: "A", wb: "B", wc: "A", wd: "B"}
                assert booked[0]["winner_id"] in (wa, wc)

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Tag match check passed.")


def run_match_edit_ui_check():
    """Selecting an already-booked match loads the booking panel into edit
    mode; changing the winner/finish and clicking Save persists, and exits
    edit mode afterward."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "match_edit_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Edit UI A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Edit UI B", role="wrestler")
                show_id = models.create_show(app.conn, name="Edit UI Show", show_date="2026-04-05")
                match_id = models.record_match(
                    app.conn, show_id=show_id, participants=[{"wrestler_id": wa}, {"wrestler_id": wb}],
                    winner_id=wa, finish="pinfall",
                )

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)
                matches_screen.tree.selection_set(f"match-{match_id}")
                matches_screen._on_card_select(None)

                assert matches_screen.editing_match_id == match_id
                assert matches_screen.book_button["text"] == "Save Match"
                assert matches_screen.winner_wrestler_id == wa

                team_b_idx = next(
                    i for i, (label, _wid) in enumerate(matches_screen._winner_options) if label == "Edit UI B"
                )
                matches_screen.winner_combo.current(team_b_idx)
                matches_screen._on_winner_selected()
                matches_screen.finish_var.set("submission")
                matches_screen._on_book_or_save_match()

                updated = models.get_match(app.conn, match_id)
                assert updated["winner_id"] == wb
                assert updated["finish"] == "submission"
                assert len(models.list_matches_for_show(app.conn, show_id)) == 1, \
                    "editing must update in place, not create a second match"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Match-edit UI check passed.")


def run_match_delete_with_title_warning_check():
    """Deleting a match that changed title history fires the warning
    (mocked) and, once confirmed, the match is actually gone."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "match_delete_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        askyesno_calls = []
        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno",
                   side_effect=lambda title, msg: (askyesno_calls.append((title, msg)), True)[1]):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Delete UI A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Delete UI B", role="wrestler")
                show_id = models.create_show(app.conn, name="Delete UI Show", show_date="2026-04-06")
                title_id = models.create_title(app.conn, name="Delete UI Title")
                models.award_title(app.conn, title_id=title_id, wrestler_id=wa, won_date="2026-04-06")
                match_id = models.record_match(
                    app.conn, show_id=show_id, participants=[{"wrestler_id": wa}, {"wrestler_id": wb}],
                    winner_id=wb, finish="pinfall", title_id=title_id,
                )
                models.transfer_title(app.conn, title_id=title_id, new_holder_id=wb,
                                       won_date="2026-04-06", match_id=match_id)

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)
                matches_screen.tree.selection_set(f"match-{match_id}")
                matches_screen._on_card_select(None)

                matches_screen._on_delete_selected()

                assert any("title" in msg.lower() for _title, msg in askyesno_calls), \
                    f"expected a title-history warning in the dialog message, got {askyesno_calls}"
                assert models.get_match(app.conn, match_id) is None

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Match-delete title-warning check passed.")


def run_move_selected_ui_check():
    """The Move Up button on the card view actually reorders the show's
    unified card, using the real selection state, not just the underlying
    model function directly."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "move_selected_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Move UI A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Move UI B", role="wrestler")
                show_id = models.create_show(app.conn, name="Move UI Show", show_date="2026-04-07")
                models.record_match(
                    app.conn, show_id=show_id, participants=[{"wrestler_id": wa}, {"wrestler_id": wb}],
                    winner_id=wa, finish="pinfall",
                )
                segment_id = models.create_segment(app.conn, show_id=show_id, segment_type="in_ring_promo",
                                                    description="A promo after the match.")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)
                assert [e["kind"] for e in models.get_show_card(app.conn, show_id)] == ["match", "segment"]

                matches_screen.tree.selection_set(f"segment-{segment_id}")
                matches_screen._on_card_select(None)
                matches_screen._on_move_selected("up")

                assert [e["kind"] for e in models.get_show_card(app.conn, show_id)] == ["segment", "match"]

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Move-selected UI check passed.")


def run_match_history_dialog_check():
    """A wrestler with a known 2-1 record shows the correct computed
    tally and match list in the real MatchHistoryDialog."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "match_history_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                hero = models.create_wrestler(app.conn, ring_name="History Hero", role="wrestler")
                rival = models.create_wrestler(app.conn, ring_name="History Rival", role="wrestler")
                show_id = models.create_show(app.conn, name="History Show", show_date="2026-04-08")

                models.record_match(app.conn, show_id=show_id, participants=[{"wrestler_id": hero}, {"wrestler_id": rival}],
                                     winner_id=hero, finish="pinfall")
                models.record_match(app.conn, show_id=show_id, participants=[{"wrestler_id": hero}, {"wrestler_id": rival}],
                                     winner_id=hero, finish="submission")
                models.record_match(app.conn, show_id=show_id, participants=[{"wrestler_id": hero}, {"wrestler_id": rival}],
                                     winner_id=rival, finish="pinfall")

                from screens.match_history_dialog import MatchHistoryDialog
                dialog = MatchHistoryDialog(app, app.conn, hero)

                assert "2-1" in dialog.record_label["text"], dialog.record_label["text"]
                assert len(dialog.tree.get_children()) == 3

                dialog.destroy()
                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Match-history dialog check passed.")


def run_finisher_dropdown_check():
    """The "Participant finishers" dropdown reflects the actual
    finisher_name of whichever wrestlers are currently selected in the
    booking panel, and picking one sets the Finisher move field -- the
    real fix for "I can't tell what someone's finisher is without
    switching tabs", not a wider text box."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "finisher_dropdown_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Finisher A", role="wrestler",
                                             finisher_name="A-Bomb")
                wb = models.create_wrestler(app.conn, ring_name="Finisher B", role="wrestler",
                                             finisher_name="B-Buster")
                show_id = models.create_show(app.conn, name="Finisher Show", show_date="2026-05-01")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(wa))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(wb))
                matches_screen._on_participant_row_selected(row_b)

                labels = [label for label, _move in matches_screen._finisher_options]
                assert any("Finisher A" in l and "A-Bomb" in l for l in labels), labels
                assert any("Finisher B" in l and "B-Buster" in l for l in labels), labels

                idx = next(i for i, (label, _move) in enumerate(matches_screen._finisher_options)
                           if "B-Buster" in label)
                matches_screen.finisher_pick_combo.current(idx)
                matches_screen._on_finisher_picked()
                assert matches_screen.finisher_var.get() == "B-Buster"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Finisher-dropdown check passed.")


def run_segment_edit_ui_check():
    """Selecting an already-saved segment loads it (including its full
    description and its participants) into the segment panel in edit
    mode; changing the description and participants and clicking Save
    persists in place (not a duplicate), and New Segment returns to
    create mode."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "segment_edit_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Segment Edit A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Segment Edit B", role="wrestler")
                show_id = models.create_show(app.conn, name="Segment Edit Show", show_date="2026-05-02")
                long_description = "A very long AI-generated description. " * 10
                segment_id = models.create_segment(
                    app.conn, show_id=show_id, segment_type="in_ring_promo",
                    description=long_description, participants=[{"wrestler_id": wa}],
                )

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                matches_screen.tree.selection_set(f"segment-{segment_id}")
                matches_screen._on_card_select(None)

                assert matches_screen.editing_segment_id == segment_id
                assert matches_screen.segment_save_button["text"] == "Save Segment"
                assert matches_screen.segment_description_text.get("1.0", "end").strip() == long_description.strip(), \
                    "the full description should be readable in the text box, not truncated"
                assert matches_screen.segment_participant_ids == [wa]

                idx = matches_screen._segment_wrestler_options.index(
                    next(pair for pair in matches_screen._segment_wrestler_options if pair[1] == wb)
                )
                matches_screen.segment_add_wrestler_combo.current(idx)
                matches_screen._on_add_segment_participant()
                assert set(matches_screen.segment_participant_ids) == {wa, wb}

                matches_screen.segment_description_text.delete("1.0", "end")
                matches_screen.segment_description_text.insert("1.0", "Edited description.")
                matches_screen._on_add_or_save_segment()

                updated = models.get_segment(app.conn, segment_id)
                assert updated["description"] == "Edited description."
                updated_participants = {p["wrestler_id"] for p in models.get_segment_participants(app.conn, segment_id)}
                assert updated_participants == {wa, wb}
                assert len(models.get_segments_for_show(app.conn, show_id)) == 1, \
                    "editing must update in place, not create a second segment"

                assert matches_screen.editing_segment_id is None
                assert matches_screen.segment_save_button["text"] == "Add Segment"

                matches_screen.tree.selection_set(f"segment-{segment_id}")
                matches_screen._on_card_select(None)
                assert matches_screen.editing_segment_id == segment_id
                matches_screen._on_new_segment()
                assert matches_screen.editing_segment_id is None
                assert matches_screen.segment_description_text.get("1.0", "end").strip() == ""

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Segment-edit UI check passed.")


def run_match_manager_ui_check():
    """Attaching a manager to a match through the real booking form
    round-trips via get_match_managers, shows up in the card's Detail
    column, and never appears in that manager's own match history or
    affects winner/tag validation."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "match_manager_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Manager Match A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Manager Match B", role="wrestler")
                manager_id = models.create_wrestler(app.conn, ring_name="Ringside Manager", role="manager")
                show_id = models.create_show(app.conn, name="Manager Match Show", show_date="2026-05-03")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(wa))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(wb))
                matches_screen._on_participant_row_selected(row_b)
                matches_screen.winner_combo.current(0)
                matches_screen._on_winner_selected()
                matches_screen.finish_var.set("pinfall")

                mgr_idx = next(i for i, (_label, wid) in enumerate(matches_screen._manager_options)
                               if wid == manager_id)
                matches_screen.manager_add_combo.current(mgr_idx)
                matches_screen._on_add_manager()
                assert matches_screen.match_manager_ids == [manager_id]

                matches_screen._on_book_or_save_match()

                booked = models.list_matches_for_show(app.conn, show_id)
                assert len(booked) == 1
                match_id = booked[0]["match_id"]

                managers = models.get_match_managers(app.conn, match_id)
                assert [m["wrestler_id"] for m in managers] == [manager_id]

                card = models.get_show_card(app.conn, show_id)
                match_entry = next(e for e in card if e["kind"] == "match")
                assert match_entry["managers"] == "Ringside Manager"

                # The manager never competed -- no match history, no
                # effect on the already-recorded winner.
                assert models.get_match_history(app.conn, manager_id) == []
                assert booked[0]["winner_id"] == wa

                # Editing the match and removing the manager persists too.
                matches_screen.tree.selection_set(f"match-{match_id}")
                matches_screen._on_card_select(None)
                assert matches_screen.match_manager_ids == [manager_id]
                matches_screen.manager_list.selection_set(0)
                matches_screen._on_remove_manager()
                assert matches_screen.match_manager_ids == []
                matches_screen._on_book_or_save_match()
                assert models.get_match_managers(app.conn, match_id) == []

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Match-manager UI check passed.")


def run_weighted_rng_match_check():
    """Switching to weighted_rng mode locks the result fields; Roll Match
    fills them from a real resolve_match() call and Book Match commits
    exactly that preview -- resolution_mode == "weighted_rng" in the DB,
    matching what was shown, not a fresh re-roll."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "weighted_rng_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                strong = models.create_wrestler(app.conn, ring_name="Weighted Strong", role="wrestler",
                                                 strength=100, technique=100, striking=100,
                                                 brawling=100, aerial=100, psychology=100)
                weak = models.create_wrestler(app.conn, ring_name="Weighted Weak", role="wrestler",
                                               strength=1, technique=1, striking=1,
                                               brawling=1, aerial=1, psychology=1)
                show_id = models.create_show(app.conn, name="Weighted Show", show_date="2026-05-04")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(strong))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(weak))
                matches_screen._on_participant_row_selected(row_b)

                matches_screen._set_resolution_mode("weighted_rng")
                assert str(matches_screen.winner_combo["state"]) == "disabled"
                assert str(matches_screen.duration_entry["state"]) == "disabled"

                matches_screen._on_roll_match()
                assert matches_screen._last_weighted_result is not None
                assert matches_screen.winner_wrestler_id in (strong, weak)
                assert matches_screen.finish_var.get()
                assert matches_screen.duration_var.get()

                rolled = matches_screen._last_weighted_result
                matches_screen._on_book_or_save_match()

                booked = models.list_matches_for_show(app.conn, show_id)
                assert len(booked) == 1
                assert booked[0]["resolution_mode"] == "weighted_rng"
                assert booked[0]["winner_id"] == rolled.winner_id
                assert booked[0]["finish"] == rolled.finish
                assert booked[0]["duration_min"] == rolled.duration_min

                # Booking resets the panel back to manual mode.
                assert matches_screen.mode_var.get() == "manual"
                assert matches_screen._last_weighted_result is None

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Weighted-rng match check passed.")


def run_weighted_rng_tag_match_check():
    """A 2-on-1 handicap tag match resolved via weighted_rng still books
    correctly through the real form: every participant's team lands, and
    winner_id is the winning team's first member (the same convention
    manual tag booking already relies on)."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "weighted_rng_tag_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="WRNG Tag A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="WRNG Tag B", role="wrestler")
                wc = models.create_wrestler(app.conn, ring_name="WRNG Tag C", role="wrestler")
                show_id = models.create_show(app.conn, name="WRNG Tag Show", show_date="2026-05-05")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)
                matches_screen._add_participant_row()

                matches_screen.match_type_var.set("tag")

                assignments = [(wa, "A"), (wb, "A"), (wc, "B")]
                for row, (wid, team) in zip(matches_screen.participant_rows, assignments):
                    row["combo"].current(row["options_ids"].index(wid))
                    matches_screen._on_participant_row_selected(row)
                    row["team_var"].set(team)
                matches_screen._refresh_winner_options()

                matches_screen._set_resolution_mode("weighted_rng")
                matches_screen._on_roll_match()

                assert matches_screen._last_weighted_result.winner_id in (wa, wc), \
                    "winner_id must be a team's first member (wa for Team A, wc for Team B)"

                matches_screen._on_book_or_save_match()

                booked = models.list_matches_for_show(app.conn, show_id)
                assert len(booked) == 1
                match_id = booked[0]["match_id"]
                team_by_id = {p["wrestler_id"]: p["team"] for p in models.get_match_participants(app.conn, match_id)}
                assert team_by_id == {wa: "A", wb: "A", wc: "B"}
                assert booked[0]["winner_id"] in (wa, wc)
                assert booked[0]["resolution_mode"] == "weighted_rng"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Weighted-rng tag-match check passed.")


def run_weighted_rng_stale_roll_check():
    """Changing the lineup after rolling, but before booking, must
    invalidate the preview -- Book Match should refuse (via the mocked
    showerror) rather than commit a roll that no longer matches who's
    actually in the match."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "weighted_rng_stale_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        errors = []
        with patch("tkinter.messagebox.showerror", side_effect=lambda title, msg: errors.append((title, msg))), \
             patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Stale A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Stale B", role="wrestler")
                wc = models.create_wrestler(app.conn, ring_name="Stale C", role="wrestler")
                show_id = models.create_show(app.conn, name="Stale Roll Show", show_date="2026-05-06")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(wa))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(wb))
                matches_screen._on_participant_row_selected(row_b)

                matches_screen._set_resolution_mode("weighted_rng")
                matches_screen._on_roll_match()
                assert matches_screen._last_weighted_result is not None

                # Swap participant B out for C -- the roll is now stale.
                row_b["combo"].current(row_b["options_ids"].index(wc))
                matches_screen._on_participant_row_selected(row_b)
                assert matches_screen._last_weighted_result is None, \
                    "changing the lineup should have invalidated the previous roll"

                matches_screen._on_book_or_save_match()
                assert any("roll again" in title.lower() for title, _msg in errors), errors
                assert models.list_matches_for_show(app.conn, show_id) == [], \
                    "a stale roll must not be committed"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Weighted-rng stale-roll check passed.")


def run_feud_quick_edit_check():
    """Opening "Edit Feud" from the Card tab -- match panel and segment
    panel both -- lets you rename/re-angle a feud without leaving the Card
    tab, without wiping whatever's mid-flight in the booking/segment
    panel, and both staging Listboxes re-render the renamed feud's text
    in place (same feud staged on both panels) rather than collapsing to
    (none)."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "feud_quick_edit_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Feud Edit A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Feud Edit B", role="wrestler")
                feud_id = models.create_feud(app.conn, name="Original Feud Name")
                models.add_feud_participant(app.conn, feud_id, wa)
                models.add_feud_participant(app.conn, feud_id, wb)
                show_id = models.create_show(app.conn, name="Feud Edit Show", show_date="2026-06-01")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                # Leave a partial match in progress -- one participant
                # picked, not booked.
                row_a = matches_screen.participant_rows[0]
                row_a["combo"].current(row_a["options_ids"].index(wa))
                matches_screen._on_participant_row_selected(row_a)

                # Stage the feud on the match panel via the add-combo.
                feud_idx = matches_screen.match_feud_add_combo["values"].index("Original Feud Name")
                matches_screen.match_feud_add_combo.current(feud_idx)
                matches_screen._on_add_match_feud()
                assert matches_screen.match_feud_ids == [feud_id]
                assert matches_screen.match_feuds_list.get(0) == "Original Feud Name"

                # Stage the same feud on the segment panel too.
                seg_feud_idx = matches_screen.segment_feud_add_combo["values"].index("Original Feud Name")
                matches_screen.segment_feud_add_combo.current(seg_feud_idx)
                matches_screen._on_add_segment_feud()
                assert matches_screen.segment_feud_ids == [feud_id]
                assert matches_screen.segment_feuds_list.get(0) == "Original Feud Name"

                # Edit it from the match panel's staged-list selection.
                matches_screen.match_feuds_list.selection_set(0)
                matches_screen._on_edit_match_feud()

                from screens.feud_quick_edit_dialog import FeudQuickEditDialog
                dialog = FeudQuickEditDialog(app, app.conn, feud_id, on_committed=matches_screen._refresh_feud_options)
                dialog.name_var.set("Renamed Feud")
                dialog._on_save()

                # The in-progress booking survives.
                assert matches_screen.participant_rows[0]["wrestler_id"] == wa
                # Both staging Listboxes re-render the renamed feud by id.
                assert matches_screen.match_feuds_list.get(0) == "Renamed Feud"
                assert matches_screen.segment_feuds_list.get(0) == "Renamed Feud"
                assert models.get_feud(app.conn, feud_id)["name"] == "Renamed Feud"

                # Edit it again from the segment panel's staged-list selection.
                matches_screen.segment_feuds_list.selection_set(0)
                matches_screen._on_edit_segment_feud()

                dialog2 = FeudQuickEditDialog(app, app.conn, feud_id, on_committed=matches_screen._refresh_feud_options)
                dialog2.name_var.set("Renamed Again")
                dialog2._on_save()
                assert matches_screen.match_feuds_list.get(0) == "Renamed Again"
                assert matches_screen.segment_feuds_list.get(0) == "Renamed Again"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Feud quick-edit check passed.")


def run_tag_team_autofill_and_booking_check():
    """Picking a named tag team for Team A auto-fills its members into
    participant rows; booking stamps tag_team_id onto those rows; and
    editing that match afterward re-selects the team without re-running
    autofill against the team's (possibly since-changed) current roster."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "tag_team_autofill_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Autofill A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Autofill B", role="wrestler")
                wc = models.create_wrestler(app.conn, ring_name="Autofill Solo", role="wrestler")
                team_id = models.create_tag_team(app.conn, name="The Autofillers")
                models.add_tag_team_member(app.conn, team_id, wa)
                models.add_tag_team_member(app.conn, team_id, wb)
                show_id = models.create_show(app.conn, name="Autofill Show", show_date="2026-06-02")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                matches_screen.match_type_var.set("tag")
                matches_screen._on_match_type_change()
                assert matches_screen.tag_team_row.grid_info(), "tag_team_row should be gridded for a tag match"

                team_idx = matches_screen.team_a_tag_team_combo["values"].index("The Autofillers")
                matches_screen.team_a_tag_team_combo.current(team_idx)
                matches_screen._apply_tag_team_autofill(
                    matches_screen.team_a_tag_team_combo, matches_screen._team_a_tag_team_options, "A"
                )

                team_a_wids = {row["wrestler_id"] for row in matches_screen.participant_rows if row["team_var"].get() == "A"}
                assert team_a_wids == {wa, wb}, team_a_wids

                # Third participant on Team B, no named team.
                matches_screen._add_participant_row()
                empty_row = next(r for r in matches_screen.participant_rows if r["wrestler_id"] is None)
                empty_row["combo"].current(empty_row["options_ids"].index(wc))
                matches_screen._on_participant_row_selected(empty_row)
                empty_row["team_var"].set("B")
                matches_screen._refresh_winner_options()

                team_a_idx = next(i for i, label in enumerate(matches_screen.winner_combo["values"])
                                   if label.startswith("Team A "))
                matches_screen.winner_combo.current(team_a_idx)
                matches_screen._on_winner_selected()
                matches_screen.finish_var.set("pinfall")
                matches_screen._on_book_or_save_match()

                booked = models.list_matches_for_show(app.conn, show_id)
                assert len(booked) == 1
                match_id = booked[0]["match_id"]
                stamped = {p["wrestler_id"]: p["tag_team_id"] for p in models.get_match_participants(app.conn, match_id)}
                assert stamped[wa] == team_id and stamped[wb] == team_id
                assert stamped[wc] is None

                # Roster changes after the fact -- b leaves the team.
                models.remove_tag_team_member(app.conn, team_id, wb)

                matches_screen.tree.selection_set(f"match-{match_id}")
                matches_screen._on_card_select(None)

                # Edit-load must show what was actually booked (both a and
                # b), not re-run autofill against the team's current
                # (b-less) membership.
                loaded_wids = {row["wrestler_id"] for row in matches_screen.participant_rows}
                assert {wa, wb, wc} <= loaded_wids, loaded_wids
                selected_team_idx = matches_screen.team_a_tag_team_combo.current()
                assert matches_screen._team_a_tag_team_options[selected_team_idx - 1][1] == team_id

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Tag-team autofill/booking check passed.")


def run_weighted_rng_odds_label_check():
    """The odds label shows/hides with mode, uses the friendly
    RESOLUTION_MODES label (never the raw "weighted_rng" string), and
    names both participants."""
    from resolution import RESOLUTION_MODES

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "odds_label_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                strong = models.create_wrestler(app.conn, ring_name="Odds Strong", role="wrestler", strength=100)
                weak = models.create_wrestler(app.conn, ring_name="Odds Weak", role="wrestler", strength=1)
                show_id = models.create_show(app.conn, name="Odds Show", show_date="2026-06-03")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                assert matches_screen.odds_label["text"] == ""

                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(strong))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(weak))
                matches_screen._on_participant_row_selected(row_b)

                assert matches_screen.odds_label["text"] == "", "no odds while still in manual mode"

                matches_screen._set_resolution_mode("weighted_rng")
                text = matches_screen.odds_label["text"]
                assert text.startswith(f"{RESOLUTION_MODES['weighted_rng']} odds:"), text
                assert "weighted_rng" not in text, "must use the friendly label, not the raw key"
                assert "Odds Strong" in text and "Odds Weak" in text, text

                matches_screen._set_resolution_mode("manual")
                assert matches_screen.odds_label["text"] == ""

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Weighted-rng odds-label check passed.")


def run_weighted_rng_title_staleness_check():
    """Selecting a title after rolling invalidates the preview the same
    way changing participants already does -- title status affects the
    finish-type distribution, so a roll made without it shouldn't quietly
    ride along into a title match."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "title_staleness_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        errors = []
        with patch("tkinter.messagebox.showerror", side_effect=lambda title, msg: errors.append((title, msg))), \
             patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Title Stale A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Title Stale B", role="wrestler")
                models.create_title(app.conn, name="Staleness Title")
                show_id = models.create_show(app.conn, name="Title Staleness Show", show_date="2026-06-04")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(wa))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(wb))
                matches_screen._on_participant_row_selected(row_b)

                matches_screen._set_resolution_mode("weighted_rng")
                matches_screen._on_roll_match()
                assert matches_screen._last_weighted_result is not None

                title_idx = matches_screen.title_combo["values"].index("Staleness Title")
                matches_screen.title_combo.current(title_idx)
                matches_screen._refresh_winner_options()  # simulates the <<ComboboxSelected>> binding

                assert matches_screen._last_weighted_result is None, \
                    "selecting a title after rolling should have invalidated the previous roll"

                matches_screen._on_book_or_save_match()
                assert any("roll again" in title.lower() for title, _msg in errors), errors
                assert models.list_matches_for_show(app.conn, show_id) == [], \
                    "a title-stale roll must not be committed"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Weighted-rng title-staleness check passed.")


def run_tag_team_picker_layout_check():
    """Team A and Team B's tag-team pickers must each sit in their own
    stacked sub-row, not packed side-by-side in one wide row -- that was
    the actual cause of Team B's combo running off the edge of the
    clamped-width scrollable panel with no horizontal scrollbar to reach
    it. A regression back to one shared wide row is exactly what this
    checks for."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "tag_team_layout_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                matches_screen = app.matches_tab
                matches_screen.match_type_var.set("tag")
                matches_screen._on_match_type_change()

                assert matches_screen.team_a_tag_team_combo.master is not matches_screen.team_b_tag_team_combo.master, \
                    "Team A and Team B pickers must live in separate sub-rows, not one shared wide row"
                assert matches_screen.team_a_tag_team_combo.master.master is matches_screen.tag_team_row
                assert matches_screen.team_b_tag_team_combo.master.master is matches_screen.tag_team_row

                # Both independently selectable/readable regardless of layout.
                matches_screen.team_a_tag_team_combo["values"] = ["(none)", "Team X"]
                matches_screen.team_b_tag_team_combo["values"] = ["(none)", "Team Y"]
                matches_screen.team_a_tag_team_combo.current(1)
                matches_screen.team_b_tag_team_combo.current(1)
                assert matches_screen.team_a_tag_team_var.get() == "Team X"
                assert matches_screen.team_b_tag_team_var.get() == "Team Y"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Tag-team picker layout check passed.")


def run_segment_team_facts_check():
    """_segment_team_facts() includes a tag team only when its *entire*
    membership is staged for the segment -- a partial subset doesn't
    count, an exact match does, and extra unrelated participants don't
    break it."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "segment_team_facts_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Segment Team A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Segment Team B", role="wrestler")
                wc = models.create_wrestler(app.conn, ring_name="Segment Solo", role="wrestler")
                team_id = models.create_tag_team(app.conn, name="The Segment Duo", backstory="Bonded backstage.")
                models.add_tag_team_member(app.conn, team_id, wa)
                models.add_tag_team_member(app.conn, team_id, wb)
                show_id = models.create_show(app.conn, name="Segment Team Show", show_date="2026-06-05")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                matches_screen.segment_participant_ids = [wa]
                assert matches_screen._segment_team_facts() == [], \
                    "a partial subset of the team shouldn't count as represented"

                matches_screen.segment_participant_ids = [wa, wb]
                assert matches_screen._segment_team_facts() == [
                    {"name": "The Segment Duo", "backstory": "Bonded backstage."}
                ]

                matches_screen.segment_participant_ids = [wa, wb, wc]
                assert matches_screen._segment_team_facts() == [
                    {"name": "The Segment Duo", "backstory": "Bonded backstage."}
                ], "an extra unrelated participant shouldn't break an otherwise fully-represented team"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Segment team-facts check passed.")


def run_show_overview_ui_check():
    """Generate + Save Overview through the real Shows screen: the
    generated text lands in the text box, persists via update_show, and
    reloads correctly when re-selecting the show."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "show_overview_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Overview A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Overview B", role="wrestler")
                show_id = models.create_show(app.conn, name="Overview Show", show_date="2026-06-06")
                models.record_match(
                    app.conn, show_id=show_id, participants=[{"wrestler_id": wa}, {"wrestler_id": wb}],
                    winner_id=wa, finish="pinfall",
                )

                shows_screen = app.shows_tab
                shows_screen.refresh()
                shows_screen.tree.selection_set(str(show_id))
                shows_screen._on_select(None)
                assert shows_screen.overview_text.get("1.0", "end").strip() == ""

                import config
                from providers import PROVIDERS
                config.save_provider_settings(app.conn, "anthropic", "fake-key", "claude-sonnet-5")
                anthropic_provider = PROVIDERS["anthropic"]

                with patch.object(anthropic_provider, "complete",
                                  return_value='{"overview": "A statement win for Overview A."}'):
                    shows_screen._on_generate_overview()

                assert shows_screen.overview_text.get("1.0", "end").strip() == "A statement win for Overview A."

                shows_screen._on_save_overview()
                assert models.get_show(app.conn, show_id)["overview"] == "A statement win for Overview A."

                # Clear the in-memory text, reselect the show, confirm it reloads from the db.
                shows_screen.overview_text.delete("1.0", "end")
                shows_screen._on_select(None)
                assert shows_screen.overview_text.get("1.0", "end").strip() == "A statement win for Overview A."

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Show-overview UI check passed.")


def run_tag_team_backstory_ui_check():
    """Generate + Save a tag team backstory through the real Tag Teams
    screen widgets -- the generated text lands in the text box and
    persists via models.get_tag_team."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "tag_team_backstory_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Backstory Member A", role="wrestler",
                                             gimmick="Masked crusader", alignment="face")
                wb = models.create_wrestler(app.conn, ring_name="Backstory Member B", role="wrestler",
                                             gimmick="Cold industrialist", alignment="heel")

                tag_teams_screen = app.tag_teams_tab
                tag_teams_screen.name_var.set("The Odd Couple")
                tag_teams_screen._on_save()
                team_id = tag_teams_screen.selected_id
                assert team_id is not None

                models.add_tag_team_member(app.conn, team_id, wa)
                models.add_tag_team_member(app.conn, team_id, wb)
                tag_teams_screen._refresh_member_list()

                import config
                from providers import PROVIDERS
                config.save_provider_settings(app.conn, "anthropic", "fake-key", "claude-sonnet-5")
                anthropic_provider = PROVIDERS["anthropic"]

                with patch.object(anthropic_provider, "complete",
                                  return_value='{"backstory": "Forged in a tag team tournament."}'):
                    tag_teams_screen._on_suggest_backstory()

                assert tag_teams_screen.backstory_text.get("1.0", "end").strip() == "Forged in a tag team tournament."

                tag_teams_screen._on_save()
                assert models.get_tag_team(app.conn, team_id)["backstory"] == "Forged in a tag team tournament."

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Tag-team backstory UI check passed.")


def run_card_review_tag_team_detection_check():
    """A generated tag match whose participants include a real named
    team's entire membership plus one extra wrestler, with the extra
    wrestler's name sandwiched between the team's two members (so naive
    first-half/second-half alternation would split the real team across
    sides): on commit, exactly the team's two members get this team's
    tag_team_id stamped on the same side, the extra wrestler lands on the
    other side with no tag_team_id."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "card_review_tag_detect_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Detect Team A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Detect Team B", role="wrestler")
                wc = models.create_wrestler(app.conn, ring_name="Detect Solo", role="wrestler")
                team_id = models.create_tag_team(app.conn, name="The Detectors")
                models.add_tag_team_member(app.conn, team_id, wa)
                models.add_tag_team_member(app.conn, team_id, wb)
                show_id = models.create_show(app.conn, name="Detect Show", show_date="2026-08-01")

                import config
                from providers import PROVIDERS
                config.save_provider_settings(app.conn, "anthropic", "fake-key", "claude-sonnet-5")
                anthropic_provider = PROVIDERS["anthropic"]

                import json as json_module
                # Extra wrestler's name sandwiched between the real team's
                # two members -- defeats naive alternation, not detection.
                canned = json_module.dumps({"card": [
                    {"kind": "match",
                     "participants": ["Detect Team A", "Detect Solo", "Detect Team B"],
                     "match_type": "tag", "title": None, "feuds": [],
                     "winner": "Detect Team A", "finish": "pinfall"},
                ]})

                from screens.card_review_dialog import CardReviewDialog
                with patch.object(anthropic_provider, "complete", return_value=canned):
                    dialog = CardReviewDialog(app, app.conn, show_id)
                assert len(dialog.items) == 1

                dialog._on_add_selected()

                booked = models.list_matches_for_show(app.conn, show_id)
                assert len(booked) == 1
                match_id = booked[0]["match_id"]
                participants = models.get_match_participants(app.conn, match_id)
                by_id = {p["wrestler_id"]: p for p in participants}

                assert by_id[wa]["tag_team_id"] == team_id
                assert by_id[wb]["tag_team_id"] == team_id
                assert by_id[wa]["team"] == by_id[wb]["team"], \
                    "the real team's members must land on the same side despite the sandwiched extra"
                assert by_id[wc]["tag_team_id"] is None
                assert by_id[wc]["team"] != by_id[wa]["team"]

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Card-review tag-team detection check passed.")


def run_leaderboard_smoke_check():
    """LeaderboardDialog opens against known wrestler/team records and
    sorts each section by win% then total matches, descending -- and its
    Match type/Show filter combos actually narrow both sections' numbers
    when driven through the real widgets."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "leaderboard_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Leaderboard Ace", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Leaderboard Scrub", role="wrestler")
                brand1_id = models.create_brand(app.conn, name="Leaderboard Brand 1")
                brand2_id = models.create_brand(app.conn, name="Leaderboard Brand 2")
                show_id = models.create_show(
                    app.conn, name="Leaderboard Show", show_date="2026-08-02", brand_id=brand1_id
                )
                show2_id = models.create_show(
                    app.conn, name="Leaderboard Show 2", show_date="2026-08-09", brand_id=brand2_id
                )

                # Ace wins both singles matches on show 1; Scrub loses both.
                models.record_match(
                    app.conn, show_id=show_id, match_type="singles",
                    participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
                    winner_id=wa, finish="pinfall",
                )
                models.record_match(
                    app.conn, show_id=show_id, match_type="singles",
                    participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
                    winner_id=wa, finish="submission",
                )
                # Ace loses a singles match on show 2.
                models.record_match(
                    app.conn, show_id=show2_id, match_type="singles",
                    participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
                    winner_id=wb, finish="pinfall",
                )
                # Ace wins a tag match on show 1 -- not singles.
                models.record_match(
                    app.conn, show_id=show_id, match_type="tag",
                    participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
                    winner_id=wa, finish="pinfall",
                )

                from screens.leaderboard_dialog import LeaderboardDialog
                dialog = LeaderboardDialog(app, app.conn)

                rows = [dialog.wrestler_tree.item(iid)["values"] for iid in dialog.wrestler_tree.get_children()]
                names_in_order = [r[0] for r in rows]
                assert names_in_order.index("Leaderboard Ace") < names_in_order.index("Leaderboard Scrub"), \
                    "the undefeated wrestler should be sorted above the winless one"
                ace_row = next(r for r in rows if r[0] == "Leaderboard Ace")
                assert ace_row[1] == 3 and ace_row[2] == 1 and ace_row[3] == "75%"

                # Filter to match_type="singles" -- drops the tag win.
                type_idx = dialog.match_type_filter_combo["values"].index("singles")
                dialog.match_type_filter_combo.current(type_idx)
                dialog._load()
                rows = {r[0]: r for r in
                        (dialog.wrestler_tree.item(iid)["values"] for iid in dialog.wrestler_tree.get_children())}
                assert tuple(rows["Leaderboard Ace"][1:3]) == (2, 1)

                # Also filter to show 1 only -- drops show 2's loss too.
                show_label = next(label for label, sid in [
                    (f"{s['name']} ({s['show_date']})", s["show_id"]) for s in models.list_shows(app.conn)
                ] if sid == show_id)
                show_idx = dialog.show_filter_combo["values"].index(show_label)
                dialog.show_filter_combo.current(show_idx)
                dialog._load()
                rows = {r[0]: r for r in
                        (dialog.wrestler_tree.item(iid)["values"] for iid in dialog.wrestler_tree.get_children())}
                assert tuple(rows["Leaderboard Ace"][1:3]) == (2, 0), \
                    "singles + show 1 filter should leave just Ace's two show-1 singles wins"

                # Clear match type/show, filter to Brand 2 only -- just show 2's loss.
                dialog.match_type_filter_combo.current(0)
                dialog.show_filter_combo.current(0)
                brand_idx = dialog.brand_filter_combo["values"].index("Leaderboard Brand 2")
                dialog.brand_filter_combo.current(brand_idx)
                dialog._load()
                rows = {r[0]: r for r in
                        (dialog.wrestler_tree.item(iid)["values"] for iid in dialog.wrestler_tree.get_children())}
                assert tuple(rows["Leaderboard Ace"][1:3]) == (0, 1), \
                    "Brand 2 filter should leave just Ace's show-2 loss"

                # Clear all filters back to "(all)" -- full record returns.
                dialog.brand_filter_combo.current(0)
                dialog._load()
                rows = {r[0]: r for r in
                        (dialog.wrestler_tree.item(iid)["values"] for iid in dialog.wrestler_tree.get_children())}
                assert tuple(rows["Leaderboard Ace"][1:3]) == (3, 1)

                dialog.destroy()
                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Leaderboard smoke check passed.")


def run_results_export_round_trip_check():
    """The Shows tab's Export Results handler, with the save dialog mocked
    to a real temp path, writes a file whose content matches
    results_export.format_show_results's own output."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "results_export_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Export UI A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Export UI B", role="wrestler")
                show_id = models.create_show(app.conn, name="Export UI Show", show_date="2026-08-03")
                models.update_show(app.conn, show_id, overview="A clean, decisive night.")
                models.record_match(
                    app.conn, show_id=show_id, match_type="singles",
                    participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
                    winner_id=wa, finish="pinfall",
                )

                shows_screen = app.shows_tab
                shows_screen.refresh()
                shows_screen.selected_id = show_id

                out_path = Path(tmp) / "exported.md"
                with patch("tkinter.filedialog.asksaveasfilename", return_value=str(out_path)):
                    shows_screen._on_export_results()

                assert out_path.exists(), "Export Results must write the file when a save path is chosen"
                written = out_path.read_text(encoding="utf-8")

                import results_export
                show = models.get_show(app.conn, show_id)
                card = models.get_show_card(app.conn, show_id)
                expected = results_export.format_show_results(dict(show, brand_name=None), card)
                assert written == expected

                # Cancel (empty path) must no-op, not raise or overwrite.
                with patch("tkinter.filedialog.asksaveasfilename", return_value=""):
                    shows_screen._on_export_results()

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Results-export round-trip check passed.")


def run_add_to_feud_file_check():
    """The Card tab's "Feud File" combo+button: for a match attached to
    two feuds, picking one and clicking "Add to Feud File" abridges the
    match's recap via the real (mocked) provider and appends a dated
    entry to just that feud's notes -- the other attached feud's notes
    are left untouched."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "feud_file_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Feud File A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Feud File B", role="wrestler")
                feud1_id = models.create_feud(app.conn, name="Feud File Story 1")
                feud2_id = models.create_feud(app.conn, name="Feud File Story 2")
                show_id = models.create_show(app.conn, name="Feud File Show", show_date="2026-09-01")
                match_id = models.record_match(
                    app.conn, show_id=show_id, match_type="singles",
                    participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
                    winner_id=wa, finish="pinfall", feud_ids=[feud1_id, feud2_id],
                )
                models.update_match_recap(app.conn, match_id, "A grueling back-and-forth that A won.")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)
                matches_screen.tree.selection_set(f"match-{match_id}")
                matches_screen._on_card_select(None)

                assert {name for name, _id in matches_screen._feud_file_options} == \
                    {"Feud File Story 1", "Feud File Story 2"}

                feud1_idx = list(matches_screen.feud_file_combo["values"]).index("Feud File Story 1")
                matches_screen.feud_file_combo.current(feud1_idx)

                import config
                from providers import PROVIDERS
                config.save_provider_settings(app.conn, "anthropic", "fake-key", "claude-sonnet-5")
                anthropic_provider = PROVIDERS["anthropic"]

                with patch.object(anthropic_provider, "complete",
                                   return_value='{"entry": "A defeated B in a hard-fought contest."}'):
                    matches_screen._on_add_to_feud_file()

                feud1_notes = models.get_feud(app.conn, feud1_id)["notes"]
                assert feud1_notes is not None and "A defeated B in a hard-fought contest." in feud1_notes
                assert "2026-09-01" in feud1_notes

                feud2_notes = models.get_feud(app.conn, feud2_id)["notes"]
                assert not feud2_notes, "the feud that wasn't picked in the combo must be untouched"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Add-to-feud-file check passed.")


def run_summarize_feud_history_check():
    """The Feuds tab's "Summarize History" button: gathers every match/
    segment actually attached to the feud, calls the real (mocked)
    provider, and the resulting summary lands in Notes under its own
    marker block -- pre-existing manual notes above it survive, and a
    second click replaces the block instead of stacking a duplicate."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "feud_summarize_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                wa = models.create_wrestler(app.conn, ring_name="Summary A", role="wrestler")
                wb = models.create_wrestler(app.conn, ring_name="Summary B", role="wrestler")
                show_id = models.create_show(app.conn, name="Summary Show", show_date="2026-09-08")

                feuds_screen = app.feuds_tab
                feuds_screen.name_var.set("Summary Storyline")
                feuds_screen._on_save()
                feud_id = feuds_screen.selected_id
                assert feud_id is not None

                models.add_feud_participant(app.conn, feud_id, wa)
                models.add_feud_participant(app.conn, feud_id, wb)
                feuds_screen.refresh()

                feuds_screen.notes_text.delete("1.0", "end")
                feuds_screen.notes_text.insert("1.0", "Manual note: keep this around.")
                feuds_screen._on_save()

                # With no history attached yet, the button must refuse.
                feuds_screen._on_summarize_history()
                assert models.get_feud(app.conn, feud_id)["notes"] == "Manual note: keep this around."

                models.record_match(
                    app.conn, show_id=show_id, match_type="singles",
                    participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
                    winner_id=wa, finish="pinfall", feud_ids=[feud_id],
                )

                import config
                from providers import PROVIDERS
                config.save_provider_settings(app.conn, "anthropic", "fake-key", "claude-sonnet-5")
                anthropic_provider = PROVIDERS["anthropic"]

                with patch.object(anthropic_provider, "complete",
                                   return_value='{"summary": "A started strong with a clean win."}'):
                    feuds_screen._on_summarize_history()

                notes = feuds_screen.notes_text.get("1.0", "end").strip()
                assert "Manual note: keep this around." in notes
                assert "History summary:" in notes
                assert "A started strong with a clean win." in notes

                # A second click replaces the summary block, not stacks it.
                with patch.object(anthropic_provider, "complete",
                                   return_value='{"summary": "The rivalry escalated further."}'):
                    feuds_screen._on_summarize_history()
                notes = feuds_screen.notes_text.get("1.0", "end").strip()
                assert notes.count("History summary:") == 1
                assert "The rivalry escalated further." in notes
                assert "A started strong with a clean win." not in notes
                assert "Manual note: keep this around." in notes

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Summarize-feud-history check passed.")


def run_no_contest_booking_check():
    """A no_contest books with no winner at all, and lands in the DB as
    winner_id NULL so get_wrestler_record counts it toward neither side.
    The booking guard used to reject a None winner outright ("Winner must
    be one of the selected participants"), which made a weighted_rng-rolled
    no_contest unbookable and a manual one impossible to enter. Any other
    finish with no winner must still be refused."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "no_contest_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        errors = []
        with patch("tkinter.messagebox.showerror", side_effect=lambda t, m: errors.append((t, m))), \
             patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                a = models.create_wrestler(app.conn, ring_name="No Contest A", role="wrestler")
                b = models.create_wrestler(app.conn, ring_name="No Contest B", role="wrestler")
                show_id = models.create_show(app.conn, name="No Contest Show", show_date="2026-06-01")

                matches_screen = app.matches_tab
                matches_screen.refresh()
                matches_screen.select_show(show_id)

                row_a, row_b = matches_screen.participant_rows[0], matches_screen.participant_rows[1]
                row_a["combo"].current(row_a["options_ids"].index(a))
                matches_screen._on_participant_row_selected(row_a)
                row_b["combo"].current(row_b["options_ids"].index(b))
                matches_screen._on_participant_row_selected(row_b)

                # A None winner on a decisive finish is still a real error.
                matches_screen._select_winner_for_wrestler(None)
                assert matches_screen.winner_wrestler_id is None
                assert matches_screen.winner_combo.get() == "", \
                    "clearing the winner must empty the combo, not leave a stale pick visible"
                matches_screen.finish_var.set("pinfall")
                matches_screen._on_book_or_save_match()
                assert models.list_matches_for_show(app.conn, show_id) == [], \
                    "a pinfall with no winner must not book"
                assert errors and "No winner" in errors[-1][0], errors

                # The same empty winner on a no_contest books fine.
                matches_screen._select_winner_for_wrestler(None)
                matches_screen.finish_var.set("no_contest")
                matches_screen._on_book_or_save_match()

                booked = models.list_matches_for_show(app.conn, show_id)
                assert len(booked) == 1, f"expected the no_contest to book, got {len(booked)} matches"
                assert booked[0]["finish"] == "no_contest"
                assert booked[0]["winner_id"] is None, \
                    f"a no_contest must store a NULL winner, got {booked[0]['winner_id']}"

                # Neither wrestler gains a win or a loss from it.
                for wrestler_id in (a, b):
                    record = models.get_wrestler_record(app.conn, wrestler_id)
                    assert record == {"wins": 0, "losses": 0, "total": 0}, \
                        f"a no_contest must not move a record, got {record}"

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("No-contest booking check passed.")


def run_wikilink_grounding_roster_ui_check():
    """End to end through the real Roster screen: a [[Name]] reference to
    an already-created manager, typed into the Creative Direction field,
    actually grounds the real (mocked) generation call in that manager's
    true stored gimmick/backstory -- not an invented one."""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "wikilink_roster_test.db"
        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path

        with patch("tkinter.messagebox.showerror"), patch("tkinter.messagebox.showinfo"), \
             patch("tkinter.messagebox.askyesno", return_value=True):
            try:
                app = App()
                models.create_wrestler(
                    app.conn, ring_name="Jim Cornette", role="manager", alignment="heel",
                    gimmick="Fast-talking Southern mouthpiece",
                    backstory="A lifelong carny with a tennis racket.",
                )

                roster = app.roster_tab
                roster.refresh()
                roster._on_new()
                roster.vars["ring_name"].set("New Guy")
                roster.direction_var.set("Managed by [[Jim Cornette]]")

                import config
                from providers import PROVIDERS
                config.save_provider_settings(app.conn, "anthropic", "fake-key", "claude-sonnet-5")
                anthropic_provider = PROVIDERS["anthropic"]

                captured_systems = []

                def _capture_and_respond(opts):
                    captured_systems.append(opts.system)
                    return '{"backstory": "b", "gimmick": "g", "entrance": "e"}'

                with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
                    roster._on_generate()

                assert captured_systems, "generation was never called"
                system = captured_systems[0]
                assert "Fast-talking Southern mouthpiece" in system, \
                    "the manager's real gimmick never reached the prompt through the real UI widgets"
                assert "A lifelong carny with a tennis racket." in system

                app.conn.close()
                app.destroy()
            finally:
                db.DEFAULT_DB_PATH = original_default

    print("Wikilink grounding roster UI check passed.")


if __name__ == "__main__":
    run()
    run_title_validation_check()
    run_defense_history_check()
    run_duplicate_name_check()
    run_delete_titled_wrestler_check()
    run_brand_date_suggestion_check()
    run_unified_card_order_check()
    run_ai_match_suggestion_check()
    run_role_filtering_check()
    run_title_edit_check()
    run_card_review_dialog_check()
    run_tag_match_check()
    run_match_edit_ui_check()
    run_match_delete_with_title_warning_check()
    run_move_selected_ui_check()
    run_match_history_dialog_check()
    run_finisher_dropdown_check()
    run_segment_edit_ui_check()
    run_match_manager_ui_check()
    run_weighted_rng_match_check()
    run_weighted_rng_tag_match_check()
    run_weighted_rng_stale_roll_check()
    run_feud_quick_edit_check()
    run_tag_team_autofill_and_booking_check()
    run_weighted_rng_odds_label_check()
    run_weighted_rng_title_staleness_check()
    run_tag_team_picker_layout_check()
    run_segment_team_facts_check()
    run_show_overview_ui_check()
    run_tag_team_backstory_ui_check()
    run_card_review_weighted_rng_check()
    run_card_review_tag_team_detection_check()
    run_leaderboard_smoke_check()
    run_results_export_round_trip_check()
    run_add_to_feud_file_check()
    run_summarize_feud_history_check()
    run_wikilink_grounding_roster_ui_check()
    run_no_contest_booking_check()
