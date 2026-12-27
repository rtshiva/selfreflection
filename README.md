# Judgment & Forecasting App

Local-first Personal Judgment & Forecasting System (`FastAPI` + `SQLite` + responsive Apple-Journal-style PWA) built to run natively on **Windows** and **macOS (Apple Silicon M4)** and accessed smoothly from **iOS devices**.

A practical guide to daily/weekly usage, blind reviews, calibration metrics, and shortcuts is in [HOW_TO_USE.md](HOW_TO_USE.md).

## Quick Start

### One-Click Launchers
* **Windows:** Double-click `start.bat`
* **macOS (M4):** `chmod +x start.command` once, then double-click `start.command`

### Manual Start
**Windows (PowerShell):**
```powershell
.\.venv\Scripts\python.exe run.py
```

**macOS (M4 / Apple Silicon):**
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
JUDGMENT_HOST=0.0.0.0 python run.py
```
* **SQLite location:** `~/Library/Application Support/judgment_app/app.db` (Windows: `%LOCALAPPDATA%\judgment_app\app.db`), overridable via `JUDGMENT_DB_PATH`.
* **Automatic backups:** Written to `<data_dir>/backups/` on startup (keeps latest 20 routine snapshots; `app_pre_v*`, `app_reset_*`, `app_pre_import_*`, and `app_pre_legacy_*` backups are never pruned).

## Keyboard Shortcuts (Desktop)

* `T` — Today | `N` — Think / New | `D` — Due & Open | `H` — Habits | `A` — Analytics | `R` — Rules & Data | `/` — Search History
* Inside Monologue scratchpad: `Enter` sends as **Self**, `Ctrl+Enter` sends as **Critic**.

## Optional Local LLM Critic (M4 Ollama / MLX)

Enable the **Ask Local Critic** button inside the Monologue scratchpad:
```bash
JUDGMENT_LLM_PROVIDER=ollama JUDGMENT_LLM_MODEL=llama3.2 python run.py
```
Also supports `openai_compat` (with `JUDGMENT_LLM_BASE_URL` and optional `JUDGMENT_LLM_API_KEY`). Every call is logged in `llm_logs` and validated against a strict JSON contract.

## Auto-Start on macOS M4 (`launchd`)

1. Edit `deploy/com.local.judgment-app.plist` with your actual repo path.
2. Copy to `~/Library/LaunchAgents/com.local.judgment-app.plist`.
3. Load it: `launchctl load ~/Library/LaunchAgents/com.local.judgment-app.plist`.

## Accessing from iOS & Apple Shortcuts

* **Home Wi-Fi:** Open `http://<your-mac-name>.local:8000` in Safari → Share → **Add to Home Screen**.
* **Anywhere + Full PWA/Service Worker:** Run [Tailscale](https://tailscale.com) and enable `tailscale serve https / http://127.0.0.1:8000`.
* **Optional PIN:** Set `JUDGMENT_PIN=yourpin` to require `X-Judgment-Pin` on `/api/*`.
* **Apple Shortcut ("Log Thought" / Action Button):**
  1. Action: *Ask for Input* (Text)
  2. Action: *Get Contents of URL* → `POST http://<mac>.local:8000/api/entries`
     * Header: `Content-Type: application/json` (plus `X-Judgment-Pin` if enabled)
     * JSON Body: `{"entry_type": "prediction", "statement": "<Provided Input>", "commit_now": false}`

## Automations

* **Smart Morning Due Alert** (zero spam when 0 due; supports macOS notification or private `ntfy` push to iOS):
  ```bash
  JUDGMENT_NTFY_URL=https://ntfy.sh/your-private-topic .venv/bin/python scripts/notify_due.py
  ```
* **Weekly Markdown Digest + Backup Mirror** (great for Obsidian or iCloud Drive):
  ```bash
  .venv/bin/python scripts/weekly_digest.py --out ~/Documents/Obsidian/Judgment --mirror-backup
  ```
* **Legacy DB Migration:**
  ```bash
  .venv/bin/python scripts/import_legacy_db.py legacy_backup/thinking_app_app.db
  ```

## Tests

```bash
pytest -v
```
