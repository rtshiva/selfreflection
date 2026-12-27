import os
import sqlite3
from datetime import date, timedelta

import pytest

from backend.analytics.queries import habit_diagnostics, rolling_brier, time_weighted_brier
from backend.db.repository import CURRENT_SCHEMA_VERSION, get_connection, init_db
from scripts.vault_sync import slugify, sync_vault


def test_v3_to_v4_additive_migration_and_immutability(tmp_path):
    db_file = tmp_path / "v3.db"
    bdir = tmp_path / "backups"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(
        """
        CREATE TABLE entries (
            entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_type TEXT NOT NULL,
            domain TEXT,
            statement TEXT NOT NULL,
            resolution_criteria TEXT,
            base_rate REAL,
            initial_confidence REAL,
            premortem_text TEXT,
            falsification_trigger TEXT,
            cue_if TEXT,
            action_then TEXT,
            created_at TEXT NOT NULL,
            committed_at TEXT,
            review_date TEXT,
            status TEXT DEFAULT 'open',
            is_locked INTEGER DEFAULT 1
        );
        CREATE TABLE reviews (
            review_id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_id INTEGER UNIQUE NOT NULL,
            resolution TEXT,
            subjective_outcome TEXT,
            process_quality INTEGER,
            actual_result TEXT,
            surprise_level INTEGER,
            reviewed_at TEXT NOT NULL
        );
        INSERT INTO entries (entry_type, statement, created_at) VALUES ('decision', 'Old dec', '2026-01-01T00:00:00+00:00');
        PRAGMA user_version = 3;
        """
    )
    conn.commit()
    conn.close()

    old_bdir = os.environ.get("JUDGMENT_BACKUP_DIR")
    os.environ["JUDGMENT_BACKUP_DIR"] = str(bdir)
    try:
        init_db(db_file)
    finally:
        if old_bdir is None:
            os.environ.pop("JUDGMENT_BACKUP_DIR", None)
        else:
            os.environ["JUDGMENT_BACKUP_DIR"] = old_bdir

    assert len(list(bdir.glob("app_pre_v4_*.db"))) == 1
    conn = get_connection(db_file)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
        row = conn.execute("SELECT options_considered, is_reversible FROM entries WHERE entry_id = 1").fetchone()
        assert row["options_considered"] is None and row["is_reversible"] is None
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute("UPDATE entries SET options_considered = 'Tampered' WHERE entry_id = 1")
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute("UPDATE entries SET is_reversible = 0 WHERE entry_id = 1")
    finally:
        conn.close()


def test_v4_decision_fields_premortem_hit_error_taxonomy_and_round_trip(client):
    # Invalid values rejected
    assert client.post(
        "/api/entries",
        json={"entry_type": "decision", "statement": "Bad", "is_reversible": 2},
    ).status_code == 422

    eid = client.post(
        "/api/entries",
        json={
            "entry_type": "decision",
            "domain": "tech",
            "statement": "Adopt local SQLite",
            "options_considered": "SQLite vs Postgres vs JSON files",
            "is_reversible": 0,
            "initial_confidence": 0.8,
            "premortem_text": "Sync conflicts",
            "review_date": "2026-12-27",
            "commit_now": True,
        },
    ).json()["entry_id"]

    rev = client.post(
        f"/api/entries/{eid}/review",
        json={
            "subjective_outcome": "worse",
            "resolution": "false",
            "process_quality": 3,
            "premortem_hit": "yes",
            "error_category": "ignored_base_rate",
        },
    )
    assert rev.status_code == 201

    analytics = client.get("/api/analytics").json()
    assert analytics["error_breakdown"] == [{"error_category": "ignored_base_rate", "count": 1}]

    # Export -> Reset -> Import preserves v4 fields
    exported = client.get("/api/export/json").json()
    assert client.post("/api/reset", json={"confirm": "RESET"}).status_code == 200
    assert client.post("/api/import/json", json=exported).json()["entries_imported"] == 1
    restored = client.get("/api/entries").json()[0]
    assert restored["options_considered"] == "SQLite vs Postgres vs JSON files"
    assert restored["is_reversible"] == 0
    detail = client.get(f"/api/entries/{restored['entry_id']}").json()
    assert detail["review"]["premortem_hit"] == "yes"
    assert detail["review"]["error_category"] == "ignored_base_rate"


def test_habit_diagnostics_weakest_weekday_and_top_reason():
    base = date(2026, 12, 27)  # Sunday
    logs = []
    # 15 days: miss both Sundays (with low_energy), done every other day
    for i in range(15):
        d = base - timedelta(days=i)
        is_sun = d.weekday() == 6
        logs.append({
            "log_date": d.isoformat(),
            "status": "missed" if is_sun else "done",
            "completed": 0 if is_sun else 1,
            "miss_reason": "low_energy" if is_sun else None,
        })

    diag = habit_diagnostics(logs, today_str=base.isoformat())
    assert diag["weakest_weekday"]["weekday"] == "Sunday"
    assert diag["weakest_weekday"]["miss_rate"] == 1.0
    assert diag["top_miss_reason"] == {"reason": "low_energy", "count": 3}


def test_time_weighted_brier_exact_math_and_rolling_windows(temp_db):
    conn = get_connection(temp_db)
    try:
        # Committed day 0 at 0.5, updated day 9 to 1.0, reviewed true day 10
        # TW-BS = 0.9 * (0.5-1)^2 + 0.1 * (1.0-1)^2 = 0.9 * 0.25 = 0.225
        conn.execute(
            """
            INSERT INTO entries (entry_type, statement, initial_confidence, created_at, committed_at, review_date, status, is_locked)
            VALUES ('prediction', 'TW test', 0.5, '2026-12-01T00:00:00+00:00', '2026-12-01T00:00:00+00:00', '2026-12-11', 'reviewed', 1)
            """
        )
        eid = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO confidence_updates (entry_id, new_confidence, reason, updated_at) VALUES (?, 1.0, 'Sure', '2026-12-10T00:00:00+00:00')",
            (eid,),
        )
        conn.execute(
            "INSERT INTO reviews (entry_id, resolution, reviewed_at) VALUES (?, 'true', '2026-12-11T00:00:00+00:00')",
            (eid,),
        )
        # Old resolved entry 60 days prior (excluded from 30d, included in 90d)
        conn.execute(
            """
            INSERT INTO entries (entry_type, statement, initial_confidence, created_at, committed_at, review_date, status, is_locked)
            VALUES ('prediction', 'Old test', 0.5, '2026-10-01T00:00:00+00:00', '2026-10-01T00:00:00+00:00', '2026-10-15', 'reviewed', 1)
            """
        )
        eid2 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO reviews (entry_id, resolution, reviewed_at) VALUES (?, 'false', '2026-10-15T00:00:00+00:00')",
            (eid2,),
        )
        conn.commit()
    finally:
        conn.close()

    # For entry 1: 0.225; entry 2: 0.25 -> average = 0.2375
    tw = time_weighted_brier()
    assert abs(tw - 0.2375) < 1e-4

    rb = rolling_brier(today_str="2026-12-27")
    assert rb["last_30d"]["count"] == 1
    assert rb["last_90d"]["count"] == 2


def test_client_mutation_id_idempotency(client):
    payload = {
        "entry_type": "prediction",
        "statement": "Offline safe create",
        "client_mutation_id": "mut-abc-123",
    }
    r1 = client.post("/api/entries", json=payload)
    r2 = client.post("/api/entries", json=payload)
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["entry_id"] == r2.json()["entry_id"]
    assert len(client.get("/api/entries").json()) == 1


def test_vault_sync_idempotent_and_sanitizes_filenames(client, temp_db, tmp_path):
    assert ":" not in slugify("A: B / C? *D*")
    p = client.post("/api/principles", json={"principle_text": "Check base: rates?"}).json()
    eid = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Will X/Y: ship?", "domain": "tech"},
    ).json()["entry_id"]
    client.post(f"/api/entries/{eid}/principles/{p['principle_id']}")

    vault = tmp_path / "obsidian"
    s1 = sync_vault(vault, temp_db)
    s2 = sync_vault(vault, temp_db)
    assert s1 == s2 == {"entries_written": 1, "principles_written": 1}
    assert len(list((vault / "entries").glob("*.md"))) == 1
    assert len(list((vault / "principles").glob("*.md"))) == 1
