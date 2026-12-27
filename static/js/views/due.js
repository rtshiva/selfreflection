import { api, withBusy } from "../api.js";
import { emptyStateHtml, esc, setTab, state, toast, todayISO } from "../ui.js";

const CLOCK_ICON = `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>`;

export async function renderDue(root) {
  const open = await api("/api/entries?status=open");
  const items = open.filter((e) => e.entry_type !== "habit");
  const today = todayISO();

  root.innerHTML = `
    <h1>Due &amp; Open</h1>
    <p class="subtitle">Core commitments stay locked. Use blind two-step review so hindsight bias can't color your process rating.</p>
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

            <div class="orig-belief-block hidden">
              <p class="muted num">
                <b>Initial:</b> ${e.initial_confidence != null ? Math.round(e.initial_confidence * 100) + "%" : "—"}
                ${e.update_count ? ` &rarr; <b>Latest:</b> ${Math.round(e.latest_confidence * 100)}% (${e.update_count} updates)` : ""}
                ${e.base_rate != null ? ` | <b>Base rate:</b> ${Math.round(e.base_rate * 100)}%` : ""}
                ${e.amendment_count ? ` | <b>Amendments:</b> ${e.amendment_count}` : ""}
              </p>
              ${e.premortem_text ? `<p class="muted"><b>Premortem:</b> ${esc(e.premortem_text)}</p>` : ""}
            </div>
            <button type="button" class="btn btn-sm btn-peek-belief" style="margin-top:4px;">Show original confidence &amp; premortem</button>

            <div class="divider"></div>
            <details>
              <summary style="cursor:pointer;font-weight:600;margin-bottom:8px;">Update Confidence (Bayesian)</summary>
              <div class="grid-2">
                <div>
                  <label>New Confidence: <span class="upd-lbl num">${Math.round((e.latest_confidence ?? 0.5) * 100)}%</span></label>
                  <input type="range" class="upd-val" min="0" max="1" step="0.01" value="${e.latest_confidence ?? 0.5}" />
                </div>
                <div>
                  <label>Reason Type</label>
                  <select class="upd-type">
                    <option value="">— optional —</option>
                    <option value="new_evidence">New evidence</option>
                    <option value="time_decay">Time decay</option>
                    <option value="base_rate_shift">Base rate shift</option>
                    <option value="gut_check">Gut check</option>
                  </select>
                </div>
              </div>
              <label>Reason for update</label>
              <input type="text" class="upd-reason" placeholder="What changed?" />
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
            <details class="rev-details">
              <summary style="cursor:pointer;font-weight:600;margin-bottom:8px;">Two-Step Blind Review</summary>
              <div class="rev-step-1">
                <p class="muted" style="margin-top:0;"><b>Step 1 of 2:</b> Record what actually happened <i>before</i> seeing your original confidence.</p>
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
                </div>
                <label>Actual Result</label>
                <textarea class="rev-actual" placeholder="Describe the facts of what happened..."></textarea>
                <div class="row" style="margin-top:8px;">
                  <button type="button" class="btn btn-primary btn-sm btn-rev-next">Reveal &amp; Continue to Step 2 &rarr;</button>
                  <button type="button" class="btn btn-danger btn-sm btn-arch">Archive</button>
                </div>
              </div>

              <div class="rev-step-2 hidden" style="margin-top:12px;">
                <p class="muted" style="margin-top:0;"><b>Step 2 of 2:</b> Original belief revealed above. Now rate process quality honestly (separate from outcome).</p>
                <div class="grid-2">
                  <div>
                    <label>Process Quality (1–5, blank = skip)</label>
                    <input type="number" class="rev-pq" min="1" max="5" placeholder="1–5" />
                  </div>
                  <div>
                    <label>Surprise Level (1–5, blank = skip)</label>
                    <input type="number" class="rev-surp" min="1" max="5" placeholder="1–5" />
                  </div>
                </div>
                ${
                  e.premortem_text
                    ? `<div class="field-group">
                        <label>Did one of your premortem risks actually happen?</label>
                        <select class="rev-pm-hit">
                          <option value="">— optional —</option>
                          <option value="yes">Yes — Predicted</option>
                          <option value="no">No — New Surprise</option>
                          <option value="na">N/A</option>
                        </select>
                      </div>`
                    : ""
                }
                <div class="field-group">
                  <label>Error Category (if missed or surprised)</label>
                  <select class="rev-err-cat">
                    <option value="">— optional —</option>
                    <option value="bad_info">Bad / incomplete info</option>
                    <option value="ignored_base_rate">Ignored base rate</option>
                    <option value="model_error">Model / reasoning error</option>
                    <option value="timing">Timing off</option>
                    <option value="pure_luck">Pure luck / noise</option>
                    <option value="other">Other</option>
                  </select>
                </div>
                <label>Learning (optional — saved right after review)</label>
                <input type="text" class="rev-learning" placeholder="What should future-you remember?" />
                <div class="row" style="margin-top:10px;">
                  <button type="button" class="btn btn-primary btn-sm btn-rev">Submit Review</button>
                  <button type="button" class="btn btn-sm btn-rev-back">&larr; Back</button>
                </div>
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
    const origBlock = card.querySelector(".orig-belief-block");
    const peekBtn = card.querySelector(".btn-peek-belief");
    peekBtn?.addEventListener("click", () => {
      const hidden = origBlock.classList.toggle("hidden");
      peekBtn.textContent = hidden ? "Show original confidence & premortem" : "Hide original confidence";
    });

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
            reason_type: card.querySelector(".upd-type").value || null,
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

    // Two-step blind review
    const step1 = card.querySelector(".rev-step-1");
    const step2 = card.querySelector(".rev-step-2");
    card.querySelector(".btn-rev-next")?.addEventListener("click", () => {
      const resVal = card.querySelector(".rev-res").value;
      const outVal = card.querySelector(".rev-out").value;
      const isPred = card.querySelector(".badge.prediction") != null;
      if (isPred && !resVal) {
        toast("Pick a resolution (True / False / Ambiguous / Cancelled) first", true);
        return;
      }
      if (!isPred && !resVal && !outVal) {
        toast("Pick a subjective outcome or resolution first", true);
        return;
      }
      origBlock.classList.remove("hidden");
      peekBtn.textContent = "Hide original confidence";
      step1.classList.add("hidden");
      step2.classList.remove("hidden");
    });
    card.querySelector(".btn-rev-back")?.addEventListener("click", () => {
      step2.classList.add("hidden");
      step1.classList.remove("hidden");
    });

    card.querySelector(".btn-rev")?.addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        const pqRaw = card.querySelector(".rev-pq").value;
        const surpRaw = card.querySelector(".rev-surp").value;
        const pq = pqRaw === "" ? null : Number(pqRaw);
        const surp = surpRaw === "" ? null : Number(surpRaw);
        if (pq !== null && (!Number.isInteger(pq) || pq < 1 || pq > 5)) {
          toast("Process Quality must be an integer 1–5", true);
          return;
        }
        if (surp !== null && (!Number.isInteger(surp) || surp < 1 || surp > 5)) {
          toast("Surprise Level must be an integer 1–5", true);
          return;
        }
        const lrnText = card.querySelector(".rev-learning").value.trim();
        await api(`/api/entries/${eid}/review`, {
          method: "POST",
          body: JSON.stringify({
            resolution: card.querySelector(".rev-res").value || null,
            subjective_outcome: card.querySelector(".rev-out").value || null,
            process_quality: pq,
            surprise_level: surp,
            premortem_hit: card.querySelector(".rev-pm-hit")?.value || null,
            error_category: card.querySelector(".rev-err-cat")?.value || null,
            actual_result: card.querySelector(".rev-actual").value || null,
          }),
        });
        if (lrnText) {
          try {
            await api(`/api/entries/${eid}/learnings`, {
              method: "POST",
              body: JSON.stringify({ learning_text: lrnText }),
            });
          } catch (lrnErr) {
            toast(`Review saved, but learning failed: ${lrnErr.message}`, true);
            renderDue(root);
            return;
          }
        }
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

  // Honor deep-link from Today (scroll & auto-open Review section)
  if (state.focusEntryId) {
    const targetCard = root.querySelector(`.card[data-entry="${state.focusEntryId}"]`);
    state.focusEntryId = null;
    if (targetCard) {
      targetCard.querySelector(".rev-details")?.setAttribute("open", "");
      targetCard.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }
}
