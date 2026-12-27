import { api, withBusy } from "../api.js";
import { emptyStateHtml, esc, state, toast } from "../ui.js";

const ARCHIVE_ICON = `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8"/><path d="M10 12h4"/></svg>`;

export async function renderHistory(root) {
  const qs = new URLSearchParams({ status: state.historyStatus });
  if (state.historySearch.trim()) qs.set("search", state.historySearch.trim());
  const items = await api(`/api/entries?${qs.toString()}`);

  root.innerHTML = `
    <h1>History &amp; Learnings</h1>
    <p class="subtitle">Inspect past reviewed and archived entries, add learnings, and promote insights into principles.</p>

    <div class="card">
      <div class="grid-2">
        <div>
          <label for="h-status">Status</label>
          <select id="h-status">
            <option value="reviewed" ${state.historyStatus === "reviewed" ? "selected" : ""}>Reviewed</option>
            <option value="archived" ${state.historyStatus === "archived" ? "selected" : ""}>Archived</option>
          </select>
        </div>
        <div>
          <label for="h-search">Search</label>
          <input type="text" id="h-search" placeholder="Filter by statement, criteria, domain..." value="${esc(state.historySearch)}" />
        </div>
      </div>
    </div>

    ${
      items.length
        ? items
            .map(
              (e) => `
          <div class="card" data-hist="${e.entry_id}">
            <div class="row space-between">
              <div class="row">
                <span class="badge ${e.entry_type}">${e.entry_type}</span>
                <span class="badge ${e.status}">${e.status}</span>
                ${e.domain ? `<span class="badge">${esc(e.domain)}</span>` : ""}
              </div>
              <span class="muted">#${e.entry_id}</span>
            </div>
            <div class="entry-title">${esc(e.statement)}</div>
            ${
              e.entry_type === "habit"
                ? `<p class="muted">If <b>${esc(e.cue_if || "—")}</b>, then <b>${esc(e.action_then || "—")}</b></p>`
                : `<p class="muted num">
                    Initial: ${e.initial_confidence != null ? Math.round(e.initial_confidence * 100) + "%" : "—"}
                    ${e.update_count ? ` &rarr; Latest: ${Math.round(e.latest_confidence * 100)}%` : ""}
                  </p>`
            }
            <button class="btn btn-sm btn-expand-hist">View Details / Add Learning</button>
            <div class="hist-detail hidden" style="margin-top:12px;"></div>
          </div>`
            )
            .join("")
        : emptyStateHtml(
            ARCHIVE_ICON,
            `No ${state.historyStatus} entries yet`,
            state.historyStatus === "reviewed"
              ? "Once you review an open prediction or decision, it appears here with learnings."
              : "Archived entries are safely preserved here without losing your audit trail."
          )
    }
  `;

  let st;
  document.getElementById("h-status").addEventListener("change", (e) => {
    clearTimeout(st);
    state.historyStatus = e.target.value;
    renderHistory(root);
  });
  document.getElementById("h-search").addEventListener("input", (e) => {
    const start = e.target.selectionStart;
    const end = e.target.selectionEnd;
    clearTimeout(st);
    st = setTimeout(async () => {
      if (state.tab !== "history") return;
      state.historySearch = e.target.value;
      await renderHistory(root);
      const next = document.getElementById("h-search");
      if (next) {
        next.focus();
        try { next.setSelectionRange(start, end); } catch {}
      }
    }, 250);
  });

  root.querySelectorAll(".card[data-hist]").forEach((card) => {
    const eid = Number(card.dataset.hist);
    const detailEl = card.querySelector(".hist-detail");
    card.querySelector(".btn-expand-hist").addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        if (!detailEl.classList.contains("hidden")) {
          detailEl.classList.add("hidden");
          return;
        }
        const d = await api(`/api/entries/${eid}`);
        detailEl.innerHTML = `
          <div class="divider"></div>
          ${d.resolution_criteria ? `<p class="muted"><b>Criteria:</b> ${esc(d.resolution_criteria)}</p>` : ""}
          ${d.review ? `<p class="muted"><b>Review:</b> resolution=<code>${esc(d.review.resolution || "—")}</code>, outcome=<code>${esc(d.review.subjective_outcome || "—")}</code>, PQ=<code>${d.review.process_quality ?? "—"}</code>, surprise=<code>${d.review.surprise_level ?? "—"}</code><br/>${esc(d.review.actual_result || "")}</p>` : ""}
          ${d.confidence_updates.length ? `<div class="muted"><b>Updates:</b> ${d.confidence_updates.map((u) => `${Math.round(u.new_confidence * 100)}% (${esc(u.reason)})`).join(" → ")}</div>` : ""}
          ${d.amendments.length ? `<div class="muted" style="margin-top:6px;"><b>Amendments:</b>${d.amendments.map((a) => `<div>• [${esc(a.target_field)}] ${esc(a.note)} <i>(${esc(a.reason)})</i></div>`).join("")}</div>` : ""}
          ${d.learnings.length ? `<div class="muted" style="margin-top:6px;"><b>Learnings:</b>${d.learnings.map((l, idx) => `<div class="row space-between" style="margin-top:4px;"><span>• ${esc(l.learning_text)}</span><button type="button" class="btn btn-sm btn-promote-saved" data-lidx="${idx}">Promote</button></div>`).join("")}</div>` : ""}
          ${
            d.review
              ? `<div style="margin-top:10px;">
                  <label>Add Learning</label>
                  <input type="text" class="lrn-text" placeholder="What should future-you remember?" />
                  <div class="row" style="margin-top:6px;">
                    <button class="btn btn-sm btn-primary btn-add-lrn">Save Learning</button>
                    <button class="btn btn-sm btn-promote">Save &amp; Promote</button>
                  </div>
                </div>`
              : ""
          }
        `;
        detailEl.classList.remove("hidden");

        detailEl.querySelectorAll(".btn-promote-saved").forEach((btn) => {
          btn.addEventListener("click", (e) =>
            withBusy(e.currentTarget, async () => {
              const lrn = d.learnings[Number(btn.dataset.lidx)];
              if (!lrn) return;
              const p = await api("/api/principles", {
                method: "POST",
                body: JSON.stringify({ principle_text: lrn.learning_text, domain: d.domain }),
              });
              await api(`/api/entries/${eid}/principles/${p.principle_id}`, { method: "POST" });
              btn.textContent = "Promoted";
              btn.dataset.promoted = "1";
              btn.disabled = true;
              toast("Learning promoted to principle");
            })
          );
        });

        detailEl.querySelector(".btn-add-lrn")?.addEventListener("click", (e) =>
          withBusy(e.currentTarget, async () => {
            const text = detailEl.querySelector(".lrn-text").value;
            await api(`/api/entries/${eid}/learnings`, {
              method: "POST",
              body: JSON.stringify({ learning_text: text }),
            });
            toast("Learning added");
            detailEl.classList.add("hidden");
            card.querySelector(".btn-expand-hist").click();
          })
        );
        detailEl.querySelector(".btn-promote")?.addEventListener("click", (e) =>
          withBusy(e.currentTarget, async () => {
            const text = detailEl.querySelector(".lrn-text").value;
            await api(`/api/entries/${eid}/learnings`, {
              method: "POST",
              body: JSON.stringify({ learning_text: text }),
            });
            const p = await api("/api/principles", {
              method: "POST",
              body: JSON.stringify({ principle_text: text, domain: d.domain }),
            });
            await api(`/api/entries/${eid}/principles/${p.principle_id}`, { method: "POST" });
            toast("Learning saved & promoted");
            detailEl.classList.add("hidden");
            card.querySelector(".btn-expand-hist").click();
          })
        );
      })
    );
  });
}
