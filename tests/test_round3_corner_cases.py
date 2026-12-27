import pytest

from backend.analytics.queries import habit_diagnostics, habit_stats, time_weighted_brier
from backend.db.repository import get_connection
from scripts.vault_sync import sync_vault


def test_unicode_emoji_xss_and_sql_like_strings_round_trip(client, temp_db, tmp_path):
    tricky = """'; DROP TABLE entries; -- <script>alert(1)</script> 日本語 🎯 "quoted" & 'single'"""
    p = client.post("/api/principles", json={"principle_text": tricky, "domain": "sec"}).json()
    eid = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "domain": "sec",
            "statement": tricky,
            "resolution_criteria": f"Verify {tricky}",
            "initial_confidence": 0.6,
            "review_date": "2027-01-15",
            "commit_now": True,
        },
    ).json()["entry_id"]
    client.post(f"/api/entries/{eid}/principles/{p['principle_id']}")
    client.post(
        f"/api/entries/{eid}/review",
        json={"resolution": "true", "actual_result": tricky, "process_quality": 5},
    )

    # Search, JSON export/import, Markdown export, and vault_sync all survive intact
    assert len(client.get("/api/entries?status=reviewed&search=DROP TABLE").json()) == 1
    md = client.get("/api/export/markdown")
    assert md.status_code == 200 and "日本語" in md.text

    exported = client.get("/api/export/json").json()
    assert client.post("/api/reset", json={"confirm": "RESET"}).status_code == 200
    assert client.post("/api/import/json", json=exported).json()["entries_imported"] == 1
    restored = client.get("/api/entries").json()[0]
    assert restored["statement"] == tricky

    vault = tmp_path / "vault"
    assert sync_vault(vault, temp_db)["entries_written"] == 1


def test_principle_double_link_and_unlink_nonlinked_never_negative(client):
    p = client.post("/api/principles", json={"principle_text": "Idempotent rule"}).json()
    pid = p["principle_id"]
    eid = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Link test"},
    ).json()["entry_id"]

    # Linking twice only increments times_applied once
    assert client.post(f"/api/entries/{eid}/principles/{pid}").status_code == 200
    assert client.post(f"/api/entries/{eid}/principles/{pid}").status_code == 200
    assert client.get("/api/principles").json()[0]["times_applied"] == 1

    # Unlinking twice leaves times_applied at 0 (never negative)
    assert client.delete(f"/api/entries/{eid}/principles/{pid}").status_code == 200
    assert client.delete(f"/api/entries/{eid}/principles/{pid}").status_code == 200
    assert client.get("/api/principles").json()[0]["times_applied"] == 0


def test_double_commit_rejected(client):
    eid = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "statement": "Double commit",
            "resolution_criteria": "Check",
            "initial_confidence": 0.5,
            "review_date": "2027-01-10",
            "commit_now": True,
        },
    ).json()["entry_id"]
    assert client.post(f"/api/entries/{eid}/commit").status_code == 400


def test_client_mutation_id_idempotency_on_messages_and_habit_logs(client):
    draft_id = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Msg idem"},
    ).json()["entry_id"]
    m1 = client.post(
        f"/api/entries/{draft_id}/messages",
        json={"role": "self", "text": "Hello", "client_mutation_id": "msg-key-1"},
    ).json()
    m2 = client.post(
        f"/api/entries/{draft_id}/messages",
        json={"role": "self", "text": "Hello", "client_mutation_id": "msg-key-1"},
    ).json()
    assert m1["message_id"] == m2["message_id"]
    assert len(client.get(f"/api/entries/{draft_id}").json()["thought_messages"]) == 1

    hid = client.post(
        "/api/entries",
        json={"entry_type": "habit", "statement": "Habit idem", "cue_if": "A", "action_then": "B", "commit_now": True},
    ).json()["entry_id"]
    h1 = client.post(
        f"/api/entries/{hid}/habit-logs",
        json={"log_date": "2026-12-27", "status": "done", "client_mutation_id": "hab-key-1"},
    ).json()
    h2 = client.post(
        f"/api/entries/{hid}/habit-logs",
        json={"log_date": "2026-12-27", "status": "done", "client_mutation_id": "hab-key-1"},
    ).json()
    assert h1["habit_log_id"] == h2["habit_log_id"]


def test_leap_year_and_probability_and_whitespace_boundaries(client):
    # Leap year 2024-02-29 valid, 2026-02-29 invalid
    assert client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Leap ok", "review_date": "2024-02-29"},
    ).status_code == 201
    assert client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Leap bad", "review_date": "2026-02-29"},
    ).status_code == 422

    # Out-of-bounds probabilities rejected
    assert client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Neg", "initial_confidence": -0.01},
    ).status_code == 422
    assert client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "High", "base_rate": 1.01},
    ).status_code == 422

    # Whitespace-only strings rejected
    assert client.post("/api/entries", json={"entry_type": "prediction", "statement": "   "}).status_code == 400
    assert client.post("/api/principles", json={"principle_text": "   "}).status_code == 400

    eid = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "statement": "WS checks",
            "resolution_criteria": "Check",
            "initial_confidence": 0.5,
            "review_date": "2027-01-10",
            "commit_now": True,
        },
    ).json()["entry_id"]
    assert client.post(
        f"/api/entries/{eid}/confidence-updates",
        json={"new_confidence": 0.6, "reason": "   "},
    ).status_code == 400
    assert client.post(
        f"/api/entries/{eid}/amendments",
        json={"target_field": "note", "note": "   ", "reason": "ok"},
    ).status_code == 400
    assert client.post(
        f"/api/entries/{eid}/amendments",
        json={"target_field": "note", "note": "ok", "reason": "   "},
    ).status_code == 400


def test_time_weighted_brier_clamps_out_of_range_updates_and_zero_horizon(temp_db):
    conn = get_connection(temp_db)
    try:
        # Update BEFORE committed_at and AFTER reviewed_at -> clamped cleanly
        conn.execute(
            """
            INSERT INTO entries (entry_type, statement, initial_confidence, created_at, committed_at, review_date, status, is_locked)
            VALUES ('prediction', 'Clamp test', 0.5, '2026-12-10T00:00:00+00:00', '2026-12-10T00:00:00+00:00', '2026-12-20', 'reviewed', 1)
            """
        )
        e1 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO confidence_updates (entry_id, new_confidence, reason, updated_at) VALUES (?, 0.8, 'Early', '2026-12-01T00:00:00+00:00')",
            (e1,),
        )
        conn.execute(
            "INSERT INTO confidence_updates (entry_id, new_confidence, reason, updated_at) VALUES (?, 1.0, 'Late', '2026-12-25T00:00:00+00:00')",
            (e1,),
        )
        conn.execute(
            "INSERT INTO reviews (entry_id, resolution, reviewed_at) VALUES (?, 'true', '2026-12-20T00:00:00+00:00')",
            (e1,),
        )
        # Zero horizon (committed_at == reviewed_at) -> falls back to initial_confidence
        conn.execute(
            """
            INSERT INTO entries (entry_type, statement, initial_confidence, created_at, committed_at, review_date, status, is_locked)
            VALUES ('prediction', 'Zero horizon', 0.5, '2026-12-10T00:00:00+00:00', '2026-12-10T00:00:00+00:00', '2026-12-10', 'reviewed', 1)
            """
        )
        e2 = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.execute(
            "INSERT INTO reviews (entry_id, resolution, reviewed_at) VALUES (?, 'false', '2026-12-10T00:00:00+00:00')",
            (e2,),
        )
        conn.commit()
    finally:
        conn.close()

    # e1 is clamped to 0.8 for entire duration -> (0.8-1)^2 = 0.04
    # e2 is (0.5-0)^2 = 0.25 -> mean = 0.145
    assert abs(time_weighted_brier() - 0.145) < 1e-4


def test_habit_streak_across_year_boundary_and_sparse_diagnostics():
    logs = [
        {"log_date": "2026-12-30", "status": "done", "completed": 1, "miss_reason": None},
        {"log_date": "2026-12-31", "status": "skipped", "completed": 0, "miss_reason": None},
        {"log_date": "2027-01-01", "status": "skipped", "completed": 0, "miss_reason": None},
        {"log_date": "2027-01-02", "status": "done", "completed": 1, "miss_reason": None},
    ]
    st = habit_stats(logs, today_str="2027-01-02")
    assert st["current_streak"] == 2
    assert st["done_last_7"] == 2
    assert st["skipped_last_7"] == 2

    diag = habit_diagnostics(logs + [{"log_date": "2027-01-03", "status": "missed", "completed": 0, "miss_reason": "friction"}], today_str="2027-01-03")
    assert diag["weakest_weekday"] is None
    assert diag["top_miss_reason"] is None


def test_untagged_domain_analytics_filter_and_invalid_status_query(client):
    e_tag = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "domain": "work", "statement": "Tagged", "resolution_criteria": "X", "initial_confidence": 0.7, "review_date": "2026-12-27", "commit_now": True},
    ).json()["entry_id"]
    client.post(f"/api/entries/{e_tag}/review", json={"resolution": "true"})

    e_un = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Untagged", "resolution_criteria": "Y", "initial_confidence": 0.4, "review_date": "2026-12-27", "commit_now": True},
    ).json()["entry_id"]
    client.post(f"/api/entries/{e_un}/review", json={"resolution": "false"})

    untagged = client.get("/api/analytics?domain=(untagged)").json()
    assert untagged["brier"]["count"] == 1
    assert untagged["brier"]["initial_brier"] == 0.16

    assert client.get("/api/entries?status=not_a_status").status_code == 422
