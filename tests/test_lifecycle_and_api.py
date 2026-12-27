def test_full_monologue_to_review_and_export_flow(client):
    # 1. Create draft
    r = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "domain": "tech",
            "statement": "Migration finishes within 2 weeks",
            "resolution_criteria": "All services running on M4 by Jan 10",
            "base_rate": 0.5,
            "initial_confidence": 0.8,
            "premortem_text": "Hidden Windows-only path bug delays cutover",
            "review_date": "2027-01-10",
            "commit_now": False,
        },
    )
    assert r.status_code == 201
    eid = r.json()["entry_id"]

    # 2. Monologue scratchpad messages + toggle + delete
    m1 = client.post(f"/api/entries/{eid}/messages", json={"role": "self", "text": "Seems straightforward"}).json()
    m2 = client.post(f"/api/entries/{eid}/messages", json={"role": "critic", "text": "Check path separators"}).json()
    toggled = client.post(f"/api/messages/{m1['message_id']}/toggle").json()
    assert toggled["role"] == "critic"
    assert client.delete(f"/api/messages/{m2['message_id']}").status_code == 200

    # 3. Commit & lock
    c = client.post(f"/api/entries/{eid}/commit")
    assert c.status_code == 200
    assert c.json()["is_locked"] == 1

    # 4. Cannot edit locked entry via PATCH
    bad_patch = client.patch(f"/api/entries/{eid}", json={"statement": "Changed mind"})
    assert bad_patch.status_code == 400

    # 5. Append Bayesian confidence update
    upd = client.post(
        f"/api/entries/{eid}/confidence-updates",
        json={"new_confidence": 0.6, "reason": "Found dependency issue"},
    )
    assert upd.status_code == 201

    # 6. Review entry
    rev = client.post(
        f"/api/entries/{eid}/review",
        json={
            "resolution": "true",
            "process_quality": 4,
            "surprise_level": 2,
            "actual_result": "Cutover completed on day 12",
        },
    )
    assert rev.status_code == 201

    # 7. Double review rejected
    rev2 = client.post(f"/api/entries/{eid}/review", json={"resolution": "false"})
    assert rev2.status_code == 400

    # 8. Learning & Principle
    assert client.post(f"/api/entries/{eid}/learnings", json={"learning_text": "Always add buffer"}).status_code == 201
    p = client.post("/api/principles", json={"principle_text": "Pad estimates by 25%", "domain": "tech"}).json()
    assert client.post(f"/api/entries/{eid}/principles/{p['principle_id']}").status_code == 200

    # 9. Export Markdown & JSON
    md = client.get("/api/export/markdown")
    assert md.status_code == 200
    assert "Migration finishes within 2 weeks" in md.text
    assert client.get("/api/export/json").status_code == 200


def test_habit_checkin_flow(client):
    r = client.post(
        "/api/entries",
        json={
            "entry_type": "habit",
            "statement": "Read daily",
            "cue_if": "After coffee",
            "action_then": "Read 10 pages",
            "commit_now": True,
        },
    )
    assert r.status_code == 201
    eid = r.json()["entry_id"]
    assert client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "2026-12-27", "completed": True}).status_code == 201
    assert client.post(f"/api/entries/{eid}/habit-logs", json={"log_date": "2026-12-27", "completed": False}).status_code == 201
    detail = client.get(f"/api/entries/{eid}").json()
    assert len(detail["habit_logs"]) == 1
    assert detail["habit_logs"][0]["completed"] == 0


def test_optional_pin_middleware(client, monkeypatch):
    monkeypatch.setenv("JUDGMENT_PIN", "1234")
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/entries").status_code == 401
    assert client.get("/api/entries", headers={"X-Judgment-Pin": "1234"}).status_code == 200
