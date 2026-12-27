import { api, withBusy } from "../api.js";
import { emptyStateHtml, esc, setTab, toast, todayISO } from "../ui.js";

const FLAME_ICON = `<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 21a7 7 0 0 0 7-7c0-4-3-7-7-11-4 4-7 7-7 11a7 7 0 0 0 7 7Z"/></svg>`;
const DOW = ["S", "M", "T", "W", "T", "F", "S"];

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

export async function renderHabits(root) {
  const today = todayISO();
  const days = last7Days();
  const habits = await api(`/api/entries?entry_type=habit&status=open&today=${today}`);

  root.innerHTML = `
    <h1>Habits</h1>
    <p class="subtitle">Tap any day in the week strip to toggle check-ins. Tracked separately from Brier scores.</p>
    ${
      habits.length
        ? habits
            .map((h) => {
              const logs = h.habit_logs || [];
              const byDate = new Map(logs.map((l) => [l.log_date, l.completed]));
              const st = h.habit_stats || { done_last_7: 0, done_last_30: 0, current_streak: 0 };
              return `
                <div class="card" data-habit="${h.entry_id}">
                  <div class="row space-between">
                    <div class="entry-title" style="margin:0;">${esc(h.statement)}</div>
                    <span class="badge habit num">${st.current_streak}d streak · ${st.done_last_7}/7 · ${st.done_last_30}/30</span>
                  </div>
                  <p class="muted" style="margin:6px 0 0;">If <b>${esc(h.cue_if || "—")}</b>, then <b>${esc(h.action_then || "—")}</b></p>
                  <div class="week-strip">
                    ${days
                      .map((day) => {
                        const status = byDate.get(day.iso);
                        const cls = status === 1 ? "done" : status === 0 ? "miss" : "";
                        return `
                          <button type="button" class="day-pill ${cls} ${day.isToday ? "today" : ""}" data-date="${day.iso}" data-cur="${status ?? ""}" title="${day.iso}">
                            <span class="dow">${day.dow}</span>
                            <span class="dom">${day.dom}</span>
                          </button>`;
                      })
                      .join("")}
                  </div>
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
          const cur = pill.dataset.cur;
          // Cycle: unlogged -> done, done -> miss, miss -> done
          const nextCompleted = cur === "1" ? false : true;
          await api(`/api/entries/${eid}/habit-logs`, {
            method: "POST",
            body: JSON.stringify({ log_date: pill.dataset.date, completed: nextCompleted }),
          });
          toast(nextCompleted ? `${pill.dataset.date} done` : `${pill.dataset.date} missed`);
          renderHabits(root);
        })
      );
    });
  });
}
