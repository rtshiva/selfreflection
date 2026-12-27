from backend.analytics.calibration import counterfactual_replay
from backend.analytics.queries import _parse_iso_ts


def test_unlink_principle_on_draft_and_block_on_locked(client):
    p = client.post("/api/principles", json={"principle_text": "Rule A", "domain": "tech"}).json()
    pid = p["principle_id"]
    eid = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "statement": "Draft unlink test",
            "resolution_criteria": "Check",
            "initial_confidence": 0.6,
            "review_date": "2027-01-10",
            "commit_now": False,
        },
    ).json()["entry_id"]

    assert client.post(f"/api/entries/{eid}/principles/{pid}").status_code == 200
    assert client.get("/api/principles").json()[0]["times_applied"] == 1

    # Unlink on draft succeeds and decrements times_applied
    assert client.delete(f"/api/entries/{eid}/principles/{pid}").status_code == 200
    assert client.get(f"/api/entries/{eid}").json()["principles"] == []
    assert client.get("/api/principles").json()[0]["times_applied"] == 0

    # Re-link, commit, then verify unlink is blocked on locked entries
    assert client.post(f"/api/entries/{eid}/principles/{pid}").status_code == 200
    assert client.post(f"/api/entries/{eid}/commit").status_code == 200
    assert client.delete(f"/api/entries/{eid}/principles/{pid}").status_code == 400


def test_cannot_review_archived_entry(client):
    eid = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "statement": "Will archive",
            "resolution_criteria": "Check",
            "initial_confidence": 0.7,
            "review_date": "2027-01-10",
            "commit_now": True,
        },
    ).json()["entry_id"]
    assert client.post(f"/api/entries/{eid}/archive", json={"reason": "Obsolete"}).status_code == 200
    resp = client.post(f"/api/entries/{eid}/review", json={"resolution": "true"})
    assert resp.status_code == 400
    assert client.get(f"/api/entries/{eid}").json()["status"] == "archived"


def test_cannot_log_habit_on_draft_or_archived_habit(client):
    draft_h = client.post(
        "/api/entries",
        json={"entry_type": "habit", "statement": "Draft habit", "cue_if": "A", "action_then": "B"},
    ).json()["entry_id"]
    assert client.post(
        f"/api/entries/{draft_h}/habit-logs",
        json={"log_date": "2026-12-27", "status": "done"},
    ).status_code == 400

    assert client.post(f"/api/entries/{draft_h}/commit").status_code == 200
    assert client.post(
        f"/api/entries/{draft_h}/habit-logs",
        json={"log_date": "2026-12-27", "status": "done"},
    ).status_code == 201

    assert client.post(f"/api/entries/{draft_h}/archive", json={"reason": "Retired"}).status_code == 200
    assert client.post(
        f"/api/entries/{draft_h}/habit-logs",
        json={"log_date": "2026-12-28", "status": "done"},
    ).status_code == 400


def test_mixed_timezone_iso_timestamps_parse_as_utc_and_sort_causally():
    # Naive, Z, and +00:00 should parse identically
    t1 = _parse_iso_ts("2026-12-27T10:00:00")
    t2 = _parse_iso_ts("2026-12-27T10:00:00Z")
    t3 = _parse_iso_ts("2026-12-27T15:30:00+05:30")
    assert t1 == t2 == t3

    # Walk-forward must sort by actual epoch instant, not string order
    rows = [
        {"entry_id": i, "confidence": 0.7, "outcome": 1.0, "domain": "tech", "reviewed_at": f"2026-12-{i:02d}T10:00:00+00:00"}
        for i in range(1, 13)
    ]
    rows.append(
        {"entry_id": 99, "confidence": 0.9, "outcome": 0.0, "domain": "tech", "reviewed_at": "2026-12-01T12:00:00+05:30"}
    )
    cf = counterfactual_replay(rows, burn_in=8, min_total=12)
    assert cf["sufficient_data"] is True
    assert cf["evaluated_count"] == 5


def test_analytics_accepts_today_and_rejects_invalid_date(client):
    assert client.get("/api/analytics?today=2026-12-27").status_code == 200
    assert client.get("/api/analytics?today=2026-02-30").status_code == 400
