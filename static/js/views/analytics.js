import { api } from "../api.js";
import { esc, state } from "../ui.js";

function renderCalibrationSvg(buckets) {
  const w = 360;
  const h = 220;
  const pad = 34;
  const iw = w - pad * 2;
  const ih = h - pad * 2;
  const sx = (v) => pad + v * iw;
  const sy = (v) => h - pad - v * ih;

  const points = buckets.map((b) => `${sx(b.predicted)},${sy(b.actual)}`).join(" ");
  const circles = buckets
    .map(
      (b) => `
      <circle cx="${sx(b.predicted)}" cy="${sy(b.actual)}" r="${Math.min(10, 4 + b.count)}" fill="var(--accent)" />
      <text x="${sx(b.predicted)}" y="${sy(b.actual) - 10}" font-size="10" text-anchor="middle" fill="var(--text)">n=${b.count}</text>`
    )
    .join("");

  return `
    <svg viewBox="0 0 ${w} ${h}" style="width:100%;max-width:480px;display:block;">
      <line x1="${pad}" y1="${h - pad}" x2="${w - pad}" y2="${h - pad}" stroke="var(--border)" />
      <line x1="${pad}" y1="${pad}" x2="${pad}" y2="${h - pad}" stroke="var(--border)" />
      <line x1="${sx(0)}" y1="${sy(0)}" x2="${sx(1)}" y2="${sy(1)}" stroke="var(--muted)" stroke-dasharray="4 4" />
      ${buckets.length > 1 ? `<polyline points="${points}" fill="none" stroke="var(--accent)" stroke-width="2" />` : ""}
      ${circles}
      <text x="${w / 2}" y="${h - 6}" font-size="11" text-anchor="middle" fill="var(--muted)">Predicted Confidence</text>
      <text x="12" y="${h / 2}" font-size="11" text-anchor="middle" fill="var(--muted)" transform="rotate(-90 12 ${h / 2})">Actual Rate</text>
    </svg>`;
}

export async function renderAnalytics(root) {
  const qs = state.analyticsDomain ? `?domain=${encodeURIComponent(state.analyticsDomain)}` : "";
  const data = await api(`/api/analytics${qs}`);
  const b = data.brier;

  root.innerHTML = `
    <div class="row space-between">
      <h1>Analytics</h1>
      <input type="text" id="a-domain" placeholder="Filter domain..." value="${esc(state.analyticsDomain)}" style="width:180px;min-height:38px;" />
    </div>
    <p class="subtitle">Proper scoring rules (lower Brier score is better; random 50% baseline = 0.25).</p>
    <div class="metrics-grid">
      <div class="metric"><div class="val">${b.initial_brier ?? "—"}</div><div class="lbl">Initial Brier Score</div></div>
      <div class="metric"><div class="val">${b.latest_brier ?? "—"}</div><div class="lbl">Latest Brier Score</div></div>
      <div class="metric"><div class="val">0.25</div><div class="lbl">Naive Baseline</div></div>
      <div class="metric"><div class="val">${b.update_delta ?? "—"}</div><div class="lbl">Update Delta (&lt;0 helped)</div></div>
      <div class="metric"><div class="val">${b.count}</div><div class="lbl">Scored (excl. ${b.excluded_count})</div></div>
    </div>

    <div class="card">
      <h2>Calibration Curve</h2>
      ${data.calibration.length ? renderCalibrationSvg(data.calibration) : `<p class="muted">Review binary predictions to populate calibration curve.</p>`}
    </div>

    <div class="card">
      <h2>Overconfidence Cases (&ge; 70% &amp; False/Worse)</h2>
      ${
        data.overconfidence.length
          ? data.overconfidence
              .map((c) => `<div class="muted" style="margin:6px 0;">• <b>${Math.round(c.confidence * 100)}%</b> — ${esc(c.statement)}</div>`)
              .join("")
          : `<p class="muted">None recorded.</p>`
      }
    </div>

    <div class="grid-2">
      <div class="card">
        <h2>Lucky Bad Process (PQ &le; 2, Good Outcome)</h2>
        ${
          data.anti_resulting.lucky_bad_process.length
            ? data.anti_resulting.lucky_bad_process
                .map((x) => `<div class="muted">• ${esc(x.statement)} (PQ ${x.process_quality})</div>`)
                .join("")
            : `<p class="muted">None.</p>`
        }
      </div>
      <div class="card">
        <h2>Unlucky Good Process (PQ &ge; 4, Bad Outcome)</h2>
        ${
          data.anti_resulting.unlucky_good_process.length
            ? data.anti_resulting.unlucky_good_process
                .map((x) => `<div class="muted">• ${esc(x.statement)} (PQ ${x.process_quality})</div>`)
                .join("")
            : `<p class="muted">None.</p>`
        }
      </div>
    </div>
  `;

  let t;
  document.getElementById("a-domain").addEventListener("input", (e) => {
    clearTimeout(t);
    t = setTimeout(() => {
      state.analyticsDomain = e.target.value.trim();
      renderAnalytics(root);
    }, 300);
  });
}
