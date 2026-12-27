import { toast } from "./ui.js";

export async function api(path, opts = {}, _retried = false) {
  const pin = localStorage.getItem("judgment_pin");
  const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
  if (pin) headers["X-Judgment-Pin"] = pin;
  const res = await fetch(path, { ...opts, headers });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = body.detail || msg;
    } catch {}
    if (res.status === 401 && !_retried) {
      const entered = prompt("Enter LAN PIN:");
      if (entered) {
        localStorage.setItem("judgment_pin", entered);
        return api(path, opts, true);
      }
    }
    throw new Error(msg);
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("application/json") ? res.json() : res.text();
}

export async function downloadExport(url, filename, _retried = false) {
  try {
    const pin = localStorage.getItem("judgment_pin");
    const headers = pin ? { "X-Judgment-Pin": pin } : {};
    const res = await fetch(url, { headers });
    if (res.status === 401 && !_retried) {
      const entered = prompt("Enter LAN PIN:");
      if (entered) {
        localStorage.setItem("judgment_pin", entered);
        return downloadExport(url, filename, true);
      }
    }
    if (!res.ok) throw new Error(`Export failed (${res.status})`);
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  } catch (err) {
    toast(err.message, true);
  }
}

export async function withBusy(btn, fn) {
  if (!btn || btn.disabled) return;
  btn.disabled = true;
  try {
    await fn();
  } catch (err) {
    toast(err.message || "Request failed", true);
  } finally {
    btn.disabled = false;
  }
}
