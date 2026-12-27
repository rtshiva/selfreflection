const root = document.getElementById("view-root");
const toastEl = document.getElementById("toast");

const state = {
  tab: "think",
  meta: null,
  activeDraftId: Number(localStorage.getItem("judgment_active_draft_id")) || null,
  historyStatus: "reviewed",
  historySearch: "",
  analyticsDomain: "",
};

function toast(msg, isErr = false) {
  toastEl.textContent = msg;
  toastEl.style.background = isErr ? "var(--danger)" : "var(--text)";
  toastEl.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => toastEl.classList.add("hidden"), 2800);
}

async function api(path, opts = {}, _retried = false) {
  const pin = localStorage.getItem("judgment_pin");
  const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
  if (pin) headers["X-Judgment-Pin"] = pin;
  const res = await fetch(path, { ...opts, headers });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = body.detail || msg;
    } catch {}
    if (res.status === 401 && !_retried) {
      const entered = prompt("Enter LAN PIN:");
      if (entered) {
        localStorage.setItem("judgment_pin", entered);
        return api(path, opts, true);
      }
    }
    throw new Error(msg);
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("application/json") ? res.json() : res.text();
}

async function downloadExport(url, filename) {
  try {
    const pin = localStorage.getItem("judgment_pin");
    const headers = pin ? { "X-Judgment-Pin": pin } : {};
    const res = await fetch(url, { headers });
    if (!res.ok) throw new Error(`Export failed (${res.status})`);
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  } catch (err) {
    toast(err.message, true);
  }
}

async function withBusy(btn, fn) {
  if (!btn || btn.disabled) return;
  btn.disabled = true;
  try {
    await fn();
  } catch (err) {
    toast(err.message || "Request failed", true);
  } finally {
    btn.disabled = false;
  }
}

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function todayISO(offsetDays = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function setTab(tab) {
  state.tab = tab;
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tab);
  });
  render();
}

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => setTab(btn.dataset.tab));
});

document.getElementById("side-export-md")?.addEventListener("click", () =>
  downloadExport("/api/export/markdown", "judgment_archive.md")
);
document.getElementById("side-export-json")?.addEventListener("click", () =>
  downloadExport("/api/export/json", "judgment_archive.json")
);

async function render() {
  try {
    if (state.tab === "think") await renderThink();
    else if (state.tab === "due") await renderDue();
    else if (state.tab === "history") await renderHistory();
    else if (state.tab === "habits") await renderHabits();
    else if (state.tab === "analytics") await renderAnalytics();
    else if (state.tab === "principles") await renderPrinciples();
  } catch (err) {
    toast(err.message, true);
  }
}

// ---------------- THINK / NEW ENTRY ----------------

async function renderThink() {
  const [principles, drafts] = await Promise.all([
    api("/api/principles"),
    api("/api/entries?status=draft"),
  ]);

  let activeDraft = null;
  if (state.activeDraftId) {
    try {
      activeDraft = await api(`/api/entries/${state.activeDraftId}`);
      if (activeDraft.is_locked) {
        activeDraft = null;
        state.activeDraftId = null;
        localStorage.removeItem("judgment_active_draft_id");
      }
    } catch {
      state.activeDraftId = null;
      localStorage.removeItem("judgment_active_draft_id");
    }
  }

  const draftBuf = activeDraft ? {} : JSON.parse(localStorage.getItem("judgment_form_draft") || "{}");
  const entryType = activeDraft?.entry_type || draftBuf.entry_type || "prediction";

  root.innerHTML = `
    <h1>Think &amp; Commit</h1>
    <p class="subtitle">Think freely in the Self/Critic scratchpad, then crystallize and lock your commitment.</p>

    <div class="card">
      <div class="row space-between">
        <h2>${activeDraft ? `Editing Draft #${activeDraft.entry_id}` : "New Entry"}</h2>
        ${
          drafts.length
            ? `<select id="draft-picker" style="width:auto; min-height:36px;">
                <option value="">Switch draft (${drafts.length})...</option>
                ${drafts
                  .map(
                    (d) =>
                      `<option value="${d.entry_id}" ${
                        activeDraft?.entry_id === d.entry_id ? "selected" : ""
                      }>#${d.entry_id} ${esc(d.statement.slice(0, 32))}</option>`
                  )
                  .join("")}
              </select>`
            : ""
        }
      </div>

      <div class="grid-2">
        <div>
          <label for="f-type">Type</label>
          <select id="f-type" ${activeDraft ? "disabled" : ""}>
            <option value="prediction" ${entryType === "prediction" ? "selected" : ""}>Prediction</option>
            <option value="decision" ${entryType === "decision" ? "selected" : ""}>Decision</option>
            <option value="habit" ${entryType === "habit" ? "selected" : ""}>Habit (If–Then)</option>
          </select>
        </div>
        <div>
          <label for="f-domain">Domain (optional)</label>
          <input type="text" id="f-domain" placeholder="work, finance, health, tech" value="${esc(activeDraft?.domain ?? draftBuf.domain ?? "")}" />
        </div>
      </div>

      <label for="f-statement">Statement</label>
      <textarea id="f-statement" placeholder="State the prediction, decision, or habit clearly...">${esc(activeDraft?.statement ?? draftBuf.statement ?? "")}</textarea>

      <div id="pred-dec-fields">
        <label for="f-resolution">Resolution Criteria (what counts as true/false?)</label>
        <input type="text" id="f-resolution" placeholder="e.g., By Mar 1, metric X reaches >= Y" value="${esc(activeDraft?.resolution_criteria ?? draftBuf.resolution_criteria ?? "")}" />

        <div class="grid-2">
          <div>
            <label for="f-base">Outside-View Base Rate: <span id="base-val">${Math.round((activeDraft?.base_rate ?? draftBuf.base_rate ?? 0.5) * 100)}%</span></label>
            <input type="range" id="f-base" min="0" max="1" step="0.01" value="${activeDraft?.base_rate ?? draftBuf.base_rate ?? 0.5}" />
          </div>
          <div>
            <label for="f-conf">Initial Confidence: <span id="conf-val">${Math.round((activeDraft?.initial_confidence ?? draftBuf.initial_confidence ?? 0.6) * 100)}%</span></label>
            <input type="range" id="f-conf" min="0" max="1" step="0.01" value="${activeDraft?.initial_confidence ?? draftBuf.initial_confidence ?? 0.6}" />
          </div>
        </div>

        <label for="f-premortem">Premortem — Imagine it already failed badly. Why?</label>
        <textarea id="f-premortem" placeholder="1–3 concrete failure chains...">${esc(activeDraft?.premortem_text ?? draftBuf.premortem_text ?? "")}</textarea>

        <div class="grid-2">
          <div>
            <label for="f-falsify">Falsification Trigger</label>
            <input type="text" id="f-falsify" placeholder="What evidence would prove you wrong?" value="${esc(activeDraft?.falsification_trigger ?? draftBuf.falsification_trigger ?? "")}" />
          </div>
          <div>
            <label for="f-review-date">Review Date</label>
            <input type="date" id="f-review-date" value="${esc(activeDraft?.review_date ?? draftBuf.review_date ?? todayISO(14))}" />
          </div>
        </div>
      </div>

      <div id="habit-fields" class="hidden">
        <div class="grid-2">
          <div>
            <label for="f-cue">If (Cue)</label>
            <input type="text" id="f-cue" placeholder="After morning coffee..." value="${esc(activeDraft?.cue_if ?? draftBuf.cue_if ?? "")}" />
          </div>
          <div>
            <label for="f-action">Then (Action)</label>
            <input type="text" id="f-action" placeholder="Read 10 pages before checking phone" value="${esc(activeDraft?.action_then ?? draftBuf.action_then ?? "")}" />
          </div>
        </div>
      </div>

      ${
        principles.length
          ? `<div style="margin-top:12px;">
              <label>Apply Relevant Principles</label>
              <div class="row">
                ${principles
                  .map(
                    (p) =>
                      `<label style="display:flex;align-items:center;gap:6px;font-weight:400;margin:2px 8px 2px 0;color:var(--text);">
                        <input type="checkbox" class="chk-principle" value="${p.principle_id}" />
                        <span>${esc(p.principle_text)}</span>
                      </label>`
                  )
                  .join("")}
              </div>
            </div>`
          : ""
      }

      <div class="row" style="margin-top:16px;">
        <button class="btn" id="btn-save-draft">${activeDraft ? "Update Draft" : "Save Draft"}</button>
        <button class="btn btn-primary" id="btn-commit">Commit &amp; Lock</button>
        ${activeDraft ? `<button class="btn" id="btn-new-blank">Start Fresh</button>` : ""}
        ${activeDraft ? `<button class="btn btn-danger" id="btn-delete-draft">Delete Draft</button>` : ""}
      </div>
    </div>

    ${
      activeDraft
        ? `
      <div class="card">
        <h2>Self / Critic Scratchpad (Monologue Mode)</h2>
        <p class="subtitle">Enter sends as <b>Self</b>. Ctrl+Enter sends as <b>Critic</b>. Click any bubble to flip speaker.</p>
        <div class="chat-box" id="chat-box">
          ${
            activeDraft.thought_messages.length
              ? activeDraft.thought_messages
                  .map(
                    (m) => `
                <div class="msg ${m.role}" data-mid="${m.message_id}">
                  <div class="msg-meta">
                    <span>${m.role === "self" ? "Self" : "Critic"}</span>
                    <span class="del-msg" data-del="${m.message_id}" title="Delete">&times;</span>
                  </div>
                  <div>${esc(m.text)}</div>
                </div>`
                  )
                  .join("")
              : `<div class="muted" style="text-align:center;padding:18px;">No thoughts yet. Argue both sides before locking.</div>`
          }
        </div>
        <textarea id="msg-input" placeholder="Write a thought or counterargument..."></textarea>
        <div class="row" style="margin-top:8px;">
          <button class="btn btn-ok btn-sm" id="btn-send-self">Send as Self</button>
          <button class="btn btn-primary btn-sm" id="btn-send-critic">Send as Critic</button>
        </div>
      </div>`
        : ""
    }
  `;

  const typeEl = document.getElementById("f-type");
  const predFields = document.getElementById("pred-dec-fields");
  const habitFields = document.getElementById("habit-fields");
  const syncTypeUI = () => {
    const isHabit = typeEl.value === "habit";
    predFields.classList.toggle("hidden", isHabit);
    habitFields.classList.toggle("hidden", !isHabit);
  };
  syncTypeUI();
  typeEl.addEventListener("change", () => {
    syncTypeUI();
    saveLocalBuffer();
  });

  const baseEl = document.getElementById("f-base");
  const confEl = document.getElementById("f-conf");
  baseEl.addEventListener("input", () => {
    document.getElementById("base-val").textContent = `${Math.round(baseEl.value * 100)}%`;
    saveLocalBuffer();
  });
  confEl.addEventListener("input", () => {
    document.getElementById("conf-val").textContent = `${Math.round(confEl.value * 100)}%`;
    saveLocalBuffer();
  });

  function collectPayload() {
    const t = typeEl.value;
    return {
      entry_type: t,
      domain: document.getElementById("f-domain").value || null,
      statement: document.getElementById("f-statement").value,
      resolution_criteria: t === "habit" ? null : document.getElementById("f-resolution").value || null,
      base_rate: t === "habit" ? null : Number(baseEl.value),
      initial_confidence: t === "habit" ? null : Number(confEl.value),
      premortem_text: t === "habit" ? null : document.getElementById("f-premortem").value || null,
      falsification_trigger: t === "habit" ? null : document.getElementById("f-falsify").value || null,
      review_date: t === "habit" ? null : document.getElementById("f-review-date").value || null,
      cue_if: t === "habit" ? document.getElementById("f-cue").value || null : null,
      action_then: t === "habit" ? document.getElementById("f-action").value || null : null,
    };
  }

  function selectedPrincipleIds() {
    return Array.from(document.querySelectorAll(".chk-principle:checked")).map((c) => Number(c.value));
  }

  function saveLocalBuffer() {
    if (!activeDraft) {
      localStorage.setItem("judgment_form_draft", JSON.stringify(collectPayload()));
    }
  }
  ["f-domain", "f-statement", "f-resolution", "f-premortem", "f-falsify", "f-review-date", "f-cue", "f-action"].forEach((id) => {
    document.getElementById(id)?.addEventListener("input", saveLocalBuffer);
  });

  document.getElementById("draft-picker")?.addEventListener("change", (e) => {
    const val = Number(e.target.value);
    if (val) {
      state.activeDraftId = val;
      localStorage.setItem("judgment_active_draft_id", String(val));
      renderThink();
    }
  });

  document.getElementById("btn-new-blank")?.addEventListener("click", () => {
    state.activeDraftId = null;
    localStorage.removeItem("judgment_active_draft_id");
    localStorage.removeItem("judgment_form_draft");
    renderThink();
  });

  document.getElementById("btn-delete-draft")?.addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      if (!confirm(`Delete draft #${activeDraft.entry_id}? This cannot be undone.`)) return;
      await api(`/api/entries/${activeDraft.entry_id}`, { method: "DELETE" });
      state.activeDraftId = null;
      localStorage.removeItem("judgment_active_draft_id");
      localStorage.removeItem("judgment_form_draft");
      toast("Draft deleted");
      renderThink();
    })
  );

  document.getElementById("btn-save-draft").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      const payload = collectPayload();
      let res;
      if (activeDraft) {
        const { entry_type, ...patch } = payload;
        res = await api(`/api/entries/${activeDraft.entry_id}`, {
          method: "PATCH",
          body: JSON.stringify(patch),
        });
      } else {
        res = await api("/api/entries", {
          method: "POST",
          body: JSON.stringify({ ...payload, commit_now: false }),
        });
        localStorage.removeItem("judgment_form_draft");
      }
      for (const pid of selectedPrincipleIds()) {
        await api(`/api/entries/${res.entry_id}/principles/${pid}`, { method: "POST" });
      }
      state.activeDraftId = res.entry_id;
      localStorage.setItem("judgment_active_draft_id", String(res.entry_id));
      toast("Draft saved");
      renderThink();
    })
  );

  document.getElementById("btn-commit").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      const payload = collectPayload();
      let eid;
      if (activeDraft) {
        const { entry_type, ...patch } = payload;
        await api(`/api/entries/${activeDraft.entry_id}`, {
          method: "PATCH",
          body: JSON.stringify(patch),
        });
        await api(`/api/entries/${activeDraft.entry_id}/commit`, { method: "POST" });
        eid = activeDraft.entry_id;
      } else {
        const created = await api("/api/entries", {
          method: "POST",
          body: JSON.stringify({ ...payload, commit_now: true }),
        });
        eid = created.entry_id;
      }
      for (const pid of selectedPrincipleIds()) {
        await api(`/api/entries/${eid}/principles/${pid}`, { method: "POST" });
      }
      state.activeDraftId = null;
      localStorage.removeItem("judgment_active_draft_id");
      localStorage.removeItem("judgment_form_draft");
      toast("Committed & locked");
      setTab(payload.entry_type === "habit" ? "habits" : "due");
    })
  );

  if (activeDraft) {
    const msgInput = document.getElementById("msg-input");
    const sendMsg = async (role, btn) => {
      const text = msgInput.value.trim();
      if (!text) return;
      const run = async () => {
        await api(`/api/entries/${activeDraft.entry_id}/messages`, {
          method: "POST",
          body: JSON.stringify({ role, text }),
        });
        renderThink();
      };
      if (btn) await withBusy(btn, run);
      else try { await run(); } catch (err) { toast(err.message, true); }
    };
    document.getElementById("btn-send-self").addEventListener("click", (e) => sendMsg("self", e.currentTarget));
    document.getElementById("btn-send-critic").addEventListener("click", (e) => sendMsg("critic", e.currentTarget));
    msgInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        sendMsg(e.ctrlKey || e.metaKey ? "critic" : "self");
      }
    });
    document.querySelectorAll(".msg").forEach((el) => {
      el.addEventListener("click", async (e) => {
        try {
          if (e.target.dataset.del) {
            e.stopPropagation();
            await api(`/api/messages/${e.target.dataset.del}`, { method: "DELETE" });
            renderThink();
            return;
          }
          await api(`/api/messages/${el.dataset.mid}/toggle`, { method: "POST" });
          renderThink();
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
    const chatBox = document.getElementById("chat-box");
    chatBox.scrollTop = chatBox.scrollHeight;
  }
}

// ---------------- DUE & OPEN ----------------

async function renderDue() {
  const open = await api("/api/entries?status=open");
  const items = open.filter((e) => e.entry_type !== "habit");
  const today = todayISO();

  root.innerHTML = `
    <h1>Due &amp; Open</h1>
    <p class="subtitle">Sorted by earliest review date. Core commitments are locked—append updates, amendments, or submit your final review.</p>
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
                ${overdue ? `<span class="badge" style="color:var(--danger);border-color:var(--danger);">DUE</span>` : ""}
                ${e.domain ? `<span class="badge">${esc(e.domain)}</span>` : ""}
              </div>
              <span class="muted">Review: ${esc(e.review_date || "—")}</span>
            </div>
            <h2 style="margin-top:10px;">${esc(e.statement)}</h2>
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
        : `<div class="card muted">No open predictions or decisions. Start one in Think / New.</div>`
    }
  `;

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
        renderDue();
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
        renderDue();
      })
    );
    card.querySelector(".btn-rev")?.addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        await api(`/api/entries/${eid}/review`, {
          method: "POST",
          body: JSON.stringify({
            resolution: card.querySelector(".rev-res").value || null,
            subjective_outcome: card.querySelector(".rev-out").value || null,
            process_quality: Number(card.querySelector(".rev-pq").value),
            surprise_level: Number(card.querySelector(".rev-surp").value),
            actual_result: card.querySelector(".rev-actual").value || null,
          }),
        });
        toast("Review saved");
        renderDue();
      })
    );
    card.querySelector(".btn-arch")?.addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        const reason = prompt("Reason for archiving (optional):") || null;
        await api(`/api/entries/${eid}/archive`, {
          method: "POST",
          body: JSON.stringify({ reason }),
        });
        toast("Entry archived");
        renderDue();
      })
    );
  });
}

// ---------------- HISTORY (REVIEWED & ARCHIVED) ----------------

async function renderHistory() {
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
    renderHistory();
  });
  let st;
  document.getElementById("h-search").addEventListener("input", (e) => {
    clearTimeout(st);
    st = setTimeout(() => {
      state.historySearch = e.target.value;
      renderHistory();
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

// ---------------- HABITS ----------------

async function renderHabits() {
  const today = todayISO();
  const habits = await api(`/api/entries?entry_type=habit&today=${today}`);

  root.innerHTML = `
    <h1>Habits</h1>
    <p class="subtitle">Implementation intentions (If–Then) tracked by calendar-day adherence &amp; streaks.</p>
    ${
      habits.length
        ? habits
            .map((h) => {
              const logs = h.habit_logs || [];
              const st = h.habit_stats || { done_last_7: 0, done_last_30: 0, current_streak: 0 };
              const todayLog = logs.find((l) => l.log_date === today);
              return `
                <div class="card" data-habit="${h.entry_id}">
                  <div class="row space-between">
                    <h2>${esc(h.statement)}</h2>
                    <span class="badge habit">🔥 ${st.current_streak}d streak · ${st.done_last_7}/7 · ${st.done_last_30}/30</span>
                  </div>
                  <p class="muted">If <b>${esc(h.cue_if || "—")}</b>, then <b>${esc(h.action_then || "—")}</b></p>
                  <div class="row" style="margin-top:10px;">
                    <button class="btn btn-sm ${todayLog?.completed === 1 ? "btn-ok" : ""} btn-done">Done Today</button>
                    <button class="btn btn-sm ${todayLog?.completed === 0 ? "btn-danger" : ""} btn-miss">Missed</button>
                    <input type="date" class="backfill-date" value="${todayISO(-1)}" style="width:auto;min-height:36px;" />
                    <button class="btn btn-sm btn-backfill">Log Past Day Done</button>
                  </div>
                </div>`;
            })
            .join("")
        : `<div class="card muted">No habits yet. Create one in Think / New with type "Habit (If–Then)".</div>`
    }
  `;

  root.querySelectorAll(".card[data-habit]").forEach((card) => {
    const eid = Number(card.dataset.habit);
    card.querySelector(".btn-done").addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        await api(`/api/entries/${eid}/habit-logs`, {
          method: "POST",
          body: JSON.stringify({ log_date: today, completed: true }),
        });
        toast("Logged done");
        renderHabits();
      })
    );
    card.querySelector(".btn-miss").addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        await api(`/api/entries/${eid}/habit-logs`, {
          method: "POST",
          body: JSON.stringify({ log_date: today, completed: false }),
        });
        toast("Logged miss");
        renderHabits();
      })
    );
    card.querySelector(".btn-backfill").addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        const dt = card.querySelector(".backfill-date").value;
        await api(`/api/entries/${eid}/habit-logs`, {
          method: "POST",
          body: JSON.stringify({ log_date: dt, completed: true }),
        });
        toast(`Logged ${dt}`);
        renderHabits();
      })
    );
  });
}

// ---------------- ANALYTICS ----------------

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

async function renderAnalytics() {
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
      renderAnalytics();
    }, 300);
  });
}

// ---------------- PRINCIPLES, EXPORT & RESET ----------------

async function renderPrinciples() {
  const principles = await api("/api/principles");
  root.innerHTML = `
    <h1>Rules &amp; Data</h1>
    <p class="subtitle">Reusable judgment rules, local-first backups, export, and safe reset.</p>

    <div class="card">
      <h2>Add Principle</h2>
      <label for="p-text">Principle</label>
      <input type="text" id="p-text" placeholder="e.g., Always check base rates before estimating schedule." />
      <label for="p-domain">Domain (optional)</label>
      <input type="text" id="p-domain" placeholder="work, finance..." />
      <button class="btn btn-primary btn-sm" id="btn-add-principle" style="margin-top:10px;">Save Principle</button>
    </div>

    <div class="card">
      <h2>Saved Principles (${principles.length})</h2>
      ${
        principles.length
          ? principles
              .map(
                (p) => `
            <div class="row space-between" style="padding:8px 0;border-bottom:1px solid var(--border);" data-pid="${p.principle_id}">
              <div>
                <b>${esc(p.principle_text)}</b>
                <div class="muted">${p.domain ? esc(p.domain) + " · " : ""}Applied ${p.times_applied}x</div>
              </div>
              <div class="row">
                <button class="btn btn-sm btn-edit-p">Edit</button>
                <button class="btn btn-sm btn-danger btn-del-p">Delete</button>
              </div>
            </div>`
              )
              .join("")
          : `<p class="muted">No principles yet.</p>`
      }
    </div>

    <div class="card">
      <h2>Local-First Backups &amp; Export</h2>
      <div class="row">
        <button class="btn btn-sm" id="btn-backup">Create SQLite Backup</button>
        <button class="btn btn-sm" id="btn-export-md">Download Markdown</button>
        <button class="btn btn-sm" id="btn-export-json">Download JSON</button>
        <button class="btn btn-sm" id="btn-clear-pin">Clear Saved PIN</button>
      </div>
    </div>

    <div class="card" style="border-color:var(--danger);">
      <h2 style="color:var(--danger);">Reset All &amp; Start Fresh</h2>
      <p class="muted">Automatically creates a permanent backup in <code>backups/app_reset_*.db</code>, then resets the active database to empty.</p>
      <button class="btn btn-danger btn-sm" id="btn-reset-all">Reset All Data</button>
    </div>
  `;

  document.getElementById("btn-add-principle").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      await api("/api/principles", {
        method: "POST",
        body: JSON.stringify({
          principle_text: document.getElementById("p-text").value,
          domain: document.getElementById("p-domain").value || null,
        }),
      });
      toast("Principle saved");
      renderPrinciples();
    })
  );

  root.querySelectorAll("[data-pid]").forEach((row) => {
    const pid = Number(row.dataset.pid);
    row.querySelector(".btn-edit-p").addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        const nextText = prompt("Edit principle text:");
        if (!nextText) return;
        await api(`/api/principles/${pid}`, {
          method: "PATCH",
          body: JSON.stringify({ principle_text: nextText }),
        });
        toast("Principle updated");
        renderPrinciples();
      })
    );
    row.querySelector(".btn-del-p").addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        if (!confirm("Delete this principle?")) return;
        await api(`/api/principles/${pid}`, { method: "DELETE" });
        toast("Principle deleted");
        renderPrinciples();
      })
    );
  });

  document.getElementById("btn-backup").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      const res = await api("/api/backup", { method: "POST" });
      toast(res.backup_path ? "Backup created" : "No database yet");
    })
  );

  document.getElementById("btn-export-md").addEventListener("click", () =>
    downloadExport("/api/export/markdown", "judgment_archive.md")
  );
  document.getElementById("btn-export-json").addEventListener("click", () =>
    downloadExport("/api/export/json", "judgment_archive.json")
  );
  document.getElementById("btn-clear-pin").addEventListener("click", () => {
    localStorage.removeItem("judgment_pin");
    toast("Saved PIN cleared");
  });

  document.getElementById("btn-reset-all").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      const confirmText = prompt('Type RESET to back up and wipe all entries:');
      if (confirmText !== "RESET") {
        toast("Reset cancelled");
        return;
      }
      await api("/api/reset", {
        method: "POST",
        body: JSON.stringify({ confirm: "RESET" }),
      });
      state.activeDraftId = null;
      localStorage.removeItem("judgment_active_draft_id");
      localStorage.removeItem("judgment_form_draft");
      toast("Backup saved & database reset");
      setTab("think");
    })
  );
}

// ---------------- Boot ----------------

(async function boot() {
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  try {
    state.meta = await api("/api/health");
    const dbEl = document.getElementById("db-status");
    if (dbEl) dbEl.textContent = state.meta.db_path.split(/[\\/]/).slice(-2).join("/");
  } catch {}
  render();
})();
