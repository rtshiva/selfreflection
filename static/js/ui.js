export const state = {
  tab: "think",
  meta: null,
  activeDraftId: Number(localStorage.getItem("judgment_active_draft_id")) || null,
  historyStatus: "reviewed",
  historySearch: "",
  analyticsDomain: "",
  criticPromptIdx: 0,
  rigorOpen: false,
  scratchpadOpen: false,
};

let renderCallback = () => {};

export function registerRenderer(fn) {
  renderCallback = fn;
}

export function triggerRender() {
  return renderCallback();
}

export function setTab(tab) {
  state.tab = tab;
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tab);
  });
  return renderCallback();
}

export function toast(msg, isErr = false) {
  const toastEl = document.getElementById("toast");
  if (!toastEl) return;
  toastEl.textContent = msg;
  toastEl.style.background = isErr ? "var(--danger)" : "var(--text)";
  toastEl.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => toastEl.classList.add("hidden"), 2800);
}

export function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

export function todayISO(offsetDays = 0) {
  const d = new Date();
  d.setDate(d.getDate() + offsetDays);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

export function getSuggestedDomains(entries = []) {
  const defaults = ["work", "tech", "finance", "health", "personal"];
  const fromData = entries.map((e) => (e.domain || "").trim()).filter(Boolean);
  return [...new Set([...fromData, ...defaults])].slice(0, 8);
}
