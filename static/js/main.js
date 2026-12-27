import { api, downloadExport } from "./api.js";
import { applyTheme, registerRenderer, setTab, state, toast, toggleTheme } from "./ui.js";
import { renderAnalytics } from "./views/analytics.js";
import { renderDue } from "./views/due.js";
import { renderHabits } from "./views/habits.js";
import { renderHistory } from "./views/history.js";
import { renderPrinciples } from "./views/principles.js";
import { renderThink } from "./views/think.js";
import { renderToday } from "./views/today.js";

const root = document.getElementById("view-root");

async function render() {
  try {
    if (state.tab === "today") await renderToday(root);
    else if (state.tab === "think") await renderThink(root);
    else if (state.tab === "due") await renderDue(root);
    else if (state.tab === "history") await renderHistory(root);
    else if (state.tab === "habits") await renderHabits(root);
    else if (state.tab === "analytics") await renderAnalytics(root);
    else if (state.tab === "principles") await renderPrinciples(root);
    root.classList.remove("view-enter");
    void root.offsetWidth;
    root.classList.add("view-enter");
  } catch (err) {
    toast(err.message, true);
  }
}

registerRenderer(render);

document.querySelectorAll(".nav-btn").forEach((btn) => {
  btn.addEventListener("click", () => setTab(btn.dataset.tab));
});

document.querySelectorAll(".theme-toggle").forEach((btn) => {
  btn.addEventListener("click", toggleTheme);
});

document.getElementById("side-export-md")?.addEventListener("click", () =>
  downloadExport("/api/export/markdown", "judgment_archive.md")
);
document.getElementById("side-export-json")?.addEventListener("click", () =>
  downloadExport("/api/export/json", "judgment_archive.json")
);

(async function boot() {
  applyTheme(localStorage.getItem("judgment_theme"));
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
