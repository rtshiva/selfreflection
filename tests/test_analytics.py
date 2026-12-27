def test_empty_analytics(client):
    data = client.get("/api/analytics").json()
    assert data["brier"]["count"] == 0
    assert data["brier"]["initial_brier"] is None
    assert data["brier"]["baseline_brier"] == 0.25
    assert data["calibration"] == []


def test_brier_score_excludes_ambiguous_and_tracks_updates(client):
    # Prediction 1: initial 0.8, updated 0.9, resolved true (1)
    # init err = (0.8 - 1)^2 = 0.04; latest err = (0.9 - 1)^2 = 0.01
    p1 = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "statement": "P1",
            "resolution_criteria": "Check X",
            "initial_confidence": 0.8,
            "review_date": "2027-01-01",
            "commit_now": True,
        },
    ).json()["entry_id"]
    client.post(f"/api/entries/{p1}/confidence-updates", json={"new_confidence": 0.9, "reason": "Strong signal"})
    client.post(f"/api/entries/{p1}/review", json={"resolution": "true", "process_quality": 2})

    # Prediction 2: initial 0.8, resolved false (0) -> overconfidence!
    # err = (0.8 - 0)^2 = 0.64
    p2 = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "statement": "P2",
            "resolution_criteria": "Check Y",
            "initial_confidence": 0.8,
            "review_date": "2027-01-01",
            "commit_now": True,
        },
    ).json()["entry_id"]
    client.post(f"/api/entries/{p2}/review", json={"resolution": "false", "process_quality": 5})

    # Prediction 3: ambiguous -> excluded from Brier score
    p3 = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "statement": "P3",
            "resolution_criteria": "Fuzzy",
            "initial_confidence": 0.5,
            "review_date": "2027-01-01",
            "commit_now": True,
        },
    ).json()["entry_id"]
    client.post(f"/api/entries/{p3}/review", json={"resolution": "ambiguous"})

    data = client.get("/api/analytics").json()
    b = data["brier"]
    assert b["count"] == 2
    assert b["excluded_count"] == 1
    assert b["initial_brier"] == round((0.04 + 0.64) / 2, 4)
    assert b["latest_brier"] == round((0.01 + 0.64) / 2, 4)
    assert b["update_delta"] < 0
    assert len(data["overconfidence"]) == 1
    assert data["overconfidence"][0]["statement"] == "P2"
    assert len(data["anti_resulting"]["lucky_bad_process"]) == 1
    assert len(data["anti_resulting"]["unlucky_good_process"]) == 1
