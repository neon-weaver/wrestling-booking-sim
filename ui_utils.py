"""
ui_utils.py
───────────
Small shared helpers used across screens/*.py.

parse_optional_int(): screens call this instead of bare int(...) so a bad
value (blank Spinbox, stray text) raises a clear, labeled ValueError the
caller can show in a message box, instead of an uncaught exception
aborting the button callback silently.

make_scrollable(): a panel with more form rows than a fixed-height window
can show needs to scroll, or its bottom controls become genuinely
unreachable (this bit the roster tab for real once already -- see
screens/roster.py's history). Any screen whose content might grow taller
than the window should use this rather than packing rows directly into a
plain Frame.
"""

import tkinter as tk
from tkinter import ttk


def parse_optional_int(raw: str, label: str) -> int | None:
    raw = raw.strip()
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f'{label} must be a whole number, got "{raw}".')


def make_scrollable(parent: tk.Widget) -> tuple[ttk.Frame, ttk.Frame]:
    """Returns (container, inner). Pack/grid `container` where the
    scrollable area should live, then build content into `inner` as if it
    were a plain Frame -- it scrolls automatically once it's taller than
    the container. Handles both Windows/macOS (<MouseWheel>) and Linux/X11
    (<Button-4>/<Button-5>) wheel events, active only while the pointer is
    over this canvas."""
    container = ttk.Frame(parent)
    canvas = tk.Canvas(container, highlightthickness=0)
    vscroll = ttk.Scrollbar(container, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=vscroll.set)
    canvas.pack(side="left", fill="both", expand=True)
    vscroll.pack(side="right", fill="y")

    inner = ttk.Frame(canvas)
    window_id = canvas.create_window((0, 0), window=inner, anchor="nw")

    def _on_inner_configure(event):
        canvas.configure(scrollregion=canvas.bbox("all"))

    def _on_canvas_configure(event):
        canvas.itemconfig(window_id, width=event.width)

    inner.bind("<Configure>", _on_inner_configure)
    canvas.bind("<Configure>", _on_canvas_configure)

    def _on_mousewheel(e):
        canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")

    def _on_wheel_up(_e):
        canvas.yview_scroll(-1, "units")

    def _on_wheel_down(_e):
        canvas.yview_scroll(1, "units")

    def _bind_wheel(_event):
        canvas.bind_all("<MouseWheel>", _on_mousewheel)
        canvas.bind_all("<Button-4>", _on_wheel_up)
        canvas.bind_all("<Button-5>", _on_wheel_down)

    def _unbind_wheel(_event):
        canvas.unbind_all("<MouseWheel>")
        canvas.unbind_all("<Button-4>")
        canvas.unbind_all("<Button-5>")

    canvas.bind("<Enter>", _bind_wheel)
    canvas.bind("<Leave>", _unbind_wheel)

    return container, inner
