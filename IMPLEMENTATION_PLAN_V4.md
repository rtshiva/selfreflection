# Implementation Plan & Test Strategy — Tier 1 & Tier 2 (v4+)

Scope: All **Tier 1** (Items #1–#8) and **Tier 2** (Items #9–#12) enhancements, sequenced for lowest risk, zero throwaway migrations, and maximum effectiveness toward *Reality > Feelings*, *Learning > Productivity*, *Accuracy > Positivity*, and *Auditability > Automation*. *(Tier 3 complete rewrites excluded.)*

---

## Sequencing Overview

```mermaid
flowchart LR
    A["Phase A: Live Loop (#10, #12)"] --> B["Phase B: v4 Schema Migration"]
    B --> C["Phase C: Core Judgment (#1, #2, #3)"]
    C --> D["Phase D: Habit & Time-Series (#4, #5, #7)"]
    D --> E["Phase E: Resilience & Ecosystem (#6, #11, #8)"]
    E --> F["Phase F: Native iOS Companion (#9)"]
```

| Phase | Items | Effort | Risk | Dependency |
| :--- | :--- | :--- | :--- | :--- |
| **A. Live Loop** | #10 Scheduled Alerts/Digest, #12 Local M4 LLM Critic doc/check | Very Low | None | Current `v3` |
| **B. Schema v4** | Single additive migration for #1, #2, #3 (+ immutability update) | Low | Low | None |
| **C. Core Judgment** | #1 Decision Options/Reversible, #2 Premortem Hit Check, #3 Error Taxonomy | Low | Low | Phase B |
| **D. Analytics & Habits** | #4 Habit Cue Diagnostics, #5 Rolling Brier & Sparkline, #7 Time-Weighted Brier | Med | Low | Phase B |
| **E. Resilience & Tools** | #6 IndexedDB Offline Queue, #11 Vault Mirror (1 `.md`/entry), #8 Fermi Builder | Med–High | Med | Phase C |
| **F. Native iOS** | #9 SwiftUI Companion App (Widgets + Action Button) | High | Med | Stable `/api/*` |

---

## Phase A — Turn On the Live Feedback Loop (#10, #12)

### Tasks
1. Add `deploy/com.local.judgment-notify.plist` (daily morning `launchd` job running `scripts/notify_due.py`) and `deploy/com.local.judgment-digest.plist` (Sunday morning `scripts/weekly_digest.py --mirror-backup`).
2. Add Windows equivalents: `deploy/setup_windows_tasks.ps1` (registers Task Scheduler jobs for `notify_due.py` and `weekly_digest.py`).
3. Add a quick verification script/flag (`scripts/check_llm.py`) to test local Ollama/MLX connectivity against `CriticSuggestion`'s strict JSON contract (#12).

### Test Cases
* `notify_due.py` exits `0` with no stdout/notification when 0 entries are due.
* `notify_due.py` formats count and truncates >3 due items cleanly; never crashes on malformed `JUDGMENT_NTFY_URL`.
* `weekly_digest.py --mirror-backup` produces valid Markdown + exactly 1 new SQLite backup file.
* `check_llm.py` reports a clear error (non-zero exit) when `JUDGMENT_LLM_PROVIDER` is unset or unreachable, and validates mock JSON contract when mocked.

---

## Phase B — Single Additive `v4` Schema Migration

Group all new columns into **one** `v3 → v4` migration (`CURRENT_SCHEMA_VERSION = 4`) so we migrate once with a permanent `app_pre_v4_*.db` backup:

* `entries`:
  * `options_considered TEXT` (nullable — for decisions)
  * `is_reversible INTEGER CHECK(is_reversible IN (0,1))` (nullable — `0` = irreversible, `1` = reversible)
* `reviews`:
  * `premortem_hit TEXT CHECK(premortem_hit IN ('yes','no','na'))` (nullable)
  * `error_category TEXT CHECK(error_category IN ('bad_info','ignored_base_rate','model_error','timing','pure_luck','other'))` (nullable)
* `entries` trigger (`prevent_locked_entry_core_edit`):
  * Add `NEW.options_considered IS NOT OLD.options_considered` and `NEW.is_reversible IS NOT OLD.is_reversible` to the locked-field guard.
* *Note:* Time-weighted Brier (#7) requires **no schema changes** (derived from `committed_at`, `confidence_updates.updated_at`, and `reviews.reviewed_at`).
* Update `import_all_data()` and `render_markdown_export()` for v4 round-trip fidelity (preserving v2/v3 archive compatibility).

### Test Cases
* **`test_v3_to_v4_migration`**: Seed a `user_version = 3` DB with existing entries/reviews; run `init_db()`; assert `app_pre_v4_*.db` exists, `user_version == 4`, all old rows intact, and new columns are `NULL`.
* **`test_v4_immutability_trigger`**: Commit a decision with `options_considered` and `is_reversible = 0`; assert direct SQL `UPDATE` on either field fails with `IntegrityError`.
* **`test_v4_import_export_round_trip`**: Export a v4 archive (with new fields populated), reset DB, import back, and verify every v4 field matches. Import a v3 archive (missing v4 fields) and verify clean defaults.

---

## Phase C — Core Judgment Upgrades (#1, #2, #3)

### Tasks
1. **#1 Decision `Options Considered` & `Reversible?` (`think.js`, `api.py`, `lifecycle.py`)**
   * Shown only when `entry_type === 'decision'`.
   * Conditional rigor auto-opens the Rigor/Premortem panel whenever `is_reversible === 0` (irreversible!).
2. **#2 Premortem Hit Check (`due.js`, `api.py`, `lifecycle.py`)**
   * In Step 2 of **Two-Step Blind Review**, when `premortem_text` is non-empty, display the user's original premortem with a 3-pill check: `Yes — Predicted` (`yes`), `No — Surprise` (`no`), `N/A` (`na`).
3. **#3 Error Taxonomy (`due.js`, `history.js`, `analytics.js`, `queries.py`)**
   * In Step 2 of Blind Review, show optional 1-tap `error_category` chips (`bad_info`, `ignored_base_rate`, `model_error`, `timing`, `pure_luck`, `other`).
   * Add `error_breakdown()` to `GET /api/analytics` and render a compact count list on **Analytics**.

### Test Cases
* Creating a decision with `is_reversible = 0` persists cleanly; invalid `is_reversible = 2` returns `422`.
* Submitting a review with `premortem_hit = 'yes'` and `error_category = 'ignored_base_rate'` persists and renders in `History` & Markdown export.
* Invalid `premortem_hit` or `error_category` values return `422`.
* `error_breakdown()` returns `[]` on empty DB and accurately counts/sorts categories when populated (respecting `domain` filter).

---

## Phase D — Habit Diagnostics & Time-Series Intelligence (#4, #5, #7)

### Tasks
1. **#4 Habit Cue Diagnostics (`queries.py`, `habits.js`)**
   * Add `habit_diagnostics(logs)` returning:
     * `weakest_weekday` (weekday with highest miss rate, gated at `≥ 14` logged days)
     * `top_miss_reason` (most frequent `miss_reason` among missed logs, gated at `≥ 2` tagged misses)
     * `momentum`: `last_7` vs. `prev_7` (`improving` / `steady` / `slipping`)
   * Display a calm 1-line diagnostic hint on each habit card once unlocked.
2. **#5 Rolling Brier Trend + Update Sparkline (`queries.py`, `due.js`, `history.js`, `analytics.js`)**
   * Add `rolling_brier(domain, window_days)` (30d and 90d) + chronological series for an inline SVG trend chart on **Analytics**.
   * Add a compact inline SVG sparkline (`initial → u1 → u2`) on expanded entries in `Due` and `History`.
3. **#7 Time-Weighted Brier Score (`queries.py`, `analytics.js`)**
   * Compute piecewise-constant time-weighted Brier over `[committed_at, reviewed_at]`:
     $$\text{TW-BS}_i = \frac{\sum_k \Delta t_k \cdot (f_k - o_i)^2}{\sum_k \Delta t_k}$$
   * Fallback to `initial_confidence` if `horizon <= 0` or no updates exist. Display beside Initial/Latest Brier with a tooltip.

### Test Cases
* **Habit diagnostics:** Sparse habit (`<14` logs) returns `weakest_weekday = None`. Habit with 4 missed Sundays and 0 missed Mondays flags `Sunday`. `top_miss_reason` ignores `done`/`skipped` rows.
* **Rolling Brier:** Predictions outside the 30d window are excluded from 30d Brier while included in 90d and lifetime Brier. Empty window returns `None` cleanly.
* **Time-weighted Brier math:**
  * Entry with no updates: `TW-BS == initial_brier == latest_brier`.
  * Entry committed day 0 at `0.5`, updated day 9 to `1.0`, resolved `true` day 10: `TW-BS = 0.9*(0.25) + 0.1*(0.0) = 0.225` (exact tolerance `1e-4`).
  * Edge case: update timestamp before `committed_at` or after `reviewed_at` is clamped to `[committed_at, reviewed_at]`.

---

## Phase E — Offline Resilience & Ecosystem (#6, #11, #8)

### Tasks
1. **#6 Offline Write Queue (`IndexedDB` + Idempotency Key)**
   * Add optional `client_mutation_id` header/field support on `POST /api/entries`, `POST /api/entries/{id}/habit-logs`, and `POST /api/entries/{id}/messages` (small SQLite `processed_mutations` table) so replayed requests never duplicate entries/messages.
   * Build `static/js/offline_queue.js`: on network error (`fetch` rejection, not HTTP 4xx/5xx), enqueue mutation in `IndexedDB`, show a subtle `"Saved offline — will sync"` badge, and flush automatically on `online` event or app resume.
2. **#11 Obsidian / Plain-Markdown Vault Mirror (`scripts/vault_sync.py`)**
   * Generates **one `.md` file per entry** (`entries/0001-slug.md`) with clean YAML frontmatter (`id`, `type`, `domain`, `status`, `confidence`, `brier`, `review_date`) + `[[Principle]]` wikilinks + `principles/` index files.
   * Deterministic filename so re-runs update in place cleanly (no duplicate files).
3. **#8 Fermi / Decomposed Probability Builder (`think.js` modal)**
   * Pure client-side calculator (zero schema bloat): add 2–5 sub-events with probabilities and combine via `AND (product)`, `OR (1 - ∏(1-p))`, or `Weighted Average`.
   * Buttons: **Apply to Confidence** and **Paste breakdown into Scratchpad**.

### Test Cases
* **Idempotency:** Sending the same `client_mutation_id` twice to `POST /api/entries` creates exactly **1** entry and returns the same `entry_id`.
* **Offline replay:** Simulated `fetch` rejection queues a habit log; restoring connectivity flushes the queue in FIFO order and clears the badge.
* **Vault mirror:** Running `vault_sync.py` twice on the same DB produces the exact same file count and valid YAML frontmatter; locked titles with special characters (`: / ? *`) are sanitized for Windows & macOS filenames.
* **Fermi math:** `AND(0.5, 0.5) == 0.25`; `OR(0.5, 0.5) == 0.75`; `Weighted([(0.8, 0.75), (0.2, 0.25)]) == 0.70`; empty/out-of-range inputs guarded cleanly.

---

## Phase F — Native SwiftUI iOS Companion (#9)

### Tasks
1. Scaffold minimal SwiftUI project (`ios_companion/`) talking strictly to the existing OpenAPI `/api/*` endpoints (with `X-Judgment-Pin` stored in iOS Keychain).
2. Screens: **Today** (Due count + 1-tap Habit toggle), **Quick Capture** (Prediction/Decision/Habit), **Pulse Widget** (Brier + Due count + Streak).
3. Register **App Intents** for Siri & iPhone Action Button capture.

### Test Cases
* Backend contract verified via FastAPI OpenAPI schema check (no breaking changes to `/api/health`, `/api/entries`, `/api/entries/{id}/habit-logs`, `/api/analytics`).
* Keychain PIN header sent on every request; `401` presents clean PIN entry sheet (no infinite loop).
* Offline state shows cached last-known Pulse + queued capture draft.

---

## Verification Gate (Every Phase)

Before moving to the next phase:
1. All `static/js/**/*.js` pass `node --check`.
2. Full `pytest -v` passes (including prior regression tests + new phase tests).
3. GitHub Actions CI (`ubuntu-latest` & `macos-latest`) is green.
4. Manual smoke check on desktop + mobile viewport (`390×844`) and Service Worker cache version bumped when static assets change.
