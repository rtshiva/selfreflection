import { api } from "../api.js";
import { emptyStateHtml, esc, setTab, state, todayISO } from "../ui.js";

const CHART_ICON = `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 19h18"/><path d="M5 15l4-4 4 3 6-7"/></svg>`;

function renderCalibrationSvg(buckets) {
  const w = 420;
  const h = 240;
  const pad = 38;
  const iw = w - pad * 2;
  const ih = h - pad * 2;
  const sx = (v) => pad + v * iw;
  const sy = (v) => h - pad - v * ih;

  const gridLines = [0, 0.25, 0.5, 0.75, 1]
    .map(
      (t) => `
      <line x1="${pad}" y1="${sy(t)}" x2="${w - pad}" y2="${sy(t)}" stroke="var(--border)" />
      <text x="${pad - 6}" y="${sy(t) + 3}" font-size="10" text-anchor="end" fill="var(--muted)">${Math.round(t * 100)}%</text>
      <text x="${sx(t)}" y="${h - pad + 14}" font-size="10" text-anchor="middle" fill="var(--muted)">${Math.round(t * 100)}%</text>`
    )
    .join("");

  const bandPts = [
    `${sx(0)},${sy(0.1)}`,
    `${sx(0.9)},${sy(1)}`,
    `${sx(1)},${sy(1)}`,
    `${sx(1)},${sy(0.9)}`,
    `${sx(0.1)},${sy(0)}`,
    `${sx(0)},${sy(0)}`,
  ].join(" ");

  const points = buckets.map((b) => `${sx(b.predicted)},${sy(b.actual)}`).join(" ");
  const circles = buckets
    .map(
      (b) => `
      <circle cx="${sx(b.predicted)}" cy="${sy(b.actual)}" r="${Math.min(11, 5 + b.count)}" fill="var(--accent)" opacity="0.9">
        <title>Bin ${b.bucket_pct}% · mean predicted ${Math.round(b.predicted * 100)}% → ${Math.round(b.actual * 100)}% actual (n=${b.count})</title>
      </circle>
      <text x="${sx(b.predicted)}" y="${sy(b.actual) - 11}" font-size="10" font-weight="600" text-anchor="middle" fill="var(--text)">n=${b.count}</text>`
    )
    .join("");

  return `
    <svg viewBox="0 0 ${w} ${h}" style="width:100%;max-width:520px;display:block;font-variant-numeric:tabular-nums;">
      ${gridLines}
      <polygon points="${bandPts}" fill="var(--accent-soft)" opacity="0.55" />
      <line x1="${sx(0)}" y1="${sy(0)}" x2="${sx(1)}" y2="${sy(1)}" stroke="var(--accent)" stroke-dasharray="4 4" opacity="0.6" />
      ${buckets.length > 1 ? `<polyline points="${points}" fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" />` : ""}
      ${circles}
      <text x="${w / 2}" y="${h - 4}" font-size="11" text-anchor="middle" fill="var(--muted)">Mean Predicted Confidence per Decile</text>
    </svg>`;
}

export async function renderAnalytics(root) {
  const params = new URLSearchParams({ today: todayISO() });
  if (state.analyticsDomain) params.set("domain", state.analyticsDomain);
  const cfQs = state.analyticsDomain ? `?domain=${encodeURIComponent(state.analyticsDomain)}` : "";
  const [data, cf] = await Promise.all([
    api(`/api/analytics?${params.toString()}`),
    api(`/api/analytics/counterfactual${cfQs}`),
  ]);
  const b = data.brier;
  const gaugePct = b.latest_brier != null ? Math.min(100, Math.max(0, (b.latest_brier / 0.35) * 100)) : null;
  const domains = data.domains || [];
  const hasUntagged = (data.domain_breakdown || []).some((d) => d.domain === "(untagged)");

  root.innerHTML = `
    <div class="row space-between">
      <h1>Analytics</h1>
      <select id="a-domain" style="width:auto;min-width:150px;min-height:38px;border-radius:999px;">
        <option value="" ${!state.analyticsDomain ? "selected" : ""}>All domains</option>
        ${domains.map((d) => `<option value="${esc(d)}" ${state.analyticsDomain === d ? "selected" : ""}>${esc(d)}</option>`).join("")}
        ${hasUntagged ? `<option value="(untagged)" ${state.analyticsDomain === "(untagged)" ? "selected" : ""}>(untagged)</option>` : ""}
      </select>
    </div>
    <p class="subtitle">Proper scoring rules — lower Brier &amp; Log Score are better; positive BSS beats a 50% coin flip.</p>

    <div class="card">
      <div class="row space-between">
        <div>
          <div class="muted">Latest Brier Score</div>
          <div style="font-size:32px;font-weight:750;letter-spacing:-0.03em;" class="num">${b.latest_brier ?? "—"}</div>
        </div>
        <div style="text-align:right;" class="muted num">
          <div>Time-weighted: <b>${b.time_weighted_brier ?? "—"}</b></div>
          <div>BSS (n&ge;3): <b>${b.brier_skill_score != null ? `${b.brier_skill_score >= 0 ? "+" : ""}${Math.round(b.brier_skill_score * 100)}%` : "—"}</b></div>
          <div title="Clamped at 1e-6; a single 0%/100% miss yields ~13.82">Log score: <b>${b.log_score ?? "—"}</b></div>
          <div>30d / 90d: <b>${data.rolling?.last_30d?.brier ?? "—"}</b> / <b>${data.rolling?.last_90d?.brier ?? "—"}</b></div>
          <div>Scored: <b>${b.count}</b> (excl. ${b.excluded_count})</div>
        </div>
      </div>
      ${
        gaugePct != null
          ? `<div class="brier-gauge">
              <div class="brier-track">
                <div class="brier-marker" style="left:${gaugePct}%;"></div>
              </div>
              <div class="brier-labels">
                <span>0.00 Perfect</span>
                <span>0.15 Strong</span>
                <span>0.25 Coin flip</span>
                <span>0.35+</span>
              </div>
            </div>`
          : ""
      }
    </div>

    ${
      data.calibration.length
        ? `<div class="card">
            <h2>Calibration Curve</h2>
            ${renderCalibrationSvg(data.calibration)}
          </div>`
        : emptyStateHtml(
            CHART_ICON,
            "No scored predictions yet",
            "Capture and review a binary prediction (True / False) to plot your Brier gauge and calibration curve.",
            "Capture a prediction",
            "empty-go-due"
          )
    }

    ${
      (data.domain_breakdown || []).length
        ? `<div class="card" style="overflow-x:auto;">
            <h2>Domain Breakdown</h2>
            <table class="data-table">
              <thead>
                <tr><th>Domain</th><th>n</th><th>Hit Rate</th><th>Avg Conf</th><th>Brier</th><th>Excl.</th></tr>
              </thead>
              <tbody>
                ${data.domain_breakdown
                  .map(
                    (row) => `
                  <tr>
                    <td><b>${esc(row.domain)}</b></td>
                    <td class="num">${row.count}</td>
                    <td class="num">${row.hit_rate != null ? Math.round(row.hit_rate * 100) + "%" : "—"}</td>
                    <td class="num">${row.avg_confidence != null ? Math.round(row.avg_confidence * 100) + "%" : "—"}</td>
                    <td class="num">${row.brier ?? "—"}</td>
                    <td class="num">${row.excluded_count}</td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>`
        : ""
    }

    ${
      (data.error_breakdown || []).length
        ? `<div class="card">
            <h2>Error Breakdown</h2>
            <div class="chip-row">
              ${data.error_breakdown
                .map((e) => `<span class="badge">${esc(e.error_category.replaceAll("_", " "))}: ${e.count}</span>`)
                .join("")}
            </div>
          </div>`
        : ""
    }

    <div class="card" style="overflow-x:auto;">
      <div class="row space-between">
        <h2 style="margin:0;">Counterfactual Replay ("What If?")</h2>
        ${cf.sufficient_data && cf.low_sample_warning ? `<span class="badge due">Directional only (n=${cf.evaluated_count})</span>` : ""}
      </div>
      <p class="muted" style="margin:4px 0 10px;">Strictly causal walk-forward replay on the same post-burn-in slice (burn-in=${cf.burn_in_count}).</p>
      ${
        cf.sufficient_data
          ? `<table class="data-table">
              <thead><tr><th>Strategy</th><th>Brier</th><th>&Delta; vs Actual</th><th>Log Score</th></tr></thead>
              <tbody>
                ${cf.strategies
                  .map(
                    (s) => `
                  <tr>
                    <td><b>${esc(s.label)}</b></td>
                    <td class="num">${s.brier}</td>
                    <td class="num" style="color:${s.delta_brier_vs_actual < 0 ? "var(--ok)" : s.delta_brier_vs_actual > 0 ? "var(--danger)" : "var(--muted)"};">${s.delta_brier_vs_actual > 0 ? "+" : ""}${s.delta_brier_vs_actual}</td>
                    <td class="num">${s.log_score}</td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>`
          : `<p class="muted" style="margin:0;">Unlocks at ${cf.min_total} scored binary predictions (${cf.total_count}/${cf.min_total} so far).</p>`
      }
    </div>

    ${
      (cf.principle_impact || []).length
        ? `<div class="card" style="overflow-x:auto;">
            <h2>Principle Impact</h2>
            <p class="muted" style="margin:0 0 8px;">Observational only — harder decisions may attract more principles.</p>
            <table class="data-table">
              <thead><tr><th>Principle</th><th>With / Without</th><th>&Delta; Brier</th><th>&Delta; PQ</th></tr></thead>
              <tbody>
                ${cf.principle_impact
                  .map(
                    (p) => `
                  <tr>
                    <td><b>${esc(p.principle_text)}</b></td>
                    <td class="num">${p.with_count} / ${p.without_count}</td>
                    <td class="num">${p.brier_delta != null ? (p.brier_delta > 0 ? "+" : "") + p.brier_delta : "—"}</td>
                    <td class="num">${p.pq_delta != null ? (p.pq_delta > 0 ? "+" : "") + p.pq_delta : "—"}</td>
                  </tr>`
                  )
                  .join("")}
              </tbody>
            </table>
          </div>`
        : ""
    }

    <div class="card">
      <h2>Overconfidence Cases (&ge; 70% &amp; False/Worse)</h2>
      ${
        data.overconfidence.length
          ? data.overconfidence
              .map((c) => `<div class="muted num" style="margin:6px 0;">• <b>${Math.round(c.confidence * 100)}%</b> — ${esc(c.statement)}</div>`)
              .join("")
          : `<p class="muted" style="margin:0;">None recorded.</p>`
      }
    </div>

    <div class="grid-2">
      <div class="card">
        <h2>Lucky Bad Process</h2>
        <p class="muted" style="margin-top:-4px;">Process quality &le; 2, good outcome</p>
        ${
          data.anti_resulting.lucky_bad_process.length
            ? data.anti_resulting.lucky_bad_process
                .map((x) => `<div class="muted">• ${esc(x.statement)} (PQ ${x.process_quality})</div>`)
                .join("")
            : `<p class="muted" style="margin:0;">None.</p>`
        }
      </div>
      <div class="card">
        <h2>Unlucky Good Process</h2>
        <p class="muted" style="margin-top:-4px;">Process quality &ge; 4, bad outcome</p>
        ${
          data.anti_resulting.unlucky_good_process.length
            ? data.anti_resulting.unlucky_good_process
                .map((x) => `<div class="muted">• ${esc(x.statement)} (PQ ${x.process_quality})</div>`)
                .join("")
            : `<p class="muted" style="margin:0;">None.</p>`
        }
      </div>
    </div>
  `;

  document.getElementById("empty-go-due")?.addEventListener("click", () => setTab("think"));
  document.getElementById("a-domain").addEventListener("change", (e) => {
    state.analyticsDomain = e.target.value;
    renderAnalytics(root);
  });
}
