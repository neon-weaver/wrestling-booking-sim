"""
main.py
────────
Entry point. Launches the Tkinter app; db.get_connection() creates the
schema on first run if wrestling_sim.db doesn't exist yet.
"""

from screens.app import main

if __name__ == "__main__":
    main()
