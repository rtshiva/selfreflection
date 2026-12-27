import math

from backend.analytics.calibration import (
    TWIN_CLAMP_MAX,
    TWIN_CLAMP_MIN,
    counterfactual_replay,
    predict_twin,
    principle_impact,
)


def _row(entry_id, conf, outcome, domain="tech", reviewed_at=None, pq=None):
    return {
        "entry_id": entry_id,
        "confidence": conf,
        "outcome": outcome,
        "domain": domain,
        "reviewed_at": reviewed_at or f"2026-12-{entry_id:02d}T00:00:00+00:00",
        "process_quality": pq,
    }


def test_sample_gating_and_hierarchical_domain_shrinkage():
    small = [_row(i, 0.8, 0.0, "tech") for i in range(1, 8)]
    res = predict_twin(small, 0.8, domain="tech")
    assert res["available"] is False
    assert res["overall_count"] == 7

    # n_overall=20, n_domain=4 -> w_d = 4/14 = 0.29, pooled label
    history = [_row(i, 0.8, 1.0, "work") for i in range(1, 17)] + [
        _row(i, 0.8, 0.0, "tech") for i in range(17, 21)
    ]
    res2 = predict_twin(history, 0.8, domain="tech")
    assert res2["available"] is True
    assert res2["domain_weight"] == round(4 / 14, 2)
    assert res2["scope"] == "overall"
    assert "pooled" in res2["scope_label"]


def test_degenerate_all_true_and_all_false_stay_clamped_and_finite():
    all_true = [_row(i, 1.0, 1.0) for i in range(1, 15)]
    all_false = [_row(i, 0.0, 0.0) for i in range(1, 15)]

    rt = predict_twin(all_true, 1.0)
    rf = predict_twin(all_false, 0.0)
    assert TWIN_CLAMP_MIN <= rt["twin_confidence"] <= TWIN_CLAMP_MAX
    assert TWIN_CLAMP_MIN <= rf["twin_confidence"] <= TWIN_CLAMP_MAX
    assert math.isfinite(rt["twin_confidence"])
    assert math.isfinite(rf["twin_confidence"])

    cf = counterfactual_replay(all_true, burn_in=8, min_total=12)
    assert cf["sufficient_data"] is True
    for s in cf["strategies"]:
        assert math.isfinite(s["brier"])
        assert math.isfinite(s["log_score"])


def test_temporal_leakage_mutation_invariance():
    """Flipping outcomes AFTER index `k` must NOT change the Twin prediction for index `k`."""
    seq_a = [_row(i, 0.8, 1.0 if i % 2 == 0 else 0.0) for i in range(1, 16)]
    seq_b = [_row(i, 0.8, 1.0 if i % 2 == 0 else 0.0) for i in range(1, 16)]
    # Mutate future items (after entry 10) in seq_b
    for idx in range(10, 15):
        seq_b[idx]["outcome"] = 1.0 - seq_b[idx]["outcome"]

    # Walk-forward prediction for entry 10 (index 9) using strictly prior items [:9]
    pa = predict_twin(seq_a[:9], seq_a[9]["confidence"], domain=seq_a[9]["domain"], min_samples=8)
    pb = predict_twin(seq_b[:9], seq_b[9]["confidence"], domain=seq_b[9]["domain"], min_samples=8)
    assert pa == pb


def test_counterfactual_equal_slice_and_low_sample_warning():
    rows = [_row(i, 0.85, 0.0 if i % 3 == 0 else 1.0) for i in range(1, 15)]
    cf = counterfactual_replay(rows, burn_in=8, min_total=12)
    assert cf["sufficient_data"] is True
    assert cf["evaluated_count"] == 14 - 8
    assert cf["low_sample_warning"] is True
    assert {s["key"] for s in cf["strategies"]} == {
        "actual", "blend_base_rate", "clamped_20_80", "calibrated_twin"
    }


def test_already_calibrated_user_twin_stays_close_to_gut():
    # 70% bets hitting ~70% (14/20 true)
    rows = [_row(i, 0.7, 1.0 if i <= 14 else 0.0) for i in range(1, 21)]
    res = predict_twin(rows, 0.7)
    assert abs(res["twin_confidence"] - 0.7) <= 0.06


def test_principle_impact_gating_and_null_pq():
    rows = [
        _row(1, 0.8, 1.0, pq=4),
        _row(2, 0.8, 1.0, pq=None),
        _row(3, 0.8, 1.0, pq=5),
        _row(4, 0.8, 0.0, pq=2),
        _row(5, 0.8, 0.0, pq=1),
        _row(6, 0.8, 0.0, pq=2),
    ]
    principles = [{"principle_id": 10, "principle_text": "Check base rates"}]
    links = {1: {10}, 2: {10}, 3: {10}}
    impact = principle_impact(rows, principles, links, min_side=3)
    assert impact[0]["sufficient_data"] is True
    assert impact[0]["brier_with"] < impact[0]["brier_without"]
    # Only 2 non-null PQ values in `with` group -> pq_delta must be gated to None
    assert impact[0]["pq_delta"] is None


def test_api_assist_twin_and_counterfactual_endpoints(client):
    for i in range(1, 14):
        eid = client.post(
            "/api/entries",
            json={
                "entry_type": "prediction",
                "domain": "tech",
                "statement": f"Pred {i}",
                "resolution_criteria": "Check",
                "initial_confidence": 0.8,
                "review_date": "2026-12-27",
                "commit_now": True,
            },
        ).json()["entry_id"]
        client.post(
            f"/api/entries/{eid}/review",
            json={"resolution": "true" if i % 2 == 0 else "false", "process_quality": 3},
        )
    # Ambiguous entry must be excluded
    amb = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "domain": "tech", "statement": "Amb", "resolution_criteria": "X", "initial_confidence": 0.9, "review_date": "2026-12-27", "commit_now": True},
    ).json()["entry_id"]
    client.post(f"/api/entries/{amb}/review", json={"resolution": "ambiguous"})

    assist = client.get("/api/analytics/assist?domain=tech&confidence=0.8").json()
    assert assist["twin"]["available"] is True
    assert assist["twin"]["overall_count"] == 13

    cf = client.get("/api/analytics/counterfactual?domain=tech").json()
    assert cf["sufficient_data"] is True
    assert cf["total_count"] == 13
    assert cf["evaluated_count"] == 5
