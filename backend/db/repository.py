import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.config import get_backup_dir, get_db_path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_connection(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db(db_path: Path | None = None) -> Path:
    path = db_path or get_db_path()
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = get_connection(path)
    try:
        conn.executescript(schema_sql)
        conn.commit()
    finally:
        conn.close()
    return path


def backup_db(db_path: Path | None = None, backup_dir: Path | None = None) -> Path | None:
    path = db_path or get_db_path()
    if not path.exists():
        return None
    target_dir = backup_dir or get_backup_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = target_dir / f"app_{stamp}.db"
    # Use SQLite online backup API so WAL state is captured consistently
    src = sqlite3.connect(str(path))
    dst = sqlite3.connect(str(dest))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    # Keep only the 20 most recent backups
    backups = sorted(target_dir.glob("app_*.db"))
    for old in backups[:-20]:
        old.unlink(missing_ok=True)
    return dest


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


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
                created_at, committed_at, review_date, status, is_locked
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_type, domain, statement, resolution_criteria,
                base_rate, initial_confidence, premortem_text,
                falsification_trigger, cue_if, action_then,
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
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if status:
        clauses.append("status = ?")
        params.append(status)
    if entry_type:
        clauses.append("entry_type = ?")
        params.append(entry_type)
    if domain:
        clauses.append("domain = ?")
        params.append(domain)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    conn = get_connection()
    try:
        rows = conn.execute(
            f"SELECT * FROM entries {where} ORDER BY created_at DESC, entry_id DESC",
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def update_draft_entry(entry_id: int, fields: dict[str, Any]) -> None:
    allowed = {
        "domain", "statement", "resolution_criteria", "base_rate",
        "initial_confidence", "premortem_text", "falsification_trigger",
        "cue_if", "action_then", "review_date",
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


def commit_entry(entry_id: int) -> None:
    now = utc_now_iso()
    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE entries
            SET status = 'open', is_locked = 1, committed_at = ?
            WHERE entry_id = ?
            """,
            (now, entry_id),
        )
        conn.commit()
    finally:
        conn.close()


def mark_entry_reviewed(entry_id: int) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE entries SET status = 'reviewed' WHERE entry_id = ?",
            (entry_id,),
        )
        conn.commit()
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

def add_confidence_update(entry_id: int, new_confidence: float, reason: str) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO confidence_updates (entry_id, new_confidence, reason, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (entry_id, new_confidence, reason, utc_now_iso()),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def get_confidence_updates(entry_id: int) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM confidence_updates WHERE entry_id = ? ORDER BY update_id ASC",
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
) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO reviews (
                entry_id, resolution, subjective_outcome, process_quality,
                actual_result, surprise_level, reviewed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_id, resolution, subjective_outcome, process_quality,
                actual_result, surprise_level, utc_now_iso(),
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

def upsert_habit_log(entry_id: int, log_date: str, completed: int, note: str | None = None) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO habit_logs (entry_id, log_date, completed, note)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(entry_id, log_date) DO UPDATE SET
                completed = excluded.completed,
                note = excluded.note
            """,
            (entry_id, log_date, completed, note),
        )
        conn.commit()
        return int(cur.lastrowid)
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
        "exported_at": utc_now_iso(),
        "db_path": str(get_db_path()),
        "entries": enriched,
        "principles": get_principles(),
    }
