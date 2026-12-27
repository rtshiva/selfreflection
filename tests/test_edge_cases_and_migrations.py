import sqlite3
from pathlib import Path

import pytest

from backend.core.lifecycle import render_markdown_export
from backend.db.repository import CURRENT_SCHEMA_VERSION, backup_db, get_connection, init_db
from backend.llm.critic import CriticSuggestion, parse_critic_response
from scripts.import_legacy_db import migrate


def test_schema_v1_to_v2_migration_creates_permanent_backup(tmp_path):
    db_file = tmp_path / "legacy_v1.db"
    bdir = tmp_path / "backups"

    # Simulate an older v1 database with user_version = 1
    conn = sqlite3.connect(str(db_file))
    conn.execute(
        """
        CREATE TABLE entries (
            entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_type TEXT NOT NULL,
            statement TEXT NOT NULL,
            created_at TEXT NOT NULL,
            status TEXT DEFAULT 'draft',
            is_locked INTEGER DEFAULT 0
        )
        """
    )
    conn.execute(
        "INSERT INTO entries (entry_type, statement, created_at) VALUES ('prediction', 'Old row', '2026-01-01T00:00:00+00:00')"
    )
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()

    # Run init_db with backups directed to tmp_path/backups
    import os
    old_bdir = os.environ.get("JUDGMENT_BACKUP_DIR")
    os.environ["JUDGMENT_BACKUP_DIR"] = str(bdir)
    try:
        init_db(db_file)
    finally:
        if old_bdir is None:
            os.environ.pop("JUDGMENT_BACKUP_DIR", None)
        else:
            os.environ["JUDGMENT_BACKUP_DIR"] = old_bdir

    pre_backups = list(bdir.glob("app_pre_v*.db"))
    assert len(pre_backups) == 1

    conn = get_connection(db_file)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == CURRENT_SCHEMA_VERSION
        rows = conn.execute("SELECT statement FROM entries").fetchall()
        assert len(rows) == 1 and rows[0]["statement"] == "Old row"
    finally:
        conn.close()


def test_backup_pruning_keeps_20_routine_and_preserves_permanent(temp_db, tmp_path):
    bdir = tmp_path / "backups"
    perm1 = backup_db(temp_db, backup_dir=bdir, prefix="app_pre_v2", prune=False)
    perm2 = backup_db(temp_db, backup_dir=bdir, prefix="app_reset", prune=False)

    for _ in range(25):
        backup_db(temp_db, backup_dir=bdir, prefix="app", prune=True)

    routine = [
        p for p in bdir.glob("app_*.db")
        if not p.name.startswith("app_pre_v") and not p.name.startswith("app_reset_")
    ]
    assert len(routine) == 20
    assert perm1.exists()
    assert perm2.exists()


def test_negative_lifecycle_edge_cases(client):
    # Create draft
    draft_id = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Edge draft", "resolution_criteria": "Check", "initial_confidence": 0.5, "review_date": "2027-01-01"},
    ).json()["entry_id"]

    assert client.post(f"/api/entries/{draft_id}/learnings", json={"learning_text": "Too early"}).status_code == 400
    assert client.post(f"/api/entries/{draft_id}/confidence-updates", json={"new_confidence": 0.7, "reason": "Draft"}).status_code == 400
    assert client.post(f"/api/entries/{draft_id}/review", json={"resolution": "true"}).status_code == 400
    assert client.post(f"/api/entries/{draft_id}/archive", json={"reason": "No"}).status_code == 400
    assert client.post(f"/api/entries/{draft_id}/amendments", json={"target_field": "note", "note": "X", "reason": "Y"}).status_code == 400

    # Decision without outcome or resolution
    dec_id = client.post(
        "/api/entries",
        json={"entry_type": "decision", "statement": "Dec 1", "initial_confidence": 0.6, "review_date": "2027-01-01", "commit_now": True},
    ).json()["entry_id"]
    assert client.post(f"/api/entries/{dec_id}/review", json={"process_quality": 4}).status_code == 400

    # Double archive rejected
    assert client.post(f"/api/entries/{dec_id}/archive", json={"reason": "Done"}).status_code == 200
    assert client.post(f"/api/entries/{dec_id}/archive", json={"reason": "Again"}).status_code == 400


def test_cancelled_excluded_and_calibration_bounds(client):
    # 0.0 -> false, 1.0 -> true, cancelled -> excluded
    e0 = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Zero", "resolution_criteria": "X", "initial_confidence": 0.0, "review_date": "2027-01-01", "commit_now": True},
    ).json()["entry_id"]
    client.post(f"/api/entries/{e0}/review", json={"resolution": "false"})

    e1 = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "One", "resolution_criteria": "Y", "initial_confidence": 1.0, "review_date": "2027-01-01", "commit_now": True},
    ).json()["entry_id"]
    client.post(f"/api/entries/{e1}/review", json={"resolution": "true"})

    ec = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Cancelled", "resolution_criteria": "Z", "initial_confidence": 0.5, "review_date": "2027-01-01", "commit_now": True},
    ).json()["entry_id"]
    client.post(f"/api/entries/{ec}/review", json={"resolution": "cancelled"})

    data = client.get("/api/analytics").json()
    assert data["brier"]["count"] == 2
    assert data["brier"]["excluded_count"] == 1
    assert data["brier"]["initial_brier"] == 0.0
    buckets = [b["bucket_pct"] for b in data["calibration"]]
    assert buckets == [0, 100]


def test_exports_respect_pin_and_json_import_round_trip(client, monkeypatch):
    p = client.post("/api/principles", json={"principle_text": "Round trip rule", "domain": "tech"}).json()
    eid = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "domain": "tech", "statement": "RT entry", "resolution_criteria": "Check", "initial_confidence": 0.7, "review_date": "2027-01-01", "commit_now": True},
    ).json()["entry_id"]
    client.post(f"/api/entries/{eid}/amendments", json={"target_field": "note", "note": "Clarified", "reason": "Typo"})
    client.post(f"/api/entries/{eid}/review", json={"resolution": "true", "process_quality": 4})
    client.post(f"/api/entries/{eid}/learnings", json={"learning_text": "Test round trips"})
    client.post(f"/api/entries/{eid}/principles/{p['principle_id']}")

    monkeypatch.setenv("JUDGMENT_PIN", "4242")
    assert client.get("/api/export/json").status_code == 401
    assert client.get("/api/export/markdown").status_code == 401
    exported = client.get("/api/export/json", headers={"X-Judgment-Pin": "4242"}).json()
    md = client.get("/api/export/markdown", headers={"X-Judgment-Pin": "4242"}).text
    assert "Clarified" in md
    assert "Test round trips" in md
    assert "Round trip rule" in md

    # Reset and re-import JSON archive
    assert client.post("/api/reset", json={"confirm": "RESET"}, headers={"X-Judgment-Pin": "4242"}).status_code == 200
    assert client.get("/api/entries", headers={"X-Judgment-Pin": "4242"}).json() == []

    imp = client.post("/api/import/json", json=exported, headers={"X-Judgment-Pin": "4242"})
    assert imp.status_code == 200
    assert imp.json()["entries_imported"] == 1
    assert imp.json()["principles_imported"] == 1
    restored = client.get("/api/entries", headers={"X-Judgment-Pin": "4242"}).json()
    assert len(restored) == 1
    assert restored[0]["statement"] == "RT entry"


def test_llm_critic_strict_json_contract():
    valid = parse_critic_response(
        '{"critique": "Consider base rates", "premortem_risks": ["Timeline slip"], "resolution_feedback": null}'
    )
    assert isinstance(valid, CriticSuggestion)
    # Extra forbidden field (e.g. confidence) must fail
    with pytest.raises(Exception):
        parse_critic_response(
            '{"critique": "Hi", "premortem_risks": [], "confidence": 0.9}'
        )


def test_critic_endpoint_gracefully_reports_unconfigured_llm(client, monkeypatch):
    monkeypatch.delenv("JUDGMENT_LLM_PROVIDER", raising=False)
    eid = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Needs critique"},
    ).json()["entry_id"]
    resp = client.post(f"/api/entries/{eid}/critic-suggest")
    assert resp.status_code == 503


def test_legacy_migration_script_on_real_schema(tmp_path):
    legacy = tmp_path / "old.db"
    target = tmp_path / "new.db"
    src = sqlite3.connect(str(legacy))
    src.executescript(
        """
        CREATE TABLE entries (entry_id INTEGER PRIMARY KEY, entry_type TEXT, statement TEXT, confidence REAL, created_at TEXT, review_date TEXT, status TEXT);
        CREATE TABLE reviews (review_id INTEGER PRIMARY KEY, entry_id INTEGER, outcome TEXT, actual_result TEXT, surprise_level INTEGER, reviewed_at TEXT);
        CREATE TABLE bias_checks (bias_check_id INTEGER PRIMARY KEY, entry_id INTEGER, bias_type TEXT, question TEXT, user_response TEXT, note TEXT);
        CREATE TABLE principles (principle_id INTEGER PRIMARY KEY, principle_text TEXT, domain TEXT, created_at TEXT, times_applied INTEGER);
        CREATE TABLE principle_links (entry_id INTEGER, principle_id INTEGER);
        INSERT INTO entries VALUES (1, 'prediction', 'Legacy pred', 0.8, '2025-12-14T00:00:00', '2026-01-14', 'reviewed');
        INSERT INTO reviews VALUES (1, 1, 'succeeded', 'Worked', 2, '2026-01-15T00:00:00');
        INSERT INTO bias_checks VALUES (1, 1, 'confirmation_bias', 'Q?', 'yes', 'note');
        INSERT INTO principles VALUES (1, 'Test early', 'tech', '2025-12-14T00:00:00', 1);
        INSERT INTO principle_links VALUES (1, 1);
        """
    )
    src.commit()
    src.close()

    stats = migrate(legacy, target)
    assert stats == {"entries": 1, "reviews": 1, "bias_checks": 1, "principles": 1, "principle_links": 1}
