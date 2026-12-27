import { api, downloadExport, syncPendingOffline } from "./api.js";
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

// Desktop keyboard shortcuts (ignored when typing inside inputs)
document.addEventListener("keydown", (e) => {
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  const tag = (e.target?.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select" || e.target?.isContentEditable) return;
  const key = e.key.toLowerCase();
  if (key === "t") setTab("today");
  else if (key === "n") setTab("think");
  else if (key === "d") setTab("due");
  else if (key === "h") setTab("habits");
  else if (key === "a") setTab("analytics");
  else if (key === "r") setTab("principles");
  else if (key === "/") {
    e.preventDefault();
    setTab("history").then(() => document.getElementById("h-search")?.focus());
  }
});

window.addEventListener("online", syncPendingOffline);
window.addEventListener("hashchange", () => {
  const hashTab = window.location.hash.replace("#", "");
  if (["today", "think", "due", "history", "habits", "analytics", "principles"].includes(hashTab) && hashTab !== state.tab) {
    setTab(hashTab, false);
  }
});

(async function boot() {
  applyTheme(localStorage.getItem("judgment_theme"));
  syncPendingOffline().catch(() => {});
  const hashTab = window.location.hash.replace("#", "");
  if (["today", "think", "due", "history", "habits", "analytics", "principles"].includes(hashTab)) {
    state.tab = hashTab;
    document.querySelectorAll(".nav-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === hashTab);
    });
  }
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
