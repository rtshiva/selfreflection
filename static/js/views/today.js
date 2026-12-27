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
    days.push({
      iso: todayISO(i),
      dow: DOW[d.getDay()],
      dom: d.getDate(),
      isToday: i === 0,
    });
  }
  return days;
}

export async function renderToday(root) {
  const today = todayISO();
  const days = last7Days();
  const [openEntries, openHabits, analytics] = await Promise.all([
    api("/api/entries?status=open"),
    api(`/api/entries?entry_type=habit&status=open&today=${today}`),
    api("/api/analytics"),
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

    <!-- Quick Capture Bar -->
    <div class="card quick-capture" id="today-quick-bar">
      <div class="quick-capture-prompt">What do you predict, decide, or want to build?</div>
      <div class="row" style="margin-top:12px;">
        <button type="button" class="chip" data-quick-type="prediction">Prediction</button>
        <button type="button" class="chip" data-quick-type="decision">Decision</button>
        <button type="button" class="chip" data-quick-type="habit">Habit</button>
      </div>
    </div>

    <!-- Due for Review Today (only shown when items are due) -->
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
                <div>
                  <div style="font-weight:600;font-size:14.5px;">${esc(e.statement)}</div>
                  <div class="muted num">${e.entry_type} · ${e.initial_confidence != null ? Math.round(e.latest_confidence * 100) + "%" : "—"} · due ${esc(e.review_date)}</div>
                </div>
                <button type="button" class="btn btn-primary btn-sm btn-go-review">Review</button>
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

    <!-- Active Habits (tappable 7-day strip) -->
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
                const byDate = new Map((h.habit_logs || []).map((l) => [l.log_date, l.completed]));
                const st = h.habit_stats || { current_streak: 0, done_last_7: 0 };
                return `
                  <div class="today-habit-item" data-habit="${h.entry_id}">
                    <div class="row space-between">
                      <span style="font-weight:600;font-size:14.5px;">${esc(h.statement)}</span>
                      <span class="badge habit num">${st.current_streak}d · ${st.done_last_7}/7</span>
                    </div>
                    <div class="week-strip" style="margin-top:8px;">
                      ${days
                        .map((day) => {
                          const status = byDate.get(day.iso);
                          const cls = status === 1 ? "done" : status === 0 ? "miss" : "";
                          return `
                            <button type="button" class="day-pill ${cls} ${day.isToday ? "today" : ""}" data-date="${day.iso}" data-cur="${status ?? ""}">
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
              ? `<div class="num" style="font-size:28px;font-weight:750;letter-spacing:-0.025em;margin-top:2px;">${b.latest_brier} <span class="muted" style="font-size:13px;font-weight:500;">Brier · ${b.count} scored</span></div>`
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

  document.getElementById("today-quick-bar").addEventListener("click", (e) => {
    const typeBtn = e.target.closest("[data-quick-type]");
    const nextType = typeBtn?.dataset.quickType;
    if (nextType) {
      localStorage.setItem(
        "judgment_form_draft",
        JSON.stringify({ entry_type: nextType, review_date: todayISO(14), initial_confidence: 0.65, base_rate: 0.5 })
      );
      state.activeDraftId = null;
      localStorage.removeItem("judgment_active_draft_id");
    }
    setTab("think");
  });

  document.getElementById("today-go-history")?.addEventListener("click", () => setTab("history"));
  document.getElementById("today-go-due")?.addEventListener("click", () => setTab("due"));
  document.getElementById("today-go-habits")?.addEventListener("click", () => setTab("habits"));
  document.getElementById("today-go-analytics")?.addEventListener("click", () => setTab("analytics"));
  root.querySelectorAll(".btn-go-review").forEach((b) => b.addEventListener("click", () => setTab("due")));

  root.querySelectorAll(".today-habit-item").forEach((item) => {
    const eid = Number(item.dataset.habit);
    item.querySelectorAll(".day-pill").forEach((pill) => {
      pill.addEventListener("click", (e) =>
        withBusy(e.currentTarget, async () => {
          const nextCompleted = pill.dataset.cur === "1" ? false : true;
          await api(`/api/entries/${eid}/habit-logs`, {
            method: "POST",
            body: JSON.stringify({ log_date: pill.dataset.date, completed: nextCompleted }),
          });
          toast(nextCompleted ? `${pill.dataset.date} done` : `${pill.dataset.date} missed`);
          renderToday(root);
        })
      );
    });
  });
}
