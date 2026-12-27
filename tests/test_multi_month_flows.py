import sqlite3
from pathlib import Path

import pytest

from backend.db.repository import backup_db, get_connection, init_db


def test_draft_create_edit_and_delete_cycle(client):
    r = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Rough draft"},
    )
    eid = r.json()["entry_id"]
    client.post(f"/api/entries/{eid}/messages", json={"role": "self", "text": "Initial thought"})
    client.post(f"/api/entries/{eid}/assumptions", json={"assumption_text": "Market stays flat", "confidence": 0.6})
    client.post(f"/api/entries/{eid}/reasons", json={"reason_text": "Historical trend", "weight": 0.7})
    client.post(
        f"/api/entries/{eid}/bias-checks",
        json={"bias_type": "confirmation_bias", "question": "What proves me wrong?", "user_response": "unsure"},
    )

    # Edit draft
    p = client.patch(f"/api/entries/{eid}", json={"statement": "Refined draft", "domain": "finance"})
    assert p.status_code == 200
    assert p.json()["statement"] == "Refined draft"

    # Delete draft succeeds and cleans up children
    d = client.delete(f"/api/entries/{eid}")
    assert d.status_code == 200
    assert client.get(f"/api/entries/{eid}").status_code == 404


def test_locked_entry_cannot_be_deleted_or_retroactively_altered(client, temp_db):
    r = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "domain": "tech",
            "statement": "Release ships by May",
            "resolution_criteria": "Tagged v1.0 by May 31",
            "base_rate": 0.5,
            "initial_confidence": 0.75,
            "premortem_text": "Scope creep",
            "review_date": "2027-05-31",
            "commit_now": False,
        },
    )
    eid = r.json()["entry_id"]
    msg = client.post(f"/api/entries/{eid}/messages", json={"role": "self", "text": "Looks solid"}).json()
    assert client.post(f"/api/entries/{eid}/commit").status_code == 200

    # API blocks delete, message mutations, and retroactive child entries
    assert client.delete(f"/api/entries/{eid}").status_code == 400
    assert client.post(f"/api/messages/{msg['message_id']}/toggle").status_code == 400
    assert client.delete(f"/api/messages/{msg['message_id']}").status_code == 400
    assert client.post(f"/api/entries/{eid}/assumptions", json={"assumption_text": "Hindsight"}).status_code == 400
    assert client.post(f"/api/entries/{eid}/reasons", json={"reason_text": "Hindsight"}).status_code == 400
    assert client.post(
        f"/api/entries/{eid}/bias-checks",
        json={"bias_type": "overconfidence", "question": "Q", "user_response": "no"},
    ).status_code == 400

    # DB trigger also blocks hard delete and NULL-safe edits on premortem/domain/etc.
    conn = get_connection(temp_db)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="Cannot delete"):
            conn.execute("DELETE FROM entries WHERE entry_id = ?", (eid,))
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute("UPDATE entries SET premortem_text = 'Rewritten' WHERE entry_id = ?", (eid,))
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute("UPDATE entries SET base_rate = NULL WHERE entry_id = ?", (eid,))
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute("UPDATE entries SET status = 'draft' WHERE entry_id = ?", (eid,))
    finally:
        conn.close()


def test_amendment_archive_history_and_search_cycle(client):
    r = client.post(
        "/api/entries",
        json={
            "entry_type": "decision",
            "domain": "career",
            "statement": "Switch to M4 hosting",
            "initial_confidence": 0.8,
            "review_date": "2027-02-01",
            "commit_now": True,
        },
    )
    eid = r.json()["entry_id"]

    # Append amendment instead of silently editing
    a = client.post(
        f"/api/entries/{eid}/amendments",
        json={"target_field": "statement", "note": "Meant Mac Mini M4", "reason": "Clarify hardware"},
    )
    assert a.status_code == 201

    # Review -> shows up in reviewed history and search
    assert client.post(
        f"/api/entries/{eid}/review",
        json={"subjective_outcome": "better", "process_quality": 4, "surprise_level": 2},
    ).status_code == 201

    reviewed = client.get("/api/entries?status=reviewed&search=M4").json()
    assert len(reviewed) == 1
    assert reviewed[0]["amendment_count"] == 1

    # Archive -> moves to archived tab; preserves amendment
    arch = client.post(f"/api/entries/{eid}/archive", json={"reason": "Done for Q1"})
    assert arch.status_code == 200
    assert arch.json()["status"] == "archived"
    assert len(client.get("/api/entries?status=archived").json()) == 1
    assert len(client.get(f"/api/entries/{eid}").json()["amendments"]) == 2


def test_habit_upsert_id_and_streak_calendar(client):
    r = client.post(
        "/api/entries",
        json={
            "entry_type": "habit",
            "statement": "Morning walk",
            "cue_if": "After waking up",
            "action_then": "Walk 20 min",
            "commit_now": True,
        },
    )
    eid = r.json()["entry_id"]
    l1 = client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "2026-12-25", "completed": True}).json()
    l2 = client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "2026-12-26", "completed": True}).json()
    l3 = client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "2026-12-27", "completed": False}).json()
    # Upsert same date returns SAME habit_log_id
    l3_upd = client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "2026-12-27", "completed": True}).json()
    assert l3_upd["habit_log_id"] == l3["habit_log_id"]

    # Invalid date format rejected
    bad = client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "27-12-2026", "completed": True})
    assert bad.status_code == 422

    habits = client.get("/api/entries?entry_type=habit&today=2026-12-27").json()
    assert habits[0]["habit_stats"]["current_streak"] == 3
    assert habits[0]["habit_stats"]["done_last_7"] == 3


def test_principle_crud_and_missing_link_404(client):
    eid = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Test", "commit_now": False},
    ).json()["entry_id"]
    # Missing principle returns 404 (not 500 FK error)
    assert client.post(f"/api/entries/{eid}/principles/9999").status_code == 404

    p = client.post("/api/principles", json={"principle_text": "Check base rates", "domain": "tech"}).json()
    pid = p["principle_id"]
    assert client.post(f"/api/entries/{eid}/principles/{pid}").status_code == 200
    assert client.patch(f"/api/principles/{pid}", json={"principle_text": "Always check base rates"}).status_code == 200
    assert client.delete(f"/api/principles/{pid}").status_code == 200
    assert client.get("/api/principles").json() == []


def test_reset_all_requires_confirm_and_backs_up(client, tmp_path):
    client.post("/api/entries", json={"entry_type": "prediction", "statement": "Before reset"})
    assert client.post("/api/reset", json={"confirm": "nope"}).status_code == 400
    assert len(client.get("/api/entries").json()) == 1

    res = client.post("/api/reset", json={"confirm": "RESET"})
    assert res.status_code == 200
    backup_path = Path(res.json()["backup_path"])
    assert backup_path.exists()
    assert backup_path.name.startswith("app_reset_")
    assert client.get("/api/entries").json() == []


def test_backup_same_second_no_collision_and_pin_rejects_query_param(client, temp_db, tmp_path, monkeypatch):
    bdir = tmp_path / "backups"
    b1 = backup_db(temp_db, backup_dir=bdir)
    b2 = backup_db(temp_db, backup_dir=bdir)
    assert b1 != b2
    assert b1.exists() and b2.exists()

    monkeypatch.setenv("JUDGMENT_PIN", "secret99")
    assert client.get("/api/entries?pin=secret99").status_code == 401
    resp = client.get("/api/entries", headers={"X-Judgment-Pin": "secret99"})
    assert resp.status_code == 200
    assert resp.headers.get("Cache-Control") == "no-store"


def test_domain_filtered_bias_frequency_and_decile_buckets(client):
    d1 = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "domain": "finance", "statement": "F1", "resolution_criteria": "X", "initial_confidence": 0.25, "review_date": "2027-01-01"},
    ).json()["entry_id"]
    client.post(f"/api/entries/{d1}/bias-checks", json={"bias_type": "anchoring", "question": "Q", "user_response": "yes"})
    client.post(f"/api/entries/{d1}/commit")
    client.post(f"/api/entries/{d1}/review", json={"resolution": "false"})

    d2 = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "domain": "health", "statement": "H1", "resolution_criteria": "Y", "initial_confidence": 0.35, "review_date": "2027-01-01"},
    ).json()["entry_id"]
    client.post(f"/api/entries/{d2}/bias-checks", json={"bias_type": "overconfidence", "question": "Q", "user_response": "yes"})
    client.post(f"/api/entries/{d2}/commit")
    client.post(f"/api/entries/{d2}/review", json={"resolution": "true"})

    fin = client.get("/api/analytics?domain=finance").json()
    assert fin["bias_frequency"] == [{"bias_type": "anchoring", "count": 1}]
    assert fin["calibration"][0]["bucket_pct"] == 20

    hlth = client.get("/api/analytics?domain=health").json()
    assert hlth["bias_frequency"] == [{"bias_type": "overconfidence", "count": 1}]
    assert hlth["calibration"][0]["bucket_pct"] == 30
