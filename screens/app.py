"""
screens/app.py
───────────────
Root window: one ttk.Notebook with seven tabs, one shared SQLite
connection. Every screen class gets a refresh() method, called on
tab-focus so, e.g., booking a match updates the roster's title column
without extra wiring.
"""

import tkinter as tk
from tkinter import ttk

import db
from screens import roster, matches, titles, feuds, shows, settings, tag_teams


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Wrestling Booking Simulator")
        self.geometry("1300x720")

        self.conn = db.get_connection()

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)

        self.roster_tab = roster.RosterScreen(self.notebook, self.conn)
        self.shows_tab = shows.ShowsScreen(self.notebook, self.conn, app=self)
        self.matches_tab = matches.MatchesScreen(self.notebook, self.conn)
        self.titles_tab = titles.TitlesScreen(self.notebook, self.conn)
        self.feuds_tab = feuds.FeudsScreen(self.notebook, self.conn)
        self.tag_teams_tab = tag_teams.TagTeamsScreen(self.notebook, self.conn)
        self.settings_tab = settings.SettingsScreen(self.notebook, self.conn)

        for tab, label in [
            (self.roster_tab, "Roster"),
            (self.shows_tab, "Shows"),
            (self.matches_tab, "Card"),
            (self.titles_tab, "Titles"),
            (self.feuds_tab, "Feuds"),
            (self.tag_teams_tab, "Tag Teams"),
            (self.settings_tab, "Settings"),
        ]:
            self.notebook.add(tab, text=label)

        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Tkinter's default Ctrl+A is emacs-style "move to line start," not
        # "select all" -- bind_class covers every Text/Entry app-wide
        # (including dialogs like CardReviewDialog/MatchHistoryDialog,
        # since it's interpreter-wide, not scoped to one window).
        def _select_all_text(event):
            event.widget.tag_add("sel", "1.0", "end-1c")
            return "break"

        def _select_all_entry(event):
            event.widget.selection_range(0, "end")
            return "break"

        self.bind_class("Text", "<Control-a>", _select_all_text)
        self.bind_class("TEntry", "<Control-a>", _select_all_entry)

    def _on_tab_changed(self, event):
        current = self.notebook.nametowidget(self.notebook.select())
        if hasattr(current, "refresh"):
            current.refresh()

    def show_matches_for(self, show_id: int):
        """Jump to the Matches tab pre-filtered to a given show."""
        self.matches_tab.select_show(show_id)
        self.notebook.select(self.matches_tab)

    def _on_close(self):
        self.conn.close()
        self.destroy()


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
