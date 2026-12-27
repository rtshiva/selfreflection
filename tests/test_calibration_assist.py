def _seed_prediction(client, statement, domain, confidence, resolution):
    eid = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "domain": domain,
            "statement": statement,
            "resolution_criteria": "Verify outcome",
            "initial_confidence": confidence,
            "review_date": "2026-12-27",
            "commit_now": True,
        },
    ).json()["entry_id"]
    client.post(f"/api/entries/{eid}/review", json={"resolution": resolution})
    return eid


def test_calibration_assist_sparse_data(client):
    _seed_prediction(client, "P1", "tech", 0.8, "true")
    resp = client.get("/api/analytics/assist?domain=tech&confidence=0.8").json()
    assert resp["sufficient_data"] is False
    assert resp["sample_count"] == 1
    assert resp["nudges"] == []


def test_calibration_assist_detects_overconfidence_and_base_rate_gap(client):
    # 4 predictions in "tech" around 80% where only 1 resolves true (25% actual)
    _seed_prediction(client, "T1", "tech", 0.8, "true")
    _seed_prediction(client, "T2", "tech", 0.8, "false")
    _seed_prediction(client, "T3", "tech", 0.85, "false")
    _seed_prediction(client, "T4", "tech", 0.75, "false")

    resp = client.get("/api/analytics/assist?domain=tech&confidence=0.8").json()
    assert resp["sufficient_data"] is True
    assert resp["scope"] == "tech"
    assert resp["sample_count"] == 4
    assert resp["historical_base_rate"] == 0.25

    kinds = {n["kind"] for n in resp["nudges"]}
    assert "base_rate" in kinds
    assert "calibration_band" in kinds
    assert "outside_view_gap" in kinds
    assert "high_conf_misses" in kinds

    band = next(n for n in resp["nudges"] if n["kind"] == "calibration_band")
    assert "overconfident" in band["message"]
    assert band["suggested_confidence"] == 0.25


def test_calibration_assist_falls_back_to_overall_when_domain_sparse(client):
    _seed_prediction(client, "W1", "work", 0.7, "true")
    _seed_prediction(client, "W2", "work", 0.7, "true")
    _seed_prediction(client, "W3", "work", 0.7, "false")
    _seed_prediction(client, "F1", "finance", 0.6, "true")

    resp = client.get("/api/analytics/assist?domain=finance&confidence=0.6").json()
    assert resp["sufficient_data"] is True
    assert resp["scope"] == "overall"
    assert resp["sample_count"] == 4
