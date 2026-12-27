# SwiftUI iOS Companion (Phase F Starter Spec)

This optional native iOS client talks strictly to the existing FastAPI OpenAPI contract (`/api/*`) hosted on your Mac (M4) over LAN (`http://<mac>.local:8000`) or Tailscale HTTPS.

## Key Design
* **Auth:** Store `JUDGMENT_PIN` in the iOS **Keychain** and attach `X-Judgment-Pin` on every request.
* **No silent defaults:** Keep confidence and base rate blank until tapped.
* **Idempotency:** Generate a UUID `client_mutation_id` per offline-queued mutation (`POST /api/entries`, `/messages`, `/habit-logs`).

## Suggested Views
1. **TodayView:** Calls `GET /api/entries?status=open`, `GET /api/entries?entry_type=habit&status=open&today=YYYY-MM-DD`, `GET /api/analytics/stale`, and `GET /api/analytics`.
2. **QuickCaptureView:** Calls `POST /api/entries` (with `client_mutation_id`).
3. **PulseWidget (WidgetKit):** Displays `brier.latest_brier`, `due_count`, and top habit `current_streak`.
4. **LogPredictionIntent (AppIntents):** Powers Siri & iPhone Action Button quick capture.

Open `/docs` on your running server (`http://127.0.0.1:8000/docs`) to generate Swift `Codable` models directly from the live OpenAPI schema.
