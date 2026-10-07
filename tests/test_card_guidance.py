"""
tests/test_card_guidance.py
──────────────────────────────
suggest_card_size(): a few hand-checked anchor points. This is an
advisory heuristic, not a precise formula, so checks assert reasonable
bounds rather than exact numbers.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from card_guidance import suggest_card_size


def _parse_range(range_str: str) -> tuple[int, int]:
    lo, hi = range_str.split("-")
    return int(lo), int(hi)


def run():
    # No duration -> no guidance, not a crash.
    assert suggest_card_size(0, "weekly") == ("?", "?")
    assert suggest_card_size(None, "weekly") == ("?", "?")

    # A 1-hour show: a handful of matches, one or two segments.
    matches, segments = suggest_card_size(60, "weekly")
    m_lo, m_hi = _parse_range(matches)
    assert 1 <= m_lo <= m_hi <= 4, matches

    # A 2-hour show: noticeably more matches than a 1-hour show.
    matches_2h, _ = suggest_card_size(120, "weekly")
    m2_lo, _ = _parse_range(matches_2h)
    assert m2_lo > m_lo, "a longer show should suggest at least as many matches as a shorter one"

    # A 3-hour show: more still.
    matches_3h, segments_3h = suggest_card_size(180, "weekly")
    m3_lo, _ = _parse_range(matches_3h)
    assert m3_lo > m2_lo

    # House shows: almost no segments regardless of length.
    _, house_segments = suggest_card_size(150, "houseshow")
    assert house_segments == "0-1"

    # PPVs run longer matches -- fewer matches per minute than a weekly TV show.
    ppv_matches, _ = suggest_card_size(180, "ppv")
    ppv_lo, _ = _parse_range(ppv_matches)
    assert ppv_lo <= m3_lo, "a PPV's longer matches should mean no more matches than a TV show of the same length"

    print("All card-guidance checks passed.")


if __name__ == "__main__":
    run()
