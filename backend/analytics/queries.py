from datetime import date, timedelta
from typing import Any

from backend.db.repository import get_connection


def _fetch_scored_entries(domain: str | None = None) -> list[dict[str, Any]]:
    params: list[Any] = []
    domain_filter = ""
    if domain:
        domain_filter = "AND e.domain = ?"
        params.append(domain)

    conn = get_connection()
    try:
        rows = conn.execute(
            f"""
            SELECT
                e.entry_id,
                e.entry_type,
                e.domain,
                e.statement,
                e.initial_confidence,
                e.status,
                r.resolution,
                r.subjective_outcome,
                r.process_quality,
                r.surprise_level,
                r.reviewed_at,
                (
                    SELECT cu.new_confidence
                    FROM confidence_updates cu
                    WHERE cu.entry_id = e.entry_id
                    ORDER BY cu.updated_at DESC, cu.update_id DESC
                    LIMIT 1
                ) AS latest_updated_confidence
            FROM entries e
            JOIN reviews r ON r.entry_id = e.entry_id
            WHERE 1=1 {domain_filter}
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def brier_summary(domain: str | None = None) -> dict[str, Any]:
    rows = _fetch_scored_entries(domain)
    binary = [
        r for r in rows
        if r["resolution"] in ("true", "false") and r["initial_confidence"] is not None
    ]
    excluded = [r for r in rows if r["resolution"] in ("ambiguous", "cancelled")]

    if not binary:
        return {
            "count": 0,
            "excluded_count": len(excluded),
            "initial_brier": None,
            "latest_brier": None,
            "baseline_brier": 0.25,
            "update_delta": None,
        }

    init_sq_err = 0.0
    latest_sq_err = 0.0
    for r in binary:
        outcome = 1.0 if r["resolution"] == "true" else 0.0
        f_init = float(r["initial_confidence"])
        f_latest = (
            float(r["latest_updated_confidence"])
            if r["latest_updated_confidence"] is not None
            else f_init
        )
        init_sq_err += (f_init - outcome) ** 2
        latest_sq_err += (f_latest - outcome) ** 2

    n = len(binary)
    init_brier = round(init_sq_err / n, 4)
    latest_brier = round(latest_sq_err / n, 4)
    return {
        "count": n,
        "excluded_count": len(excluded),
        "initial_brier": init_brier,
        "latest_brier": latest_brier,
        "baseline_brier": 0.25,
        "update_delta": round(latest_brier - init_brier, 4),
    }


def calibration_buckets(domain: str | None = None) -> list[dict[str, Any]]:
    rows = _fetch_scored_entries(domain)
    buckets: dict[int, list[float]] = {}
    for r in rows:
        if r["resolution"] not in ("true", "false") or r["initial_confidence"] is None:
            continue
        f = (
            float(r["latest_updated_confidence"])
            if r["latest_updated_confidence"] is not None
            else float(r["initial_confidence"])
        )
        outcome = 1.0 if r["resolution"] == "true" else 0.0
        # Consistent 10% decile binning without Python banker's rounding
        bucket = min(90, int(f * 10) * 10)
        if f >= 0.9999:
            bucket = 100
        buckets.setdefault(bucket, []).append(outcome)

    result = []
    for bucket in sorted(buckets.keys()):
        vals = buckets[bucket]
        result.append(
            {
                "bucket_pct": bucket,
                "predicted": bucket / 100.0,
                "actual": round(sum(vals) / len(vals), 4),
                "count": len(vals),
            }
        )
    return result


def overconfidence_cases(threshold: float = 0.7, domain: str | None = None) -> list[dict[str, Any]]:
    rows = _fetch_scored_entries(domain)
    cases = []
    for r in rows:
        conf = (
            r["latest_updated_confidence"]
            if r["latest_updated_confidence"] is not None
            else r["initial_confidence"]
        )
        if conf is None or conf < threshold:
            continue
        if r["resolution"] == "false" or r["subjective_outcome"] == "worse":
            cases.append(
                {
                    "entry_id": r["entry_id"],
                    "statement": r["statement"],
                    "domain": r["domain"],
                    "confidence": conf,
                    "resolution": r["resolution"],
                    "subjective_outcome": r["subjective_outcome"],
                }
            )
    cases.sort(key=lambda x: x["confidence"], reverse=True)
    return cases


def anti_resulting_flags(domain: str | None = None) -> dict[str, list[dict[str, Any]]]:
    rows = _fetch_scored_entries(domain)
    lucky_bad_process = []
    unlucky_good_process = []
    for r in rows:
        pq = r["process_quality"]
        if pq is None:
            continue
        positive = r["resolution"] == "true" or r["subjective_outcome"] == "better"
        negative = r["resolution"] == "false" or r["subjective_outcome"] == "worse"
        item = {
            "entry_id": r["entry_id"],
            "statement": r["statement"],
            "process_quality": pq,
            "resolution": r["resolution"],
            "subjective_outcome": r["subjective_outcome"],
        }
        if pq <= 2 and positive:
            lucky_bad_process.append(item)
        elif pq >= 4 and negative:
            unlucky_good_process.append(item)
    return {
        "lucky_bad_process": lucky_bad_process,
        "unlucky_good_process": unlucky_good_process,
    }


def bias_frequency(domain: str | None = None) -> list[dict[str, Any]]:
    conn = get_connection()
    try:
        if domain:
            rows = conn.execute(
                """
                SELECT b.bias_type, COUNT(*) AS count
                FROM bias_checks b
                JOIN entries e ON e.entry_id = b.entry_id
                WHERE e.domain = ?
                GROUP BY b.bias_type
                ORDER BY count DESC
                """,
                (domain,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT bias_type, COUNT(*) AS count
                FROM bias_checks
                GROUP BY bias_type
                ORDER BY count DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def habit_stats(logs: list[dict[str, Any]], today_str: str | None = None) -> dict[str, Any]:
    ref = date.fromisoformat(today_str) if today_str else date.today()
    done_dates = {l["log_date"] for l in logs if l["completed"] == 1}
    d7 = sum(1 for i in range(7) if (ref - timedelta(days=i)).isoformat() in done_dates)
    d30 = sum(1 for i in range(30) if (ref - timedelta(days=i)).isoformat() in done_dates)

    # Current streak ending today (or yesterday if today not yet logged)
    streak = 0
    cursor = ref if ref.isoformat() in done_dates else ref - timedelta(days=1)
    while cursor.isoformat() in done_dates:
        streak += 1
        cursor -= timedelta(days=1)

    return {
        "done_last_7": d7,
        "done_last_30": d30,
        "current_streak": streak,
        "total_logged": len(logs),
    }


def calibration_assist(
    entry_type: str = "prediction",
    domain: str | None = None,
    confidence: float | None = None,
    min_samples: int = 3,
) -> dict[str, Any]:
    """
    Lightweight, transparent, sample-size-aware statistical nudges based on the
    user's own resolved history (reference-class forecasting + calibration feedback).
    Never mutates or overrides user input.
    """
    clean_domain = domain.strip() if domain else None
    domain_rows = [
        r for r in _fetch_scored_entries(clean_domain)
        if r["resolution"] in ("true", "false") and r["initial_confidence"] is not None
    ] if clean_domain else []
    overall_rows = [
        r for r in _fetch_scored_entries(None)
        if r["resolution"] in ("true", "false") and r["initial_confidence"] is not None
    ]

    # Prefer domain reference class when it has enough samples; otherwise fall back to overall.
    if clean_domain and len(domain_rows) >= min_samples:
        ref_rows = domain_rows
        ref_scope = clean_domain
    else:
        ref_rows = overall_rows
        ref_scope = "overall"

    ref_n = len(ref_rows)
    if ref_n < min_samples:
        return {
            "sufficient_data": False,
            "scope": ref_scope,
            "sample_count": ref_n,
            "min_samples": min_samples,
            "historical_base_rate": None,
            "band_match": None,
            "nudges": [],
        }

    def _effective_conf(row: dict[str, Any]) -> float:
        return float(
            row["latest_updated_confidence"]
            if row["latest_updated_confidence"] is not None
            else row["initial_confidence"]
        )

    true_count = sum(1 for r in ref_rows if r["resolution"] == "true")
    hist_base_rate = round(true_count / ref_n, 2)
    avg_conf = round(sum(_effective_conf(r) for r in ref_rows) / ref_n, 2)
    overall_gap = round(avg_conf - hist_base_rate, 2)

    nudges: list[dict[str, Any]] = []
    nudges.append(
        {
            "kind": "base_rate",
            "message": f"Historical hit rate ({ref_scope}): {true_count}/{ref_n} ({round(hist_base_rate * 100)}%) resolved true.",
            "suggested_base_rate": hist_base_rate,
        }
    )

    band_match = None
    if confidence is not None:
        # Compare against historical predictions within +/- 12% of the selected confidence
        band_rows = [r for r in ref_rows if abs(_effective_conf(r) - confidence) <= 0.12]
        if len(band_rows) >= min_samples:
            band_true = sum(1 for r in band_rows if r["resolution"] == "true")
            band_rate = round(band_true / len(band_rows), 2)
            band_gap = round(confidence - band_rate, 2)
            band_match = {
                "sample_count": len(band_rows),
                "true_count": band_true,
                "actual_rate": band_rate,
                "gap": band_gap,
            }
            if abs(band_gap) >= 0.12:
                direction = "overconfident" if band_gap > 0 else "underconfident"
                nudges.append(
                    {
                        "kind": "calibration_band",
                        "message": (
                            f"When you picked ~{round(confidence * 100)}% before, "
                            f"{band_true}/{len(band_rows)} ({round(band_rate * 100)}%) resolved true — "
                            f"slightly {direction} by {abs(round(band_gap * 100))} pts."
                        ),
                        "suggested_confidence": band_rate,
                    }
                )
        elif abs(overall_gap) >= 0.12:
            direction = "overconfident" if overall_gap > 0 else "underconfident"
            nudges.append(
                {
                    "kind": "overall_bias",
                    "message": (
                        f"Overall trend ({ref_scope}): average confidence {round(avg_conf * 100)}% vs. "
                        f"{round(hist_base_rate * 100)}% actual ({direction} by {abs(round(overall_gap * 100))} pts)."
                    ),
                    "suggested_confidence": None,
                }
            )

        if abs(confidence - hist_base_rate) >= 0.25:
            rel = "above" if confidence > hist_base_rate else "below"
            nudges.append(
                {
                    "kind": "outside_view_gap",
                    "message": (
                        f"Your {round(confidence * 100)}% estimate is {abs(round((confidence - hist_base_rate) * 100))} pts "
                        f"{rel} your {ref_scope} base rate — note what specific evidence justifies this jump."
                    ),
                    "suggested_confidence": None,
                }
            )

    # Check high-confidence misses in reference class
    hc_misses = [r for r in ref_rows if _effective_conf(r) >= 0.7 and r["resolution"] == "false"]
    if hc_misses:
        nudges.append(
            {
                "kind": "high_conf_misses",
                "message": f"You have {len(hc_misses)} past high-confidence (>=70%) miss(es) in {ref_scope}. Consider a quick premortem.",
                "suggested_confidence": None,
            }
        )

    return {
        "sufficient_data": True,
        "scope": ref_scope,
        "sample_count": ref_n,
        "min_samples": min_samples,
        "historical_base_rate": hist_base_rate,
        "avg_confidence": avg_conf,
        "overall_gap": overall_gap,
        "band_match": band_match,
        "nudges": nudges,
    }


def analytics_dashboard(domain: str | None = None) -> dict[str, Any]:
    return {
        "domain": domain,
        "brier": brier_summary(domain),
        "calibration": calibration_buckets(domain),
        "overconfidence": overconfidence_cases(domain=domain),
        "anti_resulting": anti_resulting_flags(domain=domain),
        "bias_frequency": bias_frequency(domain=domain),
    }
