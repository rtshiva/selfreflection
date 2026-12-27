# Judgment & Forecasting App

Local-first web application (FastAPI + SQLite + responsive PWA) built to run natively on **Windows** and **macOS (Apple Silicon M4)** and to be accessed comfortably from **iOS devices**.

## Quick Start

### Windows (PowerShell)
```powershell
cd selfreflection_tool
.\.venv\Scripts\python.exe run.py
```
Open `http://127.0.0.1:8000`.

### macOS (M4 / Apple Silicon)
```bash
cd selfreflection_tool
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
JUDGMENT_HOST=0.0.0.0 python run.py
```
* **SQLite location:** `~/Library/Application Support/judgment_app/app.db` (Windows: `%LOCALAPPDATA%\judgment_app\app.db`), overridable with `JUDGMENT_DB_PATH`.
* **Automatic backups:** Written to `<data_dir>/backups/` on startup (keeps latest 20).

## Auto-Start on macOS M4 (`launchd`)

1. Edit `deploy/com.local.judgment-app.plist` with your actual `judgment_app` path.
2. Copy to `~/Library/LaunchAgents/com.local.judgment-app.plist`.
3. Load it:
   ```bash
   launchctl load ~/Library/LaunchAgents/com.local.judgment-app.plist
   ```

## Accessing from iOS (iPhone / iPad)

* **Home Wi-Fi:** Open `http://<your-mac-name>.local:8000` in Safari → Share → **Add to Home Screen**.
* **Anywhere + Full PWA/Service Worker:** Run [Tailscale](https://tailscale.com) on the M4 Mac and iOS device and enable Tailscale HTTPS (`tailscale serve https / http://127.0.0.1:8000`).
* **Optional PIN:** Set `JUDGMENT_PIN=yourpin` to require a PIN on `/api/*` when exposed on LAN.

## Tests

```bash
pytest -v
```
