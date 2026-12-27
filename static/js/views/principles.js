import { api, downloadExport, withBusy } from "../api.js";
import { esc, setTab, state, toast } from "../ui.js";

export async function renderPrinciples(root) {
  const principles = await api("/api/principles");
  root.innerHTML = `
    <h1>Rules &amp; Data</h1>
    <p class="subtitle">Reusable judgment rules, local-first backups, export, and safe reset.</p>

    <div class="card">
      <h2>Add Principle</h2>
      <label for="p-text">Principle</label>
      <input type="text" id="p-text" placeholder="e.g., Always check base rates before estimating schedule." />
      <label for="p-domain">Domain (optional)</label>
      <input type="text" id="p-domain" placeholder="work, finance..." />
      <button class="btn btn-primary btn-sm" id="btn-add-principle" style="margin-top:10px;">Save Principle</button>
    </div>

    <div class="card">
      <h2>Saved Principles (${principles.length})</h2>
      ${
        principles.length
          ? principles
              .map(
                (p) => `
            <div class="row space-between" style="padding:8px 0;border-bottom:1px solid var(--border);" data-pid="${p.principle_id}" data-ptext="${esc(p.principle_text)}">
              <div>
                <b>${esc(p.principle_text)}</b>
                <div class="muted">${p.domain ? esc(p.domain) + " · " : ""}Applied ${p.times_applied}x</div>
              </div>
              <div class="row">
                <button class="btn btn-sm btn-edit-p">Edit</button>
                <button class="btn btn-sm btn-danger btn-del-p">Delete</button>
              </div>
            </div>`
              )
              .join("")
          : `<p class="muted">No principles yet.</p>`
      }
    </div>

    <div class="card">
      <h2>Local-First Backups &amp; Export</h2>
      <div class="row">
        <button class="btn btn-sm" id="btn-backup">Create SQLite Backup</button>
        <button class="btn btn-sm" id="btn-export-md">Download Markdown</button>
        <button class="btn btn-sm" id="btn-export-json">Download JSON</button>
        <label class="btn btn-sm" style="margin:0;">
          Import JSON
          <input type="file" id="inp-import-json" accept="application/json" style="display:none;" />
        </label>
        <button class="btn btn-sm" id="btn-clear-pin">Clear Saved PIN</button>
      </div>
    </div>

    <div class="card" style="border-color:var(--danger);">
      <h2 style="color:var(--danger);">Reset All &amp; Start Fresh</h2>
      <p class="muted">Automatically creates a permanent backup in <code>backups/app_reset_*.db</code>, then resets the active database to empty.</p>
      <button class="btn btn-danger btn-sm" id="btn-reset-all">Reset All Data</button>
    </div>
  `;

  document.getElementById("btn-add-principle").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      const text = document.getElementById("p-text").value.trim();
      if (!text) {
        toast("Enter a principle first", true);
        return;
      }
      await api("/api/principles", {
        method: "POST",
        body: JSON.stringify({
          principle_text: text,
          domain: document.getElementById("p-domain").value.trim() || null,
        }),
      });
      toast("Principle saved");
      renderPrinciples(root);
    })
  );

  root.querySelectorAll("[data-pid]").forEach((row) => {
    const pid = Number(row.dataset.pid);
    row.querySelector(".btn-edit-p").addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        const nextText = prompt("Edit principle text:", row.dataset.ptext || "");
        if (!nextText || !nextText.trim()) return;
        await api(`/api/principles/${pid}`, {
          method: "PATCH",
          body: JSON.stringify({ principle_text: nextText }),
        });
        toast("Principle updated");
        renderPrinciples(root);
      })
    );
    row.querySelector(".btn-del-p").addEventListener("click", (e) =>
      withBusy(e.currentTarget, async () => {
        if (!confirm("Delete this principle?")) return;
        await api(`/api/principles/${pid}`, { method: "DELETE" });
        toast("Principle deleted");
        renderPrinciples(root);
      })
    );
  });

  document.getElementById("btn-backup").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      const res = await api("/api/backup", { method: "POST" });
      toast(res.backup_path ? "Backup created" : "No database yet");
    })
  );

  document.getElementById("btn-export-md").addEventListener("click", () =>
    downloadExport("/api/export/markdown", "judgment_archive.md")
  );
  document.getElementById("btn-export-json").addEventListener("click", () =>
    downloadExport("/api/export/json", "judgment_archive.json")
  );
  document.getElementById("inp-import-json").addEventListener("change", async (e) => {
    const input = e.target;
    const file = input.files?.[0];
    if (!file) return;
    input.disabled = true;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      const res = await api("/api/import/json", { method: "POST", body: JSON.stringify(parsed) });
      toast(`Imported ${res.entries_imported} entries & ${res.principles_imported} rules`);
      renderPrinciples(root);
    } catch (err) {
      toast(err.message, true);
    } finally {
      input.disabled = false;
      input.value = "";
    }
  });
  document.getElementById("btn-clear-pin").addEventListener("click", () => {
    localStorage.removeItem("judgment_pin");
    toast("Saved PIN cleared");
  });

  document.getElementById("btn-reset-all").addEventListener("click", (e) =>
    withBusy(e.currentTarget, async () => {
      const confirmText = prompt('Type RESET to back up and wipe all entries:');
      if (confirmText !== "RESET") {
        toast("Reset cancelled");
        return;
      }
      await api("/api/reset", {
        method: "POST",
        body: JSON.stringify({ confirm: "RESET" }),
      });
      state.activeDraftId = null;
      state.focusEntryId = null;
      state.rigorOpen = false;
      state.scratchpadOpen = false;
      state.analyticsDomain = "";
      state.historyStatus = "reviewed";
      state.historySearch = "";
      state.criticPromptIdx = 0;
      localStorage.removeItem("judgment_active_draft_id");
      localStorage.removeItem("judgment_form_draft");
      toast("Backup saved & database reset");
      setTab("think");
    })
  );
}
