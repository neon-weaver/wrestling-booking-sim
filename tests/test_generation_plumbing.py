"""
tests/test_generation_plumbing.py
────────────────────────────────────
generation._call_and_parse()'s retry/fence-stripping logic, tested by
monkeypatching provider.complete to return canned strings. No network
call, no API key needed.
"""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sqlite3
import db
import models
import generation
from providers import PROVIDERS


def run():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()

    anthropic_provider = PROVIDERS["anthropic"]

    # Plain JSON, no fences.
    with patch.object(anthropic_provider, "complete", return_value='{"backstory": "b", "gimmick": "g", "entrance": "e"}'):
        result = generation._call_and_parse(conn, "sys", "user", ["backstory", "gimmick", "entrance"],
                                             provider_id="anthropic")
        assert result["backstory"] == "b"

    # Markdown-fenced JSON.
    fenced = '```json\n{"backstory": "b2", "gimmick": "g2", "entrance": "e2"}\n```'
    with patch.object(anthropic_provider, "complete", return_value=fenced):
        result = generation._call_and_parse(conn, "sys", "user", ["backstory", "gimmick", "entrance"],
                                             provider_id="anthropic")
        assert result["backstory"] == "b2"

    # Garbage on first attempt, valid JSON on retry -- exercises the retry loop.
    responses = iter(["not json at all", '{"backstory": "b3", "gimmick": "g3", "entrance": "e3"}'])
    with patch.object(anthropic_provider, "complete", side_effect=lambda opts: next(responses)):
        result = generation._call_and_parse(conn, "sys", "user", ["backstory", "gimmick", "entrance"],
                                             provider_id="anthropic", retries=2)
        assert result["backstory"] == "b3"

    # Never-parseable output raises GenerationError instead of crashing.
    with patch.object(anthropic_provider, "complete", return_value="still not json"):
        try:
            generation._call_and_parse(conn, "sys", "user", ["backstory"], provider_id="anthropic", retries=1)
            raise AssertionError("expected GenerationError")
        except generation.GenerationError:
            pass

    # A provider-level failure (401, network error, HTTPError, etc.) must
    # surface as a GenerationError immediately, not the raw exception, and
    # must not be retried -- there's no point retrying a request exception
    # with the same bad key/network.
    call_count = {"n": 0}

    def _raise_auth_error(opts):
        call_count["n"] += 1
        raise RuntimeError("401 Unauthorized")

    with patch.object(anthropic_provider, "complete", side_effect=_raise_auth_error):
        try:
            generation._call_and_parse(conn, "sys", "user", ["backstory"], provider_id="anthropic", retries=2)
            raise AssertionError("expected GenerationError, not a raw exception")
        except generation.GenerationError as e:
            assert "401" in str(e)
        except RuntimeError:
            raise AssertionError("raw provider exception leaked out instead of being wrapped")
    assert call_count["n"] == 1, f"expected exactly one attempt, got {call_count['n']}"

    # Missing API key raises a clear GenerationError before any network call.
    conn.execute("DELETE FROM provider_settings WHERE provider_id = 'anthropic'")
    conn.commit()
    with patch.dict(os.environ, {}, clear=False):
        os.environ.pop("ANTHROPIC_API_KEY", None)
        try:
            generation._call_and_parse(conn, "sys", "user", ["backstory"], provider_id="anthropic")
            raise AssertionError("expected GenerationError for missing API key")
        except generation.GenerationError as e:
            assert "API key" in str(e)

    print("All generation-plumbing checks passed.")


def run_match_and_feud_generation_checks():
    """Canned-response checks for the three new match-generation functions
    and generate_feud_suggestion's new creative_direction param -- same
    plumbing as run(), just confirming each new contract's required_keys
    and prompt formatting actually work end to end."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    participants = [
        {"ring_name": "The Vanguard", "gimmick": "Masked crusader", "alignment": "face"},
        {"ring_name": "Iron Marrow", "gimmick": "Cold industrialist", "alignment": "heel"},
    ]

    with patch.object(anthropic_provider, "complete",
                       return_value='{"finisher_move": "Vanguard Slam", "duration_min": 14}'):
        flavor = generation.generate_match_flavor(conn, participants, creative_direction="high-flying hero")
        assert flavor["finisher_move"] == "Vanguard Slam"
        assert flavor["duration_min"] == 14

    with patch.object(anthropic_provider, "complete",
                       return_value='{"winner": "The Vanguard", "finish": "pinfall"}'):
        outcome = generation.generate_match_outcome(conn, participants)
        assert outcome["winner"] == "The Vanguard"
        assert outcome["finish"] == "pinfall"

    match_facts = {"participants": "The Vanguard vs Iron Marrow", "winner": "The Vanguard",
                   "finish": "pinfall", "finisher_move": "Vanguard Slam", "duration_min": 14}
    with patch.object(anthropic_provider, "complete",
                       return_value='{"recap": "A hard-fought contest that ended in a Vanguard Slam."}'):
        recap = generation.generate_match_recap(conn, match_facts)
        assert "Vanguard Slam" in recap["recap"]

    feud_wrestlers = [{"ring_name": "The Vanguard", "gimmick": "Masked crusader", "alignment": "face"},
                      {"ring_name": "Iron Marrow", "gimmick": "Cold industrialist", "alignment": "heel"}]
    with patch.object(anthropic_provider, "complete",
                       return_value='{"angle": "A clash of ideals.", "promo_beats": ["Confrontation", "Betrayal"]}'):
        suggestion = generation.generate_feud_suggestion(
            conn, feud_wrestlers, creative_direction="slow-burn grudge match"
        )
        assert suggestion["angle"] == "A clash of ideals."

    print("Match/feud generation checks passed.")


def run_card_generation_check():
    """generate_card_suggestion + resolve_card_suggestion: a canned
    response mixing a valid match, a match with a hallucinated participant
    (must be dropped entirely), and a segment with one valid and one
    hallucinated participant (the hallucinated one just drops out, the
    segment itself survives)."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    wrestler_a = models.create_wrestler(conn, ring_name="Real Wrestler A", role="wrestler")
    wrestler_b = models.create_wrestler(conn, ring_name="Real Wrestler B", role="wrestler")
    manager_id = models.create_wrestler(conn, ring_name="Real Manager", role="manager")
    title_id = models.create_title(conn, name="Real Title")
    models.award_title(conn, title_id=title_id, wrestler_id=wrestler_a, won_date="2026-01-01")

    canned = {
        "card": [
            {"kind": "match", "participants": ["Real Wrestler A", "Real Wrestler B"],
             "match_type": "singles", "title": "Real Title", "feud": None,
             "winner": "Real Wrestler A", "finish": "pinfall"},
            {"kind": "match", "participants": ["Real Wrestler A", "Hallucinated Wrestler"],
             "match_type": "singles", "title": None, "feud": None,
             "winner": "Real Wrestler A", "finish": "pinfall"},
            {"kind": "segment", "segment_type": "backstage_interview",
             "participants": ["Real Manager", "Hallucinated Person"], "feud": None,
             "description": "A heated interview."},
        ]
    }

    with patch.object(anthropic_provider, "complete", return_value=json.dumps(canned)):
        raw = generation.generate_card_suggestion(
            conn,
            roster_facts=[{"ring_name": "Real Wrestler A", "role": "wrestler", "gimmick": None, "alignment": "face"}],
            feud_facts=[], title_facts=[{"name": "Real Title", "current_holder": "Real Wrestler A"}],
            existing_card_summary="", target_guidance="roughly 1-2 matches and 1 segment",
            provider_id="anthropic",
        )

    resolved = generation.resolve_card_suggestion(conn, raw)
    assert len(resolved) == 2, f"expected the hallucinated-participant match to be dropped, got {len(resolved)} items"

    match_item = next(item for item in resolved if item["kind"] == "match")
    assert match_item["participant_ids"] == [wrestler_a, wrestler_b]
    assert match_item["title_id"] == title_id
    assert match_item["winner_id"] == wrestler_a

    segment_item = next(item for item in resolved if item["kind"] == "segment")
    assert segment_item["participant_ids"] == [manager_id], \
        "hallucinated segment participant should have been dropped, real one kept"

    print("Card generation check passed.")


def run_card_generation_tag_team_facts_check():
    """generate_card_suggestion's tag_team_facts param: existing named
    teams' names and members actually reach the system prompt, and
    omitting the param entirely (the pre-existing call shape) still
    renders a "(none)" block rather than erroring."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    tag_team_facts = [{"name": "The Circus Freaks", "members": ["The Vanguard", "Iron Marrow"]}]

    captured_systems = []

    def _capture_and_respond(opts):
        captured_systems.append(opts.system)
        return '{"card": []}'

    with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
        generation.generate_card_suggestion(
            conn, roster_facts=[], feud_facts=[], title_facts=[],
            existing_card_summary="", target_guidance="roughly 1 match",
            tag_team_facts=tag_team_facts, provider_id="anthropic",
        )
    assert any("The Circus Freaks" in s and "The Vanguard" in s and "Iron Marrow" in s
               for s in captured_systems), \
        "the existing tag team's name/members never reached the system prompt"

    # Existing callers that never pass tag_team_facts at all must still work.
    with patch.object(anthropic_provider, "complete", return_value='{"card": []}'):
        result = generation.generate_card_suggestion(
            conn, roster_facts=[], feud_facts=[], title_facts=[],
            existing_card_summary="", target_guidance="roughly 1 match",
            provider_id="anthropic",
        )
    assert result == {"card": []}

    print("Card generation tag-team-facts check passed.")


def run_multi_feud_resolution_check():
    """resolve_card_suggestion: a match with two proposed feud names, one
    real and one hallucinated, resolves to just the real feud_id rather
    than dropping the whole match."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    wrestler_a = models.create_wrestler(conn, ring_name="Real Wrestler A", role="wrestler")
    wrestler_b = models.create_wrestler(conn, ring_name="Real Wrestler B", role="wrestler")
    feud_id = models.create_feud(conn, name="Real Feud")
    models.add_feud_participant(conn, feud_id, wrestler_a)
    models.add_feud_participant(conn, feud_id, wrestler_b)

    canned = {
        "card": [
            {"kind": "match", "participants": ["Real Wrestler A", "Real Wrestler B"],
             "match_type": "singles", "title": None,
             "feuds": ["Real Feud", "Hallucinated Feud"],
             "winner": "Real Wrestler A", "finish": "pinfall"},
        ]
    }

    with patch.object(anthropic_provider, "complete", return_value=json.dumps(canned)):
        raw = generation.generate_card_suggestion(
            conn, roster_facts=[], feud_facts=[], title_facts=[],
            existing_card_summary="", target_guidance="roughly 1 match",
            provider_id="anthropic",
        )

    resolved = generation.resolve_card_suggestion(conn, raw)
    assert len(resolved) == 1, "the hallucinated feud name must not drop the whole match"
    assert resolved[0]["feud_ids"] == [feud_id]
    assert resolved[0]["feud_names"] == ["Real Feud"]

    print("Multi-feud resolution check passed.")


def run_segment_description_generation_check():
    """generate_segment_description: the participant's backstory text
    actually reaches the model -- that's the whole point of this
    generator versus the other, backstory-blind ones."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    participants = [{
        "ring_name": "The Vanguard", "gimmick": "Masked crusader", "alignment": "face",
        "backstory": "Raised in a travelling circus, haunted by a rival's betrayal.",
    }]

    captured_systems = []

    def _capture_and_respond(opts):
        captured_systems.append(opts.system)
        return '{"description": "The Vanguard confronts a shadow from the circus days."}'

    with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
        result = generation.generate_segment_description(conn, "in_ring_promo", participants)

    assert "circus" in result["description"] or "confronts" in result["description"]
    assert any("travelling circus" in s for s in captured_systems), \
        "the participant's backstory text never reached the system prompt"

    print("Segment description generation check passed.")


def run_segment_description_team_facts_check():
    """generate_segment_description's new team_facts param: a tag team's
    backstory reaches the system prompt the same way a wrestler's already
    does, and omitting team_facts entirely (every existing caller) still
    works unchanged."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    participants = [{"ring_name": "The Vanguard", "gimmick": "Masked crusader", "alignment": "face"}]
    team_facts = [{"name": "The Circus Freaks", "backstory": "Formed under a traveling big top."}]

    captured_systems = []

    def _capture_and_respond(opts):
        captured_systems.append(opts.system)
        return '{"description": "The Circus Freaks make their entrance."}'

    with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
        generation.generate_segment_description(conn, "in_ring_promo", participants, team_facts=team_facts)

    assert any("traveling big top" in s for s in captured_systems), \
        "the tag team's backstory text never reached the system prompt"

    # Existing callers that never pass team_facts at all must still work.
    with patch.object(anthropic_provider, "complete", return_value='{"description": "A solo promo."}'):
        result = generation.generate_segment_description(conn, "in_ring_promo", participants)
    assert result["description"] == "A solo promo."

    print("Segment-description team-facts check passed.")


def run_show_overview_generation_check():
    """generate_show_overview: the show's actual card details (a match's
    participants/winner, a segment's description) reach the system
    prompt, and the show's own name/date/venue are in there too."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    show_facts = {"name": "Friday Night Fallout", "show_date": "2026-03-01", "venue": "The Armory", "show_type": "Weekly"}
    card = [
        {"kind": "match", "participants": "The Vanguard, Iron Marrow", "match_type": "singles",
         "winner": "The Vanguard", "finish": "pinfall", "managers": "", "recap": ""},
        {"kind": "segment", "segment_type": "In-ring promo", "participants": "The Vanguard",
         "description": "The Vanguard calls out Iron Marrow."},
    ]

    captured_systems = []

    def _capture_and_respond(opts):
        captured_systems.append(opts.system)
        return '{"overview": "A hard-fought night at The Armory."}'

    with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
        result = generation.generate_show_overview(conn, show_facts, card)

    assert result["overview"] == "A hard-fought night at The Armory."
    system = captured_systems[0]
    assert "Friday Night Fallout" in system and "The Armory" in system
    assert "Iron Marrow" in system, "match participant details never reached the system prompt"
    assert "calls out Iron Marrow" in system, "segment description never reached the system prompt"

    print("Show overview generation check passed.")


def run_tag_team_backstory_generation_check():
    """generate_tag_team_backstory: the team's name and its members'
    ring names/gimmicks/alignments all reach the system prompt."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    member_facts = [
        {"ring_name": "The Vanguard", "gimmick": "Masked crusader", "alignment": "face"},
        {"ring_name": "Iron Marrow", "gimmick": "Cold industrialist", "alignment": "heel"},
    ]

    captured_systems = []

    def _capture_and_respond(opts):
        captured_systems.append(opts.system)
        return '{"backstory": "An unlikely alliance forged in a tag team tournament."}'

    with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
        result = generation.generate_tag_team_backstory(
            conn, "The Odd Couple", member_facts, creative_direction="reluctant allies"
        )

    assert result["backstory"] == "An unlikely alliance forged in a tag team tournament."
    system = captured_systems[0]
    assert "The Odd Couple" in system
    assert "The Vanguard" in system and "Masked crusader" in system
    assert "Iron Marrow" in system and "Cold industrialist" in system
    assert "reluctant allies" in system

    print("Tag team backstory generation check passed.")


def run_feud_log_entry_generation_check():
    """generate_feud_log_entry: the original recap/description text and
    the feud/show context all reach the system prompt."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    original_text = "The Vanguard battled through a grueling back-and-forth with Iron Marrow before " \
                     "finally landing the Vanguard Slam for the pin, closing out a hard-fought chapter."
    context = {"feud_name": "The Long Rivalry", "show_name": "Friday Night Fallout", "show_date": "2026-03-01"}

    captured_systems = []

    def _capture_and_respond(opts):
        captured_systems.append(opts.system)
        return '{"entry": "The Vanguard pinned Iron Marrow with the Vanguard Slam."}'

    with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
        result = generation.generate_feud_log_entry(conn, original_text, context)

    assert result["entry"] == "The Vanguard pinned Iron Marrow with the Vanguard Slam."
    system = captured_systems[0]
    assert "The Long Rivalry" in system
    assert "Friday Night Fallout" in system and "2026-03-01" in system
    assert "Vanguard Slam for the pin" in system, "the original text never reached the system prompt"

    print("Feud log entry generation check passed.")


def run_feud_recap_generation_check():
    """generate_feud_recap: the feud's name/angle/participants and every
    history entry's details (across multiple shows) all reach the
    system prompt."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    feud_facts = {
        "name": "The Long Rivalry", "angle": "A clash of ideals.",
        "participants": ["The Vanguard", "Iron Marrow"],
    }
    history = [
        {"kind": "match", "show_name": "Early Show", "show_date": "2026-03-01",
         "participants": "The Vanguard, Iron Marrow", "match_type": "singles",
         "winner": "The Vanguard", "finish": "pinfall", "managers": "", "recap": "A hard-fought opener."},
        {"kind": "segment", "show_name": "Late Show", "show_date": "2026-03-15",
         "segment_type": "In-ring promo", "participants": "Iron Marrow",
         "description": "Iron Marrow demands a rematch."},
    ]

    captured_systems = []

    def _capture_and_respond(opts):
        captured_systems.append(opts.system)
        return '{"summary": "The rivalry began with a decisive win and escalated from there."}'

    with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
        result = generation.generate_feud_recap(conn, feud_facts, history)

    assert result["summary"] == "The rivalry began with a decisive win and escalated from there."
    system = captured_systems[0]
    assert "The Long Rivalry" in system and "A clash of ideals." in system
    assert "The Vanguard" in system and "Iron Marrow" in system
    assert "Early Show" in system and "A hard-fought opener." in system
    assert "Late Show" in system and "demands a rematch" in system

    print("Feud recap generation check passed.")


def run_wikilink_grounding_backstory_check():
    """generate_backstory: a [[Name]] reference to a real, pre-existing
    manager in the creative-direction field actually pulls that
    manager's real stored backstory/gimmick into the system prompt,
    rather than leaving the model to invent something that could
    contradict the manager's real page."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    models.create_wrestler(
        conn, ring_name="Jim Cornette", role="manager", alignment="heel",
        gimmick="Fast-talking Southern mouthpiece", backstory="A lifelong carny with a tennis racket.",
    )

    captured_systems = []

    def _capture_and_respond(opts):
        captured_systems.append(opts.system)
        return '{"backstory": "b", "gimmick": "g", "entrance": "e"}'

    with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
        generation.generate_backstory(
            conn, {"ring_name": "New Guy"}, creative_direction="Managed by [[Jim Cornette]]",
        )

    system = captured_systems[0]
    assert "Managed by [[Jim Cornette]]" in system
    assert "Fast-talking Southern mouthpiece" in system, \
        "the manager's real gimmick never reached the prompt -- the model would have had to invent one"
    assert "A lifelong carny with a tennis racket." in system

    print("Wikilink grounding (backstory) check passed.")


def run_wikilink_unresolved_check():
    """A [[Name]] that doesn't match anyone on the roster is left alone --
    the literal text still reaches the prompt, no grounding block is
    added, and nothing crashes."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    captured_systems = []

    def _capture_and_respond(opts):
        captured_systems.append(opts.system)
        return '{"backstory": "b", "gimmick": "g", "entrance": "e"}'

    with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
        generation.generate_backstory(
            conn, {"ring_name": "New Guy"}, creative_direction="Rival of [[Nobody Real]]",
        )

    system = captured_systems[0]
    assert "Rival of [[Nobody Real]]" in system
    assert "EXISTING characters/teams" not in system, \
        "no grounding block should appear when nothing resolved"

    print("Wikilink unresolved-name check passed.")


def run_wikilink_grounding_feud_check():
    """generate_feud_suggestion: a [[Name]] reference inside the feud's
    existing Notes text (not just creative direction) also grounds
    against that wrestler's real facts."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    models.create_wrestler(
        conn, ring_name="Jim Cornette", role="manager", alignment="heel",
        gimmick="Fast-talking Southern mouthpiece",
    )
    feud_wrestlers = [{"ring_name": "The Vanguard", "gimmick": "Masked crusader", "alignment": "face"},
                      {"ring_name": "Iron Marrow", "gimmick": "Cold industrialist", "alignment": "heel"}]

    captured_systems = []

    def _capture_and_respond(opts):
        captured_systems.append(opts.system)
        return '{"angle": "a", "promo_beats": ["b"]}'

    with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
        generation.generate_feud_suggestion(
            conn, feud_wrestlers, existing_notes="[[Jim Cornette]] has been seen at ringside.",
        )

    system = captured_systems[0]
    assert "Fast-talking Southern mouthpiece" in system, \
        "a [[Name]] inside existing Notes text should ground the same way creative direction does"

    print("Wikilink grounding (feud notes) check passed.")


def run_wikilink_grounding_generalizes_check():
    """The shared _direction_block choke-point means wikilink grounding
    works for a generator that was never touched directly -- proves the
    generalization claim rather than assuming it."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)
    conn.execute(
        "INSERT INTO provider_settings (provider_id, api_key, model) VALUES ('anthropic', 'fake-key', 'claude-sonnet-5')"
    )
    conn.commit()
    anthropic_provider = PROVIDERS["anthropic"]

    models.create_wrestler(
        conn, ring_name="Jim Cornette", role="manager", alignment="heel",
        gimmick="Fast-talking Southern mouthpiece",
    )
    participants = [{"ring_name": "The Vanguard", "gimmick": "Masked crusader", "alignment": "face"}]

    captured_systems = []

    def _capture_and_respond(opts):
        captured_systems.append(opts.system)
        return '{"finisher_move": "m", "duration_min": 10}'

    with patch.object(anthropic_provider, "complete", side_effect=_capture_and_respond):
        generation.generate_match_flavor(
            conn, participants, creative_direction="Accompanied by [[Jim Cornette]]",
        )

    system = captured_systems[0]
    assert "Fast-talking Southern mouthpiece" in system

    print("Wikilink grounding generalizes (match flavor) check passed.")


if __name__ == "__main__":
    run()
    run_match_and_feud_generation_checks()
    run_card_generation_tag_team_facts_check()
    run_multi_feud_resolution_check()
    run_card_generation_check()
    run_segment_description_generation_check()
    run_segment_description_team_facts_check()
    run_show_overview_generation_check()
    run_tag_team_backstory_generation_check()
    run_feud_log_entry_generation_check()
    run_feud_recap_generation_check()
    run_wikilink_grounding_backstory_check()
    run_wikilink_unresolved_check()
    run_wikilink_grounding_feud_check()
    run_wikilink_grounding_generalizes_check()
