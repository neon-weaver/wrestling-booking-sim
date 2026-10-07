"""
tests/test_data_layer.py
─────────────────────────
Headless checks against db.py/models.py -- no Tkinter import, no real
wrestling_sim.db touched. Run directly: python3 tests/test_data_layer.py
"""

import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db
import models
import results_export
from resolution import resolve_match


def run():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.init_schema(conn)

    # Wrestlers CRUD
    a = models.create_wrestler(conn, ring_name="The Vanguard", alignment="face", strength=70)
    b = models.create_wrestler(conn, ring_name="Iron Marrow", alignment="heel", strength=85)
    assert models.get_wrestler(conn, a)["ring_name"] == "The Vanguard"
    models.update_wrestler(conn, a, gimmick="Masked crusader")
    assert models.get_wrestler(conn, a)["gimmick"] == "Masked crusader"
    assert len(models.list_wrestlers(conn)) == 2

    # Show + match + participants, via resolve_match()
    show_id = models.create_show(conn, name="Test Show #1", show_date="2026-01-01")
    result = resolve_match(
        participants=[{"wrestler_id": a}, {"wrestler_id": b}],
        mode="manual",
        manual_choice={"winner_id": a, "finish": "pinfall", "finisher_move": "Vanguard Slam"},
    )
    match_id = models.record_match(
        conn, show_id=show_id, match_type="singles",
        participants=[{"wrestler_id": a, "team": "A"}, {"wrestler_id": b, "team": "B"}],
        winner_id=result.winner_id, finish=result.finish,
        finisher_move=result.finisher_move, resolution_mode=result.resolution_mode,
    )
    history_a = models.get_match_history(conn, a)
    assert len(history_a) == 1 and history_a[0]["match_id"] == match_id
    participants = models.get_match_participants(conn, match_id)
    assert {p["wrestler_id"] for p in participants} == {a, b}

    # Head-to-head
    h2h = models.get_head_to_head(conn, a, b)
    assert h2h.get(a) == 1

    # Title reign transfer
    title_id = models.create_title(conn, name="Test Championship")
    models.award_title(conn, title_id=title_id, wrestler_id=b, won_date="2026-01-01")
    models.transfer_title(conn, title_id=title_id, new_holder_id=a,
                           match_id=match_id, won_date="2026-01-02")
    reigns = models.get_title_reigns(conn, title_id)
    assert len(reigns) == 2
    assert reigns[-1]["wrestler_id"] == a and reigns[-1]["is_current"] == 1
    assert reigns[0]["is_current"] == 0 and reigns[0]["lost_date"] == "2026-01-02"

    # Retaining a title bumps defense_count instead of opening a new reign,
    # and records the defense against the reign with the match linked.
    models.transfer_title(conn, title_id=title_id, new_holder_id=a,
                           match_id=match_id, won_date="2026-02-01")
    reigns = models.get_title_reigns(conn, title_id)
    assert len(reigns) == 2  # no new reign row
    assert reigns[-1]["defense_count"] == 1

    defenses = models.get_title_defenses(conn, reigns[-1]["reign_id"])
    assert len(defenses) == 1
    assert defenses[0]["match_id"] == match_id
    assert defenses[0]["defended_date"] == "2026-02-01"
    assert defenses[0]["opponents"] == "Iron Marrow"  # everyone but the champion (a)

    # A title can never have two current reigns (DB-level partial unique index)
    try:
        conn.execute(
            "INSERT INTO title_reigns (title_id, wrestler_id, won_date) VALUES (?, ?, ?)",
            (title_id, b, "2026-03-01"),
        )
        conn.commit()
        raise AssertionError("expected sqlite3.IntegrityError for a second current reign")
    except sqlite3.IntegrityError:
        conn.rollback()

    # Feud + participants
    feud_id = models.create_feud(conn, name="Test Feud", status="active")
    models.add_feud_participant(conn, feud_id, a, role="face")
    models.add_feud_participant(conn, feud_id, b, role="heel")
    feud_participants = models.get_feud_participants(conn, feud_id)
    assert len(feud_participants) == 2
    assert {p["feud_role"] for p in feud_participants} == {"face", "heel"}

    # Unified card ordering: a second match and two segments on a fresh
    # show, interleaved, must come back from get_show_card in the order
    # they were actually added, not grouped by table.
    show2_id = models.create_show(conn, name="Card Order Test Show", show_date="2026-03-01")
    seg1_id = models.create_segment(conn, show_id=show2_id, segment_type="backstage_interview",
                                     description="Opening interview.", participants=[{"wrestler_id": a}])
    match2_id = models.record_match(
        conn, show_id=show2_id, participants=[{"wrestler_id": a}, {"wrestler_id": b}],
        winner_id=b, finish="submission",
    )
    seg2_id = models.create_segment(conn, show_id=show2_id, segment_type="other", custom_type="Ambush",
                                     description="Post-match ambush.")
    card = models.get_show_card(conn, show2_id)
    assert [(entry["kind"], entry["id"]) for entry in card] == [
        ("segment", seg1_id), ("match", match2_id), ("segment", seg2_id),
    ], f"card order was not preserved: {card}"
    assert card[0]["participants"] == "The Vanguard"
    assert card[2]["segment_type"] == "Ambush"  # custom_type used as the display label for 'other'

    # Brands: default cadence lookups pick the right row when multiple
    # brands/types are mixed together.
    brand_raw_id = models.create_brand(conn, name="RAW", default_show_type="weekly", default_duration_min=180)
    brand_smackdown_id = models.create_brand(conn, name="SmackDown", default_show_type="weekly",
                                              default_duration_min=120)
    models.create_show(conn, name="RAW Ep 1", show_date="2026-01-05", brand_id=brand_raw_id, show_type="weekly")
    raw_ep2 = models.create_show(conn, name="RAW Ep 2", show_date="2026-01-12", brand_id=brand_raw_id,
                                  show_type="weekly")
    models.create_show(conn, name="SmackDown Ep 1", show_date="2026-01-13", brand_id=brand_smackdown_id,
                        show_type="weekly")
    last_raw = models.get_last_show_for_brand(conn, brand_raw_id, "weekly")
    assert last_raw["show_id"] == raw_ep2, "picked the wrong brand's/type's most recent show"

    print("All data-layer checks passed.")


def run_migration_check():
    """Builds a hand-rolled v1-shaped database (the old height_cm/weight_kg
    columns; minimal shows/matches tables present too, since later
    migrations ALTER TABLE them and that requires the table to actually
    exist -- unlike CREATE TABLE's dangling REFERENCES, which SQLite
    doesn't validate at creation time) and confirms init_schema() migrates
    it all the way to the current SCHEMA_VERSION correctly: columns
    renamed, values converted cm->in / kg->lb, NULLs left alone."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE wrestlers (
            wrestler_id INTEGER PRIMARY KEY AUTOINCREMENT,
            ring_name TEXT NOT NULL,
            real_name TEXT,
            gimmick TEXT,
            alignment TEXT CHECK(alignment IN ('face','heel','tweener')) DEFAULT 'face',
            height_cm INTEGER,
            weight_kg INTEGER,
            hometown TEXT,
            finisher_name TEXT,
            entrance_music TEXT,
            backstory TEXT,
            strength INTEGER DEFAULT 50,
            technique INTEGER DEFAULT 50,
            charisma INTEGER DEFAULT 50,
            stamina INTEGER DEFAULT 50,
            striking INTEGER DEFAULT 50,
            aerial INTEGER DEFAULT 50,
            brawling INTEGER DEFAULT 50,
            psychology INTEGER DEFAULT 50,
            status TEXT CHECK(status IN ('active','injured','inactive','retired')) DEFAULT 'active',
            debut_date TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE shows (
            show_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            show_date TEXT NOT NULL
        );
        CREATE TABLE matches (
            match_id INTEGER PRIMARY KEY AUTOINCREMENT,
            show_id INTEGER NOT NULL,
            feud_id INTEGER
        );
        CREATE TABLE match_participants (
            match_id INTEGER NOT NULL,
            wrestler_id INTEGER NOT NULL,
            team TEXT,
            PRIMARY KEY (match_id, wrestler_id)
        );
        CREATE TABLE feuds (
            feud_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL
        );
    """)
    conn.execute("INSERT INTO wrestlers (ring_name, height_cm, weight_kg) VALUES ('Test A', 188, 113)")
    conn.execute("INSERT INTO wrestlers (ring_name, height_cm, weight_kg) VALUES ('Test B', NULL, NULL)")
    conn.execute("PRAGMA user_version = 1")
    conn.commit()

    db.init_schema(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    a = conn.execute("SELECT * FROM wrestlers WHERE ring_name = 'Test A'").fetchone()
    assert a["height_in"] == 74, f"expected 188cm -> 74in, got {a['height_in']}"
    assert a["weight_lb"] == 249, f"expected 113kg -> 249lb, got {a['weight_lb']}"
    b = conn.execute("SELECT * FROM wrestlers WHERE ring_name = 'Test B'").fetchone()
    assert b["height_in"] is None and b["weight_lb"] is None

    print("Migration check passed.")


def run_v2_to_v3_migration_check():
    """A v2 database (post-imperial-units, pre-title_defenses) with a real
    title reign already in it migrates to v3 cleanly: title_defenses exists,
    the pre-existing reign is untouched, and the table is actually usable
    (a fresh row can be inserted into it) afterward."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    db.init_schema(conn)  # brings a fresh db to the current SCHEMA_VERSION

    wrestler_id = models.create_wrestler(conn, ring_name="Pre-existing Wrestler")
    title_id = models.create_title(conn, name="Pre-existing Title")
    models.award_title(conn, title_id=title_id, wrestler_id=wrestler_id, won_date="2026-01-01")

    # Roll it back to a v2 shape by hand: undo everything v3, v4, AND v5
    # added, simulating a real database that predates any of them -- not
    # just the immediately-preceding version, since SCHEMA_VERSION has
    # moved on more than once since this test was first written.
    conn.executescript("""
        DROP TABLE title_defenses;
        DROP TABLE segment_participants;
        DROP TABLE segment_feuds;
        DROP TABLE segments;
        DROP TABLE brands;
        DROP TABLE match_managers;
        DROP TABLE match_feuds;
        DROP TABLE tag_teams;
        DROP TABLE tag_team_members;
        ALTER TABLE matches ADD COLUMN feud_id INTEGER;
        ALTER TABLE shows DROP COLUMN overview;
        ALTER TABLE match_participants DROP COLUMN tag_team_id;
        ALTER TABLE shows DROP COLUMN brand_id;
        ALTER TABLE shows DROP COLUMN show_type;
        ALTER TABLE shows DROP COLUMN duration_min;
        ALTER TABLE matches DROP COLUMN recap;
        ALTER TABLE wrestlers DROP COLUMN role;
        ALTER TABLE wrestlers DROP COLUMN gender;
        ALTER TABLE wrestlers DROP COLUMN age;
    """)
    conn.execute("PRAGMA user_version = 2")
    conn.commit()

    db.init_schema(conn)  # should now apply exactly the v3 migration... and v4 too, since both are pending

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "title_defenses" in tables

    reign = models.get_current_reign(conn, title_id)
    assert reign is not None and reign["wrestler_id"] == wrestler_id, "pre-existing reign was disturbed"

    # migration 7 (elsewhere in this suite) leaves foreign_keys turned ON
    # for the connection, so this insert needs a match_id that actually
    # exists -- a dummy id would now correctly fail the FK check.
    challenger_id = models.create_wrestler(conn, ring_name="Defense Challenger")
    show_id = models.create_show(conn, name="Defense Test Show", show_date="2026-02-01")
    defense_match_id = models.record_match(
        conn, show_id=show_id, participants=[{"wrestler_id": wrestler_id}, {"wrestler_id": challenger_id}],
        winner_id=wrestler_id, finish="pinfall",
    )
    conn.execute(
        "INSERT INTO title_defenses (reign_id, match_id, defended_date) VALUES (?, ?, ?)",
        (reign["reign_id"], defense_match_id, "2026-02-01"),
    )
    conn.commit()

    print("v2 -> v3 migration check passed.")


def run_v3_to_v4_migration_check():
    """A v3 database (post-title_defenses, pre-brands/segments) with a real
    show and match already in it migrates to v4 cleanly: brands/segments/
    segment_participants exist, shows/matches have their new nullable
    columns, and the pre-existing show/match are untouched."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    db.init_schema(conn)  # brings a fresh db to the current SCHEMA_VERSION

    wrestler_a = models.create_wrestler(conn, ring_name="Pre-existing A")
    wrestler_b = models.create_wrestler(conn, ring_name="Pre-existing B")
    show_id = models.create_show(conn, name="Pre-existing Show", show_date="2026-01-01")
    match_id = models.record_match(
        conn, show_id=show_id, participants=[{"wrestler_id": wrestler_a}, {"wrestler_id": wrestler_b}],
        winner_id=wrestler_a, finish="pinfall",
    )

    # Roll back to a v3 shape: undo the v4 AND v5 additions (v5 too, since
    # SCHEMA_VERSION has moved on again since this test was first written).
    conn.executescript("""
        DROP TABLE segment_participants;
        DROP TABLE segment_feuds;
        DROP TABLE segments;
        DROP TABLE brands;
        DROP TABLE match_managers;
        DROP TABLE match_feuds;
        DROP TABLE tag_teams;
        DROP TABLE tag_team_members;
        ALTER TABLE matches ADD COLUMN feud_id INTEGER;
        ALTER TABLE shows DROP COLUMN overview;
        ALTER TABLE match_participants DROP COLUMN tag_team_id;
        ALTER TABLE shows DROP COLUMN brand_id;
        ALTER TABLE shows DROP COLUMN show_type;
        ALTER TABLE shows DROP COLUMN duration_min;
        ALTER TABLE matches DROP COLUMN recap;
        ALTER TABLE wrestlers DROP COLUMN role;
        ALTER TABLE wrestlers DROP COLUMN gender;
        ALTER TABLE wrestlers DROP COLUMN age;
    """)
    conn.execute("PRAGMA user_version = 3")
    conn.commit()

    db.init_schema(conn)  # should now apply exactly the v4 migration

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"brands", "segments", "segment_participants"} <= tables

    show_cols = {r["name"] for r in conn.execute("PRAGMA table_info(shows)")}
    assert {"brand_id", "show_type", "duration_min"} <= show_cols
    match_cols = {r["name"] for r in conn.execute("PRAGMA table_info(matches)")}
    assert "recap" in match_cols

    show = models.get_show(conn, show_id)
    assert show is not None and show["name"] == "Pre-existing Show", "pre-existing show was disturbed"
    match = models.get_match(conn, match_id)
    assert match is not None and match["winner_id"] == wrestler_a, "pre-existing match was disturbed"

    # The new tables/columns are actually usable afterward.
    brand_id = models.create_brand(conn, name="Test Brand", default_show_type="weekly", default_duration_min=120)
    segment_id = models.create_segment(conn, show_id=show_id, segment_type="in_ring_promo",
                                        description="A promo.", participants=[{"wrestler_id": wrestler_a}])
    assert models.get_brand(conn, brand_id)["name"] == "Test Brand"
    assert models.get_segment(conn, segment_id)["show_id"] == show_id

    print("v3 -> v4 migration check passed.")


def run_v4_to_v5_migration_check():
    """A v4 database (pre-role/gender) with a real, pre-existing wrestler
    migrates to v5 cleanly: that wrestler comes back role='wrestler'
    (the column's DEFAULT, satisfying NOT NULL on the ALTER TABLE ADD
    COLUMN) and gender=NULL (no default -- nobody's assigned one
    retroactively), and both columns/list_wrestlers' role filter and
    update_title are usable afterward."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    db.init_schema(conn)  # brings a fresh db to the current SCHEMA_VERSION

    wrestler_id = models.create_wrestler(conn, ring_name="Pre-existing Wrestler")
    title_id = models.create_title(conn, name="Pre-existing Title")

    conn.executescript("""
        DROP TABLE match_managers;
        DROP TABLE match_feuds;
        DROP TABLE segment_feuds;
        DROP TABLE tag_teams;
        DROP TABLE tag_team_members;
        ALTER TABLE matches ADD COLUMN feud_id INTEGER;
        ALTER TABLE segments ADD COLUMN feud_id INTEGER;
        ALTER TABLE shows DROP COLUMN overview;
        ALTER TABLE match_participants DROP COLUMN tag_team_id;
        ALTER TABLE wrestlers DROP COLUMN role;
        ALTER TABLE wrestlers DROP COLUMN gender;
        ALTER TABLE wrestlers DROP COLUMN age;
    """)
    conn.execute("PRAGMA user_version = 4")
    conn.commit()

    db.init_schema(conn)  # should now apply exactly the v5 migration

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    w = models.get_wrestler(conn, wrestler_id)
    assert w["role"] == "wrestler", f"expected default role 'wrestler', got {w['role']!r}"
    assert w["gender"] is None, f"expected gender NULL (unspecified), got {w['gender']!r}"

    manager_id = models.create_wrestler(conn, ring_name="Test Manager", role="manager", gender="female")
    assert len(models.list_wrestlers(conn, role="wrestler")) == 1
    assert len(models.list_wrestlers(conn, role="manager")) == 1
    assert models.get_wrestler(conn, manager_id)["gender"] == "female"

    models.update_title(conn, title_id, name="Renamed Title", division="Renamed Division")
    updated = models.get_title(conn, title_id)
    assert updated["name"] == "Renamed Title" and updated["division"] == "Renamed Division"

    print("v4 -> v5 migration check passed.")


def run_v5_to_v6_migration_check():
    """A v5 database (pre-age) with a real, pre-existing wrestler migrates
    to v6 cleanly: that wrestler comes back age=NULL, and the column is
    usable afterward."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    db.init_schema(conn)

    wrestler_id = models.create_wrestler(conn, ring_name="Pre-existing Wrestler")

    conn.executescript(
        "DROP TABLE match_managers; DROP TABLE match_feuds; DROP TABLE segment_feuds; "
        "DROP TABLE tag_teams; DROP TABLE tag_team_members; "
        "ALTER TABLE matches ADD COLUMN feud_id INTEGER; ALTER TABLE segments ADD COLUMN feud_id INTEGER; "
        "ALTER TABLE match_participants DROP COLUMN tag_team_id; ALTER TABLE shows DROP COLUMN overview; "
        "ALTER TABLE wrestlers DROP COLUMN age;"
    )
    conn.execute("PRAGMA user_version = 5")
    conn.commit()

    db.init_schema(conn)

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    w = models.get_wrestler(conn, wrestler_id)
    assert w["age"] is None

    models.update_wrestler(conn, wrestler_id, age=34)
    assert models.get_wrestler(conn, wrestler_id)["age"] == 34

    print("v5 -> v6 migration check passed.")


def run_v6_to_v7_migration_check():
    """A hand-rolled, genuinely v6-shaped database (role's CHECK constraint
    still in place, no match_managers table -- unlike a fresh install
    rolled back after the fact, whose wrestlers table never had the CHECK
    to begin with) with a real wrestler and its FK-dependent rows (a match
    participant, a feud participant, a title reign) migrates to v7
    cleanly: the CHECK is gone (an 'interviewer' role -- not in the old
    CHECK list -- can be inserted afterward), every pre-existing row still
    resolves by id, and a fresh insert afterward doesn't collide with the
    rebuilt table's ids."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE wrestlers (
            wrestler_id     INTEGER PRIMARY KEY AUTOINCREMENT,
            ring_name       TEXT NOT NULL,
            real_name       TEXT,
            gimmick         TEXT,
            alignment       TEXT CHECK(alignment IN ('face','heel','tweener')) DEFAULT 'face',
            role            TEXT NOT NULL DEFAULT 'wrestler'
                CHECK(role IN ('wrestler','manager','commentator','authority_figure','referee','other')),
            gender          TEXT CHECK(gender IN ('male','female')),
            age             INTEGER,
            height_in       INTEGER,
            weight_lb       INTEGER,
            hometown        TEXT,
            finisher_name   TEXT,
            entrance_music  TEXT,
            backstory       TEXT,
            strength        INTEGER DEFAULT 50,
            technique       INTEGER DEFAULT 50,
            charisma        INTEGER DEFAULT 50,
            stamina         INTEGER DEFAULT 50,
            striking        INTEGER DEFAULT 50,
            aerial          INTEGER DEFAULT 50,
            brawling        INTEGER DEFAULT 50,
            psychology      INTEGER DEFAULT 50,
            status          TEXT CHECK(status IN ('active','injured','inactive','retired')) DEFAULT 'active',
            debut_date      TEXT,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE shows (
            show_id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT NOT NULL,
            show_date       TEXT NOT NULL,
            venue           TEXT,
            notes           TEXT,
            brand_id        INTEGER,
            show_type       TEXT,
            duration_min    INTEGER,
            created_at      TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE titles (
            title_id        INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT NOT NULL UNIQUE,
            division        TEXT,
            is_active       INTEGER NOT NULL DEFAULT 1,
            created_at      TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE feuds (
            feud_id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT NOT NULL,
            status          TEXT DEFAULT 'active',
            angle           TEXT,
            started_date    TEXT,
            ended_date      TEXT,
            notes           TEXT,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE feud_participants (
            feud_id         INTEGER NOT NULL REFERENCES feuds(feud_id) ON DELETE CASCADE,
            wrestler_id     INTEGER NOT NULL REFERENCES wrestlers(wrestler_id) ON DELETE CASCADE,
            role            TEXT,
            PRIMARY KEY (feud_id, wrestler_id)
        );
        CREATE TABLE matches (
            match_id        INTEGER PRIMARY KEY AUTOINCREMENT,
            show_id         INTEGER NOT NULL REFERENCES shows(show_id) ON DELETE CASCADE,
            match_order     INTEGER NOT NULL DEFAULT 1,
            match_type      TEXT NOT NULL DEFAULT 'singles',
            title_id        INTEGER REFERENCES titles(title_id) ON DELETE SET NULL,
            feud_id         INTEGER REFERENCES feuds(feud_id) ON DELETE SET NULL,
            winner_id       INTEGER REFERENCES wrestlers(wrestler_id) ON DELETE SET NULL,
            finish          TEXT,
            finisher_move   TEXT,
            duration_min    INTEGER,
            notes           TEXT,
            resolution_mode TEXT NOT NULL DEFAULT 'manual',
            recap           TEXT,
            created_at      TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE match_participants (
            match_id        INTEGER NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
            wrestler_id     INTEGER NOT NULL REFERENCES wrestlers(wrestler_id) ON DELETE CASCADE,
            team            TEXT,
            PRIMARY KEY (match_id, wrestler_id)
        );
        CREATE TABLE title_reigns (
            reign_id        INTEGER PRIMARY KEY AUTOINCREMENT,
            title_id        INTEGER NOT NULL REFERENCES titles(title_id) ON DELETE CASCADE,
            wrestler_id     INTEGER NOT NULL REFERENCES wrestlers(wrestler_id) ON DELETE RESTRICT,
            won_match_id    INTEGER REFERENCES matches(match_id) ON DELETE SET NULL,
            lost_match_id   INTEGER REFERENCES matches(match_id) ON DELETE SET NULL,
            won_date        TEXT NOT NULL,
            lost_date       TEXT,
            defense_count   INTEGER NOT NULL DEFAULT 0,
            is_current      INTEGER NOT NULL DEFAULT 1
        );
        CREATE UNIQUE INDEX idx_one_current_reign_per_title
            ON title_reigns(title_id) WHERE is_current = 1;
        CREATE TABLE title_defenses (
            defense_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            reign_id        INTEGER NOT NULL REFERENCES title_reigns(reign_id) ON DELETE CASCADE,
            match_id        INTEGER NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
            defended_date   TEXT NOT NULL
        );
        CREATE TABLE segments (
            segment_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            show_id         INTEGER NOT NULL REFERENCES shows(show_id) ON DELETE CASCADE,
            card_position   INTEGER NOT NULL,
            segment_type    TEXT NOT NULL DEFAULT 'other',
            custom_type     TEXT,
            description     TEXT,
            feud_id         INTEGER REFERENCES feuds(feud_id) ON DELETE SET NULL,
            created_at      TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE segment_participants (
            segment_id      INTEGER NOT NULL REFERENCES segments(segment_id) ON DELETE CASCADE,
            wrestler_id     INTEGER NOT NULL REFERENCES wrestlers(wrestler_id) ON DELETE CASCADE,
            role            TEXT,
            PRIMARY KEY (segment_id, wrestler_id)
        );
        CREATE TABLE brands (
            brand_id             INTEGER PRIMARY KEY AUTOINCREMENT,
            name                 TEXT NOT NULL UNIQUE,
            default_show_type    TEXT,
            default_duration_min INTEGER,
            notes                TEXT,
            created_at           TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE provider_settings (
            provider_id     TEXT PRIMARY KEY,
            api_key         TEXT DEFAULT '',
            model           TEXT DEFAULT ''
        );
        CREATE TABLE app_settings (
            key             TEXT PRIMARY KEY,
            value           TEXT
        );
    """)
    conn.execute("PRAGMA user_version = 6")
    conn.commit()

    wrestler_id = models.create_wrestler(conn, ring_name="Pre-existing Wrestler", role="manager")
    opponent_id = models.create_wrestler(conn, ring_name="Pre-existing Opponent")
    show_id = models.create_show(conn, name="Pre-v7 Show", show_date="2026-01-01")
    # Raw SQL, not models.record_match() -- that function's INSERT already
    # targets the current schema (including tag_team_id, added in v9),
    # which this genuinely v6-shaped match_participants table doesn't have
    # yet on purpose.
    cur = conn.execute(
        "INSERT INTO matches (show_id, match_order, winner_id, finish) VALUES (?, 1, ?, 'pinfall')",
        (show_id, wrestler_id),
    )
    match_id = cur.lastrowid
    conn.execute("INSERT INTO match_participants (match_id, wrestler_id, team) VALUES (?, ?, NULL)",
                 (match_id, wrestler_id))
    conn.execute("INSERT INTO match_participants (match_id, wrestler_id, team) VALUES (?, ?, NULL)",
                 (match_id, opponent_id))
    feud_id = models.create_feud(conn, name="Pre-existing Feud")
    models.add_feud_participant(conn, feud_id, wrestler_id)
    title_id = models.create_title(conn, name="Pre-existing Title")
    models.award_title(conn, title_id=title_id, wrestler_id=wrestler_id, won_date="2026-01-01")
    conn.commit()

    db.init_schema(conn)  # should now apply exactly the v7 (and v8) migrations

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION

    w = models.get_wrestler(conn, wrestler_id)
    assert w is not None and w["ring_name"] == "Pre-existing Wrestler" and w["role"] == "manager", \
        "pre-existing wrestler row was disturbed by the table rebuild"

    assert models.get_match_participants(conn, match_id)[0]["wrestler_id"] in (wrestler_id, opponent_id), \
        "match_participants no longer resolves against the rebuilt wrestlers table"
    assert any(p["wrestler_id"] == wrestler_id for p in models.get_feud_participants(conn, feud_id)), \
        "feud_participants no longer resolves against the rebuilt wrestlers table"
    reign = models.get_current_reign(conn, title_id)
    assert reign is not None and reign["wrestler_id"] == wrestler_id, \
        "title_reigns no longer resolves against the rebuilt wrestlers table"

    interviewer_id = models.create_wrestler(conn, ring_name="Test Interviewer", role="interviewer")
    assert models.get_wrestler(conn, interviewer_id)["role"] == "interviewer", \
        "'interviewer' should be insertable now that role's CHECK constraint is gone"
    assert interviewer_id != wrestler_id and interviewer_id != opponent_id, \
        "new insert collided with an id from before the table rebuild"

    print("v6 -> v7 migration check passed.")


def run_v7_to_v8_migration_check():
    """A v7 database (pre-match_managers) with a real match migrates to v8
    cleanly: match_managers is usable (add/remove/get round-trips), and
    deleting the match cascades the manager row away with it."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    db.init_schema(conn)  # brings a fresh db to the current SCHEMA_VERSION

    wrestler_a = models.create_wrestler(conn, ring_name="Pre-v8 A")
    wrestler_b = models.create_wrestler(conn, ring_name="Pre-v8 B")
    manager_id = models.create_wrestler(conn, ring_name="Pre-v8 Manager", role="manager")
    show_id = models.create_show(conn, name="Pre-v8 Show", show_date="2026-01-01")
    match_id = models.record_match(
        conn, show_id=show_id, participants=[{"wrestler_id": wrestler_a}, {"wrestler_id": wrestler_b}],
        winner_id=wrestler_a, finish="pinfall",
    )

    conn.executescript(
        "DROP TABLE match_managers; DROP TABLE match_feuds; DROP TABLE segment_feuds; "
        "DROP TABLE tag_teams; DROP TABLE tag_team_members; "
        "ALTER TABLE matches ADD COLUMN feud_id INTEGER; ALTER TABLE segments ADD COLUMN feud_id INTEGER; "
        "ALTER TABLE match_participants DROP COLUMN tag_team_id; ALTER TABLE shows DROP COLUMN overview;"
    )
    conn.execute("PRAGMA user_version = 7")
    conn.commit()

    db.init_schema(conn)  # should now apply exactly the v8 migration

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "match_managers" in tables

    models.add_match_manager(conn, match_id, manager_id)
    assert [m["wrestler_id"] for m in models.get_match_managers(conn, match_id)] == [manager_id]

    models.delete_match(conn, match_id)
    assert models.get_match_managers(conn, match_id) == [], \
        "match_managers should cascade-delete when its match is deleted"

    print("v7 -> v8 migration check passed.")


def run_v8_to_v9_migration_check():
    """A v8 database (pre-tag_teams) with a real match migrates to v9
    cleanly: tag_teams/tag_team_members exist and are usable, and a
    pre-existing match_participants row comes back with tag_team_id NULL
    (never silently populated by the migration itself)."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    db.init_schema(conn)  # brings a fresh db to the current SCHEMA_VERSION

    wrestler_a = models.create_wrestler(conn, ring_name="Pre-v9 A")
    wrestler_b = models.create_wrestler(conn, ring_name="Pre-v9 B")
    show_id = models.create_show(conn, name="Pre-v9 Show", show_date="2026-01-01")
    match_id = models.record_match(
        conn, show_id=show_id, participants=[{"wrestler_id": wrestler_a}, {"wrestler_id": wrestler_b}],
        winner_id=wrestler_a, finish="pinfall",
    )

    conn.executescript("DROP TABLE tag_teams; DROP TABLE tag_team_members; "
                        "DROP TABLE match_feuds; DROP TABLE segment_feuds; "
                        "ALTER TABLE matches ADD COLUMN feud_id INTEGER; "
                        "ALTER TABLE segments ADD COLUMN feud_id INTEGER; "
                        "ALTER TABLE match_participants DROP COLUMN tag_team_id; "
                        "ALTER TABLE shows DROP COLUMN overview;")
    conn.execute("PRAGMA user_version = 8")
    conn.commit()

    db.init_schema(conn)  # should now apply the v9, v10, and v11 migrations

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"tag_teams", "tag_team_members"} <= tables

    participants = models.get_match_participants(conn, match_id)
    assert all(p["tag_team_id"] is None for p in participants), \
        "a pre-existing match's participants should not get a tag_team_id backfilled by the migration"

    tag_team_id = models.create_tag_team(conn, name="Migration Test Team")
    models.add_tag_team_member(conn, tag_team_id, wrestler_a)
    assert [m["wrestler_id"] for m in models.get_tag_team_members(conn, tag_team_id)] == [wrestler_a]

    print("v8 -> v9 migration check passed.")


def run_v9_to_v10_migration_check():
    """A v9 database (pre-backstory/pre-overview) with a real tag team and
    show migrates to v10 cleanly: both new columns exist, NULL for
    pre-existing rows, and usable afterward via update_tag_team/
    update_show."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    db.init_schema(conn)  # brings a fresh db to the current SCHEMA_VERSION

    show_id = models.create_show(conn, name="Pre-v10 Show", show_date="2026-01-01")
    team_id = models.create_tag_team(conn, name="Pre-v10 Team")

    conn.executescript(
        "ALTER TABLE shows DROP COLUMN overview; ALTER TABLE tag_teams DROP COLUMN backstory; "
        "DROP TABLE match_feuds; DROP TABLE segment_feuds; "
        "ALTER TABLE matches ADD COLUMN feud_id INTEGER; ALTER TABLE segments ADD COLUMN feud_id INTEGER;"
    )
    conn.execute("PRAGMA user_version = 9")
    conn.commit()

    db.init_schema(conn)  # should now apply the v10 and v11 migrations

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert models.get_show(conn, show_id)["overview"] is None
    assert models.get_tag_team(conn, team_id)["backstory"] is None

    models.update_show(conn, show_id, overview="A hard-hitting show from start to finish.")
    assert models.get_show(conn, show_id)["overview"] == "A hard-hitting show from start to finish."

    models.update_tag_team(conn, team_id, backstory="Forged in a tag team tournament.")
    assert models.get_tag_team(conn, team_id)["backstory"] == "Forged in a tag team tournament."

    print("v9 -> v10 migration check passed.")


def run_v10_to_v11_migration_check():
    """A v10 database with a match and a segment each carrying a single
    feud_id migrates to v11 cleanly: the junction tables exist and hold
    exactly that one feud-to-item row each, and the old feud_id columns
    are gone from both matches and segments."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA user_version = 0")
    conn.commit()
    db.init_schema(conn)  # brings a fresh db to the current SCHEMA_VERSION

    wa = models.create_wrestler(conn, ring_name="Pre-v11 A", role="wrestler")
    wb = models.create_wrestler(conn, ring_name="Pre-v11 B", role="wrestler")
    feud_id = models.create_feud(conn, name="Pre-v11 Feud")
    show_id = models.create_show(conn, name="Pre-v11 Show", show_date="2026-01-01")
    match_id = models.record_match(
        conn, show_id=show_id, match_type="singles",
        participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
        winner_id=wa, finish="pin", feud_ids=[feud_id],
    )
    segment_id = models.create_segment(
        conn, show_id=show_id, segment_type="promo",
        participants=[{"wrestler_id": wa}], feud_ids=[feud_id],
    )

    conn.executescript(
        "DROP TABLE match_feuds; DROP TABLE segment_feuds; "
        "ALTER TABLE matches ADD COLUMN feud_id INTEGER; "
        "ALTER TABLE segments ADD COLUMN feud_id INTEGER;"
    )
    conn.execute("UPDATE matches SET feud_id = ? WHERE match_id = ?", (feud_id, match_id))
    conn.execute("UPDATE segments SET feud_id = ? WHERE segment_id = ?", (feud_id, segment_id))
    conn.execute("PRAGMA user_version = 10")
    conn.commit()

    db.init_schema(conn)  # should now apply the v11 migration

    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION

    match_feuds = models.get_match_feuds(conn, match_id)
    assert [f["feud_id"] for f in match_feuds] == [feud_id]
    segment_feuds = models.get_segment_feuds(conn, segment_id)
    assert [f["feud_id"] for f in segment_feuds] == [feud_id]

    match_columns = {row[1] for row in conn.execute("PRAGMA table_info(matches)")}
    segment_columns = {row[1] for row in conn.execute("PRAGMA table_info(segments)")}
    assert "feud_id" not in match_columns
    assert "feud_id" not in segment_columns

    print("v10 -> v11 migration check passed.")


def run_feud_junction_crud_check():
    """update_match_feuds/update_segment_feuds full-replace round-trips
    cleanly down from two feuds to one, and down to zero."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.init_schema(conn)

    wa = models.create_wrestler(conn, ring_name="Junction A", role="wrestler")
    feud_1 = models.create_feud(conn, name="Junction Feud 1")
    feud_2 = models.create_feud(conn, name="Junction Feud 2")
    show_id = models.create_show(conn, name="Junction Show", show_date="2026-01-01")

    match_id = models.record_match(
        conn, show_id=show_id, match_type="singles",
        participants=[{"wrestler_id": wa, "team": "A"}],
        winner_id=wa, finish="pin", feud_ids=[feud_1, feud_2],
    )
    assert {f["feud_id"] for f in models.get_match_feuds(conn, match_id)} == {feud_1, feud_2}

    models.update_match_feuds(conn, match_id, [feud_1])
    assert [f["feud_id"] for f in models.get_match_feuds(conn, match_id)] == [feud_1]

    models.update_match_feuds(conn, match_id, [])
    assert models.get_match_feuds(conn, match_id) == []

    segment_id = models.create_segment(
        conn, show_id=show_id, segment_type="promo",
        participants=[{"wrestler_id": wa}], feud_ids=[feud_1, feud_2],
    )
    assert {f["feud_id"] for f in models.get_segment_feuds(conn, segment_id)} == {feud_1, feud_2}

    models.update_segment_feuds(conn, segment_id, [feud_2])
    assert [f["feud_id"] for f in models.get_segment_feuds(conn, segment_id)] == [feud_2]

    models.update_segment_feuds(conn, segment_id, [])
    assert models.get_segment_feuds(conn, segment_id) == []

    print("Feud junction CRUD check passed.")


def run_wrestler_record_check():
    """get_wrestler_record tallies wins/losses across a known multi-match
    history the same way match_history_dialog.py's per-row Result column
    does -- a teammate's pin still counts as a win, and a no_contest
    (winner_id NULL) counts toward neither."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.init_schema(conn)

    wa = models.create_wrestler(conn, ring_name="Record A", role="wrestler")
    wb = models.create_wrestler(conn, ring_name="Record B", role="wrestler")
    wc = models.create_wrestler(conn, ring_name="Record C", role="wrestler")
    wd = models.create_wrestler(conn, ring_name="Record D", role="wrestler")
    show_id = models.create_show(conn, name="Record Show", show_date="2026-01-01")

    # Match 1: wa beats wb directly.
    models.record_match(
        conn, show_id=show_id, match_type="singles",
        participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
        winner_id=wa, finish="pin",
    )
    # Match 2: wa loses to wb.
    models.record_match(
        conn, show_id=show_id, match_type="singles",
        participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
        winner_id=wb, finish="pin",
    )
    # Match 3: tag match -- wa's teammate wc gets the pin, still a win for wa.
    models.record_match(
        conn, show_id=show_id, match_type="tag",
        participants=[
            {"wrestler_id": wa, "team": "A"}, {"wrestler_id": wc, "team": "A"},
            {"wrestler_id": wb, "team": "B"}, {"wrestler_id": wd, "team": "B"},
        ],
        winner_id=wc, finish="pin",
    )
    # Match 4: no_contest -- counts toward neither.
    models.record_match(
        conn, show_id=show_id, match_type="singles",
        participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
        winner_id=None, finish="no_contest",
    )
    # Match 5: a second show -- wa beats wb again, singles.
    show2_id = models.create_show(conn, name="Record Show 2", show_date="2026-01-08")
    models.record_match(
        conn, show_id=show2_id, match_type="singles",
        participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
        winner_id=wa, finish="pin",
    )

    record = models.get_wrestler_record(conn, wa)
    assert record == {"wins": 3, "losses": 1, "total": 4}

    # match_type filter: the tag win (match 3) is the only non-singles
    # result, so filtering to "singles" drops it, and filtering to "tag"
    # keeps only it.
    singles_record = models.get_wrestler_record(conn, wa, match_type="singles")
    assert singles_record == {"wins": 2, "losses": 1, "total": 3}
    tag_record = models.get_wrestler_record(conn, wa, match_type="tag")
    assert tag_record == {"wins": 1, "losses": 0, "total": 1}

    # show_id filter: the first show has matches 1-4 (3 decisions), the
    # second show has just match 5.
    show1_record = models.get_wrestler_record(conn, wa, show_id=show_id)
    assert show1_record == {"wins": 2, "losses": 1, "total": 3}
    show2_record = models.get_wrestler_record(conn, wa, show_id=show2_id)
    assert show2_record == {"wins": 1, "losses": 0, "total": 1}

    # Combined filter: show 1, singles only -- excludes the tag win.
    combined_record = models.get_wrestler_record(conn, wa, match_type="singles", show_id=show_id)
    assert combined_record == {"wins": 1, "losses": 1, "total": 2}

    print("get_wrestler_record check passed.")


def run_tag_team_record_filter_check():
    """get_tag_team_record's match_type/show_id filters narrow the tally
    the same way get_wrestler_record's do."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.init_schema(conn)

    wa = models.create_wrestler(conn, ring_name="Team Filter A", role="wrestler")
    wb = models.create_wrestler(conn, ring_name="Team Filter B", role="wrestler")
    wc = models.create_wrestler(conn, ring_name="Team Filter C", role="wrestler")
    wd = models.create_wrestler(conn, ring_name="Team Filter D", role="wrestler")
    team_id = models.create_tag_team(conn, name="The Filterers")
    show1_id = models.create_show(conn, name="Team Filter Show 1", show_date="2026-02-01")
    show2_id = models.create_show(conn, name="Team Filter Show 2", show_date="2026-02-08")

    # Show 1, tag match: the team (wa/wb) wins.
    models.record_match(
        conn, show_id=show1_id, match_type="tag",
        participants=[
            {"wrestler_id": wa, "team": "A", "tag_team_id": team_id},
            {"wrestler_id": wb, "team": "A", "tag_team_id": team_id},
            {"wrestler_id": wc, "team": "B"}, {"wrestler_id": wd, "team": "B"},
        ],
        winner_id=wa, finish="pin",
    )
    # Show 2, tag match: the team loses.
    models.record_match(
        conn, show_id=show2_id, match_type="tag",
        participants=[
            {"wrestler_id": wa, "team": "A", "tag_team_id": team_id},
            {"wrestler_id": wb, "team": "A", "tag_team_id": team_id},
            {"wrestler_id": wc, "team": "B"}, {"wrestler_id": wd, "team": "B"},
        ],
        winner_id=wc, finish="pin",
    )
    # Show 1, singles match stamped with the same tag_team_id (e.g. a
    # one-off singles outing credited to a team member) -- should be
    # excluded by a match_type="tag" filter.
    models.record_match(
        conn, show_id=show1_id, match_type="singles",
        participants=[
            {"wrestler_id": wa, "team": "A", "tag_team_id": team_id},
            {"wrestler_id": wc, "team": "B"},
        ],
        winner_id=wa, finish="pin",
    )

    full_record = models.get_tag_team_record(conn, team_id)
    assert full_record == {"wins": 2, "losses": 1, "total": 3}

    tag_only = models.get_tag_team_record(conn, team_id, match_type="tag")
    assert tag_only == {"wins": 1, "losses": 1, "total": 2}

    show1_only = models.get_tag_team_record(conn, team_id, show_id=show1_id)
    assert show1_only == {"wins": 2, "losses": 0, "total": 2}

    show2_only = models.get_tag_team_record(conn, team_id, show_id=show2_id)
    assert show2_only == {"wins": 0, "losses": 1, "total": 1}

    print("get_tag_team_record filter check passed.")


def run_record_brand_filter_check():
    """get_wrestler_record/get_tag_team_record's brand_id filter narrows
    to just the matches booked under shows on that brand, the same way
    the match_type/show_id filters already do."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.init_schema(conn)

    wa = models.create_wrestler(conn, ring_name="Brand Filter A", role="wrestler")
    wb = models.create_wrestler(conn, ring_name="Brand Filter B", role="wrestler")
    team_id = models.create_tag_team(conn, name="The Brand Filterers")
    brand1_id = models.create_brand(conn, name="Brand One")
    brand2_id = models.create_brand(conn, name="Brand Two")
    show1_id = models.create_show(conn, name="Brand One Show", show_date="2026-03-01", brand_id=brand1_id)
    show2_id = models.create_show(conn, name="Brand Two Show", show_date="2026-03-08", brand_id=brand2_id)

    # Brand One: wa (and the team) win.
    models.record_match(
        conn, show_id=show1_id, match_type="tag",
        participants=[
            {"wrestler_id": wa, "team": "A", "tag_team_id": team_id},
            {"wrestler_id": wb, "team": "B"},
        ],
        winner_id=wa, finish="pin",
    )
    # Brand Two: wa (and the team) lose.
    models.record_match(
        conn, show_id=show2_id, match_type="tag",
        participants=[
            {"wrestler_id": wa, "team": "A", "tag_team_id": team_id},
            {"wrestler_id": wb, "team": "B"},
        ],
        winner_id=wb, finish="pin",
    )

    brand1_wrestler = models.get_wrestler_record(conn, wa, brand_id=brand1_id)
    assert brand1_wrestler == {"wins": 1, "losses": 0, "total": 1}
    brand2_wrestler = models.get_wrestler_record(conn, wa, brand_id=brand2_id)
    assert brand2_wrestler == {"wins": 0, "losses": 1, "total": 1}

    brand1_team = models.get_tag_team_record(conn, team_id, brand_id=brand1_id)
    assert brand1_team == {"wins": 1, "losses": 0, "total": 1}
    brand2_team = models.get_tag_team_record(conn, team_id, brand_id=brand2_id)
    assert brand2_team == {"wins": 0, "losses": 1, "total": 1}

    print("Record brand-filter check passed.")


def run_feud_card_check():
    """get_feud_card gathers every match/segment attached to a feud across
    every show (not just one), in the right shape, sorted chronologically
    by show_date."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.init_schema(conn)

    wa = models.create_wrestler(conn, ring_name="Feud Card A", role="wrestler")
    wb = models.create_wrestler(conn, ring_name="Feud Card B", role="wrestler")
    feud_id = models.create_feud(conn, name="Feud Card Storyline")
    show_early = models.create_show(conn, name="Early Show", show_date="2026-04-01")
    show_late = models.create_show(conn, name="Late Show", show_date="2026-04-15")

    # Booked out of chronological order to prove sorting is by show_date,
    # not insertion order.
    models.create_segment(
        conn, show_id=show_late, segment_type="in_ring_promo",
        description="A heated confrontation.", participants=[{"wrestler_id": wa}],
        feud_ids=[feud_id],
    )
    models.record_match(
        conn, show_id=show_early, match_type="singles",
        participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
        winner_id=wa, finish="pinfall", feud_ids=[feud_id],
    )

    history = models.get_feud_card(conn, feud_id)
    assert len(history) == 2
    assert [e["kind"] for e in history] == ["match", "segment"], \
        "the early show's match should come before the late show's segment"
    assert history[0]["show_name"] == "Early Show"
    assert history[0]["winner"] == "Feud Card A"
    assert history[1]["show_name"] == "Late Show"
    assert history[1]["description"] == "A heated confrontation."

    print("get_feud_card check passed.")


def run_update_show_check():
    """update_show persists every allowed field and silently ignores
    anything outside that allow-list, matching update_feud/update_brand's
    existing shape."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.init_schema(conn)

    show_id = models.create_show(conn, name="Original Name", show_date="2026-01-01")
    models.update_show(
        conn, show_id, name="Renamed Show", venue="New Arena",
        notes="Booker's notes.", overview="Generated overview text.",
        show_id_should_be_ignored=999,
    )
    updated = models.get_show(conn, show_id)
    assert updated["name"] == "Renamed Show"
    assert updated["venue"] == "New Arena"
    assert updated["notes"] == "Booker's notes."
    assert updated["overview"] == "Generated overview text."
    assert updated["show_id"] == show_id, "an unrecognized kwarg must never affect the row"

    print("update_show check passed.")


def run_tag_team_check():
    """Full tag-team CRUD + membership (including one wrestler on two
    teams at once -- no exclusivity constraint) + get_tag_team_record's
    win/loss tallying against the historical tag_team_id stamp, not
    current membership."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.init_schema(conn)

    a = models.create_wrestler(conn, ring_name="Tag CRUD A")
    b = models.create_wrestler(conn, ring_name="Tag CRUD B")
    opponent = models.create_wrestler(conn, ring_name="Tag CRUD Opponent")

    team_id = models.create_tag_team(conn, name="The Test Duo", notes="A tag team for testing.",
                                      backstory="Met in a rival promotion's tournament.")
    assert models.get_tag_team(conn, team_id)["name"] == "The Test Duo"
    assert models.get_tag_team(conn, team_id)["backstory"] == "Met in a rival promotion's tournament."

    models.update_tag_team(conn, team_id, backstory="Revised backstory.")
    assert models.get_tag_team(conn, team_id)["backstory"] == "Revised backstory."

    models.add_tag_team_member(conn, team_id, a)
    models.add_tag_team_member(conn, team_id, b)
    assert {m["wrestler_id"] for m in models.get_tag_team_members(conn, team_id)} == {a, b}

    # No exclusivity -- a can also join a second team.
    second_team_id = models.create_tag_team(conn, name="A's Other Team")
    models.add_tag_team_member(conn, second_team_id, a)
    assert {m["wrestler_id"] for m in models.get_tag_team_members(conn, second_team_id)} == {a}
    assert a in {m["wrestler_id"] for m in models.get_tag_team_members(conn, team_id)}, \
        "a should still be in the first team too -- no exclusivity constraint"

    models.remove_tag_team_member(conn, second_team_id, a)
    assert models.get_tag_team_members(conn, second_team_id) == []

    models.update_tag_team(conn, team_id, status="disbanded")
    assert models.get_tag_team(conn, team_id)["status"] == "disbanded"
    assert team_id not in [t["tag_team_id"] for t in models.list_tag_teams(conn, status="active")]

    show_id = models.create_show(conn, name="Tag Team Record Show", show_date="2026-01-01")

    def _book(winner_id, finish="pinfall"):
        return models.record_match(
            conn, show_id=show_id,
            participants=[
                {"wrestler_id": a, "team": "A", "tag_team_id": team_id},
                {"wrestler_id": b, "team": "A", "tag_team_id": team_id},
                {"wrestler_id": opponent, "team": "B"},
            ],
            winner_id=winner_id, finish=finish, match_type="tag",
        )

    _book(a)          # win (team's side wins)
    _book(a)          # win
    _book(opponent)   # loss
    _book(None, finish="no_contest")  # neither

    record = models.get_tag_team_record(conn, team_id)
    assert record == {"wins": 2, "losses": 1, "total": 3}, record

    matches = models.get_tag_team_matches(conn, team_id)
    assert len(matches) == 4  # all 4, including the no_contest -- record filters it, matches doesn't

    models.delete_tag_team(conn, team_id)
    assert models.get_tag_team(conn, team_id) is None
    surviving_participants = models.get_match_participants(conn, matches[0]["match_id"])
    assert all(p["tag_team_id"] is None for p in surviving_participants), \
        "deleting a tag team should SET NULL its stamp on past matches, not delete those matches"

    print("Tag team check passed.")


def run_match_editing_check():
    """update_match/update_match_participants_teams/delete_match/
    move_card_item: editing a match's fields persists without touching
    participants; deleting a match that ended a title reign clears the FK
    reference (SET NULL) rather than being blocked; move_card_item swaps a
    match's position with an adjacent segment's, in both directions."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.init_schema(conn)

    a = models.create_wrestler(conn, ring_name="Edit Test A")
    b = models.create_wrestler(conn, ring_name="Edit Test B")
    show_id = models.create_show(conn, name="Edit Test Show", show_date="2026-01-01")

    match_id = models.record_match(
        conn, show_id=show_id, participants=[{"wrestler_id": a}, {"wrestler_id": b}],
        winner_id=a, finish="pinfall",
    )

    models.update_match(conn, match_id, winner_id=b, finish="submission", notes="Edited.")
    updated = models.get_match(conn, match_id)
    assert updated["winner_id"] == b
    assert updated["finish"] == "submission"
    assert updated["notes"] == "Edited."
    participants_after_edit = models.get_match_participants(conn, match_id)
    assert {p["wrestler_id"] for p in participants_after_edit} == {a, b}, \
        "update_match must not touch who's in the match"

    models.update_match_participants_teams(conn, match_id, {a: "A", b: "B"})
    team_by_id = {p["wrestler_id"]: p["team"] for p in models.get_match_participants(conn, match_id)}
    assert team_by_id == {a: "A", b: "B"}

    title_id = models.create_title(conn, name="Edit Test Title")
    models.award_title(conn, title_id=title_id, wrestler_id=a, won_date="2026-01-01")
    models.transfer_title(conn, title_id=title_id, new_holder_id=b, won_date="2026-01-02", match_id=match_id)
    reign = models.get_current_reign(conn, title_id)
    assert reign["wrestler_id"] == b and reign["won_match_id"] == match_id

    models.delete_match(conn, match_id)
    assert models.get_match(conn, match_id) is None
    reign_after_delete = models.get_current_reign(conn, title_id)
    assert reign_after_delete is not None, "the reign row itself should survive the match's deletion"
    assert reign_after_delete["won_match_id"] is None, "the FK reference should go NULL, not block the delete"

    show2_id = models.create_show(conn, name="Move Test Show", show_date="2026-02-01")
    seg_id = models.create_segment(conn, show_id=show2_id, segment_type="in_ring_promo", description="promo")
    match2_id = models.record_match(
        conn, show_id=show2_id, participants=[{"wrestler_id": a}, {"wrestler_id": b}],
        winner_id=a, finish="pinfall",
    )
    assert [e["kind"] for e in models.get_show_card(conn, show2_id)] == ["segment", "match"]
    models.move_card_item(conn, show2_id, "match", match2_id, "up")
    assert [e["kind"] for e in models.get_show_card(conn, show2_id)] == ["match", "segment"]
    models.move_card_item(conn, show2_id, "match", match2_id, "down")
    assert [e["kind"] for e in models.get_show_card(conn, show2_id)] == ["segment", "match"]

    print("Match editing/delete/reorder check passed.")


def run_format_show_results_check():
    """format_show_results's Markdown output carries the show's overview
    verbatim and every card entry's key details -- participants, winner/
    finish, and the feud suffix for an entry that has one."""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.init_schema(conn)

    wa = models.create_wrestler(conn, ring_name="Export A", role="wrestler")
    wb = models.create_wrestler(conn, ring_name="Export B", role="wrestler")
    feud_id = models.create_feud(conn, name="Export Feud")
    show_id = models.create_show(conn, name="Export Show", show_date="2026-03-01", venue="The Arena")
    models.update_show(conn, show_id, overview="A night to remember.")

    models.record_match(
        conn, show_id=show_id, match_type="singles",
        participants=[{"wrestler_id": wa, "team": "A"}, {"wrestler_id": wb, "team": "B"}],
        winner_id=wa, finish="pinfall", feud_ids=[feud_id],
    )
    models.create_segment(
        conn, show_id=show_id, segment_type="in_ring_promo",
        description="Fires up the crowd.", participants=[{"wrestler_id": wa}],
    )

    show = models.get_show(conn, show_id)
    card = models.get_show_card(conn, show_id)
    text = results_export.format_show_results(show, card)

    assert "Export Show" in text
    assert "A night to remember." in text
    assert "Export A" in text and "Export B" in text
    assert "pinfall" in text
    assert "Export Feud" in text
    assert "Fires up the crowd." in text

    print("format_show_results check passed.")


if __name__ == "__main__":
    run()
    run_migration_check()
    run_v2_to_v3_migration_check()
    run_v3_to_v4_migration_check()
    run_v4_to_v5_migration_check()
    run_v5_to_v6_migration_check()
    run_v6_to_v7_migration_check()
    run_v7_to_v8_migration_check()
    run_v8_to_v9_migration_check()
    run_v9_to_v10_migration_check()
    run_v10_to_v11_migration_check()
    run_feud_junction_crud_check()
    run_wrestler_record_check()
    run_tag_team_record_filter_check()
    run_record_brand_filter_check()
    run_feud_card_check()
    run_update_show_check()
    run_tag_team_check()
    run_match_editing_check()
    run_format_show_results_check()
