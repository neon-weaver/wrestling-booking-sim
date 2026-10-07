# Wrestling Booking Simulator

A desktop tool for booking a fictional wrestling promotion: a roster of
wrestlers and non-wrestling personnel (managers, commentators, authority
figures, referees), named persistent tag teams, brands and shows, a
unified match+segment card per show, championships, storylines (now
attachable to more than one match/segment at once), and a win-rate
leaderboard, with optional AI-assisted backstory, stat, feud, match, and
full-card generation.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

## Run

```bash
.venv/bin/python main.py
```

The SQLite database (`wrestling_sim.db`) is created automatically on first
run in this folder.

## AI generation

Several buttons call out to an LLM, each with an optional free-text
"creative direction" field to steer the result (e.g. "high-flying hero"):

- Roster tab: "AI Generate Selected" -- backstory/gimmick/entrance and/or stats.
- Feuds tab: "Suggest Storyline" -- angle + promo beats. "Summarize
  History" gathers every match/segment actually attached to that feud
  (across every show it's spanned) and writes a retrospective "story so
  far" into a marked block in Notes, replacing the previous summary on
  each regeneration rather than stacking copies.
- Tag Teams tab: an AI-generatable shared `backstory` for the team.
- Card tab: "AI Suggest" on the booking panel -- finisher/duration and/or
  a suggested winner/finish (still just fills the form; you click "Book
  Match" yourself). "Generate Recap" on a selected, already-booked match.
  A "Feud File" control lets you abridge that match's recap (or a
  segment's description) into a short, dated log entry appended to one
  of its attached feuds' Notes. "Generate Card" proposes a full slate of
  matches and segments for the selected show at once, informed by active
  feuds/backstories/gimmicks, who currently holds each title, and every
  existing named tag team's membership -- opens a review dialog where
  every proposed item is pre-selected; uncheck anything you don't want,
  then "Add Selected to Card" books only those, through the same booking
  primitives as manual entry. A name the model invents that isn't on the
  actual roster gets that item dropped (a match) or that participant
  dropped (a segment), never silently guessed; a proposed tag match
  crediting a real team's full membership gets that team's members
  grouped onto one side correctly, instead of split by naive alternation.
- Shows tab: "Generate Overview" -- a whole-show recap fed the show's
  full merged card.

**Referencing an existing character**: typing `[[Name]]` into a Creative
Direction field (or the Roster tab's Gimmick box, or a feud's Angle/Notes
boxes) resolves that name against the real roster/tag-team tables and
feeds their actual stored gimmick/backstory/finisher into the prompt, so
the model grounds what it writes in who that person/team really is
instead of inventing a contradicting backstory for them. An unresolved
name (typo, or someone not created yet) is left alone -- no warning, no
blocking, same as if it weren't there.

Configure a provider in the Settings tab (API key + model) -- a key saved
there takes precedence. If you leave it blank, one of these environment
variables is used as a fallback instead:

- `ANTHROPIC_API_KEY`
- `OPENAI_API_KEY`
- `GEMINI_API_KEY`
- `XAI_API_KEY`

API keys entered in the Settings tab are stored in plaintext in
`wrestling_sim.db`, not encrypted.

## Match resolution

Every booking path goes through a single `resolve_match()` seam
(`resolution.py`), with two modes:

- **Manual** -- you always pick the winner and finish yourself. The
  default, and the only option for editing an already-booked match.
- **Weighted RNG** -- rolls the outcome from six competitive stats
  (strength, technique, striking, brawling, aerial, psychology --
  charisma is a promo/crowd stat and stamina only drives duration,
  neither factors into who wins): win probability squares
  each side's power-score gap (so a 100-vs-70 stat gap reads as roughly a
  2-to-1 favorite, not a near coin flip) with a visible odds preview
  before you roll; finish type leans toward submission for
  technique/hold-finisher wrestlers and DQ/countout for brawlers, and a
  title match specifically squeezes non-decisive finishes down to about
  a quarter of their normal rate; duration blends the stamina-driven
  window toward a tight squash-length range as the stat gap widens.

Weighted RNG is reachable from both the Card tab's own "Roll Match"
button (preview-then-commit: rolling locks the result fields, "Book
Match" commits exactly that preview, and changing the lineup afterward
invalidates it) and the AI-generated-card review dialog's "Resolve match
outcomes via" selector (chosen at commit time, not generation time, so
switching modes never re-asks the model).

## Brands and shows

A brand (e.g. RAW, SmackDown, NXT) carries default show type
(weekly/monthly/special event/PPV/house show) and default length in
minutes, auto-filled onto new shows created under it. Weekly/monthly shows
get a "Suggest date" button that fills in +7 days / +1 month from that
brand's most recent same-type show. A live guidance label shows a rough,
advisory match/segment count for the entered length (`card_guidance.py`)
-- not AI-generated, not enforced.

## Roster roles

A roster member's role is Wrestler, Manager, Commentator, Interviewer,
Authority Figure, Referee, or Other. Only Wrestlers can be match participants or
hold a title; any role can be a feud or segment participant. Gender
(Male/Female) is optional and unset by default. The Roster and Card tabs'
"Random" button next to a finisher-move field picks from `finishers.py`'s
list of ~30 real, widely-recognized finishing moves.

## Card (matches + segments)

The Card tab (`screens/matches.py`) shows one unified running order per
show, mixing matches and segments (in-ring promos, backstage interviews,
video packages, match announcements, etc.) in one shared position
sequence (`models.next_card_position()`), freely reorderable afterward --
"Move Up"/"Move Down" call `models.move_card_item()`, which swaps an
item's position with its immediate neighbor regardless of whether that
neighbor is a match or a segment, so a match can swap places with a
promo. This is the tab's own name in the code
(`MatchesScreen`/`matches.py`); the Card label is cosmetic. A match or
segment can be attached to any number of feuds at once (a staging-list
picker, not a single dropdown), and each one's detail line on the Card
tab shows every attached feud.

## Tag teams

Named, persistent tag teams (`screens/tag_teams.py`) carry a status,
notes, and an AI-generatable shared `backstory`, plus members -- no
exclusivity constraint, a wrestler can belong to more than one team at
once. A team's win/loss record is computed from the *historical*
`tag_team_id` stamp on each match's participant rows, not current
membership, so a later roster change never rewrites past results.
Picking a named team for "Team A"/"Team B" when booking a tag match
auto-fills the participant rows with that team's current members as a
fast-fill convenience (still hand-editable, not a binding).

## Leaderboard

"View Leaderboard" on the Roster tab opens a win-rate leaderboard across
every wrestler and every tag team (name/wins/losses/win%, sorted by win%
then total matches), filterable by match type, show, and brand --
the three filters combine, and all default to "(all)".

## Results export

"Export Results" on the Shows tab writes a Markdown results page for a
show (`results_export.py`): the show header, date/venue/brand line, the
show's saved AI overview if present, then the full merged card in
running order with each entry's key details.

## Tests

No test runner dependency needed -- each script asserts and prints on
success:

```bash
.venv/bin/python tests/test_data_layer.py
.venv/bin/python tests/test_resolution.py
.venv/bin/python tests/test_ui_utils.py
.venv/bin/python tests/test_card_guidance.py
.venv/bin/python tests/test_finishers.py
.venv/bin/python tests/test_generation_plumbing.py
.venv/bin/python tests/test_gui_smoke.py
.venv/bin/python tests/test_ui_flow.py
```

## Project layout

- `db.py` / `models.py` -- SQLite schema and CRUD/query layer.
- `resolution.py` -- the match-outcome seam (manual and weighted RNG).
- `results_export.py` -- pure Markdown formatting for a show's results page.
- `card_guidance.py` -- advisory match/segment-count estimate for a show's length.
- `date_utils.py` -- calendar-month arithmetic for the monthly-cadence date suggestion.
- `ui_utils.py` -- shared form-parsing (`parse_optional_int`) and the scrollable-panel helper (`make_scrollable`).
- `finishers.py` -- the common-finishers list + `random_finisher()`.
- `providers/` -- one adapter per LLM vendor (Anthropic, OpenAI, Gemini, Grok) behind a common interface.
- `config.py` -- per-provider settings storage + environment-variable fallback.
- `generation.py` -- the AI generation call contracts: backstory, stats, feud suggestion, match flavor/outcome/recap, segment description, full-card suggestion (team-aware, with its hallucination-resistant resolver), show overview, tag-team backstory, feud log entries, and feud history summaries -- plus the shared `[[Name]]` wikilink-grounding helpers every one of these funnels through.
- `screens/` -- the Tkinter UI, one module per tab, plus `card_review_dialog.py`, `match_history_dialog.py`, `leaderboard_dialog.py`, and `feud_quick_edit_dialog.py` as focused dialogs.
- `tests/` -- headless data-layer/resolution/generation-plumbing tests plus a GUI construction smoke test and a full form-driven end-to-end UI flow test.
