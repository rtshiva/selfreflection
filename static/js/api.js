import { enqueueMutation, flushOfflineQueue, makeMutationId } from "./offline_queue.js";
import { toast } from "./ui.js";

export async function api(path, opts = {}, _retried = false, allowQueue = true) {
  const pin = localStorage.getItem("judgment_pin");
  const headers = { "Content-Type": "application/json", ...(opts.headers || {}) };
  if (pin) headers["X-Judgment-Pin"] = pin;

  let res;
  try {
    res = await fetch(path, { ...opts, headers });
  } catch (networkErr) {
    // Only queue safe idempotent POST mutations on genuine network outage
    if (allowQueue && opts.method === "POST" && opts.queueOffline && opts.body) {
      const parsed = JSON.parse(opts.body);
      if (!parsed.client_mutation_id) parsed.client_mutation_id = makeMutationId();
      await enqueueMutation(path, opts.method, parsed);
      toast("Saved offline — will sync automatically");
      return { queued: true, client_mutation_id: parsed.client_mutation_id };
    }
    throw networkErr;
  }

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
        return api(path, opts, true, allowQueue);
      }
    }
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("application/json") ? res.json() : res.text();
}

export async function syncPendingOffline() {
  const count = await flushOfflineQueue(api);
  if (count > 0) toast(`Synced ${count} offline ${count === 1 ? "entry" : "entries"}`);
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
