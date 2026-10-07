"""
generation.py
─────────────
AI generation call contracts. Reuses tarot_reading.py's plumbing pattern:
a system-prompt template + structured-JSON response contract, a retry
loop that strips markdown code fences before json.loads. The one
CLI-to-GUI adaptation: raises GenerationError instead of sys.exit, so the
calling screen can catch it and show a message box instead of killing the
whole app.
"""

import json
import re
import sqlite3

import config
import models
from providers import PROVIDERS
from providers.base import ChatMessage, CompleteOptions


class GenerationError(Exception):
    pass


_WIKILINK_RE = re.compile(r"\[\[([^\[\]|]+)(?:\|[^\[\]]+)?\]\]")


def _resolve_wikilinks(conn: sqlite3.Connection, *texts: str) -> list[dict]:
    """Scans one or more free-text strings (e.g. a creative-direction
    field, or an existing gimmick/angle/notes box already being sent to a
    generator) for Obsidian-style [[Name]] references -- an optional
    [[Name|alias]] pipe is tolerated, matched on Name -- and resolves
    each to a real roster member or tag team by exact case-insensitive
    name match, returning their actual stored facts so a generator can
    ground new text in them instead of inventing a contradicting
    backstory for someone who already has a page. Deduplicated across
    all texts passed in. An unresolvable name is silently skipped --
    today's behavior for that name, unchanged."""
    names = [m for text in texts for m in _WIKILINK_RE.findall(text)]
    if not names:
        return []
    wrestlers_by_name = {w["ring_name"].lower(): w for w in models.list_wrestlers(conn)}
    teams_by_name = {t["name"].lower(): t for t in models.list_tag_teams(conn)}

    resolved = []
    seen = set()
    for raw_name in names:
        key = raw_name.strip().lower()
        if key in seen:
            continue
        seen.add(key)
        if key in wrestlers_by_name:
            w = wrestlers_by_name[key]
            resolved.append({
                "kind": "wrestler", "name": w["ring_name"], "role": w["role"],
                "alignment": w["alignment"], "gimmick": w["gimmick"],
                "backstory": w["backstory"], "finisher_name": w["finisher_name"],
            })
        elif key in teams_by_name:
            t = teams_by_name[key]
            members = models.get_tag_team_members(conn, t["tag_team_id"])
            resolved.append({
                "kind": "tag_team", "name": t["name"], "backstory": t["backstory"],
                "members": [m["ring_name"] for m in members],
            })
    return resolved


def _format_linked_entity(e: dict) -> str:
    if e["kind"] == "wrestler":
        line = f"- {e['name']} ({e['role']}, {e.get('alignment') or '?'}): {e.get('gimmick') or 'no gimmick set'}"
        if e.get("backstory"):
            line += f"\n  Backstory: {e['backstory']}"
        if e.get("finisher_name"):
            line += f"\n  Finisher: {e['finisher_name']}"
        return line
    line = f"- {e['name']} (tag team): {', '.join(e['members']) or '(no members)'}"
    if e.get("backstory"):
        line += f"\n  Backstory: {e['backstory']}"
    return line


def _grounding_block(conn: sqlite3.Connection, *texts: str) -> str:
    linked = _resolve_wikilinks(conn, *texts)
    if not linked:
        return ""
    entities_block = "\n".join(_format_linked_entity(e) for e in linked)
    return (
        "\nThe text above references these EXISTING characters/teams by [[name]] -- "
        "they already exist in the promotion with the facts below. Ground anything "
        "you write about them in these facts; never invent a contradicting backstory, "
        "gimmick, or relationship for someone who already has one.\n"
        f"{entities_block}\n"
    )


def _direction_block(conn: sqlite3.Connection, creative_direction: str) -> str:
    if not creative_direction.strip():
        return ""
    return (
        "\nCREATIVE DIRECTION FROM THE BOOKER (let this strongly shape the character "
        "concept and tone; for the stat block, let it shape the attribute distribution):\n"
        f"{creative_direction.strip()}\n"
        f"{_grounding_block(conn, creative_direction)}"
    )


def _call_and_parse(conn: sqlite3.Connection, system: str, user_content: str,
                     required_keys: list[str], provider_id: str | None = None,
                     retries: int = 2, max_tokens: int = 1024) -> dict:
    provider_id = provider_id or config.get_active_provider(conn)
    provider = PROVIDERS[provider_id]
    api_key = config.get_api_key(conn, provider_id)
    if not api_key:
        raise GenerationError(
            f"No API key configured for {provider.label}. Set it in the Settings tab "
            f"or the {config.ENV_VAR_BY_PROVIDER.get(provider_id, '')} environment variable."
        )
    opts = CompleteOptions(
        api_key=api_key,
        model=config.get_model(conn, provider_id),
        system=system,
        messages=[ChatMessage(role="user", content=user_content)],
        max_tokens=max_tokens,
    )

    last_raw = ""
    for _ in range(retries + 1):
        try:
            raw = provider.complete(opts)
        except Exception as exc:
            raise GenerationError(f"{provider.label} request failed: {exc}") from exc
        last_raw = raw
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.split("```")[1]
            if cleaned.startswith("json"):
                cleaned = cleaned[4:]
        try:
            result = json.loads(cleaned.strip())
            if all(k in result for k in required_keys):
                return result
        except Exception:
            pass
    raise GenerationError(
        f"Model didn't return parseable JSON after {retries + 1} attempts. "
        f"Last raw output:\n{last_raw}"
    )


# ── Backstory / gimmick generation ──────────────────────────────────────

BACKSTORY_SYSTEM_PROMPT = """You are a professional wrestling creative writer helping a booker \
flesh out a new or existing character for their fictional promotion.

WRESTLER FACTS PROVIDED BY THE BOOKER:
{known_facts}
{direction_block}
Write a backstory, gimmick description, and entrance concept consistent with \
these facts. Do not contradict anything given above -- invent only what's \
missing. Keep the tone like real wrestling character writing (bios on a \
promotion's roster page), not a novel excerpt.

Additionally: for each of real_name, hometown, and finisher_name, if it is \
NOT already listed in the facts above, invent a plausible one and include it \
in your response under that key. If it IS already listed above, omit that \
key entirely from your response rather than restating it.

Respond with JSON only, including only the additional keys that apply:
{{"backstory": "...", "gimmick": "...", "entrance": "...", "real_name": "... (omit if already provided)", "hometown": "... (omit if already provided)", "finisher_name": "... (omit if already provided)"}}"""


def generate_backstory(conn: sqlite3.Connection, known_facts: dict, creative_direction: str = "",
                        provider_id: str | None = None) -> dict:
    """known_facts: whatever fields the booker already filled in on the
    wrestler form (ring_name, alignment, hometown, etc.). Partial is fine
    -- the model fills gaps, never overwrites what's already there. The
    result may also include real_name/hometown/finisher_name if those
    weren't already in known_facts -- the caller decides whether to use
    them to fill blank fields. creative_direction is a free-text steer
    (e.g. "high-flying hero") that isn't a fact about the wrestler, just
    an instruction shaping how the facts get interpreted."""
    facts_block = "\n".join(f"- {k}: {v}" for k, v in known_facts.items() if v)
    direction_block = _direction_block(conn, creative_direction) + \
        _grounding_block(conn, known_facts.get("gimmick") or "")
    return _call_and_parse(
        conn,
        system=BACKSTORY_SYSTEM_PROMPT.format(
            known_facts=facts_block or "(none provided -- invent freely)",
            direction_block=direction_block,
        ),
        user_content="Generate the backstory, gimmick, and entrance now.",
        required_keys=["backstory", "gimmick", "entrance"],
        provider_id=provider_id,
    )


# ── Stat block generation ────────────────────────────────────────────────

STAT_FIELDS = models.WRESTLER_STAT_FIELDS

STAT_BLOCK_SYSTEM_PROMPT = """You are a professional wrestling booker's assistant, assigning \
in-ring attribute ratings (1-100 scale, 50 is average for a roster regular) to a wrestler \
based on their gimmick and profile below.

WRESTLER FACTS:
{known_facts}
{direction_block}
Rate strength, technique, charisma, stamina, striking, aerial, brawling, and \
psychology as integers from 1 to 100, consistent with the gimmick/build \
described above (e.g. a lumbering powerhouse should rate high strength/low \
aerial; a high-flyer the reverse). Vary the ratings realistically -- a \
believable wrestler is not uniformly excellent at everything.

Respond with JSON only:
{{"strength": 0, "technique": 0, "charisma": 0, "stamina": 0, "striking": 0, "aerial": 0, "brawling": 0, "psychology": 0}}"""


def generate_stat_block(conn: sqlite3.Connection, known_facts: dict, creative_direction: str = "",
                         provider_id: str | None = None) -> dict:
    """known_facts: same shape as generate_backstory's input (ring_name,
    gimmick, alignment, etc.) -- used to make the stat block consistent
    with the character rather than generic. creative_direction is the same
    free-text steer generate_backstory takes. Returns int 1-100 per field
    in STAT_FIELDS; the caller is responsible for clamping/validating
    before writing to the wrestlers table."""
    facts_block = "\n".join(f"- {k}: {v}" for k, v in known_facts.items() if v)
    direction_block = _direction_block(conn, creative_direction) + \
        _grounding_block(conn, known_facts.get("gimmick") or "")
    return _call_and_parse(
        conn,
        system=STAT_BLOCK_SYSTEM_PROMPT.format(
            known_facts=facts_block or "(none provided -- rate a generic roster regular)",
            direction_block=direction_block,
        ),
        user_content="Generate the stat block now.",
        required_keys=STAT_FIELDS,
        provider_id=provider_id,
    )


# ── Feud / storyline suggestion generation ──────────────────────────────

FEUD_SYSTEM_PROMPT = """You are a professional wrestling creative writer helping a booker \
plan a storyline/feud between the wrestlers listed below.

WRESTLERS IN THIS FEUD:
{wrestler_block}

EXISTING ANGLE (if any -- revise or build on this rather than ignoring it):
{existing_angle}

CURRENT NOTES ON THIS FEUD (if any):
{existing_notes}
{direction_block}
Suggest a compelling angle for this feud and a short sequence of promo/angle \
beats that could build it over the coming weeks. Stay grounded in the \
wrestlers' actual gimmicks/alignments given above -- don't contradict them.

Respond with JSON only:
{{"angle": "...", "promo_beats": ["...", "..."]}}"""


def generate_feud_suggestion(conn: sqlite3.Connection, wrestlers: list[dict], existing_notes: str = "",
                              existing_angle: str = "", creative_direction: str = "",
                              provider_id: str | None = None) -> dict:
    """wrestlers: list of {"ring_name":..., "gimmick":..., "alignment":...}
    for each participant already added to the feud in the UI. existing_angle
    is the feud's current angle text, if any -- passed through so a
    re-suggestion revises it instead of ignoring it. creative_direction is
    the same free-text steer generate_backstory/generate_stat_block take."""
    wrestler_block = "\n".join(
        f"- {w['ring_name']} ({w.get('alignment', '?')}): {w.get('gimmick') or 'no gimmick set'}"
        for w in wrestlers
    )
    direction_block = _direction_block(conn, creative_direction) + \
        _grounding_block(conn, existing_notes, existing_angle)
    return _call_and_parse(
        conn,
        system=FEUD_SYSTEM_PROMPT.format(
            wrestler_block=wrestler_block,
            existing_angle=existing_angle or "(none yet)",
            existing_notes=existing_notes or "(none yet)",
            direction_block=direction_block,
        ),
        user_content="Suggest the angle and promo beats now.",
        required_keys=["angle", "promo_beats"],
        provider_id=provider_id,
    )


# ── Tag team backstory generation ───────────────────────────────────────

TAG_TEAM_BACKSTORY_SYSTEM_PROMPT = """You are a professional wrestling creative writer helping a booker \
invent the shared history of a tag team for a fictional promotion.

TAG TEAM: {team_name}

MEMBERS:
{member_block}
{direction_block}
Write a backstory for this tag team as a unit -- how they came together, what holds them \
together (or threatens to pull them apart), and anything that would inform how they're \
booked going forward. Stay grounded in the members' actual gimmicks/alignments given above. \
Keep the tone like real wrestling tag-team lore (a bio on a promotion's roster page), not a \
novel excerpt. 2-4 sentences.

Respond with JSON only:
{{"backstory": "..."}}"""


def generate_tag_team_backstory(conn: sqlite3.Connection, team_name: str, member_facts: list[dict],
                                 creative_direction: str = "", provider_id: str | None = None) -> dict:
    """member_facts: list of {"ring_name":..., "gimmick":..., "alignment":...}
    for each of this team's current members. creative_direction is the
    same free-text steer generate_backstory/generate_feud_suggestion take."""
    member_block = "\n".join(
        f"- {m['ring_name']} ({m.get('alignment', '?')}): {m.get('gimmick') or 'no gimmick set'}"
        for m in member_facts
    )
    return _call_and_parse(
        conn,
        system=TAG_TEAM_BACKSTORY_SYSTEM_PROMPT.format(
            team_name=team_name,
            member_block=member_block,
            direction_block=_direction_block(conn, creative_direction),
        ),
        user_content="Write the tag team backstory now.",
        required_keys=["backstory"],
        provider_id=provider_id,
    )


# ── Match flavor generation (finisher + duration, pre-booking) ──────────

MATCH_FLAVOR_SYSTEM_PROMPT = """You are a professional wrestling booker's creative assistant, \
suggesting realistic flavor details for a match that's about to be booked.

PARTICIPANTS:
{participants_block}
{direction_block}
Suggest a finisher move (whichever participant's finisher makes sense for how the match \
would end, or invent one consistent with the participants' styles) and a realistic match \
duration in minutes, consistent with the participants' gimmicks/styles above.

Respond with JSON only:
{{"finisher_move": "...", "duration_min": 0}}"""


def generate_match_flavor(conn: sqlite3.Connection, participants: list[dict],
                           creative_direction: str = "", provider_id: str | None = None) -> dict:
    """participants: list of {"ring_name":..., "gimmick":..., "alignment":...}
    for everyone currently selected in the booking form. This never picks a
    winner -- just descriptive flavor (finisher_move, duration_min) to help
    fill the form before you book it."""
    participants_block = "\n".join(
        f"- {p['ring_name']} ({p.get('alignment', '?')}): {p.get('gimmick') or 'no gimmick set'}"
        for p in participants
    )
    return _call_and_parse(
        conn,
        system=MATCH_FLAVOR_SYSTEM_PROMPT.format(
            participants_block=participants_block,
            direction_block=_direction_block(conn, creative_direction),
        ),
        user_content="Suggest the finisher move and duration now.",
        required_keys=["finisher_move", "duration_min"],
        provider_id=provider_id,
    )


# ── Match outcome generation (winner + finish, pre-booking, opt-in) ─────

MATCH_OUTCOME_SYSTEM_PROMPT = """You are a professional wrestling booker's creative assistant, \
suggesting who should win a match that's about to be booked.

PARTICIPANTS:
{participants_block}
{direction_block}
Pick a winner and a finish, consistent with the participants' gimmicks/alignments above \
(e.g. a heel is more likely to win by underhanded means, a face by a clean finish -- but \
upsets and swerves are realistic too, don't be too predictable every time).

The winner MUST be exactly one of these ring names, spelled exactly as given: {ring_names}

Respond with JSON only:
{{"winner": "...", "finish": "pinfall|submission|DQ|countout|no_contest"}}"""


def generate_match_outcome(conn: sqlite3.Connection, participants: list[dict],
                            creative_direction: str = "", provider_id: str | None = None) -> dict:
    """participants: same shape as generate_match_flavor's input. Returns
    "winner" as one of the given ring_name strings (verbatim) plus "finish"
    -- the caller resolves that name back to the actual wrestler_id among
    the currently-selected participants. This is still just filling the
    booking form, not a new resolve_match() mode -- you still click "Book
    Match" yourself, and can change the suggested winner before you do."""
    participants_block = "\n".join(
        f"- {p['ring_name']} ({p.get('alignment', '?')}): {p.get('gimmick') or 'no gimmick set'}"
        for p in participants
    )
    ring_names = ", ".join(p["ring_name"] for p in participants)
    return _call_and_parse(
        conn,
        system=MATCH_OUTCOME_SYSTEM_PROMPT.format(
            participants_block=participants_block,
            ring_names=ring_names,
            direction_block=_direction_block(conn, creative_direction),
        ),
        user_content="Suggest the winner and finish now.",
        required_keys=["winner", "finish"],
        provider_id=provider_id,
    )


# ── Match recap generation (post-match, on an already-recorded match) ───

MATCH_RECAP_SYSTEM_PROMPT = """You are a professional wrestling commentator/recap writer, \
covering a match that has already happened for a fictional promotion.

MATCH FACTS (already decided -- do not change or second-guess the outcome):
{match_facts}
{direction_block}
Write a short recap/commentary of how the match went, consistent with the facts above. \
Read like real wrestling recap writing (a results page's match description, or a bit of \
color commentary), not a novel excerpt. 3-6 sentences.

Respond with JSON only:
{{"recap": "..."}}"""


def generate_match_recap(conn: sqlite3.Connection, match_facts: dict,
                          creative_direction: str = "", provider_id: str | None = None) -> dict:
    """match_facts: the already-recorded outcome, e.g. {"participants": "A vs B",
    "winner": "A", "finish": "pinfall", "finisher_move": "...", "duration_min": 12}.
    Unlike generate_match_flavor/generate_match_outcome, this runs AFTER a
    match is booked, describing what already happened rather than
    suggesting what should happen."""
    facts_block = "\n".join(f"- {k}: {v}" for k, v in match_facts.items() if v)
    return _call_and_parse(
        conn,
        system=MATCH_RECAP_SYSTEM_PROMPT.format(
            match_facts=facts_block,
            direction_block=_direction_block(conn, creative_direction),
        ),
        user_content="Write the recap now.",
        required_keys=["recap"],
        provider_id=provider_id,
    )


# ── Feud log entry generation (abridges an existing recap/description) ──

FEUD_LOG_ENTRY_SYSTEM_PROMPT = """You are condensing an already-written wrestling recap or segment \
description into a single entry for a feud's running history log, for a fictional wrestling promotion.

FEUD: {feud_name}
FROM: {show_name} ({show_date})

ORIGINAL TEXT:
{original_text}
{direction_block}
Condense the original text above into a single punchy log entry -- keep the concrete facts (who, what \
happened, how it ended/landed) and drop color commentary and flavor padding. 1-2 sentences, no preamble.

Respond with JSON only:
{{"entry": "..."}}"""


def generate_feud_log_entry(conn: sqlite3.Connection, original_text: str, context: dict,
                             creative_direction: str = "", provider_id: str | None = None) -> dict:
    """original_text: an already-written match recap or segment
    description. context: {"feud_name","show_name","show_date"}.
    Condenses original_text into a single log-file entry suitable for
    appending to a feud's running history -- used by the Card tab's
    "Add to Feud File" action, never generating new facts, just
    shortening prose that already exists."""
    return _call_and_parse(
        conn,
        system=FEUD_LOG_ENTRY_SYSTEM_PROMPT.format(
            feud_name=context["feud_name"], show_name=context["show_name"], show_date=context["show_date"],
            original_text=original_text, direction_block=_direction_block(conn, creative_direction),
        ),
        user_content="Write the log entry now.",
        required_keys=["entry"],
        provider_id=provider_id,
    )


# ── Segment description generation ──────────────────────────────────────

SEGMENT_DESCRIPTION_SYSTEM_PROMPT = """You are a professional wrestling creative writer, describing a segment \
(promo, interview, angle) for a fictional wrestling show.

SEGMENT TYPE: {segment_type}

PARTICIPANTS (including their backstory, where known -- let it genuinely inform what happens and what's said):
{participants_block}
{team_block}{direction_block}
Write a short description of what happens in this segment -- what's said, what the angle/beat is, how it \
advances any ongoing story. Read like a real production/booking sheet's segment description, not a novel \
excerpt. 2-5 sentences.

Respond with JSON only:
{{"description": "..."}}"""


def _format_segment_participant(p: dict) -> str:
    line = f"- {p['ring_name']} ({p.get('alignment', '?')}): {p.get('gimmick') or 'no gimmick set'}"
    if p.get("backstory"):
        line += f"\n  Backstory: {p['backstory']}"
    return line


def _format_team_fact(t: dict) -> str:
    line = f"- {t['name']}"
    if t.get("backstory"):
        line += f"\n  Backstory: {t['backstory']}"
    return line


def generate_segment_description(conn: sqlite3.Connection, segment_type: str, participants: list[dict],
                                  team_facts: list[dict] | None = None, creative_direction: str = "",
                                  provider_id: str | None = None) -> dict:
    """participants: list of {"ring_name","gimmick","alignment","backstory"}
    for everyone currently staged for this segment -- backstory is what
    makes this different from the other generators, since the whole point
    is grounding the segment in who these people actually are, not just
    their gimmick/alignment. team_facts: list of {"name","backstory"} for
    any tag team whose entire membership is staged for this segment --
    same grounding, at the team level."""
    participants_block = "\n".join(_format_segment_participant(p) for p in participants) or \
        "(no participants tagged -- e.g. a video package)"
    team_block = ""
    if team_facts:
        team_lines = "\n".join(_format_team_fact(t) for t in team_facts)
        team_block = f"TAG TEAMS INVOLVED (with backstory, where known):\n{team_lines}\n"
    return _call_and_parse(
        conn,
        system=SEGMENT_DESCRIPTION_SYSTEM_PROMPT.format(
            segment_type=segment_type,
            participants_block=participants_block,
            team_block=team_block,
            direction_block=_direction_block(conn, creative_direction),
        ),
        user_content="Write the segment description now.",
        required_keys=["description"],
        provider_id=provider_id,
    )


# ── Full-card generation (proposes matches + segments together) ────────

CARD_SUGGESTION_SYSTEM_PROMPT = """You are a professional wrestling booker's creative assistant, proposing a \
full card (matches and segments) for an upcoming show.

ACTIVE ROSTER (name, role, gimmick, alignment):
{roster_block}

ACTIVE FEUDS (use these to prioritize who wrestles/confronts whom -- a feud in progress should usually show up):
{feud_block}

ACTIVE TITLES (a title can only change hands or be defended in a match the current holder is actually in):
{title_block}

EXISTING TAG TEAMS (pair these wrestlers together in a tag match when it fits, rather than inventing
ad-hoc pairings -- a real team's history is worth drawing on):
{tag_team_block}

ALREADY ON THIS SHOW'S CARD (don't repeat these pairings/segments):
{existing_card_block}
{direction_block}
Guidance on card size: {target_guidance}. Use judgement, not a hard rule.

Rules:
- Only roster members with role "wrestler" can be match participants. Segment participants can be any role.
- Every name you use MUST be spelled exactly as given in the roster above -- never invent a name.
- Prefer booking wrestlers already in an active feud against each other, and let a feud's angle inform
  the match and any related segment, rather than picking pairings at random.
- Only assign a title to a match if the title's current holder is one of that match's participants, or
  the title is vacant.
- Vary alignment matchups and match types; segments should mix promo types, not repeat the same kind.
- match_type is a short free-text label (e.g. "singles", "tag", "triple_threat", "fatal4way", "ladder").
- finish is a short free-text label (e.g. "pinfall", "submission", "DQ", "countout", "no_contest").
- segment_type should be one of: {segment_types}. If none fit, still pick the closest one.
- A match or segment can be attached to zero, one, or more than one feud ("feuds": a list, possibly empty).
- Return ONE list, "card", in the actual running order you'd book them in (matches and segments
  interleaved as they'd really air, not all matches first) -- each entry tagged with "kind".

Respond with JSON only:
{{"card": [
  {{"kind": "match", "participants": ["Name A", "Name B"], "match_type": "singles", "title": "Title Name or null", "feuds": ["Feud Name"], "winner": "Name A", "finish": "pinfall"}},
  {{"kind": "segment", "segment_type": "in_ring_promo", "participants": ["Name C"], "feuds": [], "description": "..."}}
]}}"""


def generate_card_suggestion(conn: sqlite3.Connection, roster_facts: list[dict], feud_facts: list[dict],
                              title_facts: list[dict], existing_card_summary: str, target_guidance: str,
                              creative_direction: str = "", tag_team_facts: list[dict] | None = None,
                              provider_id: str | None = None) -> dict:
    """roster_facts: [{"ring_name","role","gimmick","alignment"}, ...] for
    every active roster member, not just wrestlers. feud_facts:
    [{"name","status","angle","participants": [names]}, ...]. title_facts:
    [{"name","current_holder": name or "vacant"}, ...]. tag_team_facts:
    [{"name","members": [names]}, ...] for existing named tag teams --
    purely contextual (the JSON schema still only asks for a flat
    participants list; a proposed tag match's teams are detected after
    the fact, not requested structurally). Returns the RAW name-based
    response -- pass it through resolve_card_suggestion() before trusting
    any id."""
    roster_block = "\n".join(
        f"- {w['ring_name']} ({w['role']}, {w.get('alignment', '?')}): {w.get('gimmick') or 'no gimmick set'}"
        for w in roster_facts
    )
    feud_block = "\n".join(
        f"- {f['name']} [{f['status']}]: {', '.join(f['participants'])} -- {f.get('angle') or 'no angle set'}"
        for f in feud_facts
    ) or "(none active)"
    title_block = "\n".join(
        f"- {t['name']}: held by {t['current_holder']}" for t in title_facts
    ) or "(none active)"
    tag_team_block = "\n".join(
        f"- {t['name']}: {', '.join(t['members'])}" for t in (tag_team_facts or [])
    ) or "(none)"
    return _call_and_parse(
        conn,
        system=CARD_SUGGESTION_SYSTEM_PROMPT.format(
            roster_block=roster_block or "(no active roster)",
            feud_block=feud_block,
            title_block=title_block,
            tag_team_block=tag_team_block,
            existing_card_block=existing_card_summary or "(nothing booked yet)",
            target_guidance=target_guidance,
            segment_types=", ".join(models.SEGMENT_TYPES),
            direction_block=_direction_block(conn, creative_direction),
        ),
        user_content="Propose the card now.",
        required_keys=["card"],
        provider_id=provider_id,
        max_tokens=2048,
    )


def _resolve_feud_names(feud_names: list[str] | None, feuds: dict) -> tuple[list[int], list[str]]:
    """Resolves a list of feud names to ids, dropping any individually-
    unresolvable name while keeping the rest -- same "don't guess, don't
    drop the whole item over one bad field" convention already used for a
    single unresolvable title/winner."""
    ids, names = [], []
    for name in feud_names or []:
        if name in feuds:
            ids.append(feuds[name]["feud_id"])
            names.append(name)
    return ids, names


def _resolve_match_item(m: dict, wrestlers: dict, titles: dict, feuds: dict) -> dict | None:
    names = m.get("participants") or []
    ids = []
    for name in names:
        w = wrestlers.get(name)
        if w is None or w["role"] != "wrestler":
            return None  # unresolvable/non-wrestler participant -- drop the whole match
        ids.append(w["wrestler_id"])
    if len(ids) < 2:
        return None

    title_name = m.get("title")
    title_id = None
    if title_name and title_name in titles:
        current_reign_wrestler = None
        reign = titles[title_name].get("_current_reign")
        if reign is not None:
            current_reign_wrestler = reign["wrestler_id"]
        if current_reign_wrestler is None or current_reign_wrestler in ids:
            title_id = titles[title_name]["title_id"]
        else:
            title_name = None
    else:
        title_name = None

    feud_ids, feud_names = _resolve_feud_names(m.get("feuds"), feuds)

    winner_name = m.get("winner")
    winner_id = ids[names.index(winner_name)] if winner_name in names else None
    if winner_id is None:
        winner_name = None

    return {
        "kind": "match",
        "participant_ids": ids,
        "participant_names": names,
        "match_type": m.get("match_type") or "singles",
        "title_id": title_id,
        "title_name": title_name,
        "feud_ids": feud_ids,
        "feud_names": feud_names,
        "winner_id": winner_id,
        "winner_name": winner_name,
        "finish": m.get("finish") or "pinfall",
    }


def _resolve_segment_item(s: dict, wrestlers: dict, feuds: dict) -> dict:
    names = s.get("participants") or []
    resolved_names = [n for n in names if n in wrestlers]
    ids = [wrestlers[n]["wrestler_id"] for n in resolved_names]

    feud_ids, feud_names = _resolve_feud_names(s.get("feuds"), feuds)

    segment_type = s.get("segment_type")
    custom_type = None
    if segment_type not in models.SEGMENT_TYPES:
        custom_type = segment_type or "Other"
        segment_type = "other"

    return {
        "kind": "segment",
        "participant_ids": ids,
        "participant_names": resolved_names,
        "segment_type": segment_type,
        "custom_type": custom_type,
        "feud_ids": feud_ids,
        "feud_names": feud_names,
        "description": s.get("description") or "",
    }


def resolve_card_suggestion(conn: sqlite3.Connection, suggestion: dict) -> list[dict]:
    """Turns generate_card_suggestion's raw name-based response into a
    resolved list the review dialog can trust, in the same order proposed
    (matches and segments interleaved, not regrouped). Names are replaced
    with real ids. A match with any unresolvable/non-wrestler participant
    is dropped entirely from the list -- not guessed. An unresolvable
    title/feud/winner on an otherwise-valid match just clears that one
    field rather than dropping the whole match. Segment participants that
    don't resolve are dropped from that segment's list; a segment can end
    up with none."""
    wrestlers = {w["ring_name"]: w for w in models.list_wrestlers(conn)}
    titles = {}
    for t in models.list_titles(conn, active_only=True):
        titles[t["name"]] = {"title_id": t["title_id"], "_current_reign": models.get_current_reign(conn, t["title_id"])}
    feuds = {f["name"]: f for f in models.list_feuds(conn)}

    resolved = []
    for entry in suggestion.get("card", []):
        if entry.get("kind") == "match":
            item = _resolve_match_item(entry, wrestlers, titles, feuds)
            if item is not None:
                resolved.append(item)
        elif entry.get("kind") == "segment":
            resolved.append(_resolve_segment_item(entry, wrestlers, feuds))
    return resolved


# ── Show overview generation ────────────────────────────────────────────

SHOW_OVERVIEW_SYSTEM_PROMPT = """You are a professional wrestling recap writer, summarizing an entire show \
after the fact for a fictional wrestling promotion.

SHOW: {show_name} ({show_date}{venue_suffix})

FULL CARD, IN ORDER:
{card_block}
{direction_block}
Write an overview of the whole show -- the overall flow/pacing, the standout moments, how the card built to \
its conclusion, and any storyline progress. Read like a real post-show recap article, not a play-by-play of \
every single move. 1-2 paragraphs.

Respond with JSON only:
{{"overview": "..."}}"""


def _format_card_entry(entry: dict) -> str:
    if entry["kind"] == "match":
        line = f"- Match: {entry['participants']} ({entry['match_type']})"
        if entry.get("winner"):
            line += f" -- winner: {entry['winner']} ({entry['finish']})"
        if entry.get("managers"):
            line += f" (w/ {entry['managers']})"
        if entry.get("recap"):
            line += f"\n  Recap: {entry['recap']}"
        return line
    line = f"- Segment ({entry['segment_type']}): {entry['participants']}"
    if entry.get("description"):
        line += f"\n  {entry['description']}"
    return line


def generate_show_overview(conn: sqlite3.Connection, show_facts: dict, card: list[dict],
                            creative_direction: str = "", provider_id: str | None = None) -> dict:
    """show_facts: {"name","show_date","venue","show_type"} (caller-
    formatted, like every other generator). card: the raw list from
    models.get_show_card() -- matches and segments already merged and
    position-sorted, the same running order the Card tab itself shows."""
    card_block = "\n".join(_format_card_entry(e) for e in card) or "(no matches or segments booked yet)"
    venue_suffix = f", {show_facts['venue']}" if show_facts.get("venue") else ""
    return _call_and_parse(
        conn,
        system=SHOW_OVERVIEW_SYSTEM_PROMPT.format(
            show_name=show_facts["name"], show_date=show_facts["show_date"], venue_suffix=venue_suffix,
            card_block=card_block, direction_block=_direction_block(conn, creative_direction),
        ),
        user_content="Write the show overview now.",
        required_keys=["overview"],
        provider_id=provider_id,
    )


# ── Feud history summary generation (retrospective, from booked history) ─

FEUD_RECAP_SYSTEM_PROMPT = """You are a professional wrestling recap writer, summarizing a storyline's \
history so far, based only on what has actually been booked, for a fictional wrestling promotion.

FEUD: {feud_name}
PARTICIPANTS: {participants}
CURRENT ANGLE (if any): {angle}

HISTORY, IN CHRONOLOGICAL ORDER (every match/segment actually attached to this feud):
{history_block}
{direction_block}
Write a retrospective summary of how this storyline has unfolded across the history above -- the \
throughline, the key turns, where it stands now. Read like a "the story so far" recap, grounded only in \
the events listed -- do not invent matches or segments that aren't there. 1-2 paragraphs.

Respond with JSON only:
{{"summary": "..."}}"""


def _format_feud_history_entry(entry: dict) -> str:
    show_tag = f"[{entry['show_name']}, {entry['show_date']}]"
    if entry["kind"] == "match":
        line = f"- {show_tag} Match: {entry['participants']} ({entry['match_type']})"
        if entry.get("winner"):
            line += f" -- winner: {entry['winner']} ({entry['finish']})"
        if entry.get("managers"):
            line += f" (w/ {entry['managers']})"
        if entry.get("recap"):
            line += f"\n  Recap: {entry['recap']}"
        return line
    line = f"- {show_tag} Segment ({entry['segment_type']}): {entry['participants']}"
    if entry.get("description"):
        line += f"\n  {entry['description']}"
    return line


def generate_feud_recap(conn: sqlite3.Connection, feud_facts: dict, history: list[dict],
                         creative_direction: str = "", provider_id: str | None = None) -> dict:
    """feud_facts: {"name","angle","participants": [ring_names]}. history:
    the raw list from models.get_feud_card() -- every match/segment
    actually attached to this feud, oldest first, possibly spanning
    several shows. Unlike generate_feud_suggestion (a forward-looking
    creative pitch), this is retrospective -- grounded only in what's
    actually been booked."""
    history_block = "\n".join(_format_feud_history_entry(e) for e in history) or \
        "(no matches or segments attached yet)"
    return _call_and_parse(
        conn,
        system=FEUD_RECAP_SYSTEM_PROMPT.format(
            feud_name=feud_facts["name"], participants=", ".join(feud_facts.get("participants") or []),
            angle=feud_facts.get("angle") or "(none set)", history_block=history_block,
            direction_block=_direction_block(conn, creative_direction),
        ),
        user_content="Write the feud history summary now.",
        required_keys=["summary"],
        provider_id=provider_id,
    )
