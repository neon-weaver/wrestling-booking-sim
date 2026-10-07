"""
tests/test_gui_smoke.py
─────────────────────────
Constructs the real App() against a temp SQLite file and asserts every
screen builds without exception, then destroys the window without ever
calling mainloop(). Requires a usable display (DISPLAY set, or run under
xvfb-run); this is the Tkinter analog to tarot_gui.py's
SDL_VIDEODRIVER=dummy validation.
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db
from screens.app import App


def run():
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "smoke_test.db"

        original_default = db.DEFAULT_DB_PATH
        db.DEFAULT_DB_PATH = db_path
        try:
            app = App()
            for tab_attr in ["roster_tab", "shows_tab", "matches_tab",
                              "titles_tab", "feuds_tab", "tag_teams_tab", "settings_tab"]:
                assert hasattr(app, tab_attr), f"missing {tab_attr}"

            # Exercise each tab's refresh() the way a real tab-change would.
            for tab_attr in ["roster_tab", "shows_tab", "matches_tab",
                              "titles_tab", "feuds_tab", "tag_teams_tab", "settings_tab"]:
                getattr(app, tab_attr).refresh()

            app.conn.close()
            app.destroy()
        finally:
            db.DEFAULT_DB_PATH = original_default

    print("GUI smoke test passed: all screens constructed and refreshed without exception.")


if __name__ == "__main__":
    run()
