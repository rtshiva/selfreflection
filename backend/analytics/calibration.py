"""Pure-stdlib, deterministic, zero-LLM calibration math for the Calibrated Twin
and Counterfactual Replay.

No SQLite or framework imports — operates on plain lists of dicts so every
property (monotonic safety, bounds, zero leakage) is directly unit-testable.
"""
import math
from datetime import datetime, timezone
from typing import Any

LOG_EPS = 1e-6
TWIN_CLAMP_MIN = 0.05
TWIN_CLAMP_MAX = 0.95
KERNEL_SIGMA = 0.15
PRIOR_ALPHA = 4.0
DOMAIN_SHRINK_M = 10.0
MIN_TWIN_SAMPLES = 8
MIN_COUNTERFACTUAL_TOTAL = 12
DEFAULT_BURN_IN = 8
MIN_PRINCIPLE_SIDE = 3


def clamp_twin(p: float) -> float:
    return min(max(p, TWIN_CLAMP_MIN), TWIN_CLAMP_MAX)


def _neg_log_likelihood(prob: float, outcome: float) -> float:
    p = min(max(prob, LOG_EPS), 1.0 - LOG_EPS)
    return -(outcome * math.log(p) + (1.0 - outcome) * math.log(1.0 - p))


def _beta_laplace_base_rate(rows: list[dict[str, Any]]) -> float:
    n = len(rows)
    true_n = sum(1 for r in rows if r["outcome"] == 1.0)
    return (true_n + 2.0) / (n + 4.0)


def _kernel_calibrated(rows: list[dict[str, Any]], gut_conf: float) -> float:
    b_hat = _beta_laplace_base_rate(rows)
    anchor = 0.5 * gut_conf + 0.5 * b_hat
    weighted_sum_y = 0.0
    weighted_sum = 0.0
    inv_two_sigma2 = 0.5 / (KERNEL_SIGMA * KERNEL_SIGMA)
    for r in rows:
        diff = r["confidence"] - gut_conf
        w = math.exp(-(diff * diff) * inv_two_sigma2)
        weighted_sum += w
        weighted_sum_y += w * r["outcome"]
    p = (PRIOR_ALPHA * anchor + weighted_sum_y) / (PRIOR_ALPHA + weighted_sum)
    return clamp_twin(p)


def predict_twin(
    history: list[dict[str, Any]],
    gut_conf: float | None,
    domain: str | None = None,
    min_samples: int = MIN_TWIN_SAMPLES,
) -> dict[str, Any]:
    """Predict a calibrated probability for `gut_conf` using hierarchical
    Beta-Laplace kernel shrinkage over resolved binary `history` items.

    Each history item must contain: `confidence` (float in [0,1]),
    `outcome` (0.0 or 1.0), and optional `domain` (str | None).
    """
    overall_rows = [r for r in history if r.get("confidence") is not None and r.get("outcome") in (0.0, 1.0)]
    n_overall = len(overall_rows)

    clean_domain = domain.strip() if domain else None
    domain_rows = (
        [r for r in overall_rows if (r.get("domain") or "").strip() == clean_domain]
        if clean_domain
        else []
    )
    n_domain = len(domain_rows)

    if n_overall < min_samples or gut_conf is None:
        return {
            "available": False,
            "gut_confidence": gut_conf,
            "twin_confidence": None,
            "delta": None,
            "scope": "overall",
            "scope_label": f"Need {min_samples} scored predictions ({n_overall}/{min_samples})",
            "domain_count": n_domain,
            "overall_count": n_overall,
            "domain_weight": 0.0,
            "min_samples": min_samples,
            "method": "beta_laplace_kernel",
        }

    p_gut = min(max(float(gut_conf), 0.0), 1.0)
    p_overall = _kernel_calibrated(overall_rows, p_gut)

    if clean_domain and n_domain > 0:
        w_d = n_domain / (n_domain + DOMAIN_SHRINK_M)
        p_domain = _kernel_calibrated(domain_rows, p_gut)
        p_twin = clamp_twin(w_d * p_domain + (1.0 - w_d) * p_overall)
        if n_domain >= 5:
            scope = clean_domain
            scope_label = f"{clean_domain} (n={n_domain}, {round(w_d * 100)}% wt) + overall (n={n_overall})"
        else:
            scope = "overall"
            scope_label = f"overall (n={n_overall}; {clean_domain} n={n_domain} pooled)"
    else:
        w_d = 0.0
        p_twin = p_overall
        scope = "overall"
        scope_label = f"overall (n={n_overall})"

    p_twin_r = round(p_twin, 2)
    return {
        "available": True,
        "gut_confidence": round(p_gut, 2),
        "twin_confidence": p_twin_r,
        "delta": round(p_twin_r - p_gut, 2),
        "scope": scope,
        "scope_label": scope_label,
        "domain_count": n_domain,
        "overall_count": n_overall,
        "domain_weight": round(w_d, 2),
        "min_samples": min_samples,
        "method": "beta_laplace_kernel",
    }


def _score_predictions(pairs: list[tuple[float, float]]) -> tuple[float, float]:
    n = len(pairs)
    brier = sum((p - y) ** 2 for p, y in pairs) / n
    log_s = sum(_neg_log_likelihood(p, y) for p, y in pairs) / n
    return round(brier, 4), round(log_s, 4)


def _sort_ts(raw: str | None) -> float:
    if not raw:
        return 0.0
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return 0.0


def counterfactual_replay(
    rows: list[dict[str, Any]],
    burn_in: int = DEFAULT_BURN_IN,
    min_total: int = MIN_COUNTERFACTUAL_TOTAL,
) -> dict[str, Any]:
    """Strictly causal Rolling Temporal Walk-Forward replay.

    Scores all 4 strategies on the exact same post-burn-in slice (`i >= burn_in`)
    so comparisons are apples-to-apples and free of future outcome leakage.
    """
    ordered = sorted(
        [r for r in rows if r.get("confidence") is not None and r.get("outcome") in (0.0, 1.0)],
        key=lambda r: (_sort_ts(r.get("reviewed_at")), int(r.get("entry_id") or 0)),
    )
    total = len(ordered)
    if total < min_total or total <= burn_in:
        return {
            "sufficient_data": False,
            "total_count": total,
            "burn_in_count": burn_in,
            "evaluated_count": 0,
            "min_total": min_total,
            "low_sample_warning": True,
            "strategies": [],
        }

    actual_pairs: list[tuple[float, float]] = []
    blend_pairs: list[tuple[float, float]] = []
    clamp_pairs: list[tuple[float, float]] = []
    twin_pairs: list[tuple[float, float]] = []

    for i in range(burn_in, total):
        prior = ordered[:i]
        cur = ordered[i]
        f = min(max(float(cur["confidence"]), 0.0), 1.0)
        y = float(cur["outcome"])

        running_base = _beta_laplace_base_rate(prior)
        p_blend = 0.5 * f + 0.5 * running_base
        p_clamp = min(max(f, 0.20), 0.80)
        twin_res = predict_twin(prior, f, domain=cur.get("domain"), min_samples=burn_in)
        p_twin = twin_res["twin_confidence"] if twin_res["available"] else f

        actual_pairs.append((f, y))
        blend_pairs.append((p_blend, y))
        clamp_pairs.append((p_clamp, y))
        twin_pairs.append((p_twin, y))

    eval_n = len(actual_pairs)
    b_actual, l_actual = _score_predictions(actual_pairs)
    b_blend, l_blend = _score_predictions(blend_pairs)
    b_clamp, l_clamp = _score_predictions(clamp_pairs)
    b_twin, l_twin = _score_predictions(twin_pairs)

    return {
        "sufficient_data": True,
        "total_count": total,
        "burn_in_count": burn_in,
        "evaluated_count": eval_n,
        "min_total": min_total,
        "low_sample_warning": eval_n < 15,
        "strategies": [
            {
                "key": "actual",
                "label": "Actual (effective confidence)",
                "brier": b_actual,
                "log_score": l_actual,
                "delta_brier_vs_actual": 0.0,
            },
            {
                "key": "blend_base_rate",
                "label": "50/50 blend with running base rate",
                "brier": b_blend,
                "log_score": l_blend,
                "delta_brier_vs_actual": round(b_blend - b_actual, 4),
            },
            {
                "key": "clamped_20_80",
                "label": "Clamped extremes [20%, 80%]",
                "brier": b_clamp,
                "log_score": l_clamp,
                "delta_brier_vs_actual": round(b_clamp - b_actual, 4),
            },
            {
                "key": "calibrated_twin",
                "label": "Calibrated Twin (walk-forward)",
                "brier": b_twin,
                "log_score": l_twin,
                "delta_brier_vs_actual": round(b_twin - b_actual, 4),
            },
        ],
    }


def principle_impact(
    rows: list[dict[str, Any]],
    principles: list[dict[str, Any]],
    entry_principle_ids: dict[int, set[int]],
    min_side: int = MIN_PRINCIPLE_SIDE,
) -> list[dict[str, Any]]:
    """Compare mean Brier score and process_quality for entries WITH vs. WITHOUT
    each principle (strictly observational, gated by sample size)."""
    results: list[dict[str, Any]] = []
    for p in principles:
        pid = int(p["principle_id"])
        with_brier: list[float] = []
        without_brier: list[float] = []
        with_pq: list[float] = []
        without_pq: list[float] = []

        for r in rows:
            eid = int(r["entry_id"])
            has_p = pid in entry_principle_ids.get(eid, set())
            if r.get("confidence") is not None and r.get("outcome") in (0.0, 1.0):
                sq = (float(r["confidence"]) - float(r["outcome"])) ** 2
                (with_brier if has_p else without_brier).append(sq)
            if r.get("process_quality") is not None:
                pq = float(r["process_quality"])
                (with_pq if has_p else without_pq).append(pq)

        brier_ok = len(with_brier) >= min_side and len(without_brier) >= min_side
        pq_ok = len(with_pq) >= min_side and len(without_pq) >= min_side
        b_with = round(sum(with_brier) / len(with_brier), 4) if brier_ok else None
        b_without = round(sum(without_brier) / len(without_brier), 4) if brier_ok else None
        pq_w = round(sum(with_pq) / len(with_pq), 2) if pq_ok else None
        pq_wo = round(sum(without_pq) / len(without_pq), 2) if pq_ok else None

        results.append(
            {
                "principle_id": pid,
                "principle_text": p["principle_text"],
                "with_count": max(len(with_brier), len(with_pq)),
                "without_count": max(len(without_brier), len(without_pq)),
                "brier_with": b_with,
                "brier_without": b_without,
                "brier_delta": round(b_with - b_without, 4) if brier_ok else None,
                "pq_with": pq_w,
                "pq_without": pq_wo,
                "pq_delta": round(pq_w - pq_wo, 2) if pq_ok else None,
                "sufficient_data": brier_ok or pq_ok,
            }
        )
    return results
