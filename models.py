"""
models.py
─────────
Repository layer: CRUD and cross-entity queries over the schema in db.py.
Every function takes an open sqlite3.Connection as its first argument and
manages its own commit -- callers never touch SQL directly.
"""

import sqlite3

WRESTLER_STAT_FIELDS = [
    "strength", "technique", "charisma", "stamina",
    "striking", "aerial", "brawling", "psychology",
]

ROSTER_ROLES = ["wrestler", "manager", "commentator", "interviewer", "authority_figure", "referee", "other"]

ROSTER_ROLE_LABELS = {
    "wrestler": "Wrestler",
    "manager": "Manager",
    "commentator": "Commentator",
    "interviewer": "Interviewer",
    "authority_figure": "Authority Figure",
    "referee": "Referee",
    "other": "Other",
}
# role has no DB-level CHECK constraint (dropped in migration 7, after the
# second role-addition request made clear this list keeps growing) -- this
# list is the only validation, same as SEGMENT_TYPES below. Adding another
# role is just adding a line here, never another migration.

WRESTLER_FIELDS = [
    "ring_name", "real_name", "gimmick", "alignment", "role", "gender", "age", "height_in", "weight_lb",
    "hometown", "finisher_name", "entrance_music", "backstory", "status", "debut_date",
] + WRESTLER_STAT_FIELDS


# ── Wrestlers ────────────────────────────────────────────────────────────

def create_wrestler(conn: sqlite3.Connection, **fields) -> int:
    fields = {k: v for k, v in fields.items() if k in WRESTLER_FIELDS and v is not None}
    if "ring_name" not in fields:
        raise ValueError("ring_name is required")
    columns = ", ".join(fields.keys())
    placeholders = ", ".join("?" for _ in fields)
    cur = conn.execute(
        f"INSERT INTO wrestlers ({columns}) VALUES ({placeholders})",
        tuple(fields.values()),
    )
    conn.commit()
    return cur.lastrowid


def get_wrestler(conn: sqlite3.Connection, wrestler_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM wrestlers WHERE wrestler_id = ?", (wrestler_id,)
    ).fetchone()


def list_wrestlers(conn: sqlite3.Connection, status: str | None = None,
                    role: str | None = None) -> list[sqlite3.Row]:
    clauses, params = [], []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if role:
        clauses.append("role = ?")
        params.append(role)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    return conn.execute(f"SELECT * FROM wrestlers{where} ORDER BY ring_name", params).fetchall()


def update_wrestler(conn: sqlite3.Connection, wrestler_id: int, **fields) -> None:
    fields = {k: v for k, v in fields.items() if k in WRESTLER_FIELDS}
    if not fields:
        return
    fields["updated_at"] = "CURRENT_TIMESTAMP_PLACEHOLDER"
    set_clause = ", ".join(
        f"{k} = datetime('now')" if v == "CURRENT_TIMESTAMP_PLACEHOLDER" else f"{k} = ?"
        for k, v in fields.items()
    )
    values = [v for v in fields.values() if v != "CURRENT_TIMESTAMP_PLACEHOLDER"]
    values.append(wrestler_id)
    conn.execute(f"UPDATE wrestlers SET {set_clause} WHERE wrestler_id = ?", values)
    conn.commit()


def delete_wrestler(conn: sqlite3.Connection, wrestler_id: int) -> None:
    conn.execute("DELETE FROM wrestlers WHERE wrestler_id = ?", (wrestler_id,))
    conn.commit()


# ── Brands ───────────────────────────────────────────────────────────────

SHOW_TYPES = ["weekly", "monthly", "special_event", "ppv", "houseshow"]

SHOW_TYPE_LABELS = {
    "weekly": "Weekly",
    "monthly": "Monthly",
    "special_event": "Special event",
    "ppv": "PPV",
    "houseshow": "House show",
}

# Only these cadences have a well-defined "previous show" to auto-fill a
# next date from -- special events/PPVs/house shows are irregular by nature.
DATE_AUTOFILL_TYPES = {"weekly", "monthly"}


def create_brand(conn: sqlite3.Connection, name: str, default_show_type: str | None = None,
                  default_duration_min: int | None = None, notes: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO brands (name, default_show_type, default_duration_min, notes) VALUES (?, ?, ?, ?)",
        (name, default_show_type, default_duration_min, notes),
    )
    conn.commit()
    return cur.lastrowid


def get_brand(conn: sqlite3.Connection, brand_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM brands WHERE brand_id = ?", (brand_id,)).fetchone()


def list_brands(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM brands ORDER BY name").fetchall()


def update_brand(conn: sqlite3.Connection, brand_id: int, **fields) -> None:
    allowed = {"name", "default_show_type", "default_duration_min", "notes"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE brands SET {set_clause} WHERE brand_id = ?", (*fields.values(), brand_id))
    conn.commit()


# ── Shows ────────────────────────────────────────────────────────────────

def create_show(conn: sqlite3.Connection, name: str, show_date: str, venue: str | None = None,
                 notes: str | None = None, brand_id: int | None = None,
                 show_type: str | None = None, duration_min: int | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO shows (name, show_date, venue, notes, brand_id, show_type, duration_min) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (name, show_date, venue, notes, brand_id, show_type, duration_min),
    )
    conn.commit()
    return cur.lastrowid


def get_show(conn: sqlite3.Connection, show_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM shows WHERE show_id = ?", (show_id,)).fetchone()


def update_show(conn: sqlite3.Connection, show_id: int, **fields) -> None:
    allowed = {"name", "show_date", "venue", "notes", "overview", "brand_id", "show_type", "duration_min"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE shows SET {set_clause} WHERE show_id = ?", (*fields.values(), show_id))
    conn.commit()


def list_shows(conn: sqlite3.Connection, brand_id: int | None = None) -> list[sqlite3.Row]:
    if brand_id is not None:
        return conn.execute(
            "SELECT * FROM shows WHERE brand_id = ? ORDER BY show_date DESC", (brand_id,)
        ).fetchall()
    return conn.execute("SELECT * FROM shows ORDER BY show_date DESC").fetchall()


def get_last_show_for_brand(conn: sqlite3.Connection, brand_id: int, show_type: str) -> sqlite3.Row | None:
    """Most recent (by show_date) show for this brand+type -- used to
    auto-fill the next weekly/monthly show's date."""
    return conn.execute(
        "SELECT * FROM shows WHERE brand_id = ? AND show_type = ? ORDER BY show_date DESC LIMIT 1",
        (brand_id, show_type),
    ).fetchone()


# ── Titles / reigns ──────────────────────────────────────────────────────

def create_title(conn: sqlite3.Connection, name: str, division: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO titles (name, division) VALUES (?, ?)", (name, division)
    )
    conn.commit()
    return cur.lastrowid


def get_title(conn: sqlite3.Connection, title_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM titles WHERE title_id = ?", (title_id,)).fetchone()


def update_title(conn: sqlite3.Connection, title_id: int, **fields) -> None:
    allowed = {"name", "division"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE titles SET {set_clause} WHERE title_id = ?", (*fields.values(), title_id))
    conn.commit()


def list_titles(conn: sqlite3.Connection, active_only: bool = False) -> list[sqlite3.Row]:
    if active_only:
        return conn.execute("SELECT * FROM titles WHERE is_active = 1 ORDER BY name").fetchall()
    return conn.execute("SELECT * FROM titles ORDER BY name").fetchall()


def get_current_reign(conn: sqlite3.Connection, title_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM title_reigns WHERE title_id = ? AND is_current = 1", (title_id,)
    ).fetchone()


def get_title_reigns(conn: sqlite3.Connection, title_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM title_reigns WHERE title_id = ? ORDER BY won_date", (title_id,)
    ).fetchall()


def get_title_defenses(conn: sqlite3.Connection, reign_id: int) -> list[dict]:
    """Every match recorded as a successful defense of this reign, with the
    opponent(s) resolved (everyone in the match except the champion)."""
    reign = conn.execute("SELECT * FROM title_reigns WHERE reign_id = ?", (reign_id,)).fetchone()
    if reign is None:
        return []
    rows = conn.execute(
        "SELECT td.defense_id, td.match_id, td.defended_date, m.finish "
        "FROM title_defenses td JOIN matches m ON m.match_id = td.match_id "
        "WHERE td.reign_id = ? ORDER BY td.defended_date",
        (reign_id,),
    ).fetchall()
    result = []
    for row in rows:
        participants = get_match_participants(conn, row["match_id"])
        opponents = ", ".join(
            p["ring_name"] for p in participants if p["wrestler_id"] != reign["wrestler_id"]
        )
        result.append({
            "defense_id": row["defense_id"],
            "match_id": row["match_id"],
            "defended_date": row["defended_date"],
            "finish": row["finish"],
            "opponents": opponents,
        })
    return result


def award_title(conn: sqlite3.Connection, title_id: int, wrestler_id: int, won_date: str,
                won_match_id: int | None = None) -> int:
    """Starts a reign on a title with no current holder (new title, or a
    previously vacated one). Raises if the title already has a current
    holder -- use transfer_title() for a change of hands instead."""
    if get_current_reign(conn, title_id) is not None:
        raise ValueError(f"title {title_id} already has a current holder")
    cur = conn.execute(
        "INSERT INTO title_reigns (title_id, wrestler_id, won_match_id, won_date) "
        "VALUES (?, ?, ?, ?)",
        (title_id, wrestler_id, won_match_id, won_date),
    )
    conn.commit()
    return cur.lastrowid


def transfer_title(conn: sqlite3.Connection, title_id: int, new_holder_id: int, won_date: str,
                    match_id: int | None = None) -> int:
    """Closes the current reign (if any) and opens a new one, in a single
    transaction. If the new holder is the same wrestler retaining via a
    successful defense, bumps defense_count instead of opening a new reign."""
    current = get_current_reign(conn, title_id)
    if current is not None and current["wrestler_id"] == new_holder_id:
        conn.execute(
            "UPDATE title_reigns SET defense_count = defense_count + 1 WHERE reign_id = ?",
            (current["reign_id"],),
        )
        if match_id is not None:
            conn.execute(
                "INSERT INTO title_defenses (reign_id, match_id, defended_date) VALUES (?, ?, ?)",
                (current["reign_id"], match_id, won_date),
            )
        conn.commit()
        return current["reign_id"]

    if current is not None:
        conn.execute(
            "UPDATE title_reigns SET lost_date = ?, lost_match_id = ?, is_current = 0 "
            "WHERE reign_id = ?",
            (won_date, match_id, current["reign_id"]),
        )
    cur = conn.execute(
        "INSERT INTO title_reigns (title_id, wrestler_id, won_match_id, won_date) "
        "VALUES (?, ?, ?, ?)",
        (title_id, new_holder_id, match_id, won_date),
    )
    conn.commit()
    return cur.lastrowid


def vacate_title(conn: sqlite3.Connection, title_id: int, lost_date: str) -> None:
    current = get_current_reign(conn, title_id)
    if current is None:
        return
    conn.execute(
        "UPDATE title_reigns SET lost_date = ?, is_current = 0 WHERE reign_id = ?",
        (lost_date, current["reign_id"]),
    )
    conn.commit()


# ── Feuds ────────────────────────────────────────────────────────────────

def create_feud(conn: sqlite3.Connection, name: str, status: str = "active",
                 angle: str | None = None, started_date: str | None = None,
                 notes: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO feuds (name, status, angle, started_date, notes) VALUES (?, ?, ?, ?, ?)",
        (name, status, angle, started_date, notes),
    )
    conn.commit()
    return cur.lastrowid


def get_feud(conn: sqlite3.Connection, feud_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM feuds WHERE feud_id = ?", (feud_id,)).fetchone()


def list_feuds(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM feuds ORDER BY updated_at DESC").fetchall()


def update_feud(conn: sqlite3.Connection, feud_id: int, **fields) -> None:
    allowed = {"name", "status", "angle", "started_date", "ended_date", "notes"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    set_clause = ", ".join(f"{k} = ?" for k in fields) + ", updated_at = datetime('now')"
    conn.execute(
        f"UPDATE feuds SET {set_clause} WHERE feud_id = ?",
        (*fields.values(), feud_id),
    )
    conn.commit()


def add_feud_participant(conn: sqlite3.Connection, feud_id: int, wrestler_id: int,
                          role: str | None = None) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO feud_participants (feud_id, wrestler_id, role) VALUES (?, ?, ?)",
        (feud_id, wrestler_id, role),
    )
    conn.commit()


def remove_feud_participant(conn: sqlite3.Connection, feud_id: int, wrestler_id: int) -> None:
    conn.execute(
        "DELETE FROM feud_participants WHERE feud_id = ? AND wrestler_id = ?",
        (feud_id, wrestler_id),
    )
    conn.commit()


def get_feud_participants(conn: sqlite3.Connection, feud_id: int) -> list[sqlite3.Row]:
    # fp.role is aliased -- wrestlers.role (personnel type: wrestler/manager/
    # etc.) would otherwise collide by name with the feud-narrative role
    # (face/heel) from feud_participants, since this selects w.* too.
    return conn.execute(
        "SELECT w.*, fp.role AS feud_role FROM feud_participants fp "
        "JOIN wrestlers w ON w.wrestler_id = fp.wrestler_id "
        "WHERE fp.feud_id = ? ORDER BY w.ring_name",
        (feud_id,),
    ).fetchall()


# ── Unified card ordering (shared between matches and segments) ─────────

def next_card_position(conn: sqlite3.Connection, show_id: int) -> int:
    """The next position in a show's running order, drawn from one shared
    sequence across matches.match_order and segments.card_position -- so a
    match and a segment booked back-to-back get consecutive numbers
    regardless of which table they land in, letting the card view sort
    both by a single field."""
    match_max = conn.execute(
        "SELECT COALESCE(MAX(match_order), 0) FROM matches WHERE show_id = ?", (show_id,)
    ).fetchone()[0]
    segment_max = conn.execute(
        "SELECT COALESCE(MAX(card_position), 0) FROM segments WHERE show_id = ?", (show_id,)
    ).fetchone()[0]
    return max(match_max, segment_max) + 1


# ── Matches ──────────────────────────────────────────────────────────────

def record_match(conn: sqlite3.Connection, show_id: int, participants: list[dict],
                  winner_id: int | None, finish: str, match_type: str = "singles",
                  title_id: int | None = None, feud_ids: list[int] | None = None,
                  finisher_move: str | None = None, duration_min: int | None = None,
                  notes: str | None = None, resolution_mode: str = "manual",
                  match_order: int | None = None) -> int:
    """participants: list of {"wrestler_id": int, "team": str|None,
    "tag_team_id": int|None}. tag_team_id is a historical stamp of which
    named tag team (if any) occupied that side in this specific match --
    frozen at booking time, independent of that team's current roster.
    feud_ids: zero or more feuds this match is attached to (match_feuds
    junction table -- a match isn't limited to one storyline).
    Does not itself touch title_reigns -- callers with a title_id decide
    whether to call transfer_title()/vacate_title() based on the finish.
    winner_id is None for a no_contest -- nobody won, and both
    get_wrestler_record and get_tag_team_record treat a NULL winner as
    counting toward neither a win nor a loss."""
    if match_order is None:
        match_order = next_card_position(conn, show_id)

    cur = conn.execute(
        "INSERT INTO matches (show_id, match_order, match_type, title_id, "
        "winner_id, finish, finisher_move, duration_min, notes, resolution_mode) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (show_id, match_order, match_type, title_id, winner_id, finish,
         finisher_move, duration_min, notes, resolution_mode),
    )
    match_id = cur.lastrowid
    for p in participants:
        conn.execute(
            "INSERT INTO match_participants (match_id, wrestler_id, team, tag_team_id) VALUES (?, ?, ?, ?)",
            (match_id, p["wrestler_id"], p.get("team"), p.get("tag_team_id")),
        )
    for feud_id in (feud_ids or []):
        conn.execute("INSERT OR IGNORE INTO match_feuds (match_id, feud_id) VALUES (?, ?)", (match_id, feud_id))
    conn.commit()
    return match_id


def get_match(conn: sqlite3.Connection, match_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM matches WHERE match_id = ?", (match_id,)).fetchone()


def update_match_recap(conn: sqlite3.Connection, match_id: int, recap: str | None) -> None:
    conn.execute("UPDATE matches SET recap = ? WHERE match_id = ?", (recap, match_id))
    conn.commit()


def update_match(conn: sqlite3.Connection, match_id: int, **fields) -> None:
    """Deliberately does not touch participants -- who's in an
    already-booked match isn't editable this way; delete and rebook
    covers that. Does not touch title_reigns either -- editing a match
    that already changed title history doesn't automatically un-happen
    that change; the caller decides whether to warn about that."""
    allowed = {"match_type", "title_id", "winner_id", "finish",
               "finisher_move", "duration_min", "notes"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE matches SET {set_clause} WHERE match_id = ?", (*fields.values(), match_id))
    conn.commit()


def update_match_participants_teams(conn: sqlite3.Connection, match_id: int,
                                     team_by_wrestler_id: dict[int, str | None],
                                     tag_team_by_wrestler_id: dict[int, int | None] | None = None) -> None:
    """Updates just the team (and, optionally, tag_team_id) column for
    existing participant rows -- still doesn't add or remove who's in the
    match, only fixes A/B assignment. tag_team_by_wrestler_id is optional
    and only touches wrestler_ids it explicitly lists, so every existing
    team-only caller keeps working unchanged and never silently nulls out
    a participant's tag_team_id just by omitting this argument."""
    tag_team_by_wrestler_id = tag_team_by_wrestler_id or {}
    for wrestler_id, team in team_by_wrestler_id.items():
        if wrestler_id in tag_team_by_wrestler_id:
            conn.execute(
                "UPDATE match_participants SET team = ?, tag_team_id = ? WHERE match_id = ? AND wrestler_id = ?",
                (team, tag_team_by_wrestler_id[wrestler_id], match_id, wrestler_id),
            )
        else:
            conn.execute(
                "UPDATE match_participants SET team = ? WHERE match_id = ? AND wrestler_id = ?",
                (team, match_id, wrestler_id),
            )
    conn.commit()


def delete_match(conn: sqlite3.Connection, match_id: int) -> None:
    """match_participants cascades; title_reigns.won_match_id/lost_match_id
    are ON DELETE SET NULL and title_defenses is ON DELETE CASCADE, so this
    never violates a foreign key -- but it also doesn't reconcile title
    history (a reign that this match created or ended stays as it is,
    just with its match reference cleared/removed). That warning is a
    screen-level concern, not this function's."""
    conn.execute("DELETE FROM matches WHERE match_id = ?", (match_id,))
    conn.commit()


def list_matches_for_show(conn: sqlite3.Connection, show_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM matches WHERE show_id = ? ORDER BY match_order", (show_id,)
    ).fetchall()


def get_match_participants(conn: sqlite3.Connection, match_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT w.*, mp.team, mp.tag_team_id FROM match_participants mp "
        "JOIN wrestlers w ON w.wrestler_id = mp.wrestler_id "
        "WHERE mp.match_id = ?",
        (match_id,),
    ).fetchall()


def add_match_manager(conn: sqlite3.Connection, match_id: int, wrestler_id: int) -> None:
    """Separate from match_participants entirely -- a manager tagged this
    way never touches winner selection, tag validation, or match history."""
    conn.execute(
        "INSERT OR IGNORE INTO match_managers (match_id, wrestler_id) VALUES (?, ?)",
        (match_id, wrestler_id),
    )
    conn.commit()


def remove_match_manager(conn: sqlite3.Connection, match_id: int, wrestler_id: int) -> None:
    conn.execute(
        "DELETE FROM match_managers WHERE match_id = ? AND wrestler_id = ?",
        (match_id, wrestler_id),
    )
    conn.commit()


def get_match_managers(conn: sqlite3.Connection, match_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT w.* FROM match_managers mm "
        "JOIN wrestlers w ON w.wrestler_id = mm.wrestler_id "
        "WHERE mm.match_id = ? ORDER BY w.ring_name",
        (match_id,),
    ).fetchall()


def update_match_feuds(conn: sqlite3.Connection, match_id: int, feud_ids: list[int]) -> None:
    """Full-replace, same delete-then-reinsert shape as
    update_segment_participants -- the feud picker is a staging list, not
    fixed rows, so editing just means delete-all-then-reinsert."""
    conn.execute("DELETE FROM match_feuds WHERE match_id = ?", (match_id,))
    for feud_id in feud_ids:
        conn.execute("INSERT OR IGNORE INTO match_feuds (match_id, feud_id) VALUES (?, ?)", (match_id, feud_id))
    conn.commit()


def get_match_feuds(conn: sqlite3.Connection, match_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT f.* FROM match_feuds mf "
        "JOIN feuds f ON f.feud_id = mf.feud_id "
        "WHERE mf.match_id = ? ORDER BY f.name",
        (match_id,),
    ).fetchall()


# ── Tag teams ────────────────────────────────────────────────────────────

TAG_TEAM_STATUSES = ["active", "disbanded"]


def create_tag_team(conn: sqlite3.Connection, name: str, status: str = "active",
                     notes: str | None = None, backstory: str | None = None) -> int:
    cur = conn.execute(
        "INSERT INTO tag_teams (name, status, notes, backstory) VALUES (?, ?, ?, ?)",
        (name, status, notes, backstory),
    )
    conn.commit()
    return cur.lastrowid


def get_tag_team(conn: sqlite3.Connection, tag_team_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM tag_teams WHERE tag_team_id = ?", (tag_team_id,)).fetchone()


def list_tag_teams(conn: sqlite3.Connection, status: str | None = None) -> list[sqlite3.Row]:
    if status is not None:
        return conn.execute(
            "SELECT * FROM tag_teams WHERE status = ? ORDER BY name", (status,)
        ).fetchall()
    return conn.execute("SELECT * FROM tag_teams ORDER BY name").fetchall()


def update_tag_team(conn: sqlite3.Connection, tag_team_id: int, **fields) -> None:
    allowed = {"name", "status", "notes", "backstory"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    set_clause = ", ".join(f"{k} = ?" for k in fields) + ", updated_at = datetime('now')"
    conn.execute(
        f"UPDATE tag_teams SET {set_clause} WHERE tag_team_id = ?",
        (*fields.values(), tag_team_id),
    )
    conn.commit()


def delete_tag_team(conn: sqlite3.Connection, tag_team_id: int) -> None:
    """tag_team_members cascades; match_participants.tag_team_id is
    ON DELETE SET NULL, so past matches keep their team/wrestler rows,
    they just lose the team-identity stamp."""
    conn.execute("DELETE FROM tag_teams WHERE tag_team_id = ?", (tag_team_id,))
    conn.commit()


def add_tag_team_member(conn: sqlite3.Connection, tag_team_id: int, wrestler_id: int) -> None:
    """No exclusivity constraint -- a wrestler can belong to more than one
    active tag team at once (overlapping factions/stables are common)."""
    conn.execute(
        "INSERT OR IGNORE INTO tag_team_members (tag_team_id, wrestler_id) VALUES (?, ?)",
        (tag_team_id, wrestler_id),
    )
    conn.commit()


def remove_tag_team_member(conn: sqlite3.Connection, tag_team_id: int, wrestler_id: int) -> None:
    conn.execute(
        "DELETE FROM tag_team_members WHERE tag_team_id = ? AND wrestler_id = ?",
        (tag_team_id, wrestler_id),
    )
    conn.commit()


def get_tag_team_members(conn: sqlite3.Connection, tag_team_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT w.* FROM tag_team_members ttm "
        "JOIN wrestlers w ON w.wrestler_id = ttm.wrestler_id "
        "WHERE ttm.tag_team_id = ? ORDER BY w.ring_name",
        (tag_team_id,),
    ).fetchall()


def get_tag_team_matches(conn: sqlite3.Connection, tag_team_id: int) -> list[sqlite3.Row]:
    """Every match where this team was historically stamped into at least
    one participant row -- oldest first, matching get_match_history()."""
    return conn.execute(
        "SELECT DISTINCT m.* FROM matches m "
        "JOIN match_participants mp ON mp.match_id = m.match_id "
        "WHERE mp.tag_team_id = ? ORDER BY m.created_at",
        (tag_team_id,),
    ).fetchall()


def get_tag_team_record(conn: sqlite3.Connection, tag_team_id: int, match_type: str | None = None,
                         show_id: int | None = None, brand_id: int | None = None) -> dict:
    """wins/losses based on the historical tag_team_id stamp on each
    match's participant rows -- not current membership, so a roster
    change never rewrites past results. Mirrors the per-wrestler win/loss
    logic in match_history_dialog.py, generalized to a team: a win is
    when the match's winner shares this team's stamped side (team
    letter) for that match; a winner_id IS NULL match (no_contest) counts
    toward neither. match_type/show_id/brand_id optionally narrow which
    matches count, e.g. for the leaderboard's filters -- leaving all out
    tallies the full history, same as before these params existed."""
    show_brand_by_id = {s["show_id"]: s["brand_id"] for s in list_shows(conn)} if brand_id else {}
    wins = losses = 0
    for m in get_tag_team_matches(conn, tag_team_id):
        if match_type and m["match_type"] != match_type:
            continue
        if show_id and m["show_id"] != show_id:
            continue
        if brand_id and show_brand_by_id.get(m["show_id"]) != brand_id:
            continue
        if m["winner_id"] is None:
            continue
        participants = get_match_participants(conn, m["match_id"])
        mine = [p for p in participants if p["tag_team_id"] == tag_team_id]
        if not mine:
            continue
        my_team = mine[0]["team"]
        winner_participant = next((p for p in participants if p["wrestler_id"] == m["winner_id"]), None)
        if winner_participant is not None and my_team and winner_participant["team"] == my_team:
            wins += 1
        else:
            losses += 1
    return {"wins": wins, "losses": losses, "total": wins + losses}


def get_match_history(conn: sqlite3.Connection, wrestler_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT m.* FROM matches m "
        "JOIN match_participants mp ON mp.match_id = m.match_id "
        "WHERE mp.wrestler_id = ? "
        "ORDER BY m.created_at",
        (wrestler_id,),
    ).fetchall()


def get_wrestler_record(conn: sqlite3.Connection, wrestler_id: int, match_type: str | None = None,
                         show_id: int | None = None, brand_id: int | None = None) -> dict:
    """wins/losses across this wrestler's match history -- the exact
    logic match_history_dialog.py already computes per-wrestler (a
    teammate getting the pin still counts as a win for this wrestler too),
    factored out so a leaderboard can compute it for every wrestler
    without duplicating the rule. A winner_id IS NULL match (no_contest)
    counts toward neither. match_type/show_id/brand_id optionally narrow
    which matches count, e.g. for the leaderboard's filters -- leaving
    all out tallies the full history, same as before these params
    existed."""
    show_brand_by_id = {s["show_id"]: s["brand_id"] for s in list_shows(conn)} if brand_id else {}
    wins = losses = 0
    for m in get_match_history(conn, wrestler_id):
        if match_type and m["match_type"] != match_type:
            continue
        if show_id and m["show_id"] != show_id:
            continue
        if brand_id and show_brand_by_id.get(m["show_id"]) != brand_id:
            continue
        if m["winner_id"] is None:
            continue
        participants = get_match_participants(conn, m["match_id"])
        me = next((p for p in participants if p["wrestler_id"] == wrestler_id), None)
        my_team = me["team"] if me else None
        if m["winner_id"] == wrestler_id:
            wins += 1
        else:
            winner_participant = next((p for p in participants if p["wrestler_id"] == m["winner_id"]), None)
            if winner_participant is not None and my_team and winner_participant["team"] == my_team:
                wins += 1
            else:
                losses += 1
    return {"wins": wins, "losses": losses, "total": wins + losses}


def get_head_to_head(conn: sqlite3.Connection, wrestler_a_id: int, wrestler_b_id: int) -> dict:
    """Returns {wrestler_id: win_count} for matches both wrestlers were in."""
    rows = conn.execute(
        "SELECT m.winner_id, COUNT(*) as wins FROM matches m "
        "WHERE m.match_id IN ("
        "  SELECT match_id FROM match_participants WHERE wrestler_id = ? "
        "  INTERSECT "
        "  SELECT match_id FROM match_participants WHERE wrestler_id = ?"
        ") "
        "GROUP BY m.winner_id",
        (wrestler_a_id, wrestler_b_id),
    ).fetchall()
    return {row["winner_id"]: row["wins"] for row in rows if row["winner_id"] is not None}


# ── Segments ─────────────────────────────────────────────────────────────

SEGMENT_TYPES = [
    "in_ring_promo", "backstage_interview", "video_package",
    "contract_signing", "confrontation", "post_match_brawl", "match_announcement", "other",
]

SEGMENT_TYPE_LABELS = {
    "in_ring_promo": "In-ring promo",
    "backstage_interview": "Backstage interview",
    "video_package": "Video package",
    "contract_signing": "Contract signing",
    "confrontation": "Confrontation",
    "post_match_brawl": "Post-Match Brawl",
    "match_announcement": "Match Announcement",
    "other": "Other",
}


def create_segment(conn: sqlite3.Connection, show_id: int, segment_type: str,
                    custom_type: str | None = None, description: str | None = None,
                    feud_ids: list[int] | None = None, participants: list[dict] | None = None,
                    card_position: int | None = None) -> int:
    """participants: list of {"wrestler_id": int}. feud_ids: zero or more
    feuds this segment is attached to (segment_feuds junction table).
    card_position defaults to the show's next shared card slot (see
    next_card_position)."""
    if card_position is None:
        card_position = next_card_position(conn, show_id)
    cur = conn.execute(
        "INSERT INTO segments (show_id, card_position, segment_type, custom_type, description) "
        "VALUES (?, ?, ?, ?, ?)",
        (show_id, card_position, segment_type, custom_type, description),
    )
    segment_id = cur.lastrowid
    for p in (participants or []):
        conn.execute(
            "INSERT INTO segment_participants (segment_id, wrestler_id) VALUES (?, ?)",
            (segment_id, p["wrestler_id"]),
        )
    for feud_id in (feud_ids or []):
        conn.execute("INSERT OR IGNORE INTO segment_feuds (segment_id, feud_id) VALUES (?, ?)",
                     (segment_id, feud_id))
    conn.commit()
    return segment_id


def get_segment(conn: sqlite3.Connection, segment_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM segments WHERE segment_id = ?", (segment_id,)).fetchone()


def get_segments_for_show(conn: sqlite3.Connection, show_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM segments WHERE show_id = ? ORDER BY card_position", (show_id,)
    ).fetchall()


def get_segment_participants(conn: sqlite3.Connection, segment_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT w.* FROM segment_participants sp "
        "JOIN wrestlers w ON w.wrestler_id = sp.wrestler_id "
        "WHERE sp.segment_id = ? ORDER BY w.ring_name",
        (segment_id,),
    ).fetchall()


def update_segment_participants(conn: sqlite3.Connection, segment_id: int, wrestler_ids: list[int]) -> None:
    """Full-replace, same shape as feud_participants/title_reigns elsewhere --
    the segment panel's participant picker is a staging list, not fixed
    rows, so editing just means delete-all-then-reinsert."""
    conn.execute("DELETE FROM segment_participants WHERE segment_id = ?", (segment_id,))
    for wrestler_id in wrestler_ids:
        conn.execute(
            "INSERT INTO segment_participants (segment_id, wrestler_id) VALUES (?, ?)",
            (segment_id, wrestler_id),
        )
    conn.commit()


def update_segment(conn: sqlite3.Connection, segment_id: int, **fields) -> None:
    allowed = {"segment_type", "custom_type", "description", "card_position"}
    fields = {k: v for k, v in fields.items() if k in allowed}
    if not fields:
        return
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(f"UPDATE segments SET {set_clause} WHERE segment_id = ?", (*fields.values(), segment_id))
    conn.commit()


def update_segment_feuds(conn: sqlite3.Connection, segment_id: int, feud_ids: list[int]) -> None:
    """Full-replace, same shape as update_segment_participants/
    update_match_feuds."""
    conn.execute("DELETE FROM segment_feuds WHERE segment_id = ?", (segment_id,))
    for feud_id in feud_ids:
        conn.execute("INSERT OR IGNORE INTO segment_feuds (segment_id, feud_id) VALUES (?, ?)",
                     (segment_id, feud_id))
    conn.commit()


def get_segment_feuds(conn: sqlite3.Connection, segment_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT f.* FROM segment_feuds sf "
        "JOIN feuds f ON f.feud_id = sf.feud_id "
        "WHERE sf.segment_id = ? ORDER BY f.name",
        (segment_id,),
    ).fetchall()


def delete_segment(conn: sqlite3.Connection, segment_id: int) -> None:
    conn.execute("DELETE FROM segments WHERE segment_id = ?", (segment_id,))
    conn.commit()


def get_show_card(conn: sqlite3.Connection, show_id: int) -> list[dict]:
    """Matches and segments for a show, merged into one list sorted by
    their shared position -- the single source the unified card view reads
    from. Each entry is tagged "kind": "match" or "segment"."""
    card = []
    for m in list_matches_for_show(conn, show_id):
        participants = get_match_participants(conn, m["match_id"])
        managers = get_match_managers(conn, m["match_id"])
        feuds = get_match_feuds(conn, m["match_id"])
        winner = get_wrestler(conn, m["winner_id"]) if m["winner_id"] else None
        card.append({
            "kind": "match",
            "position": m["match_order"],
            "id": m["match_id"],
            "match_type": m["match_type"],
            "participants": ", ".join(p["ring_name"] for p in participants),
            "managers": ", ".join(mgr["ring_name"] for mgr in managers),
            "feuds": ", ".join(f["name"] for f in feuds),
            "winner": winner["ring_name"] if winner else "",
            "finish": m["finish"] or "",
            "recap": m["recap"],
        })
    for s in get_segments_for_show(conn, show_id):
        participants = get_segment_participants(conn, s["segment_id"])
        feuds = get_segment_feuds(conn, s["segment_id"])
        type_label = s["custom_type"] if s["segment_type"] == "other" and s["custom_type"] \
            else SEGMENT_TYPE_LABELS.get(s["segment_type"], s["segment_type"])
        card.append({
            "kind": "segment",
            "position": s["card_position"],
            "id": s["segment_id"],
            "segment_type": type_label,
            "participants": ", ".join(p["ring_name"] for p in participants),
            "feuds": ", ".join(f["name"] for f in feuds),
            "description": s["description"] or "",
        })
    card.sort(key=lambda entry: entry["position"])
    return card


def get_feud_card(conn: sqlite3.Connection, feud_id: int) -> list[dict]:
    """Every match and segment attached to this feud (via match_feuds/
    segment_feuds), across every show, merged into one chronological list
    -- the feud-history equivalent of get_show_card(), which only ever
    looks at a single show's running order. Sorted by show_date then each
    item's position within that show, oldest first, since a feud's
    history naturally spans multiple shows."""
    card = []
    match_rows = conn.execute(
        "SELECT m.*, s.name AS show_name, s.show_date AS show_date FROM matches m "
        "JOIN match_feuds mf ON mf.match_id = m.match_id "
        "JOIN shows s ON s.show_id = m.show_id "
        "WHERE mf.feud_id = ?",
        (feud_id,),
    ).fetchall()
    for m in match_rows:
        participants = get_match_participants(conn, m["match_id"])
        managers = get_match_managers(conn, m["match_id"])
        winner = get_wrestler(conn, m["winner_id"]) if m["winner_id"] else None
        card.append({
            "kind": "match",
            "show_name": m["show_name"],
            "show_date": m["show_date"],
            "position": m["match_order"],
            "id": m["match_id"],
            "match_type": m["match_type"],
            "participants": ", ".join(p["ring_name"] for p in participants),
            "managers": ", ".join(mgr["ring_name"] for mgr in managers),
            "winner": winner["ring_name"] if winner else "",
            "finish": m["finish"] or "",
            "recap": m["recap"],
        })
    segment_rows = conn.execute(
        "SELECT sg.*, s.name AS show_name, s.show_date AS show_date FROM segments sg "
        "JOIN segment_feuds sf ON sf.segment_id = sg.segment_id "
        "JOIN shows s ON s.show_id = sg.show_id "
        "WHERE sf.feud_id = ?",
        (feud_id,),
    ).fetchall()
    for sg in segment_rows:
        participants = get_segment_participants(conn, sg["segment_id"])
        type_label = sg["custom_type"] if sg["segment_type"] == "other" and sg["custom_type"] \
            else SEGMENT_TYPE_LABELS.get(sg["segment_type"], sg["segment_type"])
        card.append({
            "kind": "segment",
            "show_name": sg["show_name"],
            "show_date": sg["show_date"],
            "position": sg["card_position"],
            "id": sg["segment_id"],
            "segment_type": type_label,
            "participants": ", ".join(p["ring_name"] for p in participants),
            "description": sg["description"] or "",
        })
    card.sort(key=lambda entry: (entry["show_date"], entry["position"]))
    return card


def _set_card_position(conn: sqlite3.Connection, kind: str, item_id: int, position: int) -> None:
    if kind == "match":
        conn.execute("UPDATE matches SET match_order = ? WHERE match_id = ?", (position, item_id))
    else:
        conn.execute("UPDATE segments SET card_position = ? WHERE segment_id = ?", (position, item_id))


def move_card_item(conn: sqlite3.Connection, show_id: int, kind: str, item_id: int, direction: str) -> bool:
    """Swaps this item's position with its immediate neighbor in the show's
    unified running order, regardless of whether that neighbor is a match
    or a segment -- that's what makes reordering work across the shared
    position sequence. direction: "up" or "down". Returns True if a swap
    happened, False if the item was already at that end of the card."""
    card = get_show_card(conn, show_id)
    index = next(
        (i for i, entry in enumerate(card) if entry["kind"] == kind and entry["id"] == item_id), None
    )
    if index is None:
        return False
    neighbor_index = index - 1 if direction == "up" else index + 1
    if neighbor_index < 0 or neighbor_index >= len(card):
        return False

    current, neighbor = card[index], card[neighbor_index]
    _set_card_position(conn, current["kind"], current["id"], neighbor["position"])
    _set_card_position(conn, neighbor["kind"], neighbor["id"], current["position"])
    conn.commit()
    return True
