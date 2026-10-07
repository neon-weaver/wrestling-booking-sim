"""
tests/test_ui_utils.py
─────────────────────────
parse_optional_int(): blank -> None, valid digits -> int, anything else ->
a ValueError naming the field, instead of a bare int() crashing a callback.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ui_utils import parse_optional_int


def run():
    assert parse_optional_int("", "Duration") is None
    assert parse_optional_int("   ", "Duration") is None
    assert parse_optional_int("12", "Duration") == 12
    assert parse_optional_int(" 7 ", "Duration") == 7

    try:
        parse_optional_int("12 min", "Duration")
        raise AssertionError("expected ValueError for non-numeric input")
    except ValueError as e:
        assert "Duration" in str(e)

    try:
        parse_optional_int("abc", "Weight")
        raise AssertionError("expected ValueError for non-numeric input")
    except ValueError as e:
        assert "Weight" in str(e)

    print("All ui_utils checks passed.")


if __name__ == "__main__":
    run()
