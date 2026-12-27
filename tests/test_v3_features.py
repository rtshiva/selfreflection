import math
import os
import sqlite3

from backend.db.repository import CURRENT_SCHEMA_VERSION, get_connection, init_db


def test_v2_to_v3_additive_migration_backfills_habit_status(tmp_path):
    db_file = tmp_path / "v2.db"
    bdir = tmp_path / "backups"

    conn = sqlite3.connect(str(db_file))
    conn.executescript(
        """
        CREATE TABLE entries (
            entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_type TEXT NOT NULL,
            statement TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT DEFAULT 'open',
            is_locked INTEGER DEFAULT 1
        );
        CREATE TABLE habit_logs (
            habit_log_id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_id INTEGER NOT NULL,
            log_date TEXT NOT NULL,
            completed INTEGER CHECK(completed IN (0,1)) NOT NULL,
            note TEXT,
            UNIQUE(entry_id, log_date)
        );
        CREATE TABLE confidence_updates (
            update_id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_id INTEGER NOT NULL,
            new_confidence REAL NOT NULL,
            reason TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        INSERT INTO entries (entry_type, statement, created_at) VALUES ('habit', 'Walk', '2026-01-01T00:00:00+00:00');
        INSERT INTO habit_logs (entry_id, log_date, completed) VALUES (1, '2026-01-01', 1);
        INSERT INTO habit_logs (entry_id, log_date, completed) VALUES (1, '2026-01-02', 0);
        PRAGMA user_version = 2;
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

    assert len(list(bdir.glob(f"app_pre_v{CURRENT_SCHEMA_VERSION}_*.db"))) == 1
    conn = get_connection(db_file)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
        rows = conn.execute("SELECT log_date, status FROM habit_logs ORDER BY log_date").fetchall()
        assert [(r["log_date"], r["status"]) for r in rows] == [
            ("2026-01-01", "done"),
            ("2026-01-02", "missed"),
        ]
    finally:
        conn.close()


def test_habit_skipped_state_neutral_streak_and_miss_reason(client):
    eid = client.post(
        "/api/entries",
        json={"entry_type": "habit", "statement": "Read", "cue_if": "Coffee", "action_then": "10 pages", "commit_now": True},
    ).json()["entry_id"]

    client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "2026-12-24", "status": "done"})
    client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "2026-12-25", "status": "skipped"})
    client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "2026-12-26", "status": "done"})
    client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "2026-12-27", "status": "missed", "miss_reason": "low_energy"})

    # Streak as of 2026-12-26 (before miss) = 2 (skipped day is neutral!)
    h_before = client.get("/api/entries?entry_type=habit&today=2026-12-26").json()[0]
    assert h_before["habit_stats"]["current_streak"] == 2
    assert h_before["habit_stats"]["done_last_7"] == 2
    assert h_before["habit_stats"]["skipped_last_7"] == 1

    # On 2026-12-27 miss breaks streak and stores miss_reason
    detail = client.get(f"/api/entries/{eid}").json()
    miss_log = next(l for l in detail["habit_logs"] if l["log_date"] == "2026-12-27")
    assert miss_log["status"] == "missed"
    assert miss_log["completed"] == 0
    assert miss_log["miss_reason"] == "low_energy"

    # Both status and completed omitted rejected
    assert client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "2026-12-28"}).status_code == 400


def test_update_reason_type_and_stale_entries(client, temp_db):
    # Insert an already-committed entry with an older committed_at (trigger blocks mutating locked rows!)
    conn = get_connection(temp_db)
    try:
        cur = conn.execute(
            """
            INSERT INTO entries (
                entry_type, statement, resolution_criteria, initial_confidence,
                created_at, committed_at, review_date, status, is_locked
            ) VALUES (
                'prediction', 'Stale candidate', 'Check', 0.7,
                '2026-12-20T00:00:00+00:00', '2026-12-20T00:00:00+00:00', '2026-12-30', 'open', 1
            )
            """
        )
        eid = int(cur.lastrowid)
        conn.commit()
    finally:
        conn.close()

    stale = client.get("/api/analytics/stale?today=2026-12-27").json()
    assert len(stale) == 1
    assert stale[0]["entry_id"] == eid
    assert stale[0]["progress_pct"] == 70

    # Adding an update clears it from stale list
    upd = client.post(
        f"/api/entries/{eid}/confidence-updates",
        json={"new_confidence": 0.75, "reason": "Strong progress", "reason_type": "new_evidence"},
    )
    assert upd.status_code == 201
    assert upd.json()["reason_type"] == "new_evidence"
    assert client.get("/api/analytics/stale?today=2026-12-27").json() == []


def test_analytics_bin_mean_bss_log_score_and_domain_breakdown(client):
    # n=2 -> BSS must be None
    def add_resolved(statement, domain, conf, res):
        eid = client.post(
            "/api/entries",
            json={
                "entry_type": "prediction",
                "domain": domain,
                "statement": statement,
                "resolution_criteria": "Check",
                "initial_confidence": conf,
                "review_date": "2026-12-27",
                "commit_now": True,
            },
        ).json()["entry_id"]
        client.post(f"/api/entries/{eid}/review", json={"resolution": res})

    add_resolved("P1", "tech", 0.52, "true")
    add_resolved("P2", "tech", 0.58, "true")
    d2 = client.get("/api/analytics").json()
    assert d2["brier"]["brier_skill_score"] is None
    # Bin 50% must use ACTUAL mean predicted probability (0.55), not floor (0.50)
    assert d2["calibration"][0]["predicted"] == 0.55

    # Add 3rd untagged prediction at 0.0 -> false (clamped log score stays finite)
    add_resolved("P3", None, 0.0, "false")
    d3 = client.get("/api/analytics").json()
    assert d3["brier"]["brier_skill_score"] is not None
    assert math.isfinite(d3["brier"]["log_score"])
    assert "tech" in d3["domains"]
    dom_names = {row["domain"] for row in d3["domain_breakdown"]}
    assert dom_names == {"tech", "(untagged)"}
