import { api, withBusy } from "../api.js";
import { esc, toast, todayISO } from "../ui.js";

export async function renderHabits(root) {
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
        : `<div class="card muted">No habits yet. Create one in Think / New with type "Habit".</div>`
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
        renderHabits(root);
      })
    );
    card.querySelector(".btn-miss").addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        await api(`/api/entries/${eid}/habit-logs`, {
          method: "POST",
          body: JSON.stringify({ log_date: today, completed: false }),
        });
        toast("Logged miss");
        renderHabits(root);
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
        renderHabits(root);
      })
    );
  });
}
