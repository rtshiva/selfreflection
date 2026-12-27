import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import get_backup_dir, get_db_path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
CURRENT_SCHEMA_VERSION = 4


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 10000;")
    return conn


def _apply_additive_migrations(conn: sqlite3.Connection) -> None:
    """Idempotently add v3 columns without recreating existing tables."""
    hl_cols = {r[1] for r in conn.execute("PRAGMA table_info(habit_logs)").fetchall()}
    if "status" not in hl_cols:
        conn.execute(
            "ALTER TABLE habit_logs ADD COLUMN status TEXT CHECK(status IN ('done','missed','skipped'))"
        )
    conn.execute(
        "UPDATE habit_logs SET status = CASE WHEN completed = 1 THEN 'done' ELSE 'missed' END WHERE status IS NULL"
    )
    if "miss_reason" not in hl_cols:
        conn.execute("ALTER TABLE habit_logs ADD COLUMN miss_reason TEXT")

    cu_cols = {r[1] for r in conn.execute("PRAGMA table_info(confidence_updates)").fetchall()}
    if "reason_type" not in cu_cols:
        conn.execute(
            "ALTER TABLE confidence_updates ADD COLUMN reason_type TEXT "
            "CHECK(reason_type IN ('new_evidence','time_decay','base_rate_shift','gut_check'))"
        )

    # v4 additive columns (Decision options/reversibility, review premortem_hit/error_category)
    e_cols = {r[1] for r in conn.execute("PRAGMA table_info(entries)").fetchall()}
    if "options_considered" not in e_cols:
        conn.execute("ALTER TABLE entries ADD COLUMN options_considered TEXT")
    if "is_reversible" not in e_cols:
        conn.execute("ALTER TABLE entries ADD COLUMN is_reversible INTEGER CHECK(is_reversible IN (0,1))")

    r_cols = {r[1] for r in conn.execute("PRAGMA table_info(reviews)").fetchall()}
    if "premortem_hit" not in r_cols:
        conn.execute("ALTER TABLE reviews ADD COLUMN premortem_hit TEXT CHECK(premortem_hit IN ('yes','no','na'))")
    if "error_category" not in r_cols:
        conn.execute(
            "ALTER TABLE reviews ADD COLUMN error_category TEXT "
            "CHECK(error_category IN ('bad_info','ignored_base_rate','model_error','timing','pure_luck','other'))"
        )


def init_db(db_path: Path | None = None) -> Path:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    # If upgrading an existing DB from an older schema version, take a permanent pre-migration backup.
    if path.exists() and path.stat().st_size > 0:
        conn_check = get_connection(path)
        try:
            current_ver = conn_check.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn_check.close()
        if 0 < current_ver < CURRENT_SCHEMA_VERSION:
            backup_db(path, prefix=f"app_pre_v{CURRENT_SCHEMA_VERSION}", prune=False)

    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = get_connection(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executescript(schema_sql)
        _apply_additive_migrations(conn)
        conn.execute(f"PRAGMA user_version = {CURRENT_SCHEMA_VERSION};")
        conn.commit()
    finally:
        conn.close()
    return path


def backup_db(
    db_path: Path | None = None,
    backup_dir: Path | None = None,
    prefix: str = "app",
    prune: bool = True,
) -> Path | None:
    path = db_path or get_db_path()
    if not path.exists():
        return None
    target_dir = backup_dir or get_backup_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    unique = uuid.uuid4().hex[:6]
    dest = target_dir / f"{prefix}_{stamp}_{unique}.db"
    tmp_dest = target_dir / f".{prefix}_{stamp}_{unique}.tmp"

    src = sqlite3.connect(str(path))
    dst = sqlite3.connect(str(tmp_dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    tmp_dest.replace(dest)

    # Only prune routine `app_*.db` backups; never prune `app_pre_v*` or `app_reset_*`.
    if prune and prefix == "app":
        routine = sorted(
            p for p in target_dir.glob("app_*.db")
            if not p.name.startswith("app_pre_v") and not p.name.startswith("app_reset_")
        )
        for old in routine[:-20]:
            old.unlink(missing_ok=True)
    return dest


def reset_database(db_path: Path | None = None, backup_dir: Path | None = None) -> Path | None:
    """Safely back up the existing DB to a non-pruned snapshot, remove it, and initialize fresh."""
    path = db_path or get_db_path()
    backup_path = backup_db(path, backup_dir=backup_dir, prefix="app_reset", prune=False)
    for suffix in ("", "-wal", "-shm"):
        candidate = Path(f"{path}{suffix}")
        if candidate.exists():
            candidate.unlink()
    init_db(path)
    return backup_path


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def get_processed_mutation(client_mutation_id: str) -> int | None:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT entity_id FROM processed_mutations WHERE client_mutation_id = ?",
            (client_mutation_id,),
        ).fetchone()
        return int(row[0]) if row and row[0] is not None else None
    finally:
        conn.close()


def record_processed_mutation(client_mutation_id: str, entity_id: int) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO processed_mutations (client_mutation_id, entity_id, created_at) VALUES (?, ?, ?)",
            (client_mutation_id, entity_id, utc_now_iso()),
        )
        conn.commit()
    finally:
        conn.close()


# ---------------- Entries ----------------

def create_entry(
    entry_type: str,
    statement: str,
    domain: str | None = None,
    resolution_criteria: str | None = None,
    base_rate: float | None = None,
    initial_confidence: float | None = None,
    premortem_text: str | None = None,
    falsification_trigger: str | None = None,
    cue_if: str | None = None,
    action_then: str | None = None,
    options_considered: str | None = None,
    is_reversible: int | None = None,
    review_date: str | None = None,
    status: str = "draft",
    is_locked: int = 0,
) -> int:
    now = utc_now_iso()
    committed_at = now if is_locked else None
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO entries (
                entry_type, domain, statement, resolution_criteria,
                base_rate, initial_confidence, premortem_text,
                falsification_trigger, cue_if, action_then,
                options_considered, is_reversible,
                created_at, committed_at, review_date, status, is_locked
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_type, domain, statement, resolution_criteria,
                base_rate, initial_confidence, premortem_text,
                falsification_trigger, cue_if, action_then,
                options_considered, is_reversible,
                now, committed_at, review_date, status, is_locked,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_entry(entry_id: int) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM entries WHERE entry_id = ?", (entry_id,)).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def list_entries(
    status: str | None = None,
    entry_type: str | None = None,
    domain: str | None = None,
    search: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("e.status = ?")
        params.append(status)
    if entry_type:
        clauses.append("e.entry_type = ?")
        params.append(entry_type)
    if domain:
        clauses.append("e.domain = ?")
        params.append(domain)
    if search:
        clauses.append("(e.statement LIKE ? OR COALESCE(e.resolution_criteria, '') LIKE ? OR COALESCE(e.domain, '') LIKE ?)")
        like = f"%{search}%"
        params.extend([like, like, like])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    order = (
        "ORDER BY CASE WHEN e.review_date IS NULL THEN 1 ELSE 0 END, e.review_date ASC, e.entry_id DESC"
        if status == "open"
        else "ORDER BY e.created_at DESC, e.entry_id DESC"
    )
    conn = get_connection()
    try:
        rows = conn.execute(
            f"""
            SELECT
                e.*,
                COALESCE(
                    (
                        SELECT cu.new_confidence
                        FROM confidence_updates cu
                        WHERE cu.entry_id = e.entry_id
                        ORDER BY cu.updated_at DESC, cu.update_id DESC
                        LIMIT 1
                    ),
                    e.initial_confidence
                ) AS latest_confidence,
                (
                    SELECT COUNT(*)
                    FROM confidence_updates cu
                    WHERE cu.entry_id = e.entry_id
                ) AS update_count,
                (
                    SELECT COUNT(*)
                    FROM amendments a
                    WHERE a.entry_id = e.entry_id
                ) AS amendment_count
            FROM entries e
            {where}
            {order}
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def update_draft_entry(entry_id: int, fields: dict[str, Any]) -> None:
    allowed = {
        "domain", "statement", "resolution_criteria", "base_rate",
        "initial_confidence", "premortem_text", "falsification_trigger",
        "cue_if", "action_then", "options_considered", "is_reversible",
        "review_date",
    }
    updates = {k: v for k, v in fields.items() if k in allowed}
    if not updates:
        return
    set_sql = ", ".join(f"{col} = ?" for col in updates)
    params = list(updates.values()) + [entry_id]
    conn = get_connection()
    try:
        conn.execute(f"UPDATE entries SET {set_sql} WHERE entry_id = ?", params)
        conn.commit()
    finally:
        conn.close()


def delete_draft_entry(entry_id: int) -> bool:
    """Explicitly remove a draft entry and its child rows in a single transaction."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT is_locked FROM entries WHERE entry_id = ?",
            (entry_id,),
        ).fetchone()
        if not row or row["is_locked"] == 1:
            return False
        # Preserve llm_logs audit trail while detaching FK to the deleted draft
        conn.execute("UPDATE llm_logs SET entry_id = NULL WHERE entry_id = ?", (entry_id,))
        for table in (
            "thought_messages",
            "assumptions",
            "reasons",
            "bias_checks",
            "principle_links",
            "habit_logs",
            "confidence_updates",
            "amendments",
            "learnings",
        ):
            conn.execute(f"DELETE FROM {table} WHERE entry_id = ?", (entry_id,))
        cur = conn.execute(
            "DELETE FROM entries WHERE entry_id = ? AND is_locked = 0",
            (entry_id,),
        )
        conn.commit()
        return cur.rowcount > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def commit_entry(entry_id: int) -> None:
    now = utc_now_iso()
    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE entries
            SET status = 'open', is_locked = 1, committed_at = ?
            WHERE entry_id = ? AND is_locked = 0
            """,
            (now, entry_id),
        )
        conn.commit()
    finally:
        conn.close()


def set_entry_status(entry_id: int, status: str) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE entries SET status = ? WHERE entry_id = ?",
            (status, entry_id),
        )
        conn.commit()
    finally:
        conn.close()


# ---------------- Amendments ----------------

def add_amendment(entry_id: int, target_field: str, note: str, reason: str) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO amendments (entry_id, target_field, note, reason, amended_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (entry_id, target_field, note, reason, utc_now_iso()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_amendments(entry_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM amendments WHERE entry_id = ? ORDER BY amendment_id ASC",
            (entry_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------- Thought Messages (Monologue Scratchpad) ----------------

def add_thought_message(entry_id: int, role: str, text: str) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO thought_messages (entry_id, role, text, created_at) VALUES (?, ?, ?, ?)",
            (entry_id, role, text, utc_now_iso()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_thought_message(message_id: int) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM thought_messages WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def get_thought_messages(entry_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM thought_messages WHERE entry_id = ? ORDER BY message_id ASC",
            (entry_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def toggle_thought_message_role(message_id: int) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM thought_messages WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        if not row:
            return None
        new_role = "critic" if row["role"] == "self" else "self"
        conn.execute(
            "UPDATE thought_messages SET role = ? WHERE message_id = ?",
            (new_role, message_id),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM thought_messages WHERE message_id = ?",
            (message_id,),
        ).fetchone()
        return _row_to_dict(updated)
    finally:
        conn.close()


def delete_thought_message(message_id: int) -> bool:
    conn = get_connection()
    try:
        cur = conn.execute(
            "DELETE FROM thought_messages WHERE message_id = ?",
            (message_id,),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


# ---------------- Confidence Updates (Bayesian) ----------------

def add_confidence_update(
    entry_id: int,
    new_confidence: float,
    reason: str,
    reason_type: str | None = None,
) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO confidence_updates (entry_id, new_confidence, reason, reason_type, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (entry_id, new_confidence, reason, reason_type, utc_now_iso()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_confidence_updates(entry_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM confidence_updates WHERE entry_id = ? ORDER BY updated_at ASC, update_id ASC",
            (entry_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------- Assumptions, Reasons, Bias Checks ----------------

def add_assumption(entry_id: int, text: str, confidence: float | None = None) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO assumptions (entry_id, assumption_text, confidence) VALUES (?, ?, ?)",
            (entry_id, text, confidence),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_assumptions(entry_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM assumptions WHERE entry_id = ? ORDER BY assumption_id ASC",
            (entry_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def add_reason(entry_id: int, text: str, weight: float | None = None) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO reasons (entry_id, reason_text, weight) VALUES (?, ?, ?)",
            (entry_id, text, weight),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_reasons(entry_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM reasons WHERE entry_id = ? ORDER BY reason_id ASC",
            (entry_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def add_bias_check(
    entry_id: int,
    bias_type: str,
    question: str,
    user_response: str,
    note: str | None = None,
) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO bias_checks (entry_id, bias_type, question, user_response, note)
            VALUES (?, ?, ?, ?, ?)
            """,
            (entry_id, bias_type, question, user_response, note),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_bias_checks(entry_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM bias_checks WHERE entry_id = ? ORDER BY bias_check_id ASC",
            (entry_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------- Reviews ----------------

def create_review(
    entry_id: int,
    resolution: str | None,
    subjective_outcome: str | None,
    process_quality: int | None,
    actual_result: str | None,
    surprise_level: int | None,
    premortem_hit: str | None = None,
    error_category: str | None = None,
) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO reviews (
                entry_id, resolution, subjective_outcome, process_quality,
                actual_result, surprise_level, premortem_hit, error_category, reviewed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_id, resolution, subjective_outcome, process_quality,
                actual_result, surprise_level, premortem_hit, error_category, utc_now_iso(),
            ),
        )
        conn.execute("UPDATE entries SET status = 'reviewed' WHERE entry_id = ?", (entry_id,))
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_review(entry_id: int) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM reviews WHERE entry_id = ?", (entry_id,)).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


# ---------------- Habits ----------------

def upsert_habit_log(
    entry_id: int,
    log_date: str,
    completed: int,
    note: str | None = None,
    status: str | None = None,
    miss_reason: str | None = None,
) -> int:
    resolved_status = status if status in ("done", "missed", "skipped") else ("done" if completed == 1 else "missed")
    resolved_completed = 1 if resolved_status == "done" else 0
    resolved_miss_reason = miss_reason if resolved_status == "missed" else None
    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO habit_logs (entry_id, log_date, completed, status, miss_reason, note)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(entry_id, log_date) DO UPDATE SET
                completed = excluded.completed,
                status = excluded.status,
                miss_reason = excluded.miss_reason,
                note = excluded.note
            RETURNING habit_log_id
            """,
            (entry_id, log_date, resolved_completed, resolved_status, resolved_miss_reason, note),
        ).fetchone()
        conn.commit()
        return int(row[0])
    finally:
        conn.close()


def get_habit_logs(entry_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM habit_logs WHERE entry_id = ? ORDER BY log_date DESC",
            (entry_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------- Learnings & Principles ----------------

def add_learning(entry_id: int, text: str, category: str | None = None) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO learnings (entry_id, learning_text, category, created_at) VALUES (?, ?, ?, ?)",
            (entry_id, text, category, utc_now_iso()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_learnings(entry_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM learnings WHERE entry_id = ? ORDER BY learning_id ASC",
            (entry_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def create_principle(text: str, domain: str | None = None) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT INTO principles (principle_text, domain, created_at) VALUES (?, ?, ?)",
            (text, domain, utc_now_iso()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_principle(principle_id: int) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM principles WHERE principle_id = ?",
            (principle_id,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def update_principle(principle_id: int, text: str | None = None, domain: str | None = None) -> bool:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM principles WHERE principle_id = ?",
            (principle_id,),
        ).fetchone()
        if not row:
            return False
        new_text = text if text is not None else row["principle_text"]
        new_domain = domain if domain is not None else row["domain"]
        conn.execute(
            "UPDATE principles SET principle_text = ?, domain = ? WHERE principle_id = ?",
            (new_text, new_domain, principle_id),
        )
        conn.commit()
        return True
    finally:
        conn.close()


def delete_principle(principle_id: int) -> bool:
    conn = get_connection()
    try:
        conn.execute("DELETE FROM principle_links WHERE principle_id = ?", (principle_id,))
        cur = conn.execute("DELETE FROM principles WHERE principle_id = ?", (principle_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def get_principles(domain: str | None = None) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        if domain:
            rows = conn.execute(
                "SELECT * FROM principles WHERE domain = ? ORDER BY times_applied DESC, principle_id DESC",
                (domain,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM principles ORDER BY times_applied DESC, principle_id DESC"
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def link_principle(entry_id: int, principle_id: int, increment: bool = False) -> None:
    conn = get_connection()
    try:
        cur = conn.execute(
            "INSERT OR IGNORE INTO principle_links (entry_id, principle_id) VALUES (?, ?)",
            (entry_id, principle_id),
        )
        if increment and cur.rowcount > 0:
            conn.execute(
                "UPDATE principles SET times_applied = times_applied + 1 WHERE principle_id = ?",
                (principle_id,),
            )
        conn.commit()
    finally:
        conn.close()


def unlink_principle(entry_id: int, principle_id: int) -> bool:
    conn = get_connection()
    try:
        cur = conn.execute(
            "DELETE FROM principle_links WHERE entry_id = ? AND principle_id = ?",
            (entry_id, principle_id),
        )
        if cur.rowcount > 0:
            conn.execute(
                "UPDATE principles SET times_applied = MAX(0, times_applied - 1) WHERE principle_id = ?",
                (principle_id,),
            )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def get_linked_principles(entry_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT p.* FROM principles p
            JOIN principle_links pl ON pl.principle_id = p.principle_id
            WHERE pl.entry_id = ?
            ORDER BY p.principle_id ASC
            """,
            (entry_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


# ---------------- Full Export ----------------

def export_all_data() -> dict[str, Any]:
    entries = list_entries()
    enriched: list[dict[str, Any]] = []
    for e in entries:
        eid = e["entry_id"]
        enriched.append(
            {
                **e,
                "thought_messages": get_thought_messages(eid),
                "confidence_updates": get_confidence_updates(eid),
                "amendments": get_amendments(eid),
                "assumptions": get_assumptions(eid),
                "reasons": get_reasons(eid),
                "bias_checks": get_bias_checks(eid),
                "review": get_review(eid),
                "habit_logs": get_habit_logs(eid),
                "learnings": get_learnings(eid),
                "principles": get_linked_principles(eid),
            }
        )
    return {
        "schema_version": CURRENT_SCHEMA_VERSION,
        "exported_at": utc_now_iso(),
        "db_path": str(get_db_path()),
        "entries": enriched,
        "principles": get_principles(),
    }


def _validate_import_payload(payload: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not isinstance(payload, dict):
        raise ValueError("Import payload must be a JSON object")
    principles = payload.get("principles", [])
    entries = payload.get("entries", [])
    if not isinstance(principles, list) or not isinstance(entries, list):
        raise ValueError("'principles' and 'entries' must be JSON arrays")
    for p in principles:
        if not isinstance(p, dict) or not isinstance(p.get("principle_text"), str) or not p["principle_text"].strip():
            raise ValueError("Each principle must be an object with non-empty 'principle_text'")
    for e in entries:
        if not isinstance(e, dict):
            raise ValueError("Each entry must be a JSON object")
        if e.get("entry_type") not in ("prediction", "decision", "habit"):
            raise ValueError(f"Invalid entry_type in import: {e.get('entry_type')}")
        if not isinstance(e.get("statement"), str) or not e["statement"].strip():
            raise ValueError("Each entry must have a non-empty 'statement'")
    return principles, entries


def import_all_data(payload: dict[str, Any]) -> dict[str, int]:
    """Import a JSON archive produced by export_all_data(), validating BEFORE backup."""
    principles, entries = _validate_import_payload(payload)
    backup_db(prefix="app_pre_import", prune=False)
    conn = get_connection()
    stats = {"entries_imported": 0, "principles_imported": 0, "skipped_principle_links": 0}
    principle_map: dict[int, int] = {}
    try:
        for p in principles:
            times_applied = p.get("times_applied")
            cur = conn.execute(
                """
                INSERT INTO principles (principle_text, domain, created_at, times_applied)
                VALUES (?, ?, ?, ?)
                """,
                (
                    p["principle_text"].strip(),
                    p.get("domain"),
                    p.get("created_at") or utc_now_iso(),
                    0 if times_applied is None else int(times_applied),
                ),
            )
            if p.get("principle_id") is not None:
                principle_map[int(p["principle_id"])] = int(cur.lastrowid)
            stats["principles_imported"] += 1

        for e in entries:
            is_locked_raw = e.get("is_locked")
            is_locked = 0 if is_locked_raw is None else int(bool(is_locked_raw))
            cur = conn.execute(
                """
                INSERT INTO entries (
                    entry_type, domain, statement, resolution_criteria,
                    base_rate, initial_confidence, premortem_text,
                    falsification_trigger, cue_if, action_then,
                    options_considered, is_reversible,
                    created_at, committed_at, review_date, status, is_locked
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    e["entry_type"], e.get("domain"), e["statement"].strip(), e.get("resolution_criteria"),
                    e.get("base_rate"), e.get("initial_confidence"), e.get("premortem_text"),
                    e.get("falsification_trigger"), e.get("cue_if"), e.get("action_then"),
                    e.get("options_considered"), e.get("is_reversible"),
                    e.get("created_at") or utc_now_iso(), e.get("committed_at"), e.get("review_date"),
                    e.get("status") or "draft", is_locked,
                ),
            )
            new_eid = int(cur.lastrowid)
            stats["entries_imported"] += 1

            for m in (e.get("thought_messages") or []):
                conn.execute(
                    "INSERT INTO thought_messages (entry_id, role, text, created_at) VALUES (?, ?, ?, ?)",
                    (new_eid, m["role"], m["text"], m.get("created_at") or utc_now_iso()),
                )
            for u in (e.get("confidence_updates") or []):
                conn.execute(
                    "INSERT INTO confidence_updates (entry_id, new_confidence, reason, reason_type, updated_at) VALUES (?, ?, ?, ?, ?)",
                    (new_eid, u["new_confidence"], u["reason"], u.get("reason_type"), u.get("updated_at") or utc_now_iso()),
                )
            for a in (e.get("amendments") or []):
                conn.execute(
                    "INSERT INTO amendments (entry_id, target_field, note, reason, amended_at) VALUES (?, ?, ?, ?, ?)",
                    (new_eid, a["target_field"], a["note"], a["reason"], a.get("amended_at") or utc_now_iso()),
                )
            for asm in (e.get("assumptions") or []):
                conn.execute(
                    "INSERT INTO assumptions (entry_id, assumption_text, confidence) VALUES (?, ?, ?)",
                    (new_eid, asm["assumption_text"], asm.get("confidence")),
                )
            for rsn in (e.get("reasons") or []):
                conn.execute(
                    "INSERT INTO reasons (entry_id, reason_text, weight) VALUES (?, ?, ?)",
                    (new_eid, rsn["reason_text"], rsn.get("weight")),
                )
            for bc in (e.get("bias_checks") or []):
                conn.execute(
                    "INSERT INTO bias_checks (entry_id, bias_type, question, user_response, note) VALUES (?, ?, ?, ?, ?)",
                    (new_eid, bc["bias_type"], bc["question"], bc["user_response"], bc.get("note")),
                )
            rev = e.get("review")
            if rev:
                conn.execute(
                    """
                    INSERT INTO reviews (
                        entry_id, resolution, subjective_outcome, process_quality,
                        actual_result, surprise_level, premortem_hit, error_category, reviewed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_eid, rev.get("resolution"), rev.get("subjective_outcome"),
                        rev.get("process_quality"), rev.get("actual_result"),
                        rev.get("surprise_level"), rev.get("premortem_hit"),
                        rev.get("error_category"), rev.get("reviewed_at") or utc_now_iso(),
                    ),
                )
            for hl in (e.get("habit_logs") or []):
                completed = 0 if hl.get("completed") is None else int(bool(hl["completed"]))
                st = hl.get("status") if hl.get("status") in ("done", "missed", "skipped") else ("done" if completed == 1 else "missed")
                completed = 1 if st == "done" else 0
                conn.execute(
                    "INSERT OR IGNORE INTO habit_logs (entry_id, log_date, completed, status, miss_reason, note) VALUES (?, ?, ?, ?, ?, ?)",
                    (new_eid, hl["log_date"], completed, st, hl.get("miss_reason"), hl.get("note")),
                )
            for lrn in (e.get("learnings") or []):
                conn.execute(
                    "INSERT INTO learnings (entry_id, learning_text, category, created_at) VALUES (?, ?, ?, ?)",
                    (new_eid, lrn["learning_text"], lrn.get("category"), lrn.get("created_at") or utc_now_iso()),
                )
            for lp in (e.get("principles") or []):
                old_pid = lp.get("principle_id")
                if old_pid is not None and int(old_pid) in principle_map:
                    conn.execute(
                        "INSERT OR IGNORE INTO principle_links (entry_id, principle_id) VALUES (?, ?)",
                        (new_eid, principle_map[int(old_pid)]),
                    )
                else:
                    stats["skipped_principle_links"] += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return stats
