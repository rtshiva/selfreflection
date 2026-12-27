import { api, withBusy } from "../api.js";
import { emptyStateHtml, esc, setTab, toast, todayISO } from "../ui.js";

const CLOCK_ICON = `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>`;

export async function renderDue(root) {
  const open = await api("/api/entries?status=open");
  const items = open.filter((e) => e.entry_type !== "habit");
  const today = todayISO();

  root.innerHTML = `
    <h1>Due &amp; Open</h1>
    <p class="subtitle">Core commitments stay locked. Append updates, amendments, or submit your review.</p>
    ${
      items.length
        ? items
            .map((e) => {
              const overdue = e.review_date && e.review_date <= today;
              return `
          <div class="card" data-entry="${e.entry_id}">
            <div class="row space-between">
              <div class="row">
                <span class="badge ${e.entry_type}">${e.entry_type}</span>
                <span class="badge locked">locked</span>
                ${overdue ? `<span class="badge due">DUE</span>` : ""}
                ${e.domain ? `<span class="badge">${esc(e.domain)}</span>` : ""}
              </div>
              <span class="muted num">Review ${esc(e.review_date || "—")}</span>
            </div>
            <div class="entry-title">${esc(e.statement)}</div>
            ${e.resolution_criteria ? `<p class="muted"><b>Criteria:</b> ${esc(e.resolution_criteria)}</p>` : ""}
            <p class="muted">
              <b>Initial:</b> ${e.initial_confidence != null ? Math.round(e.initial_confidence * 100) + "%" : "—"}
              ${e.update_count ? ` &rarr; <b>Latest:</b> ${Math.round(e.latest_confidence * 100)}% (${e.update_count} updates)` : ""}
              ${e.base_rate != null ? ` | <b>Base rate:</b> ${Math.round(e.base_rate * 100)}%` : ""}
              ${e.amendment_count ? ` | <b>Amendments:</b> ${e.amendment_count}` : ""}
            </p>
            ${e.premortem_text ? `<p class="muted"><b>Premortem:</b> ${esc(e.premortem_text)}</p>` : ""}

            <div class="divider"></div>
            <details>
              <summary style="cursor:pointer;font-weight:600;margin-bottom:8px;">Update Confidence (Bayesian)</summary>
              <div class="grid-2">
                <div>
                  <label>New Confidence: <span class="upd-lbl">${Math.round((e.latest_confidence ?? 0.5) * 100)}%</span></label>
                  <input type="range" class="upd-val" min="0" max="1" step="0.01" value="${e.latest_confidence ?? 0.5}" />
                </div>
                <div>
                  <label>Reason for update</label>
                  <input type="text" class="upd-reason" placeholder="New evidence arrived..." />
                </div>
              </div>
              <button class="btn btn-sm btn-upd" style="margin-top:8px;">Append Update</button>
            </details>

            <div class="divider"></div>
            <details>
              <summary style="cursor:pointer;font-weight:600;margin-bottom:8px;">Add Clarification / Amendment</summary>
              <div class="grid-2">
                <div>
                  <label>Field</label>
                  <select class="amd-field">
                    <option value="note">Note / Clarification</option>
                    <option value="statement">Statement Typo</option>
                    <option value="resolution_criteria">Resolution Criteria</option>
                    <option value="premortem_text">Premortem</option>
                  </select>
                </div>
                <div>
                  <label>Reason</label>
                  <input type="text" class="amd-reason" placeholder="Why is this note added?" />
                </div>
              </div>
              <label>Correction / Addendum</label>
              <textarea class="amd-note" placeholder="Original stays locked; this is appended with timestamp."></textarea>
              <button class="btn btn-sm btn-amd" style="margin-top:8px;">Append Amendment</button>
            </details>

            <div class="divider"></div>
            <details>
              <summary style="cursor:pointer;font-weight:600;margin-bottom:8px;">Submit Review</summary>
              <div class="grid-2">
                <div>
                  <label>Resolution (for Brier score)</label>
                  <select class="rev-res">
                    <option value="">—</option>
                    <option value="true">True (1)</option>
                    <option value="false">False (0)</option>
                    <option value="ambiguous">Ambiguous (excluded)</option>
                    <option value="cancelled">Cancelled (excluded)</option>
                  </select>
                </div>
                <div>
                  <label>Subjective Outcome (decisions)</label>
                  <select class="rev-out">
                    <option value="">—</option>
                    <option value="better">Better</option>
                    <option value="same">Same</option>
                    <option value="worse">Worse</option>
                  </select>
                </div>
                <div>
                  <label>Process Quality (1–5, anti-resulting)</label>
                  <input type="number" class="rev-pq" min="1" max="5" value="3" />
                </div>
                <div>
                  <label>Surprise Level (1–5)</label>
                  <input type="number" class="rev-surp" min="1" max="5" value="3" />
                </div>
              </div>
              <label>Actual Result</label>
              <textarea class="rev-actual" placeholder="What actually happened?"></textarea>
              <div class="row" style="margin-top:8px;">
                <button class="btn btn-primary btn-sm btn-rev">Submit Review</button>
                <button class="btn btn-danger btn-sm btn-arch">Archive</button>
              </div>
            </details>
          </div>`;
            })
            .join("")
        : emptyStateHtml(
            CLOCK_ICON,
            "All caught up",
            "You have no open predictions or decisions waiting for review.",
            "Capture first thought",
            "empty-go-think"
          )
    }
  `;

  document.getElementById("empty-go-think")?.addEventListener("click", () => setTab("think"));

  root.querySelectorAll(".card[data-entry]").forEach((card) => {
    const eid = Number(card.dataset.entry);
    const updVal = card.querySelector(".upd-val");
    const updLbl = card.querySelector(".upd-lbl");
    updVal?.addEventListener("input", () => {
      updLbl.textContent = `${Math.round(updVal.value * 100)}%`;
    });
    card.querySelector(".btn-upd")?.addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        await api(`/api/entries/${eid}/confidence-updates`, {
          method: "POST",
          body: JSON.stringify({
            new_confidence: Number(updVal.value),
            reason: card.querySelector(".upd-reason").value,
          }),
        });
        toast("Confidence updated");
        renderDue(root);
      })
    );
    card.querySelector(".btn-amd")?.addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        await api(`/api/entries/${eid}/amendments`, {
          method: "POST",
          body: JSON.stringify({
            target_field: card.querySelector(".amd-field").value,
            note: card.querySelector(".amd-note").value,
            reason: card.querySelector(".amd-reason").value,
          }),
        });
        toast("Amendment recorded");
        renderDue(root);
      })
    );
    card.querySelector(".btn-rev")?.addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        const pqRaw = card.querySelector(".rev-pq").value;
        const surpRaw = card.querySelector(".rev-surp").value;
        await api(`/api/entries/${eid}/review`, {
          method: "POST",
          body: JSON.stringify({
            resolution: card.querySelector(".rev-res").value || null,
            subjective_outcome: card.querySelector(".rev-out").value || null,
            process_quality: pqRaw === "" ? null : Number(pqRaw),
            surprise_level: surpRaw === "" ? null : Number(surpRaw),
            actual_result: card.querySelector(".rev-actual").value || null,
          }),
        });
        toast("Review saved");
        renderDue(root);
      })
    );
    card.querySelector(".btn-arch")?.addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        const reason = prompt("Reason for archiving (optional):");
        if (reason === null) return;
        await api(`/api/entries/${eid}/archive`, {
          method: "POST",
          body: JSON.stringify({ reason: reason.trim() || null }),
        });
        toast("Entry archived");
        renderDue(root);
      })
    );
  });
}
