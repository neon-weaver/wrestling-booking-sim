"""
card_guidance.py
──────────────────
Advisory-only estimate of how many matches and segments a show of a given
length typically carries. Not AI-generated and not enforced anywhere --
just a hand-written, industry-informed heuristic shown as a hint in the
New Show form. Anchors (roughly): a 3-hour weekly TV show ~ 5-7 matches +
4-6 segments (WWE Raw-shaped); a 2-hour show ~ 4-5 matches + 3-4 segments
(SmackDown/NXT/Dynamite-shaped); a 1-hour show ~ 2-3 matches + 1-2 segments.
PPVs/special events run longer matches with fewer promos; house shows are
almost all wrestling with little to no promo time.
"""

# (minutes per match, minutes per segment) by show type. House shows use a
# flat, near-zero segment count instead of a per-minute rate -- promos
# aren't really a house-show thing.
_RATES = {
    "weekly": (25, 30),
    "monthly": (25, 30),
    "special_event": (28, 45),
    "ppv": (28, 45),
    "houseshow": (20, None),
}


def suggest_card_size(duration_min: int, show_type: str) -> tuple[str, str]:
    """Returns (match_range_str, segment_range_str), e.g. ("4-5", "3-4")."""
    if duration_min is None or duration_min <= 0:
        return ("?", "?")

    match_rate, segment_rate = _RATES.get(show_type, _RATES["weekly"])

    match_estimate = max(1, round(duration_min / match_rate))
    match_range = f"{match_estimate}-{match_estimate + 1}"

    if segment_rate is None:
        segment_range = "0-1"
    else:
        segment_estimate = max(0, round(duration_min / segment_rate))
        segment_range = f"{segment_estimate}-{segment_estimate + 1}" if segment_estimate > 0 else "0-1"

    return (match_range, segment_range)
