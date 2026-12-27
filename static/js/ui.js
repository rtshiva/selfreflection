export const state = {
  tab: "today",
  meta: null,
  activeDraftId: Number(localStorage.getItem("judgment_active_draft_id")) || null,
  focusEntryId: null,
  historyStatus: "reviewed",
  historySearch: "",
  analyticsDomain: "",
  criticPromptIdx: 0,
  rigorOpen: false,
  scratchpadOpen: false,
};

const SUN_SVG = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>`;
const MOON_SVG = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>`;

export function getEffectiveTheme() {
  const saved = localStorage.getItem("judgment_theme");
  if (saved === "light" || saved === "dark") return saved;
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export function applyTheme(theme) {
  if (theme === "light" || theme === "dark") {
    document.documentElement.setAttribute("data-theme", theme);
  }
  const effective = getEffectiveTheme();
  document.querySelectorAll(".theme-toggle").forEach((btn) => {
    btn.innerHTML = effective === "dark" ? SUN_SVG : MOON_SVG;
  });
}

export function toggleTheme() {
  const next = getEffectiveTheme() === "dark" ? "light" : "dark";
  localStorage.setItem("judgment_theme", next);
  applyTheme(next);
}

let renderCallback = () => {};

export function registerRenderer(fn) {
  renderCallback = fn;
}

export function triggerRender() {
  return renderCallback();
}

export function setTab(tab, updateHash = true) {
  state.tab = tab;
  if (updateHash && window.location.hash !== `#${tab}`) {
    window.location.hash = `#${tab}`;
  }
  document.querySelectorAll(".nav-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tab);
  });
  window.scrollTo(0, 0);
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

export function emptyStateHtml(iconSvg, title, text, ctaLabel = "", ctaId = "") {
  return `
    <div class="card empty-state">
      <div class="empty-icon">${iconSvg}</div>
      <h3>${esc(title)}</h3>
      <p>${esc(text)}</p>
      ${ctaLabel ? `<button type="button" class="btn btn-primary btn-sm" id="${ctaId}">${esc(ctaLabel)}</button>` : ""}
    </div>`;
}
