"""One-off migration script: import legacy thinking_app SQLite DB into the new schema.

Usage:
    python scripts/import_legacy_db.py legacy_backup/thinking_app_app.db
"""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.db.repository import get_connection, init_db, utc_now_iso


def migrate(legacy_path: Path, target_path: Path | None = None) -> dict[str, int]:
    if not legacy_path.exists():
        raise FileNotFoundError(f"Legacy DB not found: {legacy_path}")

    dest = init_db(target_path)
    src = sqlite3.connect(str(legacy_path))
    src.row_factory = sqlite3.Row
    dst = get_connection(dest)

    stats = {"entries": 0, "reviews": 0, "bias_checks": 0, "principles": 0, "principle_links": 0}
    entry_map: dict[int, int] = {}
    principle_map: dict[int, int] = {}

    try:
        for row in src.execute("SELECT * FROM entries ORDER BY entry_id ASC").fetchall():
            r = dict(row)
            status = r.get("status") or "open"
            is_locked = 1 if status in ("open", "reviewed") else 0
            cur = dst.execute(
                """
                INSERT INTO entries (
                    entry_type, statement, initial_confidence, created_at,
                    committed_at, review_date, status, is_locked
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    r["entry_type"],
                    r["statement"],
                    r.get("confidence"),
                    r["created_at"],
                    r["created_at"] if is_locked else None,
                    r.get("review_date"),
                    status,
                    is_locked,
                ),
            )
            entry_map[r["entry_id"]] = int(cur.lastrowid)
            stats["entries"] += 1

        for row in src.execute("SELECT * FROM reviews ORDER BY review_id ASC").fetchall():
            r = dict(row)
            new_eid = entry_map.get(r["entry_id"])
            if not new_eid:
                continue
            outcome = r.get("outcome")
            resolution = "true" if outcome == "succeeded" else "false" if outcome == "failed" else None
            subj = outcome if outcome in ("better", "same", "worse") else None
            dst.execute(
                """
                INSERT OR IGNORE INTO reviews (
                    entry_id, resolution, subjective_outcome, actual_result, surprise_level, reviewed_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (new_eid, resolution, subj, r.get("actual_result"), r.get("surprise_level"), r["reviewed_at"]),
            )
            stats["reviews"] += 1

        for row in src.execute("SELECT * FROM bias_checks ORDER BY bias_check_id ASC").fetchall():
            r = dict(row)
            new_eid = entry_map.get(r["entry_id"])
            if not new_eid:
                continue
            dst.execute(
                """
                INSERT INTO bias_checks (entry_id, bias_type, question, user_response, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                (new_eid, r["bias_type"], r["question"], r["user_response"], r.get("note")),
            )
            stats["bias_checks"] += 1

        for row in src.execute("SELECT * FROM principles ORDER BY principle_id ASC").fetchall():
            r = dict(row)
            cur = dst.execute(
                """
                INSERT INTO principles (principle_text, domain, created_at, times_applied)
                VALUES (?, ?, ?, ?)
                """,
                (r["principle_text"], r.get("domain"), r.get("created_at") or utc_now_iso(), r.get("times_applied") or 0),
            )
            principle_map[r["principle_id"]] = int(cur.lastrowid)
            stats["principles"] += 1

        for row in src.execute("SELECT * FROM principle_links").fetchall():
            r = dict(row)
            ne = entry_map.get(r["entry_id"])
            np = principle_map.get(r["principle_id"])
            if ne and np:
                dst.execute(
                    "INSERT OR IGNORE INTO principle_links (entry_id, principle_id) VALUES (?, ?)",
                    (ne, np),
                )
                stats["principle_links"] += 1

        dst.commit()
    finally:
        src.close()
        dst.close()

    return stats


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python scripts/import_legacy_db.py <path-to-legacy-app.db>")
        sys.exit(1)
    result = migrate(Path(sys.argv[1]))
    print("Migration complete:", result)
