"""
tests/test_resolution.py
──────────────────────────
resolve_match() manual-mode behavior, plus real coverage of the
weighted_rng resolver: determinism via rng_seed, the squared win curve
and compute_win_probabilities, tag-match team aggregation, style-driven
finish selection, title-match decisiveness, finisher_move defaulting,
mismatch-driven duration bounds, the winning side's fall-scorer roll, and
the no-winner contract for a no_contest.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import finishers
import resolution
from resolution import resolve_match, compute_win_probabilities, RESOLUTION_MODES


def run():
    participants = [{"wrestler_id": 1}, {"wrestler_id": 2}]

    result = resolve_match(
        participants, mode="manual",
        manual_choice={"winner_id": 1, "finish": "pinfall", "finisher_move": "Vanguard Slam"},
    )
    assert result.winner_id == 1
    assert result.finish == "pinfall"
    assert result.finisher_move == "Vanguard Slam"
    assert result.resolution_mode == "manual"

    try:
        resolve_match(participants, mode="manual")
        raise AssertionError("expected ValueError when manual_choice is missing")
    except ValueError:
        pass

    try:
        resolve_match(participants, mode="bogus_mode")
        raise AssertionError("expected ValueError for an unknown mode")
    except ValueError:
        pass

    assert "manual" in RESOLUTION_MODES and "weighted_rng" in RESOLUTION_MODES

    print("All resolution checks passed.")


def run_weighted_rng_determinism_check():
    """The same rng_seed must reproduce an identical MatchResult -- the
    whole point of the rng_seed param existing, and what makes the rest of
    this file's assertions reproducible instead of flaky."""
    participants = [{"wrestler_id": 1, "strength": 80, "finisher_name": "A-Bomb"},
                     {"wrestler_id": 2, "strength": 40}]
    results = [resolve_match(participants, mode="weighted_rng", rng_seed=42) for _ in range(5)]
    first = results[0]
    for r in results[1:]:
        assert (r.winner_id, r.finish, r.finisher_move, r.duration_min) == \
               (first.winner_id, first.finish, first.finisher_move, first.duration_min)
    assert first.resolution_mode == "weighted_rng"

    print("Weighted-rng determinism check passed.")


def run_win_curve_squaring_check():
    """compute_win_probabilities squares each side's power before
    weighting -- a 100-vs-70 differential (all 6 competitive stats equal
    to those values) should land close to a 2-to-1 favorite (100^2:70^2 =
    10000:4900 = 67.1%:32.9%), not the ~58.8%:41.2% a linear model gives."""
    strong = {"wrestler_id": 1, "strength": 100, "technique": 100, "striking": 100,
              "brawling": 100, "aerial": 100, "psychology": 100}
    mid = {"wrestler_id": 2, "strength": 70, "technique": 70, "striking": 70,
           "brawling": 70, "aerial": 70, "psychology": 70}
    sides = compute_win_probabilities([strong, mid])
    probs_by_id = {ids[0]: prob for _team, ids, prob in sides}
    assert abs(probs_by_id[1] - 0.671) < 0.01, probs_by_id
    assert abs(probs_by_id[2] - 0.329) < 0.01, probs_by_id

    squash = compute_win_probabilities([strong, {"wrestler_id": 2, "strength": 1, "technique": 1,
                                                   "striking": 1, "brawling": 1, "aerial": 1, "psychology": 1}])
    squash_probs = {ids[0]: prob for _team, ids, prob in squash}
    assert squash_probs[1] > 0.999, "a 100-vs-1 squash should stay a near-total squash"

    print("Win-curve squaring check passed.")


def run_compute_win_probabilities_shape_check():
    """Probabilities always sum to 1 -- singles, an uneven tag split, and
    a team-less free-for-all -- and the actual roll's winner distribution
    over a seed sweep tracks what compute_win_probabilities reports."""
    singles = [{"wrestler_id": 1, "strength": 70}, {"wrestler_id": 2, "strength": 40}]
    assert abs(sum(prob for *_r, prob in compute_win_probabilities(singles)) - 1.0) < 1e-9

    tag = [{"wrestler_id": 1, "team": "A", "strength": 60}, {"wrestler_id": 2, "team": "A", "strength": 60},
           {"wrestler_id": 3, "team": "B", "strength": 60}]
    sides = compute_win_probabilities(tag)
    assert len(sides) == 2
    assert abs(sum(prob for *_r, prob in sides) - 1.0) < 1e-9

    ffa = [{"wrestler_id": 1, "strength": 50}, {"wrestler_id": 2, "strength": 50}, {"wrestler_id": 3, "strength": 50}]
    ffa_sides = compute_win_probabilities(ffa)
    assert len(ffa_sides) == 3
    assert abs(sum(prob for *_r, prob in ffa_sides) - 1.0) < 1e-9

    expected = {ids[0]: prob for _team, ids, prob in compute_win_probabilities(singles)}
    wins = {1: 0, 2: 0}
    decisive = 0
    for seed in range(400):
        result = resolve_match(singles, mode="weighted_rng", rng_seed=seed)
        if result.winner_id is None:
            # A rolled no_contest credits nobody, so it isn't evidence
            # either way about the side-selection weighting this is
            # measuring -- compare against the decisive rolls only.
            continue
        decisive += 1
        wins[result.winner_id] += 1
    observed = wins[1] / decisive
    assert abs(observed - expected[1]) < 0.08, f"expected ~{expected[1]:.2f}, observed {observed:.2f}"

    print("compute_win_probabilities shape check passed.")


def run_weighted_rng_win_probability_check():
    """A participant maxed on every competitive stat should win a clear
    supermajority against one minimized on every competitive stat, across
    a seed sweep -- not "always" (it's still a weighted roll), but not
    anywhere near 50/50 either. Equal stats should land roughly even."""
    strong = {"wrestler_id": 1, "strength": 100, "technique": 100, "striking": 100,
              "brawling": 100, "aerial": 100, "psychology": 100}
    weak = {"wrestler_id": 2, "strength": 1, "technique": 1, "striking": 1,
            "brawling": 1, "aerial": 1, "psychology": 1}

    strong_wins = sum(
        1 for seed in range(200)
        if resolve_match([strong, weak], mode="weighted_rng", rng_seed=seed).winner_id == 1
    )
    assert strong_wins > 160, f"expected a clear supermajority, strong won {strong_wins}/200"

    even_a = {"wrestler_id": 1, "strength": 50, "technique": 50, "striking": 50,
              "brawling": 50, "aerial": 50, "psychology": 50}
    even_b = {"wrestler_id": 2, "strength": 50, "technique": 50, "striking": 50,
              "brawling": 50, "aerial": 50, "psychology": 50}
    a_wins = sum(
        1 for seed in range(200)
        if resolve_match([even_a, even_b], mode="weighted_rng", rng_seed=seed).winner_id == 1
    )
    assert 70 < a_wins < 130, f"expected a roughly even split, A won {a_wins}/200"

    print("Weighted-rng win-probability check passed.")


def run_weighted_rng_tag_team_check():
    """A 2-on-1 handicap team should win more often than the lone
    opponent (sum, not average, so headcount matters -- unchanged by
    squaring, since equal-stat teammates keep the same 2:1 ratio either
    way), and winner_id must always be that team's first member in row
    order -- the existing convention every other tag-related code path
    relies on."""
    team_a = [
        {"wrestler_id": 1, "team": "A", "strength": 60, "technique": 60, "striking": 60,
         "brawling": 60, "aerial": 60, "psychology": 60},
        {"wrestler_id": 2, "team": "A", "strength": 60, "technique": 60, "striking": 60,
         "brawling": 60, "aerial": 60, "psychology": 60},
    ]
    team_b = [{"wrestler_id": 3, "team": "B", "strength": 60, "technique": 60, "striking": 60,
               "brawling": 60, "aerial": 60, "psychology": 60}]
    participants = team_a + team_b

    a_wins = 0
    decisive = 0
    for seed in range(200):
        result = resolve_match(participants, mode="weighted_rng", rng_seed=seed)
        if result.winner_id is None:
            # A rolled no_contest credits no side at all -- see
            # run_no_contest_has_no_winner_check. Not evidence about the
            # handicap weighting this is measuring.
            continue
        decisive += 1
        assert result.winner_id in (1, 3), f"unexpected winner_id {result.winner_id}"
        if result.winner_id == 1:
            a_wins += 1
        else:
            assert result.winner_id != 2, "winner_id must be the winning team's first member, not the second"
    assert a_wins / decisive > 0.6, \
        f"expected the 2-on-1 team to win more often, team A won {a_wins}/{decisive} decisive rolls"

    print("Weighted-rng tag-team check passed.")


def run_style_driven_finish_check():
    """High technique (and a hold-type finisher) leans the finish toward
    submission; high brawling leans it toward DQ/countout -- both as
    seed-sweep tendencies, not exact pins."""
    weak = {"wrestler_id": 2, "strength": 1, "technique": 1, "striking": 1,
            "brawling": 1, "aerial": 1, "psychology": 1}

    high_technique_holder = {"wrestler_id": 1, "strength": 100, "technique": 100, "striking": 100,
                              "brawling": 100, "aerial": 100, "psychology": 100,
                              "finisher_name": "Sharpshooter"}
    low_technique_striker = {"wrestler_id": 1, "strength": 100, "technique": 0, "striking": 100,
                              "brawling": 100, "aerial": 100, "psychology": 100,
                              "finisher_name": "Big Boot"}

    def _submission_rate(winner_dict):
        subs = sum(
            1 for seed in range(300)
            if resolve_match([winner_dict, weak], mode="weighted_rng", rng_seed=seed).finish == "submission"
        )
        return subs / 300

    high_rate = _submission_rate(high_technique_holder)
    low_rate = _submission_rate(low_technique_striker)
    assert high_rate > low_rate + 0.1, f"expected technique+hold to raise submission rate: {high_rate} vs {low_rate}"

    high_brawler = {"wrestler_id": 1, "strength": 100, "technique": 50, "striking": 100,
                     "brawling": 100, "aerial": 100, "psychology": 100}
    low_brawler = {"wrestler_id": 1, "strength": 100, "technique": 50, "striking": 100,
                    "brawling": 0, "aerial": 100, "psychology": 100}

    def _non_decision_rate(winner_dict):
        count = sum(
            1 for seed in range(300)
            if resolve_match([winner_dict, weak], mode="weighted_rng", rng_seed=seed).finish in ("DQ", "countout")
        )
        return count / 300

    assert _non_decision_rate(high_brawler) > _non_decision_rate(low_brawler), \
        "expected higher brawling to raise the DQ/countout rate"

    print("Style-driven finish check passed.")


def run_no_finisher_on_countout_or_no_contest_check():
    """No finisher_move on a countout or no-contest; DQ keeps one."""
    participants = [{"wrestler_id": 1, "strength": 80, "brawling": 90, "finisher_name": "Lariat"},
                     {"wrestler_id": 2, "strength": 30}]
    saw_dq = False
    for seed in range(500):
        result = resolve_match(participants, mode="weighted_rng", rng_seed=seed)
        if result.finish in ("countout", "no_contest"):
            assert result.finisher_move is None, \
                f"expected no finisher_move on {result.finish}, got {result.finisher_move!r}"
        elif result.finish == "DQ":
            saw_dq = True
            assert result.finisher_move is not None, "DQ should still keep a finisher_move"
    assert saw_dq, "expected at least one DQ across 500 seeds to actually exercise that branch"

    print("No-finisher-on-countout/no-contest check passed.")


def run_title_match_decisiveness_check():
    """Title matches should roll non-decisions (DQ/countout/no_contest)
    far less often than a non-title match with the same participants."""
    participants = [{"wrestler_id": 1, "strength": 60, "technique": 50, "brawling": 50},
                     {"wrestler_id": 2, "strength": 40, "technique": 50, "brawling": 50}]

    def _non_decision_rate(is_title):
        count = sum(
            1 for seed in range(300)
            if resolve_match(participants, mode="weighted_rng", rng_seed=seed,
                              is_title_match=is_title).finish in ("DQ", "countout", "no_contest")
        )
        return count / 300

    non_title_rate = _non_decision_rate(False)
    title_rate = _non_decision_rate(True)
    assert title_rate < 0.08, f"expected a title match's non-decision rate well under 8%, got {title_rate:.0%}"
    assert title_rate < non_title_rate, (title_rate, non_title_rate)

    print("Title-match decisiveness check passed.")


def run_weighted_rng_finisher_and_duration_check():
    """finisher_move defaults to the winner's own finisher_name when set,
    otherwise falls back to a COMMON_FINISHERS entry (unless the finish
    itself excludes a finisher); duration_min always falls within the
    stamina/mismatch-derived bounds."""
    with_finisher = [
        {"wrestler_id": 1, "strength": 100, "technique": 100, "striking": 100, "brawling": 100,
         "aerial": 100, "psychology": 100, "finisher_name": "Vanguard Slam"},
        {"wrestler_id": 2, "strength": 1, "technique": 1, "striking": 1, "brawling": 1,
         "aerial": 1, "psychology": 1},
    ]
    for seed in range(20):
        result = resolve_match(with_finisher, mode="weighted_rng", rng_seed=seed)
        if result.finish in ("countout", "no_contest"):
            assert result.finisher_move is None
        else:
            assert result.finisher_move == "Vanguard Slam"

    without_finisher = [{"wrestler_id": 1, "strength": 100}, {"wrestler_id": 2, "strength": 1}]
    for seed in range(20):
        result = resolve_match(without_finisher, mode="weighted_rng", rng_seed=seed)
        if result.finish in ("countout", "no_contest"):
            assert result.finisher_move is None
        else:
            assert result.finisher_move in finishers.COMMON_FINISHERS

    low_stamina = [{"wrestler_id": 1, "stamina": 0}, {"wrestler_id": 2, "stamina": 0}]
    high_stamina = [{"wrestler_id": 1, "stamina": 100}, {"wrestler_id": 2, "stamina": 100}]
    for seed in range(30):
        low_result = resolve_match(low_stamina, mode="weighted_rng", rng_seed=seed)
        assert 4 <= low_result.duration_min <= 12, low_result.duration_min
        high_result = resolve_match(high_stamina, mode="weighted_rng", rng_seed=seed)
        assert 10 <= high_result.duration_min <= 30, high_result.duration_min

    print("Weighted-rng finisher/duration check passed.")


def run_mismatch_duration_check():
    """A big power gap pulls duration toward the tight squash window
    regardless of stamina; an even, high-stamina match keeps the wider
    stamina-driven window; an intermediate mismatch lands strictly
    between the two extremes' bounds."""
    squash = [{"wrestler_id": 1, "strength": 100, "technique": 100, "striking": 100,
               "brawling": 100, "aerial": 100, "psychology": 100, "stamina": 100},
              {"wrestler_id": 2, "strength": 1, "technique": 1, "striking": 1,
               "brawling": 1, "aerial": 1, "psychology": 1, "stamina": 100}]
    for seed in range(30):
        result = resolve_match(squash, mode="weighted_rng", rng_seed=seed)
        assert 6 <= result.duration_min <= 10, result.duration_min

    even_main_event = [{"wrestler_id": 1, "strength": 90, "technique": 90, "striking": 90,
                         "brawling": 90, "aerial": 90, "psychology": 90, "stamina": 100},
                        {"wrestler_id": 2, "strength": 90, "technique": 90, "striking": 90,
                         "brawling": 90, "aerial": 90, "psychology": 90, "stamina": 100}]
    for seed in range(30):
        result = resolve_match(even_main_event, mode="weighted_rng", rng_seed=seed)
        assert 10 <= result.duration_min <= 30, result.duration_min

    intermediate = [{"wrestler_id": 1, "strength": 90, "technique": 90, "striking": 90,
                      "brawling": 90, "aerial": 90, "psychology": 90, "stamina": 100},
                     {"wrestler_id": 2, "strength": 50, "technique": 50, "striking": 50,
                      "brawling": 50, "aerial": 50, "psychology": 50, "stamina": 100}]
    for seed in range(30):
        result = resolve_match(intermediate, mode="weighted_rng", rng_seed=seed)
        assert 6 <= result.duration_min <= 30, result.duration_min

    print("Mismatch-duration check passed.")


def run_tag_team_fall_scorer_check():
    """Who scores the fall is rolled among the winning side, separately
    from winner_id (which stays the side's first member by convention --
    see run_weighted_rng_tag_team_check). Stress-run across many seeds
    rather than trusting one pass: the bug this guards against was total
    (the second member's finisher appeared in 0 of 3000 rolls) yet
    invisible to every single-roll assertion."""
    participants = [
        {"wrestler_id": 1, "team": "A", "finisher_name": "Alpha Bomb"},
        {"wrestler_id": 2, "team": "A", "finisher_name": "Beta Drop"},
        {"wrestler_id": 3, "team": "B", "finisher_name": "Gamma Slam"},
        {"wrestler_id": 4, "team": "B", "finisher_name": "Delta Lock"},
    ]
    seen_finishers = set()
    for seed in range(600):
        result = resolve_match(participants, mode="weighted_rng", rng_seed=seed)
        assert result.winner_id in (1, 3, None), \
            f"winner_id must stay the winning side's first member (or None), got {result.winner_id}"
        if result.finisher_move is not None:
            seen_finishers.add(result.finisher_move)

    for move in ("Alpha Bomb", "Beta Drop", "Gamma Slam", "Delta Lock"):
        assert move in seen_finishers, \
            f"{move!r} never scored a fall across 600 seeds -- a tag partner is locked out"

    # The partner's fighting style must actually reach the finish-type
    # weighting, not just their finisher name. Two submission specialists
    # should submit more often than one paired with a pure brawler.
    def _submission_rate(team_a):
        team_b = [
            {"wrestler_id": 3, "team": "B", "strength": 20, "technique": 20, "striking": 20,
             "brawling": 20, "aerial": 20, "psychology": 20},
            {"wrestler_id": 4, "team": "B", "strength": 20, "technique": 20, "striking": 20,
             "brawling": 20, "aerial": 20, "psychology": 20},
        ]
        subs = sum(
            1 for seed in range(600)
            if resolve_match(team_a + team_b, mode="weighted_rng", rng_seed=seed).finish == "submission"
        )
        return subs / 600

    specialist = {"wrestler_id": 1, "team": "A", "strength": 60, "technique": 100, "striking": 60,
                   "brawling": 10, "aerial": 60, "psychology": 60, "finisher_name": "Sharpshooter"}
    second_specialist = {"wrestler_id": 2, "team": "A", "strength": 60, "technique": 100, "striking": 60,
                          "brawling": 10, "aerial": 60, "psychology": 60, "finisher_name": "Crossface"}
    brawler_partner = {"wrestler_id": 2, "team": "A", "strength": 60, "technique": 10, "striking": 60,
                        "brawling": 100, "aerial": 60, "psychology": 60, "finisher_name": "Lariat"}

    both_specialists = _submission_rate([specialist, second_specialist])
    mixed = _submission_rate([specialist, brawler_partner])
    assert both_specialists > mixed + 0.05, \
        f"a tag partner's style should reach the finish weighting: {both_specialists} vs {mixed}"

    print("Tag-team fall-scorer check passed.")


def run_no_contest_has_no_winner_check():
    """A rolled no_contest must carry no winner. models.get_wrestler_record
    and get_tag_team_record both document a NULL winner_id as counting
    toward neither a win nor a loss, so returning one anyway booked a
    phantom win and loss into every record and leaderboard query. Every
    other finish (countout included -- someone legitimately won that one)
    must still name a winner."""
    participants = [
        {"wrestler_id": 1, "strength": 60, "technique": 50, "striking": 50,
         "brawling": 90, "aerial": 50, "psychology": 50, "finisher_name": "Lariat"},
        {"wrestler_id": 2, "strength": 55, "technique": 50, "striking": 50,
         "brawling": 85, "aerial": 50, "psychology": 50, "finisher_name": "Spear"},
    ]
    saw_no_contest = False
    saw_countout = False
    for seed in range(1500):
        result = resolve_match(participants, mode="weighted_rng", rng_seed=seed)
        if result.finish == "no_contest":
            saw_no_contest = True
            assert result.winner_id is None, \
                f"no_contest must have no winner, got winner_id={result.winner_id}"
        else:
            assert result.winner_id in (1, 2), \
                f"{result.finish} must still name a winner, got {result.winner_id}"
            if result.finish == "countout":
                saw_countout = True
    assert saw_no_contest, "expected at least one no_contest across 1500 seeds to exercise the branch"
    assert saw_countout, "expected at least one countout to confirm it still keeps its winner"

    print("No-contest-has-no-winner check passed.")


def run_finish_weights_guard_check():
    """resolution.py deliberately doesn't import screens/matches.py (domain
    logic shouldn't depend on UI), so _FINISH_WEIGHTS duplicates its
    FINISHES list by hand -- this guard catches the two drifting apart."""
    from screens.matches import FINISHES

    assert set(resolution._FINISH_WEIGHTS.keys()) == set(FINISHES), \
        f"_FINISH_WEIGHTS {sorted(resolution._FINISH_WEIGHTS)} vs FINISHES {sorted(FINISHES)}"

    print("Finish-weights guard check passed.")


if __name__ == "__main__":
    run()
    run_weighted_rng_determinism_check()
    run_win_curve_squaring_check()
    run_compute_win_probabilities_shape_check()
    run_weighted_rng_win_probability_check()
    run_weighted_rng_tag_team_check()
    run_tag_team_fall_scorer_check()
    run_no_contest_has_no_winner_check()
    run_style_driven_finish_check()
    run_no_finisher_on_countout_or_no_contest_check()
    run_title_match_decisiveness_check()
    run_weighted_rng_finisher_and_duration_check()
    run_mismatch_duration_check()
    run_finish_weights_guard_check()
