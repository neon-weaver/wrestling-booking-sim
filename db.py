"""
db.py
─────
SQLite connection + schema for the wrestling booking simulator.

init_schema() has two paths, both keyed off PRAGMA user_version:

- A brand-new database (version 0) gets SCHEMA_SQL applied once via
  executescript(). SCHEMA_SQL is always kept in its *current* shape, so a
  fresh install jumps straight to SCHEMA_VERSION with nothing to migrate.
- An existing database steps through MIGRATIONS one version at a time,
  bumping user_version after each, so a partially-applied upgrade (an
  interrupted run) resumes from where it stopped rather than skipping a
  step. Re-running against an already-current database is a no-op.

Adding a schema change therefore means two edits, not one: the new shape
in SCHEMA_SQL (for fresh installs) *and* a MIGRATIONS entry (for the live
database), plus a bump to SCHEMA_VERSION.

Every connection turns foreign keys on explicitly -- SQLite defaults that
off per-connection. Two consequences worth knowing before writing a
migration:

- FK enforcement is ON while migrations run, which makes SQLite validate
  a REFERENCES target eagerly instead of tolerating a dangling one. A
  migration that creates a table referencing another needs that other
  table to already exist -- real databases always have it, but a
  hand-rolled "old schema" test fixture may not.
- Migration 7 (the role CHECK-constraint removal) does the full table-
  rebuild dance and ends with an explicit PRAGMA foreign_keys = ON. A
  pragma set inside executescript() outlives the statement that set it
  and persists for the rest of that connection's life.
"""

import sqlite3
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "wrestling_sim.db"

SCHEMA_VERSION = 11

SCHEMA_SQL = """
CREATE TABLE brands (
    brand_id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name                 TEXT NOT NULL UNIQUE,
    default_show_type    TEXT CHECK(default_show_type IN ('weekly','monthly','special_event','ppv','houseshow')),
    default_duration_min INTEGER,
    notes                TEXT,
    created_at           TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE wrestlers (
    wrestler_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    ring_name       TEXT NOT NULL,
    real_name       TEXT,
    gimmick         TEXT,
    alignment       TEXT CHECK(alignment IN ('face','heel','tweener')) DEFAULT 'face',
    role            TEXT NOT NULL DEFAULT 'wrestler',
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
    overview        TEXT,
    brand_id        INTEGER REFERENCES brands(brand_id) ON DELETE SET NULL,
    show_type       TEXT CHECK(show_type IN ('weekly','monthly','special_event','ppv','houseshow')),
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
    status          TEXT CHECK(status IN ('active','cooling','blown_off','dormant')) DEFAULT 'active',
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
    winner_id       INTEGER REFERENCES wrestlers(wrestler_id) ON DELETE SET NULL,
    finish          TEXT,
    finisher_move   TEXT,
    duration_min    INTEGER,
    notes           TEXT,
    resolution_mode TEXT NOT NULL DEFAULT 'manual',
    recap           TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE tag_teams (
    tag_team_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT NOT NULL,
    status          TEXT CHECK(status IN ('active','disbanded')) DEFAULT 'active',
    notes           TEXT,
    backstory       TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE tag_team_members (
    tag_team_id     INTEGER NOT NULL REFERENCES tag_teams(tag_team_id) ON DELETE CASCADE,
    wrestler_id     INTEGER NOT NULL REFERENCES wrestlers(wrestler_id) ON DELETE CASCADE,
    PRIMARY KEY (tag_team_id, wrestler_id)
);

CREATE TABLE match_participants (
    match_id        INTEGER NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
    wrestler_id     INTEGER NOT NULL REFERENCES wrestlers(wrestler_id) ON DELETE CASCADE,
    team            TEXT,
    tag_team_id     INTEGER REFERENCES tag_teams(tag_team_id) ON DELETE SET NULL,
    PRIMARY KEY (match_id, wrestler_id)
);

CREATE TABLE match_managers (
    match_id        INTEGER NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
    wrestler_id     INTEGER NOT NULL REFERENCES wrestlers(wrestler_id) ON DELETE CASCADE,
    PRIMARY KEY (match_id, wrestler_id)
);

CREATE TABLE match_feuds (
    match_id        INTEGER NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
    feud_id         INTEGER NOT NULL REFERENCES feuds(feud_id) ON DELETE CASCADE,
    PRIMARY KEY (match_id, feud_id)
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
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE segment_feuds (
    segment_id      INTEGER NOT NULL REFERENCES segments(segment_id) ON DELETE CASCADE,
    feud_id         INTEGER NOT NULL REFERENCES feuds(feud_id) ON DELETE CASCADE,
    PRIMARY KEY (segment_id, feud_id)
);

CREATE TABLE segment_participants (
    segment_id      INTEGER NOT NULL REFERENCES segments(segment_id) ON DELETE CASCADE,
    wrestler_id     INTEGER NOT NULL REFERENCES wrestlers(wrestler_id) ON DELETE CASCADE,
    role            TEXT,
    PRIMARY KEY (segment_id, wrestler_id)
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
"""

# Applied in order when upgrading an existing database from (version - 1) to
# version. Brand-new databases skip these entirely -- they get SCHEMA_SQL
# above, already in its current shape, and jump straight to SCHEMA_VERSION.
MIGRATIONS: dict[int, str] = {
    2: """
        ALTER TABLE wrestlers RENAME COLUMN height_cm TO height_in;
        ALTER TABLE wrestlers RENAME COLUMN weight_kg TO weight_lb;
        UPDATE wrestlers SET height_in = CAST(ROUND(height_in * 0.393701) AS INTEGER)
            WHERE height_in IS NOT NULL;
        UPDATE wrestlers SET weight_lb = CAST(ROUND(weight_lb * 2.20462) AS INTEGER)
            WHERE weight_lb IS NOT NULL;
    """,
    3: """
        CREATE TABLE title_defenses (
            defense_id      INTEGER PRIMARY KEY AUTOINCREMENT,
            reign_id        INTEGER NOT NULL REFERENCES title_reigns(reign_id) ON DELETE CASCADE,
            match_id        INTEGER NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
            defended_date   TEXT NOT NULL
        );
    """,
    4: """
        CREATE TABLE brands (
            brand_id             INTEGER PRIMARY KEY AUTOINCREMENT,
            name                 TEXT NOT NULL UNIQUE,
            default_show_type    TEXT CHECK(default_show_type IN ('weekly','monthly','special_event','ppv','houseshow')),
            default_duration_min INTEGER,
            notes                TEXT,
            created_at           TEXT NOT NULL DEFAULT (datetime('now'))
        );
        ALTER TABLE shows ADD COLUMN brand_id INTEGER REFERENCES brands(brand_id) ON DELETE SET NULL;
        ALTER TABLE shows ADD COLUMN show_type TEXT CHECK(show_type IN ('weekly','monthly','special_event','ppv','houseshow'));
        ALTER TABLE shows ADD COLUMN duration_min INTEGER;
        ALTER TABLE matches ADD COLUMN recap TEXT;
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
    """,
    5: """
        ALTER TABLE wrestlers ADD COLUMN role TEXT NOT NULL DEFAULT 'wrestler'
            CHECK(role IN ('wrestler','manager','commentator','authority_figure','referee','other'));
        ALTER TABLE wrestlers ADD COLUMN gender TEXT CHECK(gender IN ('male','female'));
    """,
    6: """
        ALTER TABLE wrestlers ADD COLUMN age INTEGER;
    """,
    7: """
        -- SQLite has no ALTER TABLE ... DROP CONSTRAINT, so relaxing
        -- role's CHECK requires the full rebuild dance. Explicit column
        -- names on both sides of INSERT...SELECT (not SELECT *) --
        -- role/gender/age were appended via ALTER TABLE ADD COLUMN in
        -- migrations 5/6, so their physical position in an already-
        -- migrated database is at the end, not wherever SCHEMA_SQL
        -- happens to list them for a fresh install.
        PRAGMA foreign_keys=OFF;
        CREATE TABLE wrestlers_new (
            wrestler_id     INTEGER PRIMARY KEY AUTOINCREMENT,
            ring_name       TEXT NOT NULL,
            real_name       TEXT,
            gimmick         TEXT,
            alignment       TEXT CHECK(alignment IN ('face','heel','tweener')) DEFAULT 'face',
            role            TEXT NOT NULL DEFAULT 'wrestler',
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
        INSERT INTO wrestlers_new (
            wrestler_id, ring_name, real_name, gimmick, alignment, role, gender, age,
            height_in, weight_lb, hometown, finisher_name, entrance_music, backstory,
            strength, technique, charisma, stamina, striking, aerial, brawling, psychology,
            status, debut_date, created_at, updated_at
        )
        SELECT
            wrestler_id, ring_name, real_name, gimmick, alignment, role, gender, age,
            height_in, weight_lb, hometown, finisher_name, entrance_music, backstory,
            strength, technique, charisma, stamina, striking, aerial, brawling, psychology,
            status, debut_date, created_at, updated_at
        FROM wrestlers;
        DROP TABLE wrestlers;
        ALTER TABLE wrestlers_new RENAME TO wrestlers;
        PRAGMA foreign_keys=ON;
    """,
    8: """
        CREATE TABLE match_managers (
            match_id        INTEGER NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
            wrestler_id     INTEGER NOT NULL REFERENCES wrestlers(wrestler_id) ON DELETE CASCADE,
            PRIMARY KEY (match_id, wrestler_id)
        );
    """,
    9: """
        CREATE TABLE tag_teams (
            tag_team_id     INTEGER PRIMARY KEY AUTOINCREMENT,
            name            TEXT NOT NULL,
            status          TEXT CHECK(status IN ('active','disbanded')) DEFAULT 'active',
            notes           TEXT,
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE tag_team_members (
            tag_team_id     INTEGER NOT NULL REFERENCES tag_teams(tag_team_id) ON DELETE CASCADE,
            wrestler_id     INTEGER NOT NULL REFERENCES wrestlers(wrestler_id) ON DELETE CASCADE,
            PRIMARY KEY (tag_team_id, wrestler_id)
        );
        ALTER TABLE match_participants ADD COLUMN tag_team_id INTEGER REFERENCES tag_teams(tag_team_id) ON DELETE SET NULL;
    """,
    10: """
        ALTER TABLE tag_teams ADD COLUMN backstory TEXT;
        ALTER TABLE shows ADD COLUMN overview TEXT;
    """,
    11: """
        CREATE TABLE match_feuds (
            match_id        INTEGER NOT NULL REFERENCES matches(match_id) ON DELETE CASCADE,
            feud_id         INTEGER NOT NULL REFERENCES feuds(feud_id) ON DELETE CASCADE,
            PRIMARY KEY (match_id, feud_id)
        );
        CREATE TABLE segment_feuds (
            segment_id      INTEGER NOT NULL REFERENCES segments(segment_id) ON DELETE CASCADE,
            feud_id         INTEGER NOT NULL REFERENCES feuds(feud_id) ON DELETE CASCADE,
            PRIMARY KEY (segment_id, feud_id)
        );
        INSERT INTO match_feuds (match_id, feud_id)
            SELECT match_id, feud_id FROM matches WHERE feud_id IS NOT NULL;
        INSERT INTO segment_feuds (segment_id, feud_id)
            SELECT segment_id, feud_id FROM segments WHERE feud_id IS NOT NULL;
        ALTER TABLE matches DROP COLUMN feud_id;
        ALTER TABLE segments DROP COLUMN feud_id;
    """,
}


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    if db_path is None:
        db_path = DEFAULT_DB_PATH  # read at call time, not bound at def time --
        # a caller reassigning db.DEFAULT_DB_PATH (e.g. tests redirecting to a
        # temp file) must actually take effect, which a mutable default arg
        # bound once at function definition would silently ignore.
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    init_schema(conn)
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    current_version = conn.execute("PRAGMA user_version").fetchone()[0]
    if current_version >= SCHEMA_VERSION:
        return

    if current_version == 0:
        # Brand-new database: SCHEMA_SQL is already in its current shape,
        # so there's nothing to migrate through -- jump straight to the top.
        conn.executescript(SCHEMA_SQL)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
        return

    # Existing database: apply each pending migration in order, advancing
    # the version one step at a time so a partially-applied upgrade (e.g.
    # an interrupted run) resumes correctly rather than skipping a step.
    for version in range(current_version + 1, SCHEMA_VERSION + 1):
        if version in MIGRATIONS:
            conn.executescript(MIGRATIONS[version])
        conn.execute(f"PRAGMA user_version = {version}")
    conn.commit()
