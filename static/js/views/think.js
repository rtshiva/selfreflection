import { api, withBusy } from "../api.js";
import { esc, getSuggestedDomains, setTab, state, toast, todayISO } from "../ui.js";

const CONF_CHIPS = [20, 35, 50, 65, 75, 85, 95];
const DATE_CHIPS = [
  { label: "+1d", days: 1 },
  { label: "+1w", days: 7 },
  { label: "+2w", days: 14 },
  { label: "+1m", days: 30 },
  { label: "+3m", days: 90 },
];

const FALLBACK_PROMPTS = [
  "What is the outside-view base rate for similar cases?",
  "Imagine it is past the review date and this failed badly. Why?",
  "What concrete evidence would prove you wrong?",
  "Would you still choose this if you started fresh today?",
  "Are you overweighting a recent or vivid example?",
];

const TEMPLATES = [
  {
    label: "Schedule bet",
    entry_type: "prediction",
    domain: "work",
    statement: "Project X will ship on or before ",
    resolution_criteria: "Merged/released and usable in production by the review date.",
    confidence: 0.65,
    days: 14,
  },
  {
    label: "Purchase decision",
    entry_type: "decision",
    domain: "finance",
    statement: "Should I buy ",
    resolution_criteria: "Used consistently and worth the cost after 30 days.",
    confidence: 0.65,
    days: 30,
  },
  {
    label: "Daily habit",
    entry_type: "habit",
    domain: "health",
    cue_if: "After morning coffee",
    action_then: "Take a 15-minute walk",
  },
];

export async function renderThink(root) {
  const [principles, drafts, allRecent] = await Promise.all([
    api("/api/principles"),
    api("/api/entries?status=draft"),
    api("/api/entries"),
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

  let draftBuf = {};
  if (!activeDraft) {
    try {
      draftBuf = JSON.parse(localStorage.getItem("judgment_form_draft") || "{}");
      if (!draftBuf || typeof draftBuf !== "object") draftBuf = {};
    } catch {
      draftBuf = {};
      localStorage.removeItem("judgment_form_draft");
    }
  }
  const linkedPrincipleIds = new Set((activeDraft?.principles || []).map((lp) => lp.principle_id));
  const entryType = activeDraft?.entry_type || draftBuf.entry_type || "prediction";
  const currentConf = activeDraft?.initial_confidence ?? draftBuf.initial_confidence ?? null;
  const currentBase = activeDraft?.base_rate ?? draftBuf.base_rate ?? null;
  const currentDate = activeDraft?.review_date ?? draftBuf.review_date ?? todayISO(14);
  const currentDomain = activeDraft?.domain ?? draftBuf.domain ?? "";
  const domains = getSuggestedDomains(allRecent);

  const hasRigorContent = Boolean(
    activeDraft?.resolution_criteria ||
    activeDraft?.premortem_text ||
    activeDraft?.falsification_trigger ||
    draftBuf.resolution_criteria ||
    draftBuf.premortem_text
  );
  const openRigor = state.rigorOpen || hasRigorContent;
  const openScratchpad = state.scratchpadOpen || Boolean(activeDraft?.thought_messages?.length);

  root.innerHTML = `
    <div class="row space-between" style="margin-bottom:4px;">
      <h1>${activeDraft ? `Draft #${activeDraft.entry_id}` : "Quick Capture"}</h1>
      ${
        drafts.length
          ? `<select id="draft-picker" style="width:auto; min-height:36px;">
              <option value="">Drafts (${drafts.length})...</option>
              ${drafts
                .map(
                  (d) =>
                    `<option value="${d.entry_id}" ${
                      activeDraft?.entry_id === d.entry_id ? "selected" : ""
                    }>#${d.entry_id} ${esc(d.statement.slice(0, 28))}</option>`
                )
                .join("")}
            </select>`
          : ""
      }
    </div>
    <p class="subtitle">Capture fast with one-tap chips. Open rigor or the Monologue scratchpad whenever you want to think deeper.</p>

    <div class="card capture-card">
      <!-- Segmented Type Switch -->
      <div class="segmented" role="tablist" aria-label="Entry Type">
        <button type="button" class="seg-btn ${entryType === "prediction" ? "active" : ""}" data-type="prediction" ${activeDraft ? "disabled" : ""}>Prediction</button>
        <button type="button" class="seg-btn ${entryType === "decision" ? "active" : ""}" data-type="decision" ${activeDraft ? "disabled" : ""}>Decision</button>
        <button type="button" class="seg-btn ${entryType === "habit" ? "active" : ""}" data-type="habit" ${activeDraft ? "disabled" : ""}>Habit</button>
      </div>
      <input type="hidden" id="f-type" value="${entryType}" />

      ${
        !activeDraft
          ? `<div class="chip-row" style="margin:0 0 10px;">
              <span class="muted" style="font-size:12px;">Templates:</span>
              ${TEMPLATES.map((t, i) => `<button type="button" class="chip" style="min-height:28px;padding:3px 10px;font-size:12px;" data-tpl="${i}">${esc(t.label)}</button>`).join("")}
            </div>`
          : ""
      }

      <!-- Main Statement -->
      <label for="f-statement" id="lbl-statement" class="sr-only">Statement</label>
      <textarea id="f-statement" class="hero-input" placeholder="${
        entryType === "habit"
          ? "Optional short title (auto-filled from If–Then below)..."
          : entryType === "decision"
          ? "What are you deciding?"
          : "What do you predict will happen?"
      }">${esc(activeDraft?.statement ?? draftBuf.statement ?? "")}</textarea>

      <!-- Prediction / Decision Fast Controls (Outside-View Base Rate ABOVE Confidence) -->
      <div id="pred-dec-fields">
        <div class="field-group">
          <div class="row space-between">
            <label style="margin:0;">Outside-View Base Rate <span class="muted" style="font-weight:400;">(anchor first)</span></label>
            <span class="muted num" id="base-val">${currentBase != null ? Math.round(currentBase * 100) + "%" : "unset"}</span>
          </div>
          <div class="chip-row" id="base-chips">
            ${[10, 25, 50, 70, 85]
              .map(
                (pct) =>
                  `<button type="button" class="chip ${currentBase != null && Math.round(currentBase * 100) === pct ? "active" : ""}" data-base="${pct / 100}">${pct}%</button>`
              )
              .join("")}
          </div>
          <input type="range" id="f-base" min="0" max="1" step="0.01" value="${currentBase ?? 0.5}" data-set="${currentBase != null ? "1" : "0"}" />
        </div>

        <div class="field-group">
          <div class="row space-between">
            <label style="margin:0;">Confidence <span class="muted" style="font-weight:400;">(tap to set)</span></label>
            <span class="chip-readout" id="conf-val">${currentConf != null ? Math.round(currentConf * 100) + "%" : "unset"}</span>
          </div>
          <div class="chip-row" id="conf-chips">
            ${CONF_CHIPS.map(
              (pct) =>
                `<button type="button" class="chip ${currentConf != null && Math.round(currentConf * 100) === pct ? "active" : ""}" data-conf="${pct / 100}">${pct}%</button>`
            ).join("")}
          </div>
          <input type="range" id="f-conf" min="0" max="1" step="0.01" value="${currentConf ?? 0.5}" data-set="${currentConf != null ? "1" : "0"}" />
          <div id="calibration-assist" class="assist-strip hidden"></div>
          <details class="disclosure" style="margin-top:8px;">
            <summary>Decompose probability (Fermi helper)</summary>
            <div class="disclosure-body">
              <div class="grid-2">
                <div>
                  <label>Combine mode</label>
                  <select id="fermi-mode">
                    <option value="and">AND (all must happen)</option>
                    <option value="or">OR (at least one happens)</option>
                    <option value="avg">Average</option>
                  </select>
                </div>
                <div>
                  <label>Sub-event % (comma-separated)</label>
                  <input type="text" id="fermi-vals" placeholder="e.g., 70, 80, 90" />
                </div>
              </div>
              <div class="row space-between" style="margin-top:8px;">
                <span class="muted num" id="fermi-out">Result: —</span>
                <button type="button" class="btn btn-sm" id="btn-fermi-apply">Apply to Confidence</button>
              </div>
            </div>
          </details>
        </div>

        <div class="field-group">
          <div class="row space-between">
            <label style="margin:0;">Review Date</label>
            <span class="muted" id="date-readout">${esc(currentDate)}</span>
          </div>
          <div class="chip-row" id="date-chips">
            ${DATE_CHIPS.map((c) => {
              const iso = todayISO(c.days);
              return `<button type="button" class="chip ${currentDate === iso ? "active" : ""}" data-date="${iso}">${c.label}</button>`;
            }).join("")}
            <input type="date" id="f-review-date" class="chip-date" value="${esc(currentDate)}" aria-label="Custom review date" />
          </div>
        </div>
      </div>

      <!-- Decision-only fields (Options considered & Reversibility) -->
      <div id="decision-fields" class="hidden">
        <label for="f-options">Options Considered <span class="muted" style="font-weight:400;">(list 2+ alternatives)</span></label>
        <input type="text" id="f-options" placeholder="e.g., Build vs. Buy vs. Do nothing" value="${esc(activeDraft?.options_considered ?? draftBuf.options_considered ?? "")}" />
        <div class="field-group">
          <label style="margin:0 0 6px;">Is this decision reversible?</label>
          <div class="chip-row" id="rev-chips">
            <button type="button" class="chip ${(activeDraft?.is_reversible ?? draftBuf.is_reversible) === 1 ? "active" : ""}" data-rev="1">Reversible (2-way door)</button>
            <button type="button" class="chip ${(activeDraft?.is_reversible ?? draftBuf.is_reversible) === 0 ? "active" : ""}" data-rev="0">Irreversible (1-way door)</button>
          </div>
          <input type="hidden" id="f-reversible" value="${activeDraft?.is_reversible ?? draftBuf.is_reversible ?? ""}" />
        </div>
      </div>

      <!-- Habit Fast Controls -->
      <div id="habit-fields" class="hidden">
        <div class="grid-2" style="margin-top:6px;">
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

      <!-- Domain Chips -->
      <div class="field-group">
        <label style="margin:0 0 6px;">Domain <span class="muted" style="font-weight:400;">(optional)</span></label>
        <div class="chip-row" id="domain-chips">
          ${domains
            .map(
              (d) =>
                `<button type="button" class="chip ${currentDomain === d ? "active" : ""}" data-domain="${esc(d)}">${esc(d)}</button>`
            )
            .join("")}
          <input type="text" id="f-domain" class="chip-input" placeholder="+ custom" value="${esc(currentDomain)}" aria-label="Custom domain" />
        </div>
      </div>

      <!-- Progressive Disclosure: Rigor -->
      <details id="rigor-details" class="disclosure" ${openRigor ? "open" : ""}>
        <summary>Add rigor (Criteria, Base Rate, Premortem, Rules)</summary>
        <div class="disclosure-body">
          <div id="rigor-pred-only">
            <label for="f-resolution">Resolution Criteria <span class="muted" style="font-weight:400;">(required to commit a prediction)</span></label>
            <input type="text" id="f-resolution" placeholder="By ${esc(currentDate)}, [observable fact] is true/false" value="${esc(activeDraft?.resolution_criteria ?? draftBuf.resolution_criteria ?? "")}" />
            <div id="criteria-lint" class="muted" style="margin-top:4px;font-size:12px;"></div>

            <label for="f-premortem">Premortem — Assume it failed badly. Why?</label>
            <textarea id="f-premortem" placeholder="1–3 concrete failure chains...">${esc(activeDraft?.premortem_text ?? draftBuf.premortem_text ?? "")}</textarea>

            <label for="f-falsify">Falsification Trigger</label>
            <input type="text" id="f-falsify" placeholder="What evidence would prove you wrong?" value="${esc(activeDraft?.falsification_trigger ?? draftBuf.falsification_trigger ?? "")}" />
          </div>

          ${
            principles.length
              ? `<div style="margin-top:10px;">
                  <label>Apply Relevant Principles <span class="muted" style="font-weight:400;">(matching domain shown first)</span></label>
                  <div class="chip-row" id="principles-list">
                    ${[...principles]
                      .sort((a, b) => {
                        const dm = currentDomain.trim().toLowerCase();
                        const am = dm && (a.domain || "").toLowerCase() === dm ? 0 : 1;
                        const bm = dm && (b.domain || "").toLowerCase() === dm ? 0 : 1;
                        return am - bm;
                      })
                      .map((p) => {
                        const isMatch = currentDomain.trim() && (p.domain || "").toLowerCase() === currentDomain.trim().toLowerCase();
                        return `
                        <label class="chip-check" data-pdomain="${esc((p.domain || "").toLowerCase())}" style="${isMatch ? "border-color:var(--accent);background:var(--accent-soft);" : ""}">
                          <input type="checkbox" class="chk-principle" value="${p.principle_id}" ${linkedPrincipleIds.has(p.principle_id) ? "checked" : ""} />
                          <span>${esc(p.principle_text)}</span>
                        </label>`;
                      })
                      .join("")}
                  </div>
                </div>`
              : `<p class="muted" style="margin-top:8px;">No principles saved yet. Promote learnings in History or add them in Rules &amp; Data.</p>`
          }
        </div>
      </details>

      <!-- Action Bar -->
      <div class="row space-between" style="margin-top:16px;">
        <div class="row">
          <button type="button" class="btn" id="btn-save-draft">${activeDraft ? "Update Draft" : "Save Draft"}</button>
          ${activeDraft ? `<button type="button" class="btn" id="btn-new-blank">Start Fresh</button>` : ""}
          ${activeDraft ? `<button type="button" class="btn btn-danger" id="btn-delete-draft">Delete</button>` : ""}
        </div>
        <button type="button" class="btn btn-primary" id="btn-commit">Commit &amp; Lock</button>
      </div>
    </div>

    <!-- Progressive Disclosure: Always-Available Monologue Scratchpad -->
    <details id="scratchpad-details" class="card disclosure" ${openScratchpad ? "open" : ""}>
      <summary>Think it through first (Self / Critic Scratchpad${activeDraft?.thought_messages?.length ? ` · ${activeDraft.thought_messages.length}` : ""})</summary>
      <div class="disclosure-body">
        <div class="row space-between" style="margin-bottom:8px;">
          <span class="muted"><kbd>Enter</kbd> Self · <kbd>Ctrl+Enter</kbd> Critic · Tap bubble to flip</span>
          <div class="row">
            <button type="button" class="btn btn-sm" id="btn-critic-prompt">Drop Critic Prompt</button>
            <button type="button" class="btn btn-sm" id="btn-ask-llm-critic">Ask Local Critic</button>
          </div>
        </div>
        <div class="chat-box" id="chat-box">
          ${
            activeDraft?.thought_messages?.length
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
              : `<div class="muted" style="text-align:center;padding:18px;">Argue both sides here. Sending your first message auto-creates a draft.</div>`
          }
        </div>
        <textarea id="msg-input" placeholder="Write a thought or counterargument..."></textarea>
        <div class="row" style="margin-top:8px;">
          <button type="button" class="btn btn-ok btn-sm" id="btn-send-self">Send as Self</button>
          <button type="button" class="btn btn-primary btn-sm" id="btn-send-critic">Send as Critic</button>
        </div>
      </div>
    </details>
  `;

  // Wire disclosures so open state persists across re-renders
  const rigorDetails = document.getElementById("rigor-details");
  const scratchDetails = document.getElementById("scratchpad-details");
  rigorDetails.addEventListener("toggle", () => (state.rigorOpen = rigorDetails.open));
  scratchDetails.addEventListener("toggle", () => (state.scratchpadOpen = scratchDetails.open));

  const typeEl = document.getElementById("f-type");
  const stmtEl = document.getElementById("f-statement");
  const predFields = document.getElementById("pred-dec-fields");
  const decisionFields = document.getElementById("decision-fields");
  const habitFields = document.getElementById("habit-fields");
  const rigorPredOnly = document.getElementById("rigor-pred-only");
  const baseEl = document.getElementById("f-base");
  const confEl = document.getElementById("f-conf");
  const dateEl = document.getElementById("f-review-date");
  const domainEl = document.getElementById("f-domain");
  const revEl = document.getElementById("f-reversible");
  const optEl = document.getElementById("f-options");

  const syncTypeUI = () => {
    const t = typeEl.value;
    const isHabit = t === "habit";
    const isDecision = t === "decision";
    predFields.classList.toggle("hidden", isHabit);
    rigorPredOnly.classList.toggle("hidden", isHabit);
    decisionFields.classList.toggle("hidden", !isDecision);
    habitFields.classList.toggle("hidden", !isHabit);
    stmtEl.placeholder = isHabit
      ? "Optional short title (auto-filled from If–Then below)..."
      : isDecision
      ? "What are you deciding?"
      : "What do you predict will happen?";
  };
  syncTypeUI();

  root.querySelectorAll("#rev-chips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const next = revEl.value === chip.dataset.rev ? "" : chip.dataset.rev;
      revEl.value = next;
      root.querySelectorAll("#rev-chips .chip").forEach((c) => c.classList.toggle("active", c.dataset.rev === next));
      if (next === "0") {
        rigorDetails.open = true;
        state.rigorOpen = true;
      }
      saveLocalBuffer();
    });
  });

  // Fermi probability calculator (pure client-side, zero schema bloat)
  const fermiMode = document.getElementById("fermi-mode");
  const fermiVals = document.getElementById("fermi-vals");
  const fermiOut = document.getElementById("fermi-out");
  let fermiComputed = null;
  const computeFermi = () => {
    const nums = (fermiVals?.value || "")
      .split(",")
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n) && n >= 0 && n <= 100)
      .map((n) => n / 100);
    if (!nums.length) {
      fermiComputed = null;
      if (fermiOut) fermiOut.textContent = "Result: —";
      return;
    }
    const mode = fermiMode.value;
    let res;
    if (mode === "and") res = nums.reduce((a, b) => a * b, 1);
    else if (mode === "or") res = 1 - nums.reduce((a, b) => a * (1 - b), 1);
    else res = nums.reduce((a, b) => a + b, 0) / nums.length;
    fermiComputed = Math.max(0, Math.min(1, Math.round(res * 100) / 100));
    fermiOut.textContent = `Result: ${Math.round(fermiComputed * 100)}%`;
  };
  fermiMode?.addEventListener("change", computeFermi);
  fermiVals?.addEventListener("input", computeFermi);
  document.getElementById("btn-fermi-apply")?.addEventListener("click", () => {
    if (fermiComputed == null) {
      toast("Enter comma-separated percentages (0–100)", true);
      return;
    }
    confEl.value = String(fermiComputed);
    confEl.dataset.set = "1";
    syncConfChips();
    saveLocalBuffer();
    toast(`Confidence set to ${Math.round(fermiComputed * 100)}%`);
  });

  root.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (activeDraft) return;
      root.querySelectorAll(".seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      typeEl.value = btn.dataset.type;
      syncTypeUI();
      saveLocalBuffer();
    });
  });

  const checkConditionalRigor = () => {
    if (typeEl.value === "habit") return;
    const confSet = confEl.dataset.set === "1";
    const baseSet = baseEl.dataset.set === "1";
    const c = Number(confEl.value);
    const b = Number(baseEl.value);
    const extreme = confSet && (c >= 0.8 || c <= 0.2);
    const bigJump = confSet && baseSet && Math.abs(c - b) >= 0.25;
    if (extreme || bigJump) {
      rigorDetails.open = true;
      state.rigorOpen = true;
    }
  };

  const syncConfChips = () => {
    const isSet = confEl.dataset.set === "1";
    const pct = Math.round(Number(confEl.value) * 100);
    document.getElementById("conf-val").textContent = isSet ? `${pct}%` : "unset";
    root.querySelectorAll("#conf-chips .chip").forEach((c) => {
      c.classList.toggle("active", isSet && Math.round(Number(c.dataset.conf) * 100) === pct);
    });
    checkConditionalRigor();
    scheduleAssistRefresh();
  };
  confEl.addEventListener("input", () => {
    confEl.dataset.set = "1";
    syncConfChips();
    saveLocalBuffer();
  });
  root.querySelectorAll("#conf-chips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      confEl.value = chip.dataset.conf;
      confEl.dataset.set = "1";
      syncConfChips();
      saveLocalBuffer();
    });
  });

  const syncBaseChips = () => {
    const isSet = baseEl.dataset.set === "1";
    const pct = Math.round(Number(baseEl.value) * 100);
    document.getElementById("base-val").textContent = isSet ? `${pct}%` : "unset";
    root.querySelectorAll("#base-chips .chip").forEach((c) => {
      c.classList.toggle("active", isSet && Math.round(Number(c.dataset.base) * 100) === pct);
    });
    checkConditionalRigor();
  };
  baseEl.addEventListener("input", () => {
    baseEl.dataset.set = "1";
    syncBaseChips();
    saveLocalBuffer();
  });
  root.querySelectorAll("#base-chips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      baseEl.value = chip.dataset.base;
      baseEl.dataset.set = "1";
      syncBaseChips();
      saveLocalBuffer();
    });
  });

  // Deterministic resolution-criteria linter (zero LLM)
  const VAGUE_RE = /\b(soon|better|worse|maybe|likely|mostly|improve|good|bad|some|many|enough|eventually)\b/i;
  const MEASURABLE_RE = /(\d|>=|<=|>|<|%|by\s+\w+|yes\/no|merged|released|shipped|completed)/i;
  const resLintEl = document.getElementById("criteria-lint");
  const resInputEl = document.getElementById("f-resolution");
  const runCriteriaLint = () => {
    if (!resLintEl || !resInputEl) return;
    const text = resInputEl.value.trim();
    if (!text) {
      resLintEl.textContent = "";
      return;
    }
    const hints = [];
    const vague = text.match(VAGUE_RE);
    if (vague) hints.push(`Avoid vague word "${vague[0]}"`);
    if (!MEASURABLE_RE.test(text)) hints.push("Add a number, threshold, or deadline");
    resLintEl.style.color = hints.length ? "var(--warn)" : "var(--ok)";
    resLintEl.textContent = hints.length ? `Tip: ${hints.join(" · ")}` : "Clear & verifiable";
  };
  resInputEl?.addEventListener("input", runCriteriaLint);
  runCriteriaLint();

  // Live statistical calibration nudges (read-only, strictly assistive)
  let assistTimer;
  const assistEl = document.getElementById("calibration-assist");
  const refreshAssist = async () => {
    if (!assistEl || typeEl.value === "habit") {
      assistEl?.classList.add("hidden");
      return;
    }
    try {
      const qs = new URLSearchParams({ entry_type: typeEl.value });
      if (confEl.dataset.set === "1") qs.set("confidence", String(confEl.value));
      if (domainEl.value.trim()) qs.set("domain", domainEl.value.trim());
      const info = await api(`/api/analytics/assist?${qs.toString()}`);
      if (!info.sufficient_data) {
        assistEl.innerHTML = `<span class="muted">Calibration nudges unlock after ${info.min_samples} scored predictions (${info.sample_count}/${info.min_samples} so far).</span>`;
        assistEl.classList.remove("hidden");
        return;
      }
      const twin = info.twin;
      const twinBlock = twin?.available
        ? `<div class="assist-row" style="padding:6px 0;border-bottom:1px solid var(--border);margin-bottom:4px;">
            <span><b>Your Gut:</b> ${Math.round(twin.gut_confidence * 100)}% &nbsp;·&nbsp; <b>Calibrated Twin:</b> ${Math.round(twin.twin_confidence * 100)}% <span class="muted">(${esc(twin.scope_label)})</span></span>
            <button type="button" class="chip assist-apply-conf" data-val="${twin.twin_confidence}">Use Twin ${Math.round(twin.twin_confidence * 100)}%</button>
          </div>`
        : twin && !twin.available && twin.gut_confidence != null
        ? `<div class="muted" style="font-size:12px;">Calibrated Twin unlocks at ${twin.min_samples} scored predictions (${twin.overall_count}/${twin.min_samples}).</div>`
        : "";
      assistEl.innerHTML = `
        <div class="assist-title">Your Calibration Evidence <span class="muted num">(${esc(info.scope)}, n=${info.sample_count})</span></div>
        ${twinBlock}
        ${info.nudges
          .map(
            (n) => `
          <div class="assist-row">
            <span>${esc(n.message)}</span>
            ${
              n.suggested_base_rate != null
                ? `<button type="button" class="chip assist-apply-base" data-val="${n.suggested_base_rate}">Use ${Math.round(n.suggested_base_rate * 100)}% base rate</button>`
                : ""
            }
            ${
              n.suggested_confidence != null
                ? `<button type="button" class="chip assist-apply-conf" data-val="${n.suggested_confidence}">Try ${Math.round(n.suggested_confidence * 100)}%</button>`
                : ""
            }
          </div>`
          )
          .join("")}
      `;
      assistEl.classList.remove("hidden");
      assistEl.querySelectorAll(".assist-apply-base").forEach((b) => {
        b.addEventListener("click", () => {
          baseEl.value = b.dataset.val;
          baseEl.dataset.set = "1";
          syncBaseChips();
          saveLocalBuffer();
          toast(`Base rate set to ${Math.round(Number(b.dataset.val) * 100)}%`);
        });
      });
      assistEl.querySelectorAll(".assist-apply-conf").forEach((b) => {
        b.addEventListener("click", () => {
          confEl.value = b.dataset.val;
          confEl.dataset.set = "1";
          syncConfChips();
          saveLocalBuffer();
        });
      });
    } catch {
      assistEl.classList.add("hidden");
    }
  };
  const scheduleAssistRefresh = () => {
    clearTimeout(assistTimer);
    assistTimer = setTimeout(refreshAssist, 220);
  };
  scheduleAssistRefresh();

  baseEl.addEventListener("input", () => {
    document.getElementById("base-val").textContent = `${Math.round(Number(baseEl.value) * 100)}%`;
    saveLocalBuffer();
  });

  const syncDateChips = () => {
    const v = dateEl.value;
    document.getElementById("date-readout").textContent = v || "—";
    root.querySelectorAll("#date-chips .chip").forEach((c) => {
      c.classList.toggle("active", c.dataset.date === v);
    });
    const resEl = document.getElementById("f-resolution");
    if (resEl && !resEl.value && v) {
      resEl.placeholder = `By ${v}, [observable fact] is true/false`;
    }
  };
  dateEl.addEventListener("input", () => {
    syncDateChips();
    saveLocalBuffer();
  });
  root.querySelectorAll("#date-chips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      dateEl.value = chip.dataset.date;
      syncDateChips();
      saveLocalBuffer();
    });
  });

  const syncDomainChips = () => {
    const val = domainEl.value.trim();
    root.querySelectorAll("#domain-chips .chip").forEach((c) => {
      c.classList.toggle("active", c.dataset.domain === val);
    });
  };
  domainEl.addEventListener("input", () => {
    syncDomainChips();
    saveLocalBuffer();
    scheduleAssistRefresh();
  });
  root.querySelectorAll("#domain-chips .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const next = domainEl.value.trim() === chip.dataset.domain ? "" : chip.dataset.domain;
      domainEl.value = next;
      syncDomainChips();
      saveLocalBuffer();
      scheduleAssistRefresh();
    });
  });

  function collectPayload() {
    const t = typeEl.value;
    const cue = document.getElementById("f-cue")?.value.trim() || "";
    const action = document.getElementById("f-action")?.value.trim() || "";
    let statement = stmtEl.value.trim();
    if (t === "habit" && !statement && cue && action) {
      statement = `If ${cue}, then ${action}`;
    }
    return {
      entry_type: t,
      domain: domainEl.value.trim() || null,
      statement,
      resolution_criteria: t === "habit" ? null : document.getElementById("f-resolution")?.value.trim() || null,
      base_rate: t === "habit" || baseEl.dataset.set !== "1" ? null : Number(baseEl.value),
      initial_confidence: t === "habit" || confEl.dataset.set !== "1" ? null : Number(confEl.value),
      premortem_text: t === "habit" ? null : document.getElementById("f-premortem")?.value.trim() || null,
      falsification_trigger: t === "habit" ? null : document.getElementById("f-falsify")?.value.trim() || null,
      review_date: t === "habit" ? null : dateEl.value || null,
      cue_if: t === "habit" ? cue || null : null,
      action_then: t === "habit" ? action || null : null,
      options_considered: t === "decision" ? optEl?.value.trim() || null : null,
      is_reversible: t === "decision" && revEl?.value !== "" ? Number(revEl.value) : null,
    };
  }

  function selectedPrincipleIds() {
    return Array.from(document.querySelectorAll(".chk-principle:checked")).map((c) => Number(c.value));
  }

  function saveLocalBuffer() {
    if (activeDraft) return;
    // Merge into existing buffer so switching to Habit doesn't wipe Prediction/Decision fields
    let prev = {};
    try {
      prev = JSON.parse(localStorage.getItem("judgment_form_draft") || "{}");
      if (!prev || typeof prev !== "object") prev = {};
    } catch {
      prev = {};
    }
    const cur = collectPayload();
    const merged = { ...prev, entry_type: cur.entry_type, domain: cur.domain, statement: cur.statement };
    if (cur.entry_type === "habit") {
      merged.cue_if = cur.cue_if;
      merged.action_then = cur.action_then;
    } else {
      merged.resolution_criteria = cur.resolution_criteria;
      merged.base_rate = cur.base_rate;
      merged.initial_confidence = cur.initial_confidence;
      merged.premortem_text = cur.premortem_text;
      merged.falsification_trigger = cur.falsification_trigger;
      merged.review_date = cur.review_date;
      if (cur.entry_type === "decision") {
        merged.options_considered = cur.options_considered;
        merged.is_reversible = cur.is_reversible;
      }
    }
    localStorage.setItem("judgment_form_draft", JSON.stringify(merged));
  }
  ["f-statement", "f-resolution", "f-premortem", "f-falsify", "f-cue", "f-action", "f-options"].forEach((id) => {
    document.getElementById(id)?.addEventListener("input", saveLocalBuffer);
  });

  async function ensureDraftId(fallbackStatement = "Untitled thought") {
    if (activeDraft) return activeDraft.entry_id;
    const payload = collectPayload();
    if (!payload.statement) payload.statement = fallbackStatement;
    const created = await api("/api/entries", {
      method: "POST",
      body: JSON.stringify({ ...payload, commit_now: false }),
    });
    localStorage.removeItem("judgment_form_draft");
    state.activeDraftId = created.entry_id;
    localStorage.setItem("judgment_active_draft_id", String(created.entry_id));
    activeDraft = created;
    return created.entry_id;
  }

  document.getElementById("draft-picker")?.addEventListener("change", (e) => {
    const val = Number(e.target.value);
    if (val) {
      state.activeDraftId = val;
      localStorage.setItem("judgment_active_draft_id", String(val));
      renderThink(root);
    }
  });

  document.getElementById("btn-new-blank")?.addEventListener("click", () => {
    state.activeDraftId = null;
    state.rigorOpen = false;
    state.scratchpadOpen = false;
    localStorage.removeItem("judgment_active_draft_id");
    localStorage.removeItem("judgment_form_draft");
    renderThink(root);
  });

  document.getElementById("btn-delete-draft")?.addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      if (!confirm(`Delete draft #${activeDraft.entry_id}? This cannot be undone.`)) return;
      await api(`/api/entries/${activeDraft.entry_id}`, { method: "DELETE" });
      state.activeDraftId = null;
      localStorage.removeItem("judgment_active_draft_id");
      localStorage.removeItem("judgment_form_draft");
      toast("Draft deleted");
      renderThink(root);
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
      const selectedIds = new Set(selectedPrincipleIds());
      for (const pid of selectedIds) {
        await api(`/api/entries/${res.entry_id}/principles/${pid}`, { method: "POST" });
      }
      if (activeDraft) {
        for (const oldPid of linkedPrincipleIds) {
          if (!selectedIds.has(oldPid)) {
            await api(`/api/entries/${res.entry_id}/principles/${oldPid}`, { method: "DELETE" });
          }
        }
      }
      state.activeDraftId = res.entry_id;
      localStorage.setItem("judgment_active_draft_id", String(res.entry_id));
      toast("Draft saved");
      renderThink(root);
    })
  );

  document.getElementById("btn-commit").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      const payload = collectPayload();
      if (payload.entry_type === "habit") {
        if (!payload.cue_if || !payload.action_then) {
          const target = !payload.cue_if ? document.getElementById("f-cue") : document.getElementById("f-action");
          target?.focus();
          target?.classList.add("pulse-warn");
          setTimeout(() => target?.classList.remove("pulse-warn"), 900);
          toast("Fill both 'If (Cue)' and 'Then (Action)' for a habit", true);
          return;
        }
      }
      if (!payload.statement) {
        stmtEl.focus();
        stmtEl.classList.add("pulse-warn");
        setTimeout(() => stmtEl.classList.remove("pulse-warn"), 900);
        toast("Enter a statement first", true);
        return;
      }
      if (payload.entry_type !== "habit" && payload.initial_confidence == null) {
        toast("Pick a confidence level before committing", true);
        return;
      }
      if (payload.entry_type === "prediction" && !payload.resolution_criteria) {
        rigorDetails.open = true;
        state.rigorOpen = true;
        const resEl = document.getElementById("f-resolution");
        resEl?.focus();
        resEl?.classList.add("pulse-warn");
        setTimeout(() => resEl?.classList.remove("pulse-warn"), 900);
        toast("Add resolution criteria to lock this prediction", true);
        return;
      }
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
      const selectedIds = new Set(selectedPrincipleIds());
      for (const pid of selectedIds) {
        await api(`/api/entries/${eid}/principles/${pid}`, { method: "POST" });
      }
      if (activeDraft) {
        for (const oldPid of linkedPrincipleIds) {
          if (!selectedIds.has(oldPid)) {
            await api(`/api/entries/${eid}/principles/${oldPid}`, { method: "DELETE" });
          }
        }
      }
      state.activeDraftId = null;
      state.rigorOpen = false;
      state.scratchpadOpen = false;
      localStorage.removeItem("judgment_active_draft_id");
      localStorage.removeItem("judgment_form_draft");
      toast("Committed & locked");
      setTab(payload.entry_type === "habit" ? "habits" : "due");
    })
  );

  // Scratchpad actions: update ONLY #chat-box so unsaved form edits are never wiped!
  const chatBox = document.getElementById("chat-box");
  const bindMessageClicks = () => {
    chatBox.querySelectorAll(".msg").forEach((el) => {
      el.addEventListener("click", async (e) => {
        try {
          if (e.target.dataset.del) {
            e.stopPropagation();
            await api(`/api/messages/${e.target.dataset.del}`, { method: "DELETE" });
          } else {
            // Do not flip speaker when the user is highlighting text to copy
            if (window.getSelection()?.toString()) return;
            await api(`/api/messages/${el.dataset.mid}/toggle`, { method: "POST" });
          }
          await refreshChatOnly();
        } catch (err) {
          toast(err.message, true);
        }
      });
    });
  };

  const refreshChatOnly = async () => {
    if (!activeDraft) return;
    const fresh = await api(`/api/entries/${activeDraft.entry_id}`);
    activeDraft.thought_messages = fresh.thought_messages;
    const sumEl = scratchDetails.querySelector(":scope > summary");
    if (sumEl) {
      const n = activeDraft.thought_messages.length;
      sumEl.textContent = `Think it through first (Self / Critic Scratchpad${n ? ` · ${n}` : ""})`;
    }
    chatBox.innerHTML = activeDraft.thought_messages.length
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
      : `<div class="muted" style="text-align:center;padding:18px;">Argue both sides here. Sending your first message auto-creates a draft.</div>`;
    bindMessageClicks();
    chatBox.scrollTop = chatBox.scrollHeight;
  };

  const msgInput = document.getElementById("msg-input");
  let sendingMsg = false;
  const sendMsg = async (role, textOverride, btn) => {
    const text = (textOverride ?? msgInput.value).trim();
    if (!text || sendingMsg) return;
    sendingMsg = true;
    msgInput.disabled = true;
    if (btn) btn.disabled = true;
    try {
      const hadDraft = Boolean(activeDraft);
      const eid = await ensureDraftId(role === "self" ? text.slice(0, 80) : "Untitled thought");
      await api(`/api/entries/${eid}/messages`, {
        method: "POST",
        body: JSON.stringify({ role, text }),
      });
      if (!textOverride) msgInput.value = "";
      state.scratchpadOpen = true;
      if (hadDraft) {
        await refreshChatOnly();
      } else {
        await renderThink(root);
      }
    } catch (err) {
      toast(err.message || "Failed to send message", true);
    } finally {
      sendingMsg = false;
      const curInput = document.getElementById("msg-input");
      if (curInput) curInput.disabled = false;
      if (btn) btn.disabled = false;
    }
  };

  document.getElementById("btn-send-self").addEventListener("click", (e) => sendMsg("self", null, e.currentTarget));
  document.getElementById("btn-send-critic").addEventListener("click", (e) => sendMsg("critic", null, e.currentTarget));
  root.querySelectorAll("[data-tpl]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tpl = TEMPLATES[Number(btn.dataset.tpl)];
      if (!tpl) return;
      root.querySelectorAll(".seg-btn").forEach((b) => b.classList.toggle("active", b.dataset.type === tpl.entry_type));
      typeEl.value = tpl.entry_type;
      syncTypeUI();
      if (tpl.domain) {
        domainEl.value = tpl.domain;
        syncDomainChips();
      }
      if (tpl.statement) stmtEl.value = tpl.statement;
      if (tpl.resolution_criteria) {
        document.getElementById("f-resolution").value = tpl.resolution_criteria;
        rigorDetails.open = true;
        state.rigorOpen = true;
        runCriteriaLint();
      }
      if (tpl.confidence != null) {
        confEl.value = tpl.confidence;
        confEl.dataset.set = "1";
        syncConfChips();
      }
      if (tpl.days) {
        dateEl.value = todayISO(tpl.days);
        syncDateChips();
      }
      if (tpl.cue_if) document.getElementById("f-cue").value = tpl.cue_if;
      if (tpl.action_then) document.getElementById("f-action").value = tpl.action_then;
      saveLocalBuffer();
      stmtEl.focus();
    });
  });

  document.getElementById("btn-critic-prompt").addEventListener("click", (e) => {
    const pool = state.meta?.bias_questions?.map((q) => q.question) || FALLBACK_PROMPTS;
    const q = pool[state.criticPromptIdx % pool.length];
    state.criticPromptIdx += 1;
    sendMsg("critic", q, e.currentTarget);
  });

  document.getElementById("btn-ask-llm-critic").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      const hadDraft = Boolean(activeDraft);
      const eid = await ensureDraftId("Untitled thought");
      const res = await api(`/api/entries/${eid}/critic-suggest`, { method: "POST" });
      const s = res.suggestion;
      const parts = [s.critique];
      if (s.premortem_risks?.length) {
        parts.push("Risks: " + s.premortem_risks.join(" • "));
      }
      if (s.resolution_feedback) {
        parts.push("Criteria: " + s.resolution_feedback);
      }
      await api(`/api/entries/${eid}/messages`, {
        method: "POST",
        body: JSON.stringify({ role: "critic", text: parts.join("\n") }),
      });
      state.scratchpadOpen = true;
      toast(`Critic replied (${res.model})`);
      if (hadDraft) await refreshChatOnly();
      else await renderThink(root);
    })
  );

  msgInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMsg(e.ctrlKey || e.metaKey ? "critic" : "self");
    }
  });

  bindMessageClicks();
  if (chatBox) chatBox.scrollTop = chatBox.scrollHeight;
}
