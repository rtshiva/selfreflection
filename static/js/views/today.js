import { api, withBusy } from "../api.js";
import { esc, setTab, state, toast, todayISO } from "../ui.js";

const DOW = ["S", "M", "T", "W", "T", "F", "S"];

function formattedToday() {
  return new Date().toLocaleDateString(undefined, {
    weekday: "long",
    month: "long",
    day: "numeric",
  });
}

function last7Days() {
  const days = [];
  for (let i = -6; i <= 0; i += 1) {
    const d = new Date();
    d.setDate(d.getDate() + i);
    days.push({ iso: todayISO(i), dow: DOW[d.getDay()], dom: d.getDate(), isToday: i === 0 });
  }
  return days;
}

function logStatus(log) {
  if (!log) return "";
  if (log.status === "done" || log.status === "missed" || log.status === "skipped") return log.status;
  return log.completed === 1 ? "done" : "missed";
}

function nextStatus(cur) {
  if (!cur) return "done";
  if (cur === "done") return "missed";
  if (cur === "missed") return "skipped";
  return "done";
}

export async function renderToday(root) {
  const today = todayISO();
  const days = last7Days();
  const [openEntries, openHabits, analytics, stale] = await Promise.all([
    api("/api/entries?status=open"),
    api(`/api/entries?entry_type=habit&status=open&today=${today}`),
    api("/api/analytics"),
    api(`/api/analytics/stale?today=${today}`),
  ]);

  const openNonHabits = openEntries.filter((e) => e.entry_type !== "habit");
  const dueNow = openNonHabits.filter((e) => e.review_date && e.review_date <= today);
  const b = analytics.brier;
  const gaugePct = b.latest_brier != null ? Math.min(100, Math.max(0, (b.latest_brier / 0.35) * 100)) : null;

  root.innerHTML = `
    <div class="row space-between" style="align-items:baseline;">
      <div>
        <div class="muted" style="font-size:13px;font-weight:600;margin-bottom:2px;">${esc(formattedToday())}</div>
        <h1>Today</h1>
      </div>
      <button type="button" class="btn btn-sm" id="today-go-history">History &rarr;</button>
    </div>

    <!-- Inline Quick Capture Bar (no silent numeric defaults!) -->
    <div class="card">
      <div class="row" style="gap:8px;flex-wrap:nowrap;">
        <input type="text" id="quick-inline-input" placeholder="Capture a quick thought (Enter saves draft)..." style="font-family:var(--font-serif);font-size:16px;" />
        <button type="button" class="btn btn-primary btn-sm" id="quick-inline-save">Save</button>
      </div>
      <div class="row" style="margin-top:10px;">
        <button type="button" class="chip" data-quick-type="prediction">+ Prediction</button>
        <button type="button" class="chip" data-quick-type="decision">+ Decision</button>
        <button type="button" class="chip" data-quick-type="habit">+ Habit</button>
        <span class="muted" style="margin-left:auto;font-size:12px;">Keys: <kbd>N</kbd> <kbd>D</kbd> <kbd>H</kbd> <kbd>A</kbd> <kbd>/</kbd></span>
      </div>
    </div>

    <!-- Due for Review Today (routes to Two-Step Blind Review instead of 1-click bypass) -->
    ${
      dueNow.length
        ? `<div class="card">
            <div class="row space-between" style="margin-bottom:8px;">
              <h2 style="margin:0;">Due for Review <span class="badge due" style="margin-left:6px;">${dueNow.length}</span></h2>
              <button type="button" class="btn btn-sm" id="today-go-due">Review All</button>
            </div>
            ${dueNow
              .slice(0, 4)
              .map(
                (e) => `
              <div class="today-due-row">
                <div style="flex:1;min-width:0;">
                  <div style="font-weight:600;font-size:14.5px;">${esc(e.statement)}</div>
                  <div class="muted num">${e.entry_type} · due ${esc(e.review_date)} · confidence hidden until review</div>
                </div>
                <button type="button" class="btn btn-primary btn-sm btn-go-review" data-eid="${e.entry_id}">Blind Review &rarr;</button>
              </div>`
              )
              .join("")}
          </div>`
        : `<div class="card row space-between" style="padding:16px 22px;">
            <div>
              <strong style="font-size:14.5px;">No reviews due today</strong>
              <div class="muted num">${openNonHabits.length} open ${openNonHabits.length === 1 ? "entry" : "entries"} scheduled for later</div>
            </div>
            ${openNonHabits.length ? `<button type="button" class="btn btn-sm" id="today-go-due">View Open</button>` : ""}
          </div>`
    }

    <!-- Stale Open Entries (>50% horizon elapsed, no updates yet) -->
    ${
      stale.length
        ? `<div class="card">
            <div class="row space-between" style="margin-bottom:6px;">
              <h2 style="margin:0;">Time to Update? <span class="badge" style="margin-left:6px;">${stale.length}</span></h2>
              <button type="button" class="btn btn-sm" id="today-go-due-stale">Update in Due</button>
            </div>
            <p class="muted" style="margin:0 0 8px;">Past 50% of their horizon with no Bayesian update yet.</p>
            ${stale
              .slice(0, 3)
              .map(
                (s) => `
              <div class="today-due-row">
                <div>
                  <div style="font-weight:600;font-size:14px;">${esc(s.statement)}</div>
                  <div class="muted num">${s.progress_pct}% elapsed · due ${esc(s.review_date)}</div>
                </div>
                <button type="button" class="btn btn-sm btn-go-review" data-eid="${s.entry_id}">Update</button>
              </div>`
              )
              .join("")}
          </div>`
        : ""
    }

    <!-- Active Habits (tappable 7-day strip with neutral skipped state) -->
    ${
      openHabits.length
        ? `<div class="card">
            <div class="row space-between" style="margin-bottom:6px;">
              <h2 style="margin:0;">Habits</h2>
              <button type="button" class="btn btn-sm" id="today-go-habits">All Habits</button>
            </div>
            ${openHabits
              .slice(0, 3)
              .map((h) => {
                const byDate = new Map((h.habit_logs || []).map((l) => [l.log_date, l]));
                const st = h.habit_stats || { current_streak: 0, done_last_7: 0, skipped_last_7: 0 };
                const denom7 = Math.max(1, 7 - (st.skipped_last_7 || 0));
                return `
                  <div class="today-habit-item" data-habit="${h.entry_id}">
                    <div class="row space-between">
                      <span style="font-weight:600;font-size:14.5px;">${esc(h.statement)}</span>
                      <span class="badge habit num">${st.current_streak}d · ${st.done_last_7}/${denom7}</span>
                    </div>
                    <div class="week-strip" style="margin-top:8px;">
                      ${days
                        .map((day) => {
                          const status = logStatus(byDate.get(day.iso));
                          const cls = status === "done" ? "done" : status === "missed" ? "miss" : status === "skipped" ? "skip" : "";
                          return `
                            <button type="button" class="day-pill ${cls} ${day.isToday ? "today" : ""}" data-date="${day.iso}" data-cur="${status}">
                              <span class="dow">${day.dow}</span>
                              <span class="dom">${day.dom}</span>
                            </button>`;
                        })
                        .join("")}
                    </div>
                  </div>`;
              })
              .join("")}
          </div>`
        : ""
    }

    <!-- Mini Calibration Pulse -->
    <div class="card pulse-card" id="today-go-analytics" role="button" tabindex="0">
      <div class="row space-between">
        <div>
          <div class="muted" style="font-weight:600;font-size:12.5px;text-transform:uppercase;letter-spacing:0.04em;">Calibration Pulse</div>
          ${
            b.latest_brier != null
              ? `<div class="num" style="font-size:28px;font-weight:750;letter-spacing:-0.025em;margin-top:2px;">${b.latest_brier} <span class="muted" style="font-size:13px;font-weight:500;">Brier · ${b.count} scored${b.brier_skill_score != null ? ` · BSS ${b.brier_skill_score >= 0 ? "+" : ""}${Math.round(b.brier_skill_score * 100)}%` : ""}</span></div>`
              : `<div style="font-size:16px;font-weight:600;margin-top:4px;">Review 1 prediction to unlock your Brier gauge</div>`
          }
        </div>
        <span class="btn btn-sm">Analytics &rarr;</span>
      </div>
      ${
        gaugePct != null
          ? `<div class="brier-gauge" style="margin-top:12px;">
              <div class="brier-track"><div class="brier-marker" style="left:${gaugePct}%;"></div></div>
              <div class="brier-labels">
                <span>0.00 Perfect</span>
                <span>0.25 Coin flip</span>
                <span>0.35+</span>
              </div>
            </div>`
          : ""
      }
    </div>
  `;

  const qInput = document.getElementById("quick-inline-input");
  let savingQuick = false;
  const saveQuickDraft = async (btn) => {
    const text = qInput.value.trim();
    if (!text || savingQuick) return;
    savingQuick = true;
    qInput.disabled = true;
    if (btn) btn.disabled = true;
    try {
      const created = await api("/api/entries", {
        method: "POST",
        queueOffline: true,
        body: JSON.stringify({
          entry_type: "prediction",
          statement: text,
          review_date: todayISO(14),
          commit_now: false,
        }),
      });
      if (created?.queued) {
        qInput.value = "";
        return;
      }
      state.activeDraftId = created.entry_id;
      localStorage.setItem("judgment_active_draft_id", String(created.entry_id));
      localStorage.removeItem("judgment_form_draft");
      toast(`Draft #${created.entry_id} saved`);
      qInput.value = "";
      setTab("think");
    } catch (err) {
      toast(err.message || "Failed to save draft", true);
    } finally {
      savingQuick = false;
      const cur = document.getElementById("quick-inline-input");
      if (cur) cur.disabled = false;
      if (btn) btn.disabled = false;
    }
  };
  document.getElementById("quick-inline-save").addEventListener("click", (e) => saveQuickDraft(e.currentTarget));
  qInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      saveQuickDraft();
    }
  });

  root.querySelectorAll("[data-quick-type]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const text = qInput.value.trim();
      localStorage.setItem(
        "judgment_form_draft",
        JSON.stringify({
          entry_type: btn.dataset.quickType,
          statement: text,
          review_date: todayISO(14),
          initial_confidence: null,
          base_rate: null,
        })
      );
      state.activeDraftId = null;
      localStorage.removeItem("judgment_active_draft_id");
      setTab("think");
    });
  });

  document.getElementById("today-go-history")?.addEventListener("click", () => setTab("history"));
  document.getElementById("today-go-due")?.addEventListener("click", () => setTab("due"));
  document.getElementById("today-go-due-stale")?.addEventListener("click", () => setTab("due"));
  document.getElementById("today-go-habits")?.addEventListener("click", () => setTab("habits"));
  const pulseCard = document.getElementById("today-go-analytics");
  pulseCard?.addEventListener("click", () => setTab("analytics"));
  pulseCard?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      setTab("analytics");
    }
  });
  root.querySelectorAll(".btn-go-review").forEach((b) =>
    b.addEventListener("click", () => {
      if (b.dataset.eid) state.focusEntryId = Number(b.dataset.eid);
      setTab("due");
    })
  );

  root.querySelectorAll(".today-habit-item").forEach((item) => {
    const eid = Number(item.dataset.habit);
    item.querySelectorAll(".day-pill").forEach((pill) => {
      pill.addEventListener("click", (e) =>
        withBusy(e.currentTarget, async () => {
          const savedText = qInput?.value || "";
          const next = nextStatus(pill.dataset.cur);
          const res = await api(`/api/entries/${eid}/habit-logs`, {
            method: "POST",
            queueOffline: true,
            body: JSON.stringify({ log_date: pill.dataset.date, status: next }),
          });
          if (res?.queued) {
            pill.dataset.cur = next;
            pill.classList.remove("done", "miss", "skip");
            pill.classList.add(next === "done" ? "done" : next === "missed" ? "miss" : "skip");
            return;
          }
          toast(`${pill.dataset.date}: ${next}`);
          await renderToday(root);
          const nextInput = document.getElementById("quick-inline-input");
          if (nextInput && savedText) nextInput.value = savedText;
        })
      );
    });
  });
}
