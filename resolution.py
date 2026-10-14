"""
resolution.py
─────────────
The one seam every match-booking flow calls through, regardless of how the
result was actually decided. "manual" -- the booker always picks the
winner/finish. "weighted_rng" rolls a winner/finish/finisher/duration from
each participant's stats; deliberately no import from screens/* here
(that's UI, this is domain logic), so _FINISH_WEIGHTS duplicates
screens/matches.py's FINISHES key set on purpose -- see
tests/test_resolution.py's guard assertion that keeps them in sync.
"""

import random
from dataclasses import dataclass
from typing import Literal

import finishers

ResolutionMode = Literal["manual", "weighted_rng"]

RESOLUTION_MODES: dict[str, str] = {
    "manual": "Manual (booker picks the winner)",
    "weighted_rng": "Stat-weighted RNG",
}

# Competitive stats only -- charisma is a promo/crowd stat, not a fighting
# one, and stamina drives duration instead of win probability. Sums to 1.0.
_WIN_STAT_WEIGHTS: dict[str, float] = {
    "strength": 0.20, "technique": 0.20, "striking": 0.15,
    "brawling": 0.15, "aerial": 0.15, "psychology": 0.15,
}
_FINISH_WEIGHTS: dict[str, int] = {
    "pinfall": 60, "submission": 25, "DQ": 8, "countout": 5, "no_contest": 2,
}
_DEFAULT_STAT = 50

# Winner's technique (and a hold-type finisher) lean the finish toward
# submission; winner's brawling leans it toward DQ/countout, a smaller
# nudge. Factor = 1.0 + (stat-50)/50 * span, so stat=100 -> 1+span,
# stat=0 -> 1-span, stat=50 -> unchanged.
_SUBMISSION_TECHNIQUE_SPAN = 0.6
_SUBMISSION_HOLD_BONUS = 0.5
_DQ_COUNTOUT_BRAWLING_SPAN = 0.3

# Title matches feel like "the dice broke the title" if a big chunk of
# rolls can't actually change the belt -- squeeze non-decisions down hard.
_TITLE_NON_DECISION_MULTIPLIER = 0.25

# A big enough power gap between sides pulls the match toward this tight
# window regardless of stamina -- a squash stays short even between two
# gassed-up giants.
_MISMATCH_SQUASH_WINDOW = (6, 10)


@dataclass
class MatchResult:
    # None for a no_contest -- nobody won, and the record layer
    # (models.get_wrestler_record/get_tag_team_record) documents a NULL
    # winner_id as counting toward neither a win nor a loss.
    winner_id: int | None
    finish: str
    finisher_move: str | None = None
    duration_min: int | None = None
    resolution_mode: str = "manual"


def _stat(participant: dict, name: str) -> int:
    # `participant.get(name) or _DEFAULT_STAT` would be wrong here -- an
    # explicit stat of 0 is falsy and would silently collapse to 50.
    value = participant.get(name)
    return _DEFAULT_STAT if value is None else value


def _power_score(participant: dict) -> float:
    return sum(weight * _stat(participant, stat) for stat, weight in _WIN_STAT_WEIGHTS.items())


def _side_groups(participants: list[dict]) -> list[tuple[str | None, list[dict]]]:
    """One entry per distinct team (in order of first appearance) if >=2
    teams are present among the participants; otherwise one entry per
    individual (singles/triple-threat/fatal-4-way). Shared by win-
    probability weighting and the duration mismatch calc -- one grouping,
    two different summaries of it."""
    teams: dict[str, list[dict]] = {}
    order: list[str] = []
    for p in participants:
        team = p.get("team")
        if team:
            if team not in teams:
                teams[team] = []
                order.append(team)
            teams[team].append(p)
    if len(teams) >= 2:
        return [(team, teams[team]) for team in order]
    return [(None, [p]) for p in participants]


def _side_power(members: list[dict]) -> float:
    """Sum of *squared* individual power scores -- steepens the win curve
    (a 100-vs-70 differential goes from a near coin flip to roughly a
    2-to-1 favorite) while keeping "more teammates helps" from the sum
    (not average): an equal-stat 2-on-1 handicap is still exactly 2:1,
    squaring only bites when stats within a match actually differ."""
    return sum(_power_score(p) ** 2 for p in members)


def compute_win_probabilities(participants: list[dict]) -> list[tuple[str | None, list[int], float]]:
    """Pure, deterministic (no RNG) -- the exact weighting
    _resolve_weighted_rng rolls against, exposed so a UI can preview odds
    before committing to a roll; the preview and the real roll can never
    drift apart since both call this. One tuple per side: (team letter or
    None, member wrestler_ids, win probability). Probabilities sum to 1."""
    sides = _side_groups(participants)
    powers = [_side_power(members) for _team, members in sides]
    total = sum(powers)
    if total <= 0:
        n = len(sides) or 1
        return [(team, [p["wrestler_id"] for p in members], 1.0 / n) for team, members in sides]
    return [(team, [p["wrestler_id"] for p in members], power / total)
            for (team, members), power in zip(sides, powers)]


def _finish_weights(winner: dict, is_title_match: bool) -> dict[str, float]:
    technique = _stat(winner, "technique")
    brawling = _stat(winner, "brawling")

    weights = dict(_FINISH_WEIGHTS)
    submission_factor = 1.0 + (technique - 50) / 50 * _SUBMISSION_TECHNIQUE_SPAN
    if winner.get("finisher_name") in finishers.HOLD_FINISHERS:
        submission_factor += _SUBMISSION_HOLD_BONUS
    weights["submission"] *= submission_factor

    dq_countout_factor = 1.0 + (brawling - 50) / 50 * _DQ_COUNTOUT_BRAWLING_SPAN
    weights["DQ"] *= dq_countout_factor
    weights["countout"] *= dq_countout_factor

    if is_title_match:
        for key in ("DQ", "countout", "no_contest"):
            weights[key] *= _TITLE_NON_DECISION_MULTIPLIER

    return weights


def _resolve_weighted_rng(participants: list[dict], rng_seed: int | None,
                           is_title_match: bool = False) -> MatchResult:
    rng = random.Random(rng_seed) if rng_seed is not None else random.Random()

    sides = compute_win_probabilities(participants)
    chosen_idx = rng.choices(range(len(sides)), weights=[prob for *_rest, prob in sides], k=1)[0]
    _winning_team, winning_ids, _prob = sides[chosen_idx]

    # winner_id stays the winning side's *first* member on purpose -- it's
    # a representative stand-in for the side, not a claim about who scored
    # the fall, and that convention is shared with manual tag booking
    # (screens/matches.py's _refresh_winner_options stores members[0] the
    # same way) and asserted by tests/test_resolution.py.
    winner = next(p for p in participants if p["wrestler_id"] == winning_ids[0])

    # Who actually *scores the fall* is a separate roll among the winning
    # side, weighted by power score. Deriving this from `winner` instead
    # (as this originally did) meant a tag team's second member could
    # never contribute: the finishing move was always the first member's
    # finisher, and only the first member's technique/brawling/hold-type
    # finisher ever shaped the finish type, so a submission specialist
    # tagging with a brawler read exactly like the brawler alone. In a
    # singles match the winning side has one member, so this is the same
    # person as `winner` and nothing changes.
    winning_id_set = set(winning_ids)
    winning_members = [p for p in participants if p["wrestler_id"] in winning_id_set]
    member_weights = [_power_score(p) for p in winning_members]
    if sum(member_weights) > 0:
        fall_scorer = rng.choices(winning_members, weights=member_weights, k=1)[0]
    else:
        # Every member rated 0 across the board -- all-zero weights are
        # something rng.choices rejects outright; fall back to an even pick.
        fall_scorer = rng.choice(winning_members)

    finish_weights = _finish_weights(fall_scorer, is_title_match)
    finish = rng.choices(list(finish_weights), weights=list(finish_weights.values()), k=1)[0]

    if finish in ("countout", "no_contest"):
        finisher_move = None
    else:
        finisher_move = fall_scorer.get("finisher_name") or rng.choice(finishers.COMMON_FINISHERS)

    avg_stamina = sum(_stat(p, "stamina") for p in participants) / len(participants)
    even_low = 4 + round(avg_stamina / 100 * 6)
    even_high = 12 + round(avg_stamina / 100 * 18)

    # Mismatch uses *unsquared* power -- "how lopsided is this on paper,"
    # a different question from the squared win curve above.
    side_avg_powers = [sum(_power_score(p) for p in members) / len(members)
                        for _team, members in _side_groups(participants)]
    mismatch = max(0.0, min(1.0, (max(side_avg_powers) - min(side_avg_powers)) / 99))
    squash_low, squash_high = _MISMATCH_SQUASH_WINDOW
    low = round(even_low + (squash_low - even_low) * mismatch)
    high = round(even_high + (squash_high - even_high) * mismatch)
    # Average of two draws (not one) biases toward the middle of the
    # window instead of a flat draw -- so "an even main event is twenty"
    # reads as a real center of gravity, not just one equally-likely
    # value among many from 10 to 30.
    duration_min = round((rng.randint(low, high) + rng.randint(low, high)) / 2)

    return MatchResult(
        # A no_contest clears the winner the same way it clears the
        # finisher above: the roll decided nobody won, so recording one
        # anyway would land a phantom win and loss in every record and
        # leaderboard query. countout keeps its winner -- someone
        # legitimately won that one.
        winner_id=None if finish == "no_contest" else winner["wrestler_id"],
        finish=finish, finisher_move=finisher_move,
        duration_min=duration_min, resolution_mode="weighted_rng",
    )


def resolve_match(participants: list[dict], mode: ResolutionMode = "manual", *,
                   manual_choice: dict | None = None,
                   rng_seed: int | None = None,
                   is_title_match: bool = False) -> MatchResult:
    """participants: list of {"wrestler_id": int, "team": str|None, ...stat
    fields if the caller includes them}. Unused by "manual"; the weighting
    input for "weighted_rng" (missing/None stats default to 50, so a bare
    {"wrestler_id": 1} degrades gracefully instead of crashing)."""
    if mode == "manual":
        if manual_choice is None:
            raise ValueError("manual mode requires manual_choice")
        return MatchResult(
            winner_id=manual_choice["winner_id"],
            finish=manual_choice["finish"],
            finisher_move=manual_choice.get("finisher_move"),
            duration_min=manual_choice.get("duration_min"),
            resolution_mode="manual",
        )
    elif mode == "weighted_rng":
        return _resolve_weighted_rng(participants, rng_seed, is_title_match=is_title_match)
    else:
        raise ValueError(f"unknown resolution mode: {mode}")
