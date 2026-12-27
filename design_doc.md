# 🧠 Personal Judgment & Forecasting System

**High-Level Design (HLD), Low-Level Design (LLD) & Architecture Decision Record (ADR)**

---

## 1. PURPOSE & VISION

### 1.1 Objective

Build a **local-first, cross-platform web application** (Windows, macOS Apple Silicon M4, and mobile access from iOS) that helps a user:

* Reflect on decisions, predictions, and habits
* Track confidence vs. reality with proper scoring
* Learn from outcomes without hindsight bias
* Improve future judgment and forecasting skill over time

### 1.2 Core Philosophy

* **Reality > Feelings**
* **Learning > Productivity**
* **Accuracy > Positivity**
* **Auditability > Automation**
* **Immutable Commitments:** Once a prediction or decision is committed, the original statement, resolution criteria, initial confidence, and timestamp cannot be edited—only amended via append-only updates and reviews.
* **Scratchpad → Commit Separation:** Free-form thinking (Monologue-style self-dialogue) is frictionless and editable; committing an entry to be scored is deliberate and locked.

The system must make it *easy to think clearly* and *hard to lie to oneself*.

### 1.3 Local-First Principles (Ink & Switch / Kleppmann)

* **No spinners / instant feel:** Local reads and writes hit SQLite with minimal latency.
* **Single source of truth & portability:** One pinned SQLite file on disk (never relative to the working directory), identical binary format across Windows x64 and macOS ARM64.
* **Offline-resilient UI:** Client-side draft buffering ensures a reflection typed on iOS is not lost if Wi-Fi drops temporarily.
* **Long-term preservation:** One-click/automated export to plain Markdown and JSON so data outlives the app.
* **User ownership & privacy:** Zero mandatory cloud services, zero mandatory external APIs.

---

## 2. ARCHITECTURE DECISION RECORD (ADR): TECH STACK

### 2.1 Decision

Use **Python (FastAPI + SQLite + Pydantic)** as the backend API & static host, paired with a **responsive TypeScript SPA/PWA frontend (Svelte/Vite or React/Vite)** compiled to static files and served by the same single FastAPI process.

### 2.2 Requirements Driving the Choice

1. **Cross-platform host:** Develop on Windows, host reliably on **macOS (M4 / ARM64)** with native performance and minimal setup.
2. **iOS access:** Use comfortably from **iPhone/iPad** (Safari + "Add to Home Screen" PWA) over LAN or Tailscale.
3. **Reuse existing work:** Preserve the current `thinking_app` Python domain logic, SQLite schema concepts, and `pytest` suite.
4. **No Streamlit bottlenecks:** Eliminate full-script reruns, slow mobile UX, and form-heavy interaction lag.
5. **Future extensibility:** Clean JSON/OpenAPI contract allows adding a native SwiftUI iOS app or local LLM integration later without rewriting the core.

### 2.3 Alternatives Considered & Why They Were Not Chosen

| Option | Verdict | Reason |
| :--- | :--- | :--- |
| **WinUI 3 / C# (like Monologue)** | Rejected | Windows-only; cannot run natively on macOS M4 or serve iOS devices without a separate backend/sync system. |
| **Streamlit (current prototype)** | Rejected | Full-script reruns on every click break Monologue-style instant interaction; poor mobile/PWA ergonomics on iOS; weak separation of API vs. UI. |
| **Go / Rust single binary + SQLite** | Deferred | Great deployment story on macOS M4, but throws away existing Python domain/test code and slows down future local LLM/data-science tooling integration. |
| **Node / Next.js** | Rejected | Heavier runtime/toolchain for a single-user local app; weaker reuse of existing Python analytics and `pytest` suite. |
| **Electron / Tauri desktop app** | Deferred | Desktop packaging does not solve iOS LAN access; FastAPI + PWA can still be wrapped in Tauri/WebView2 later if a native window is ever desired. |

### 2.4 Why This Stack Wins for Windows + macOS M4 + iOS

* **Single deployable process in production:** FastAPI serves both `/api/*` and the compiled static PWA bundle—no separate frontend server needed on the M4 host.
* **Native Apple Silicon (M4) & Windows support:** Python, `sqlite3`, FastAPI, and Uvicorn all run natively on both `win-x64` and `darwin-arm64`.
* **Best-in-class iOS web experience:** A compiled SPA/PWA supports touch-friendly controls, `viewport-fit=cover` safe-area insets, dark/light theme parity, instant chat-style self-dialogue, and local draft caching (`localStorage` / `IndexedDB`).
* **Clean migration path:** Existing `thinking_app/core`, `db`, `analytics`, and `tests/` port directly with minimal friction.
* **Optional native iOS path:** Because the backend is a documented OpenAPI REST service, a SwiftUI client can be built later against the exact same SQLite database without changing server logic.

---

## 3. NON-FUNCTIONAL REQUIREMENTS (GLOBAL)

### 3.1 Data & Storage

* SQLite is the **single source of truth**, stored at an explicit configured path (e.g., `THINKING_APP_DB_PATH` env var or OS user data dir, never relative to `cwd`).
* WAL mode enabled (`PRAGMA journal_mode = WAL;`) and foreign keys enforced (`PRAGMA foreign_keys = ON;`).
* Data must be normalized, human-readable, and queryable without app code.
* No opaque JSON blobs in core tables.
* Periodic automated backup snapshots of the SQLite file + Markdown/JSON export.

### 3.2 Networking & Cross-Device Access

* Bind to `127.0.0.1` by default for local-only use; opt-in `0.0.0.0` for LAN access.
* Optional PIN/passcode auth when exposed on LAN.
* **iOS Hosting Recommendation:**
  * *Home Wi-Fi only:* Access via macOS mDNS hostname (e.g., `http://<mac-name>.local:8000`).
  * *Anywhere + full PWA capabilities:* Use **Tailscale** with Tailscale HTTPS certificates. iOS Safari requires HTTPS for full Service Worker offline caching and seamless Home Screen PWA behavior.
* **macOS M4 Auto-Start:** Run as a lightweight `launchd` agent plist so the server survives reboots silently.

### 3.3 LLM Usage (Optional, Stage 4)

* LLM is **assistive only**—app must work 100% offline without any LLM configured.
* All LLM interactions must be logged, reproducible, and replaceable (local Ollama/MLX on M4 or cloud API).
* No silent LLM decisions; strict JSON contract validation.

### 3.4 Testing

* Unit tests mandatory (`pytest`) for:
  * Schema constraints & immutability rules
  * Entry lifecycle & review separation
  * Scoring math (Brier score, calibration buckets, update deltas)
  * API contract & LLM JSON contract
* Backend logic must never live inside UI components.

---

# 🧱 HIGH LEVEL DESIGN (HLD)

---

## 4. SYSTEM OVERVIEW

### 4.1 User Flow (Unified Mental Loop)

```
Think (Monologue Thread) → Structure → Base Rate & Premortem → Commit (Lock) → Update (Optional) → Review → Learn → Improve
```

### 4.2 Entry Types

An **Entry** represents one of:

* **Prediction:** Resolves to a verifiable outcome (`true`, `false`, `ambiguous`, `cancelled`) and is scored with **Brier score** and calibration curves.
* **Decision:** Tracks both **outcome** (`better`/`same`/`worse`) and **process quality** (`1–5`) separately to prevent *resulting* bias (Annie Duke).
* **Habit:** Modeled with **implementation intentions** (*"If [cue], then [action]"*, Gollwitzer) and repeated adherence check-ins rather than a single one-off Brier score.

---

## 5. MODULE-LEVEL ARCHITECTURE

| Layer / Module | Responsibility |
| :--- | :--- |
| **Web PWA (TypeScript / Svelte or React)** | Responsive desktop + iOS UI, Monologue-style thread view, local draft buffer, offline read shell |
| **API (FastAPI + Pydantic)** | Validation, REST/OpenAPI endpoints, LAN/PIN auth, static asset serving |
| **Core (`core/`)** | Lifecycle rules, immutability enforcement, premortem/bias engine, scoring math (Brier, calibration) |
| **DB (`db/`)** | Versioned SQLite migrations, repository queries, WAL/FK enforcement, backups |
| **Analytics (`analytics/`)** | Read-only SQL/Python calibration, domain breakdown, overconfidence, lucky-bad-process, update delta |
| **Export (`export/`)** | Human-readable Markdown + JSON archive generation |
| **LLM (`llm/`, optional)** | Prompting, strict JSON parsing, `llm_logs` auditing, local MLX/Ollama or API adapter |
| **Tests (`tests/`)** | Automated `pytest` verification without UI |

---

## 6. DEPLOYMENT MODEL

### Development (Windows)
* Run FastAPI (`uvicorn`) + Vite dev server locally, or single FastAPI serving built assets.
* SQLite file at configured local path (e.g., `%LOCALAPPDATA%\thinking_app\app.db`).

### Hosting (macOS M4)
* Single Python process via `uvicorn` managed by `launchd` (starts automatically on login).
* SQLite file at `~/Library/Application Support/thinking_app/app.db` (included in Time Machine / scheduled backups).
* Accessed from Mac browser, Windows laptop, or **iOS devices** over LAN (`http://*.local:8000`) or **Tailscale HTTPS**.
* Zero Docker requirement for simplicity (optional Dockerfile provided if desired).

---

# 🧱 LOW LEVEL DESIGN (LLD)

---

## 7. DATABASE DESIGN (SQLite)

### 7.1 Design Rules

* No cascading deletes
* Explicit foreign keys (`PRAGMA foreign_keys = ON`)
* ISO-8601 UTC timestamps
* Probabilities stored as `REAL CHECK(val BETWEEN 0 AND 1)`
* Committed entries are immutable at the application & trigger/check layer (`is_locked = 1`)

---

### 7.2 Core Tables

#### 7.2.1 `entries`

```sql
CREATE TABLE entries (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_type TEXT CHECK(entry_type IN ('prediction','decision','habit')) NOT NULL,
    domain TEXT,
    statement TEXT NOT NULL,
    resolution_criteria TEXT,          -- Required before lock for prediction/decision
    base_rate REAL CHECK(base_rate BETWEEN 0 AND 1), -- Outside view (Kahneman/Tetlock)
    initial_confidence REAL CHECK(initial_confidence BETWEEN 0 AND 1),
    premortem_text TEXT,               -- Prospective hindsight: "It failed—why?" (Klein)
    falsification_trigger TEXT,        -- What evidence would prove me wrong?
    cue_if TEXT,                       -- Habit implementation intention: "If [cue]..."
    action_then TEXT,                  -- Habit implementation intention: "...then [action]"
    created_at TEXT NOT NULL,
    committed_at TEXT,
    review_date TEXT,                  -- Required for prediction/decision before lock
    status TEXT CHECK(status IN ('draft','open','reviewed','archived')) DEFAULT 'draft',
    is_locked INTEGER CHECK(is_locked IN (0,1)) DEFAULT 0
);
```

#### 7.2.2 `thought_messages` *(Monologue-Style Scratchpad)*

Allows free-form self-dialogue attached to an entry before (or during) commitment.

```sql
CREATE TABLE thought_messages (
    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    role TEXT CHECK(role IN ('self','critic')) NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);
```

#### 7.2.3 `confidence_updates` *(Bayesian Updating)*

Appended whenever new evidence shifts belief—never overwrites `initial_confidence`.

```sql
CREATE TABLE confidence_updates (
    update_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    new_confidence REAL CHECK(new_confidence BETWEEN 0 AND 1) NOT NULL,
    reason TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);
```

#### 7.2.4 `assumptions`

```sql
CREATE TABLE assumptions (
    assumption_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    assumption_text TEXT NOT NULL,
    confidence REAL CHECK(confidence BETWEEN 0 AND 1),
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);
```

#### 7.2.5 `reasons`

```sql
CREATE TABLE reasons (
    reason_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    reason_text TEXT NOT NULL,
    weight REAL CHECK(weight BETWEEN 0 AND 1),
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);
```

#### 7.2.6 `bias_checks`

Optional structured labels complementing the premortem.

```sql
CREATE TABLE bias_checks (
    bias_check_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    bias_type TEXT NOT NULL,
    question TEXT NOT NULL,
    user_response TEXT CHECK(user_response IN ('yes','no','unsure')),
    note TEXT,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);
```

#### 7.2.7 `reviews` *(Separates Resolution, Outcome & Process Quality)*

```sql
CREATE TABLE reviews (
    review_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER UNIQUE NOT NULL,
    resolution TEXT CHECK(resolution IN ('true','false','ambiguous','cancelled')),
    subjective_outcome TEXT CHECK(subjective_outcome IN ('better','same','worse')),
    process_quality INTEGER CHECK(process_quality BETWEEN 1 AND 5),
    actual_result TEXT,
    surprise_level INTEGER CHECK(surprise_level BETWEEN 1 AND 5),
    reviewed_at TEXT NOT NULL,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);
```

#### 7.2.8 `habit_logs`

```sql
CREATE TABLE habit_logs (
    habit_log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    log_date TEXT NOT NULL,
    completed INTEGER CHECK(completed IN (0,1)) NOT NULL,
    note TEXT,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);
```

#### 7.2.9 `learnings`, `principles`, `principle_links`

```sql
CREATE TABLE learnings (
    learning_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    learning_text TEXT NOT NULL,
    category TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);

CREATE TABLE principles (
    principle_id INTEGER PRIMARY KEY AUTOINCREMENT,
    principle_text TEXT NOT NULL,
    domain TEXT,
    created_at TEXT NOT NULL,
    times_applied INTEGER DEFAULT 0
);

CREATE TABLE principle_links (
    entry_id INTEGER NOT NULL,
    principle_id INTEGER NOT NULL,
    PRIMARY KEY(entry_id, principle_id),
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id),
    FOREIGN KEY(principle_id) REFERENCES principles(principle_id)
);
```

#### 7.2.10 `llm_logs`

```sql
CREATE TABLE llm_logs (
    llm_log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    prompt TEXT NOT NULL,
    response TEXT NOT NULL,
    purpose TEXT,
    is_valid INTEGER CHECK(is_valid IN (0,1)) NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);
```

---

## 8. RESEARCH-BACKED BUSINESS LOGIC

### 8.1 Entry Lifecycle & Immutability

* Entries begin as `draft` (freely editable, attach `thought_messages` like Monologue).
* **Commit** transitions `draft → open`, sets `is_locked = 1` and `committed_at`.
  * `prediction` and `decision` **must** have `resolution_criteria` and `review_date` before commit.
  * Once `is_locked = 1`, `statement`, `resolution_criteria`, `base_rate`, `initial_confidence`, and `created_at` are immutable.
* Beliefs evolve only via `confidence_updates`.
* Only one `review` per entry is allowed; review transitions `open → reviewed`.
* Learnings require a completed review; converting a learning to a principle requires explicit user approval.

### 8.2 Scoring & Analytics Rules

* **Brier Score (for resolved predictions where `resolution IN ('true','false')`):**
  $$BS = \frac{1}{N} \sum_{i=1}^{N} (f_i - o_i)^2 \quad \text{where } o_i \in \{0, 1\}$$
  * Displayed alongside the uninformative `0.25` (always guessing `50%`) baseline.
  * Compute both **Initial Brier Score** (using `initial_confidence`) and **Updated/Latest Brier Score** (using the last `confidence_update`) to measure whether updates helped or hurt.
* **Exclude `ambiguous` and `cancelled`** from Brier and calibration calculations; display their count separately so users notice poorly specified predictions.
* **Calibration Curve:** Group into 10% buckets with sample count `n` displayed per bucket.
* **Overconfidence Flag:** `confidence >= 0.7` and `resolution = 'false'` (or `subjective_outcome = 'worse'`).
* **Anti-Resulting Flag:** `process_quality <= 2` with `resolution = 'true'` or `subjective_outcome = 'better'` ("lucky bad process"), and `process_quality >= 4` with `resolution = 'false'` or `subjective_outcome = 'worse'` ("unlucky good process").

### 8.3 Premortem & Debiasing Engine

* Primary intervention (prospective hindsight): *"Imagine it is past the review date and this failed badly. What are the 1–3 most likely reasons it happened?"*
* Secondary intervention (consider-the-opposite): *"What concrete evidence would make you drop your confidence below 20%?"*
* Optional bias checklist tags (`confirmation_bias`, `overconfidence`, `availability_bias`, `sunk_cost_fallacy`) stored permanently.

---

## 9. LLM DESIGN (STRICT, OPTIONAL)

### 9.1 Allowed Tasks

* Act as **Critic / Devil's Advocate** inside `thought_messages` (only when requested by user)
* Draft candidate premortem failure modes
* Flag vague/unfalsifiable `resolution_criteria`
* Suggest candidate assumptions or summarize completed learnings

### 9.2 Forbidden Tasks

* Assign `base_rate` or `confidence`
* Decide `resolution`, `subjective_outcome`, or `process_quality`
* Create or modify `principles` without explicit user approval

### 9.3 Prompt Contract

All LLM responses must be valid JSON matching a strict Pydantic schema. Invalid output is rejected and logged with `is_valid = 0`.

---

## 10. UI / UX DESIGN (DESKTOP + iOS PWA)

### 10.1 Navigation (Bottom Tab Bar on iOS, Sidebar on Desktop)

* **Think / New Entry** — Monologue-style Self/Critic scratchpad that crystallizes into a structured Entry card.
* **Due & Open** — Open entries (allow Bayesian `confidence_updates`) and Reviews Due (separated resolution / outcome / process quality).
* **Habits** — Fast daily/weekly `If [cue] → then [action]` check-ins.
* **Analytics** — Brier score (initial vs. updated vs. `0.25`), calibration chart with `n` counts, domain filter, lucky-bad-process & overconfidence lists.
* **Principles** — Reusable rules surfaced automatically during new entry creation.

### 10.2 iOS-Specific UX Requirements

* `viewport-fit=cover` + CSS safe-area insets for notch / Dynamic Island / Home indicator.
* Minimum `44×44px` touch targets for buttons, sliders, and radio controls.
* Local draft persistence (`localStorage` / `IndexedDB`) for in-progress `thought_messages` and draft entries.
* Web App Manifest + icons for "Add to Home Screen".

---

# 🧪 TEST PLAN (MANDATORY)

---

## 11. AUTOMATED TESTS (`pytest`)

1. **Schema & Immutability Tests:** Invalid probabilities rejected, FK integrity enforced, editing locked entry fields blocked, double review prevented.
2. **Lifecycle Tests:** `draft → open (locked) → confidence_update → review → learning → principle` transitions verified; `habit` skips one-off Brier review.
3. **Scoring & Analytics Tests:** Brier score exactness (0.0 perfect, 0.25 at 0.5, 1.0 maximally wrong on binary), `ambiguous`/`cancelled` excluded, sparse/empty DB returns cleanly with no division by zero.
4. **API & Export Tests:** OpenAPI contract tests, Markdown/JSON export round-trip integrity.
5. **LLM Contract Tests:** Missing/extra JSON keys rejected, invalid outputs logged with `is_valid = 0`.

---

# 🚀 IMPLEMENTATION STAGES

---

## STAGE 1 – Core Local-First Backend & Data Migration
* FastAPI app structure, explicit DB path config, versioned SQLite migrations (WAL + FKs).
* Port existing `thinking_app` domain logic and `pytest` suite.
* Implement immutability rules, `resolution_criteria`, `base_rate`, `premortem_text`, `confidence_updates`, and separated `reviews`.
* Implement Brier score + calibration analytics endpoints.

## STAGE 2 – Responsive Web PWA (Desktop + iOS)
* TypeScript SPA/PWA (Svelte/Vite or React/Vite) compiled and served by FastAPI.
* Monologue-style `thought_messages` scratchpad + crystallize-to-Entry workflow.
* Mobile-first iOS layout, safe-area insets, local draft buffering, Web App Manifest.

## STAGE 3 – Habits, Durability & macOS M4 Hosting
* `habit_logs` with `If [cue] → then [action]` check-ins.
* Automated SQLite backup snapshots + Markdown/JSON export.
* `launchd` plist for macOS M4 auto-start + Tailscale HTTPS setup docs for iOS PWA.
* Optional PIN auth when exposed on LAN.

## STAGE 4 – Optional Local/Cloud LLM Critic
* `llm_logs` table + Pydantic contract validation.
* Adapter supporting local Apple Silicon inference (Ollama / MLX on M4) or cloud APIs.
* Opt-in Critic suggestions inside `thought_messages`, premortem drafts, and resolution-criteria checks.

---

# ✅ DEFINITION OF DONE

The rewrite is complete when:

* It runs natively on both Windows and macOS (M4) from a single codebase and single pinned SQLite file.
* It installs and operates smoothly from an iOS device over LAN / Tailscale HTTPS.
* Committed predictions are immutable and scored with Brier score + calibration curves (excluding ambiguous/cancelled).
* Decisions score process quality separately from outcome.
* All data exports cleanly to plain Markdown/JSON, and all backend tests pass independently of the UI.
