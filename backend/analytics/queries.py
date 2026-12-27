import math
from datetime import date, datetime, timedelta, timezone
from typing import Any

from backend.analytics.calibration import counterfactual_replay, predict_twin, principle_impact
from backend.db.repository import get_connection, get_principles

LOG_EPS = 1e-6


def _fetch_scored_entries(domain: str | None = None) -> list[dict[str, Any]]:
    params: list[Any] = []
    domain_filter = ""
    if domain:
        if domain == "(untagged)":
            domain_filter = "AND (e.domain IS NULL OR TRIM(e.domain) = '')"
        else:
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


def _effective_conf(row: dict[str, Any]) -> float:
    return float(
        row["latest_updated_confidence"]
        if row["latest_updated_confidence"] is not None
        else row["initial_confidence"]
    )


def _neg_log_likelihood(prob: float, outcome: float) -> float:
    p = min(max(prob, LOG_EPS), 1.0 - LOG_EPS)
    return -(outcome * math.log(p) + (1.0 - outcome) * math.log(1.0 - p))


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
            "brier_skill_score": None,
            "log_score": None,
            "update_delta": None,
        }

    init_sq_err = 0.0
    latest_sq_err = 0.0
    log_loss_sum = 0.0
    for r in binary:
        outcome = 1.0 if r["resolution"] == "true" else 0.0
        f_init = float(r["initial_confidence"])
        f_latest = _effective_conf(r)
        init_sq_err += (f_init - outcome) ** 2
        latest_sq_err += (f_latest - outcome) ** 2
        log_loss_sum += _neg_log_likelihood(f_latest, outcome)

    n = len(binary)
    init_brier_raw = init_sq_err / n
    latest_brier_raw = latest_sq_err / n
    # Compute BSS from unrounded Brier to prevent rounding drift; gate at n >= 3
    bss = round(1.0 - (latest_brier_raw / 0.25), 4) if n >= 3 else None

    return {
        "count": n,
        "excluded_count": len(excluded),
        "initial_brier": round(init_brier_raw, 4),
        "latest_brier": round(latest_brier_raw, 4),
        "baseline_brier": 0.25,
        "brier_skill_score": bss,
        "log_score": round(log_loss_sum / n, 4),
        "update_delta": round(latest_brier_raw - init_brier_raw, 4),
    }


def calibration_buckets(domain: str | None = None) -> list[dict[str, Any]]:
    rows = _fetch_scored_entries(domain)
    buckets: dict[int, list[tuple[float, float]]] = {}
    for r in rows:
        if r["resolution"] not in ("true", "false") or r["initial_confidence"] is None:
            continue
        f = _effective_conf(r)
        outcome = 1.0 if r["resolution"] == "true" else 0.0
        bucket = min(90, int(f * 10) * 10)
        if f >= 0.9999:
            bucket = 100
        buckets.setdefault(bucket, []).append((f, outcome))

    result = []
    for bucket in sorted(buckets.keys()):
        pairs = buckets[bucket]
        probs = [p for p, _ in pairs]
        vals = [o for _, o in pairs]
        result.append(
            {
                "bucket_pct": bucket,
                "predicted": round(sum(probs) / len(probs), 4),
                "actual": round(sum(vals) / len(vals), 4),
                "count": len(vals),
            }
        )
    return result


def list_distinct_domains() -> list[str]:
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT TRIM(domain) AS d
            FROM entries
            WHERE domain IS NOT NULL AND TRIM(domain) != ''
            ORDER BY d ASC
            """
        ).fetchall()
        return [r[0] for r in rows]
    finally:
        conn.close()


def domain_breakdown() -> list[dict[str, Any]]:
    rows = _fetch_scored_entries(None)
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        key = (r["domain"] or "").strip() or "(untagged)"
        groups.setdefault(key, []).append(r)

    result = []
    for dom, items in sorted(groups.items()):
        binary = [r for r in items if r["resolution"] in ("true", "false") and r["initial_confidence"] is not None]
        excluded = [r for r in items if r["resolution"] in ("ambiguous", "cancelled")]
        if binary:
            n = len(binary)
            true_n = sum(1 for r in binary if r["resolution"] == "true")
            avg_conf = round(sum(_effective_conf(r) for r in binary) / n, 4)
            brier = round(
                sum((_effective_conf(r) - (1.0 if r["resolution"] == "true" else 0.0)) ** 2 for r in binary) / n,
                4,
            )
            hit_rate = round(true_n / n, 4)
        else:
            n = 0
            avg_conf = None
            brier = None
            hit_rate = None
        result.append(
            {
                "domain": dom,
                "count": n,
                "excluded_count": len(excluded),
                "hit_rate": hit_rate,
                "avg_confidence": avg_conf,
                "brier": brier,
            }
        )
    return result


def stale_open_entries(today_str: str | None = None) -> list[dict[str, Any]]:
    """Open predictions/decisions past 50% of their horizon with zero confidence updates."""
    today = date.fromisoformat(today_str) if today_str else date.today()
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                e.entry_id,
                e.entry_type,
                e.domain,
                e.statement,
                e.initial_confidence,
                e.committed_at,
                e.review_date,
                (
                    SELECT COUNT(*) FROM confidence_updates cu WHERE cu.entry_id = e.entry_id
                ) AS update_count
            FROM entries e
            WHERE e.status = 'open'
              AND e.entry_type != 'habit'
              AND e.committed_at IS NOT NULL
              AND e.review_date IS NOT NULL
            ORDER BY e.review_date ASC
            """
        ).fetchall()
    finally:
        conn.close()

    stale: list[dict[str, Any]] = []
    for r in rows:
        if r["update_count"] > 0:
            continue
        try:
            committed_dt = date.fromisoformat(r["committed_at"][:10])
            review_dt = date.fromisoformat(r["review_date"])
        except ValueError:
            continue
        if review_dt <= today:
            continue
        horizon = (review_dt - committed_dt).days
        if horizon <= 0:
            continue
        elapsed = (today - committed_dt).days
        frac = elapsed / horizon
        if frac > 0.5:
            stale.append(
                {
                    "entry_id": r["entry_id"],
                    "entry_type": r["entry_type"],
                    "domain": r["domain"],
                    "statement": r["statement"],
                    "initial_confidence": r["initial_confidence"],
                    "review_date": r["review_date"],
                    "progress_pct": round(frac * 100),
                }
            )
    return stale


def overconfidence_cases(threshold: float = 0.7, domain: str | None = None) -> list[dict[str, Any]]:
    rows = _fetch_scored_entries(domain)
    cases = []
    for r in rows:
        conf = _effective_conf(r) if r["initial_confidence"] is not None else None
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
        if domain and domain != "(untagged)":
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
        elif domain == "(untagged)":
            rows = conn.execute(
                """
                SELECT b.bias_type, COUNT(*) AS count
                FROM bias_checks b
                JOIN entries e ON e.entry_id = b.entry_id
                WHERE e.domain IS NULL OR TRIM(e.domain) = ''
                GROUP BY b.bias_type
                ORDER BY count DESC
                """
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


def _log_status(log: dict[str, Any]) -> str:
    st = log.get("status")
    if st in ("done", "missed", "skipped"):
        return st
    return "done" if log.get("completed") == 1 else "missed"


def habit_stats(logs: list[dict[str, Any]], today_str: str | None = None) -> dict[str, Any]:
    ref = date.fromisoformat(today_str) if today_str else date.today()
    by_date = {l["log_date"]: _log_status(l) for l in logs}
    done_dates = {d for d, s in by_date.items() if s == "done"}
    skipped_dates = {d for d, s in by_date.items() if s == "skipped"}
    active_dates = done_dates | skipped_dates

    d7 = sum(1 for i in range(7) if (ref - timedelta(days=i)).isoformat() in done_dates)
    s7 = sum(1 for i in range(7) if (ref - timedelta(days=i)).isoformat() in skipped_dates)
    d30 = sum(1 for i in range(30) if (ref - timedelta(days=i)).isoformat() in done_dates)
    s30 = sum(1 for i in range(30) if (ref - timedelta(days=i)).isoformat() in skipped_dates)

    # Neutral-skipped streak walk, bounded by earliest logged date
    streak = 0
    if logs:
        earliest = min(date.fromisoformat(l["log_date"]) for l in logs)
        cursor = ref if ref.isoformat() in active_dates else ref - timedelta(days=1)
        while cursor >= earliest and cursor.isoformat() in active_dates:
            if cursor.isoformat() in done_dates:
                streak += 1
            cursor -= timedelta(days=1)

    return {
        "done_last_7": d7,
        "skipped_last_7": s7,
        "done_last_30": d30,
        "skipped_last_30": s30,
        "current_streak": streak,
        "total_logged": len(logs),
    }


_WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def habit_diagnostics(logs: list[dict[str, Any]], today_str: str | None = None) -> dict[str, Any]:
    """Actionable habit diagnostics: weakest weekday (>=14 logs), top miss_reason (>=2), momentum."""
    ref = date.fromisoformat(today_str) if today_str else date.today()
    by_date = {l["log_date"]: _log_status(l) for l in logs}

    # Weakest weekday (exclude skipped days)
    weakest_weekday = None
    if len(logs) >= 14:
        counts: dict[int, list[int]] = {}  # weekday -> [missed, total_non_skipped]
        for l in logs:
            st = _log_status(l)
            if st == "skipped":
                continue
            try:
                wd = date.fromisoformat(l["log_date"]).weekday()
            except ValueError:
                continue
            bucket = counts.setdefault(wd, [0, 0])
            bucket[1] += 1
            if st == "missed":
                bucket[0] += 1
        candidates = [(wd, m / t) for wd, (m, t) in counts.items() if t >= 2 and m > 0]
        if candidates:
            worst_wd, worst_rate = max(candidates, key=lambda x: x[1])
            weakest_weekday = {"weekday": _WEEKDAY_NAMES[worst_wd], "miss_rate": round(worst_rate, 2)}

    # Top miss_reason (>= 2 tagged misses)
    reason_counts: dict[str, int] = {}
    for l in logs:
        if _log_status(l) == "missed" and l.get("miss_reason"):
            r = l["miss_reason"]
            reason_counts[r] = reason_counts.get(r, 0) + 1
    top_miss_reason = None
    if reason_counts:
        top_r, top_c = max(reason_counts.items(), key=lambda x: x[1])
        if top_c >= 2:
            top_miss_reason = {"reason": top_r, "count": top_c}

    # Momentum: last 7d done vs prior 7d done
    last_7 = sum(1 for i in range(7) if by_date.get((ref - timedelta(days=i)).isoformat()) == "done")
    prev_7 = sum(1 for i in range(7, 14) if by_date.get((ref - timedelta(days=i)).isoformat()) == "done")
    if last_7 > prev_7:
        momentum = "improving"
    elif last_7 < prev_7:
        momentum = "slipping"
    else:
        momentum = "steady"

    return {
        "weakest_weekday": weakest_weekday,
        "top_miss_reason": top_miss_reason,
        "last_7_done": last_7,
        "prev_7_done": prev_7,
        "momentum": momentum,
    }


def error_breakdown(domain: str | None = None) -> list[dict[str, Any]]:
    params: list[Any] = []
    domain_filter = ""
    if domain:
        if domain == "(untagged)":
            domain_filter = "AND (e.domain IS NULL OR TRIM(e.domain) = '')"
        else:
            domain_filter = "AND e.domain = ?"
            params.append(domain)
    conn = get_connection()
    try:
        rows = conn.execute(
            f"""
            SELECT r.error_category, COUNT(*) AS count
            FROM reviews r
            JOIN entries e ON e.entry_id = r.entry_id
            WHERE r.error_category IS NOT NULL {domain_filter}
            GROUP BY r.error_category
            ORDER BY count DESC
            """,
            params,
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def _parse_iso_ts(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return None


def time_weighted_brier(domain: str | None = None) -> float | None:
    """Piecewise-constant time-weighted Brier score over [committed_at, reviewed_at]."""
    params: list[Any] = []
    domain_filter = ""
    if domain:
        if domain == "(untagged)":
            domain_filter = "AND (e.domain IS NULL OR TRIM(e.domain) = '')"
        else:
            domain_filter = "AND e.domain = ?"
            params.append(domain)

    conn = get_connection()
    try:
        rows = conn.execute(
            f"""
            SELECT e.entry_id, e.initial_confidence, e.committed_at, e.created_at,
                   r.resolution, r.reviewed_at
            FROM entries e
            JOIN reviews r ON r.entry_id = e.entry_id
            WHERE r.resolution IN ('true','false')
              AND e.initial_confidence IS NOT NULL
              {domain_filter}
            """,
            params,
        ).fetchall()
        scores: list[float] = []
        for row in rows:
            outcome = 1.0 if row["resolution"] == "true" else 0.0
            f0 = float(row["initial_confidence"])
            t_start = _parse_iso_ts(row["committed_at"] or row["created_at"])
            t_end = _parse_iso_ts(row["reviewed_at"])
            updates = conn.execute(
                "SELECT new_confidence, updated_at FROM confidence_updates WHERE entry_id = ? ORDER BY updated_at ASC, update_id ASC",
                (row["entry_id"],),
            ).fetchall()
            if not updates or t_start is None or t_end is None or t_end <= t_start:
                scores.append((f0 - outcome) ** 2)
                continue

            segments: list[tuple[float, float]] = [(t_start, f0)]
            for u in updates:
                tu = _parse_iso_ts(u["updated_at"])
                if tu is None:
                    continue
                tu = max(t_start, min(t_end, tu))
                segments.append((tu, float(u["new_confidence"])))

            total_dur = t_end - t_start
            weighted_err = 0.0
            for idx, (seg_t, seg_f) in enumerate(segments):
                next_t = segments[idx + 1][0] if idx + 1 < len(segments) else t_end
                dt = max(0.0, next_t - seg_t)
                weighted_err += dt * ((seg_f - outcome) ** 2)
            scores.append(weighted_err / total_dur)
        return round(sum(scores) / len(scores), 4) if scores else None
    finally:
        conn.close()


def rolling_brier(domain: str | None = None, today_str: str | None = None) -> dict[str, Any]:
    ref = date.fromisoformat(today_str) if today_str else date.today()
    rows = [
        r for r in _fetch_scored_entries(domain)
        if r["resolution"] in ("true", "false") and r["initial_confidence"] is not None
    ]

    def _window(days: int) -> dict[str, Any]:
        cutoff = (ref - timedelta(days=days)).isoformat()
        subset = [r for r in rows if (r.get("reviewed_at") or "")[:10] >= cutoff]
        if not subset:
            return {"count": 0, "brier": None}
        err = sum((_effective_conf(r) - (1.0 if r["resolution"] == "true" else 0.0)) ** 2 for r in subset)
        return {"count": len(subset), "brier": round(err / len(subset), 4)}

    return {"last_30d": _window(30), "last_90d": _window(90)}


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

    if clean_domain and len(domain_rows) >= min_samples:
        ref_rows = domain_rows
        ref_scope = clean_domain
    else:
        ref_rows = overall_rows
        ref_scope = "overall"

    ref_n = len(ref_rows)
    twin_history = [
        {
            "confidence": _effective_conf(r),
            "outcome": 1.0 if r["resolution"] == "true" else 0.0,
            "domain": r["domain"],
        }
        for r in overall_rows
    ]
    twin_info = predict_twin(twin_history, confidence, domain=clean_domain)

    if ref_n < min_samples:
        return {
            "sufficient_data": False,
            "scope": ref_scope,
            "sample_count": ref_n,
            "min_samples": min_samples,
            "historical_base_rate": None,
            "band_match": None,
            "nudges": [],
            "twin": twin_info,
        }

    true_count = sum(1 for r in ref_rows if r["resolution"] == "true")
    hist_base_rate = round(true_count / ref_n, 2)
    avg_conf = round(sum(_effective_conf(r) for r in ref_rows) / ref_n, 2)
    overall_gap = round(avg_conf - hist_base_rate, 2)

    nudges: list[dict[str, Any]] = [
        {
            "kind": "base_rate",
            "message": f"Historical hit rate ({ref_scope}): {true_count}/{ref_n} ({round(hist_base_rate * 100)}%) resolved true.",
            "suggested_base_rate": hist_base_rate,
        }
    ]

    band_match = None
    if confidence is not None:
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
        "twin": twin_info,
    }


def counterfactual_dashboard(domain: str | None = None) -> dict[str, Any]:
    raw_rows = _fetch_scored_entries(domain)
    prepared: list[dict[str, Any]] = []
    for r in raw_rows:
        outcome = 1.0 if r["resolution"] == "true" else 0.0 if r["resolution"] == "false" else None
        conf = _effective_conf(r) if r["initial_confidence"] is not None else None
        prepared.append(
            {
                "entry_id": r["entry_id"],
                "domain": r["domain"],
                "confidence": conf,
                "outcome": outcome,
                "process_quality": r["process_quality"],
                "reviewed_at": r["reviewed_at"],
            }
        )

    replay = counterfactual_replay(prepared)

    conn = get_connection()
    try:
        links = conn.execute("SELECT entry_id, principle_id FROM principle_links").fetchall()
    finally:
        conn.close()
    link_map: dict[int, set[int]] = {}
    for row in links:
        link_map.setdefault(int(row["entry_id"]), set()).add(int(row["principle_id"]))

    principles = get_principles()
    impact = principle_impact(prepared, principles, link_map)
    return {
        "domain": domain,
        **replay,
        "principle_impact": impact,
    }


def analytics_dashboard(domain: str | None = None, today_str: str | None = None) -> dict[str, Any]:
    return {
        "domain": domain,
        "domains": list_distinct_domains(),
        "brier": {
            **brier_summary(domain),
            "time_weighted_brier": time_weighted_brier(domain),
        },
        "rolling": rolling_brier(domain, today_str=today_str),
        "calibration": calibration_buckets(domain),
        "domain_breakdown": domain_breakdown(),
        "error_breakdown": error_breakdown(domain),
        "overconfidence": overconfidence_cases(domain=domain),
        "anti_resulting": anti_resulting_flags(domain=domain),
        "bias_frequency": bias_frequency(domain=domain),
    }
