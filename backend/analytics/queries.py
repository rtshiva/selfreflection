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


def analytics_dashboard(domain: str | None = None) -> dict[str, Any]:
    return {
        "domain": domain,
        "brier": brier_summary(domain),
        "calibration": calibration_buckets(domain),
        "overconfidence": overconfidence_cases(domain=domain),
        "anti_resulting": anti_resulting_flags(domain=domain),
        "bias_frequency": bias_frequency(domain=domain),
    }
