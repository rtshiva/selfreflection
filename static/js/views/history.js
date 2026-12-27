import { api, withBusy } from "../api.js";
import { esc, state, toast } from "../ui.js";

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
            <h2 style="margin-top:8px;">${esc(e.statement)}</h2>
            <p class="muted">
              Initial: ${e.initial_confidence != null ? Math.round(e.initial_confidence * 100) + "%" : "—"}
              ${e.update_count ? ` &rarr; Latest: ${Math.round(e.latest_confidence * 100)}%` : ""}
            </p>
            <button class="btn btn-sm btn-expand-hist">View Details / Add Learning</button>
            <div class="hist-detail hidden" style="margin-top:12px;"></div>
          </div>`
            )
            .join("")
        : `<div class="card muted">No ${esc(state.historyStatus)} entries found.</div>`
    }
  `;

  document.getElementById("h-status").addEventListener("change", (e) => {
    state.historyStatus = e.target.value;
    renderHistory(root);
  });
  let st;
  document.getElementById("h-search").addEventListener("input", (e) => {
    clearTimeout(st);
    st = setTimeout(() => {
      state.historySearch = e.target.value;
      renderHistory(root);
    }, 250);
  });

  root.querySelectorAll(".card[data-hist]").forEach((card) => {
    const eid = Number(card.dataset.hist);
    const detailEl = card.querySelector(".hist-detail");
    card.querySelector(".btn-expand-hist").addEventListener("click", async () => {
      if (!detailEl.classList.contains("hidden")) {
        detailEl.classList.add("hidden");
        return;
      }
      try {
        const d = await api(`/api/entries/${eid}`);
        detailEl.innerHTML = `
          <div class="divider"></div>
          ${d.resolution_criteria ? `<p class="muted"><b>Criteria:</b> ${esc(d.resolution_criteria)}</p>` : ""}
          ${d.review ? `<p class="muted"><b>Review:</b> resolution=<code>${esc(d.review.resolution || "—")}</code>, outcome=<code>${esc(d.review.subjective_outcome || "—")}</code>, PQ=<code>${d.review.process_quality ?? "—"}</code>, surprise=<code>${d.review.surprise_level ?? "—"}</code><br/>${esc(d.review.actual_result || "")}</p>` : ""}
          ${d.confidence_updates.length ? `<div class="muted"><b>Updates:</b> ${d.confidence_updates.map((u) => `${Math.round(u.new_confidence * 100)}% (${esc(u.reason)})`).join(" → ")}</div>` : ""}
          ${d.amendments.length ? `<div class="muted" style="margin-top:6px;"><b>Amendments:</b>${d.amendments.map((a) => `<div>• [${esc(a.target_field)}] ${esc(a.note)} <i>(${esc(a.reason)})</i></div>`).join("")}</div>` : ""}
          ${d.learnings.length ? `<div class="muted" style="margin-top:6px;"><b>Learnings:</b>${d.learnings.map((l) => `<div>• ${esc(l.learning_text)}</div>`).join("")}</div>` : ""}
          ${
            d.review
              ? `<div style="margin-top:10px;">
                  <label>Add Learning</label>
                  <input type="text" class="lrn-text" placeholder="What should future-you remember?" />
                  <div class="row" style="margin-top:6px;">
                    <button class="btn btn-sm btn-primary btn-add-lrn">Save Learning</button>
                    <button class="btn btn-sm btn-promote">Promote to Principle</button>
                  </div>
                </div>`
              : ""
          }
        `;
        detailEl.classList.remove("hidden");

        detailEl.querySelector(".btn-add-lrn")?.addEventListener("click", (e) =>
          withBusy(e.currentTarget, async () => {
            const text = detailEl.querySelector(".lrn-text").value;
            await api(`/api/entries/${eid}/learnings`, {
              method: "POST",
              body: JSON.stringify({ learning_text: text }),
            });
            toast("Learning added");
            detailEl.classList.add("hidden");
          })
        );
        detailEl.querySelector(".btn-promote")?.addEventListener("click", (e) =>
          withBusy(e.currentTarget, async () => {
            const text = detailEl.querySelector(".lrn-text").value;
            const p = await api("/api/principles", {
              method: "POST",
              body: JSON.stringify({ principle_text: text, domain: d.domain }),
            });
            await api(`/api/entries/${eid}/principles/${p.principle_id}`, { method: "POST" });
            toast("Principle created & linked");
          })
        );
      } catch (err) {
        toast(err.message, true);
      }
    });
  });
}
