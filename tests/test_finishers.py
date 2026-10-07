"""
tests/test_finishers.py
──────────────────────────
The finisher list is non-empty, has no duplicates, and random_finisher()
always returns one of its entries.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from finishers import COMMON_FINISHERS, random_finisher


def run():
    assert len(COMMON_FINISHERS) >= 20, f"expected at least 20 finishers, got {len(COMMON_FINISHERS)}"
    assert len(set(COMMON_FINISHERS)) == len(COMMON_FINISHERS), "duplicate entries in COMMON_FINISHERS"
    assert all(isinstance(f, str) and f.strip() for f in COMMON_FINISHERS), "blank/non-string entry found"

    for _ in range(50):
        assert random_finisher() in COMMON_FINISHERS

    print("All finisher checks passed.")


if __name__ == "__main__":
    run()
