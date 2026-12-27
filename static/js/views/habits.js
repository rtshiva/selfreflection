import { api, withBusy } from "../api.js";
import { emptyStateHtml, esc, setTab, toast, todayISO } from "../ui.js";

const FLAME_ICON = `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 21a7 7 0 0 0 7-7c0-4-3-7-7-11-4 4-7 7-7 11a7 7 0 0 0 7 7Z"/></svg>`;
const DOW = ["S", "M", "T", "W", "T", "F", "S"];
const MISS_REASONS = ["forgot_cue", "low_energy", "friction", "no_time"];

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

export async function renderHabits(root) {
  const today = todayISO();
  const days = last7Days();
  const habits = await api(`/api/entries?entry_type=habit&status=open&today=${today}`);

  root.innerHTML = `
    <h1>Habits</h1>
    <p class="subtitle">Tap any day to cycle: <b>done</b> → <b>missed</b> → <b>skipped</b> (neutral rest/travel day, keeps streak intact).</p>
    ${
      habits.length
        ? habits
            .map((h) => {
              const logs = h.habit_logs || [];
              const byDate = new Map(logs.map((l) => [l.log_date, l]));
              const st = h.habit_stats || { done_last_7: 0, skipped_last_7: 0, done_last_30: 0, current_streak: 0 };
              const denom7 = Math.max(1, 7 - (st.skipped_last_7 || 0));
              const todayLog = byDate.get(today);
              const todaySt = logStatus(todayLog);
              return `
                <div class="card" data-habit="${h.entry_id}">
                  <div class="row space-between">
                    <div class="entry-title" style="margin:0;">${esc(h.statement)}</div>
                    <div class="row">
                      <span class="badge habit num">${st.current_streak}d streak · ${st.done_last_7}/${denom7}${st.skipped_last_7 ? ` (${st.skipped_last_7} skip)` : ""}</span>
                      <button type="button" class="btn btn-sm btn-danger btn-retire-habit" title="Archive habit">Retire</button>
                    </div>
                  </div>
                  <p class="muted" style="margin:6px 0 0;">If <b>${esc(h.cue_if || "—")}</b>, then <b>${esc(h.action_then || "—")}</b></p>
                  ${
                    h.habit_diagnostics && (h.habit_diagnostics.weakest_weekday || h.habit_diagnostics.top_miss_reason)
                      ? `<div class="muted" style="margin-top:6px;font-size:12px;">
                          ${h.habit_diagnostics.weakest_weekday ? `Weakest: <b>${esc(h.habit_diagnostics.weakest_weekday.weekday)}</b> (${Math.round(h.habit_diagnostics.weakest_weekday.miss_rate * 100)}% miss)` : ""}
                          ${h.habit_diagnostics.top_miss_reason ? ` · Top miss: <b>${esc(h.habit_diagnostics.top_miss_reason.reason.replace("_", " "))}</b> (${h.habit_diagnostics.top_miss_reason.count}x)` : ""}
                          · Trend: <b>${esc(h.habit_diagnostics.momentum)}</b>
                        </div>`
                      : ""
                  }
                  <div class="week-strip">
                    ${days
                      .map((day) => {
                        const status = logStatus(byDate.get(day.iso));
                        const cls = status === "done" ? "done" : status === "missed" ? "miss" : status === "skipped" ? "skip" : "";
                        return `
                          <button type="button" class="day-pill ${cls} ${day.isToday ? "today" : ""}" data-date="${day.iso}" data-cur="${status}" title="${day.iso}${status ? ` (${status})` : ""}">
                            <span class="dow">${day.dow}</span>
                            <span class="dom">${day.dom}</span>
                          </button>`;
                      })
                      .join("")}
                  </div>
                  ${
                    todaySt === "missed"
                      ? `<div class="chip-row" style="margin-top:10px;">
                          <span class="muted" style="font-size:12px;">Why missed today?</span>
                          ${MISS_REASONS.map(
                            (r) =>
                              `<button type="button" class="chip ${todayLog?.miss_reason === r ? "active" : ""}" style="min-height:28px;padding:3px 10px;font-size:12px;" data-miss-reason="${r}">${r.replace("_", " ")}</button>`
                          ).join("")}
                        </div>`
                      : ""
                  }
                </div>`;
            })
            .join("")
        : emptyStateHtml(
            FLAME_ICON,
            "No habits yet",
            "Create an If–Then habit to build consistency with a tappable 7-day strip.",
            "Create a habit",
            "empty-go-habit"
          )
    }
  `;

  document.getElementById("empty-go-habit")?.addEventListener("click", () => setTab("think"));

  root.querySelectorAll(".card[data-habit]").forEach((card) => {
    const eid = Number(card.dataset.habit);
    card.querySelectorAll(".day-pill").forEach((pill) => {
      pill.addEventListener("click", (e) =>
        withBusy(e.currentTarget, async () => {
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
          renderHabits(root);
        })
      );
    });
    card.querySelector(".btn-retire-habit")?.addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        const reason = prompt("Reason for retiring this habit (optional):");
        if (reason === null) return;
        await api(`/api/entries/${eid}/archive`, {
          method: "POST",
          body: JSON.stringify({ reason: reason.trim() || null }),
        });
        toast("Habit retired to History → Archived");
        renderHabits(root);
      })
    );
    card.querySelectorAll("[data-miss-reason]").forEach((btn) => {
      btn.addEventListener("click", (e) =>
        withBusy(e.currentTarget, async () => {
          await api(`/api/entries/${eid}/habit-logs`, {
            method: "POST",
            queueOffline: true,
            body: JSON.stringify({ log_date: today, status: "missed", miss_reason: btn.dataset.missReason }),
          });
          toast("Miss reason logged");
          renderHabits(root);
        })
      );
    });
  });
}
