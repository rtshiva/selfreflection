# How to Use — Judgment & Forecasting App

A practical guide to building clearer judgment, sharper predictions, and honest habits using your local-first journal.

---

## The Core Loop (2–5 Minutes a Day)

```
Capture (Today / Think) → Anchor (Base Rate) → Think (Scratchpad) → Commit (Lock)
   → Update (When evidence shifts) → Blind Review → Learn → Promote Principle
```

* **Reality > Feelings:** Predictions lock once committed so you can't rewrite what you originally believed.
* **Process > Outcome:** Decisions score *how* you decided separately from whether you got lucky.
* **Local-First:** Everything lives in one SQLite file on your machine. No mandatory cloud, no mandatory AI.

---

## 1. Quick Start

* **Windows:** Double-click `start.bat` (or run `.\.venv\Scripts\python.exe run.py`).
* **macOS (M4):** Double-click `start.command` (or run `JUDGMENT_HOST=0.0.0.0 python run.py` to access from iPhone/iPad).
* **iOS (Home Screen App):** Open `http://<your-mac-name>.local:8000` (or your Tailscale HTTPS URL) in Safari → **Share → Add to Home Screen**.

---

## 2. Screen-by-Screen Guide

### Today (Home Screen)
* **Quick Capture bar:** Type a one-line thought and press `Enter` to save it as a draft immediately, or tap `+ Prediction` / `+ Decision` / `+ Habit`.
* **Due for Review:** Shows entries whose review date has arrived. Tap **Blind Review →** to record what happened honestly.
* **Time to Update?:** Surfaces open entries that are **past 50% of their timeline** with no confidence update yet.
* **Habits:** Tap any day pill in the 7-day strip to log directly from home.
* **Calibration Pulse:** Compact Brier Score & gauge—tap to open full **Analytics**.

### Think (Capture & Monologue Scratchpad)
1. **Pick a type:** `Prediction`, `Decision`, or `Habit` (or tap a **Template** chip like *Schedule bet* or *Purchase decision*).
2. **Write a clear statement.**
3. **For Predictions / Decisions:**
   * **Anchor on Outside-View Base Rate first** (*"How often does this happen in similar cases?"*). Both Base Rate and Confidence start **unset** on purpose—no autopilot defaults.
   * **Tap your Confidence** (`20%`–`95%` chips or slider). Once you have ≥3 scored predictions, a live **Calibration Nudge** strip shows your historical hit rate and gently flags over/underconfidence.
   * **Pick a Review Date** (`+1d`, `+1w`, `+2w`, `+1m`, `+3m`, or custom date).
   * **Domain:** Tap a domain chip (e.g., `tech`, `work`, `finance`, `health`) or type a custom one. Matching **Principles** float to the top automatically.
   * **Add Rigor** *(auto-opens if confidence is ≥80%, ≤20%, or ≥25 pts from base rate)*:
     * **Resolution Criteria** *(required for predictions)*: Write an observable yes/no condition. The built-in linter warns against vague words like *soon*, *better*, or *likely*.
     * **Premortem:** Imagine it already failed badly—write 1–3 concrete reasons why.
     * **Falsification Trigger:** What evidence would prove you wrong?
4. **Think It Through First (Monologue Scratchpad):**
   * Argue both sides before locking! `Enter` sends as **Self**, `Ctrl+Enter` sends as **Critic**. Tap any bubble to flip who said it.
   * Tap **Drop Critic Prompt** for a deterministic debiasing question (no AI required).
   * Optional: **Ask Local Critic** if you configured Ollama/MLX (see `README.md`).
5. **Save Draft** (editable/deletable anytime) or **Commit & Lock** (permanent immutable record).

### Due & Open (Updating, Amendments & Blind Review)
* **Update Confidence (Bayesian):** When real new evidence arrives, append a new probability + reason + reason type (`New evidence`, `Time decay`, `Base rate shift`, `Gut check`). Your original confidence is preserved.
* **Add Clarification / Amendment:** Fix typos or add context transparently with a timestamp—never silently rewriting the original.
* **Two-Step Blind Review:**
  * **Step 1:** Original confidence and premortem stay **hidden**. Record `Resolution` (`True` / `False` / `Ambiguous` / `Cancelled`), `Subjective Outcome` (for decisions), and `Actual Result`.
  * **Step 2:** Tap **Reveal & Continue**. Now your original belief and premortem appear—rate **Process Quality (1–5)**, **Surprise Level (1–5)**, and optionally write a **Learning**.
* **Archive:** Moves an entry out of your open queue without deleting history.

### History & Learnings
* Browse **Reviewed** or **Archived** entries and filter by search text.
* Expand any entry to inspect its criteria, updates, amendments, and review.
* Add new **Learnings** or click **Promote** on any saved learning to turn it into a reusable **Principle**.

### Habits (If–Then Tracking)
* Habits use **implementation intentions** (*"If [cue], then [action]"*).
* Tap any day in the **7-day strip** to cycle:
  * **Done** (green) — completed
  * **Missed** (soft red) — missed (unlocks 1-tap `miss_reason` chips for today: *forgot cue*, *low energy*, *friction*, *no time*)
  * **Skipped** (dashed gray) — sick/travel/rest day; **neutral** (does not break your streak and adjusts the 7-day denominator)

### Analytics
* Filter by **Domain** dropdown (`All domains`, each domain, or `(untagged)`).
* **Brier Score:** `0.00` is perfect, `0.25` is guessing `50%` on everything. Lower is better.
* **Brier Skill Score (BSS):** Shown once `n ≥ 3`. Positive `%` means you beat a coin flip; negative means you're currently worse than chance.
* **Log Score:** Strongly penalizes overconfident misses (`0%`/`100%` misses score `~13.82`, clamped at `1e-6`).
* **Update Delta:** Negative (`< 0`) means your Bayesian updates improved accuracy.
* **Calibration Curve:** Plots your **actual mean predicted probability** per decile against actual hit rate (shaded band = ±10% ideal zone).
* **Domain Breakdown Table:** Shows `n`, hit rate, average confidence, Brier score, and excluded (`ambiguous`/`cancelled`) counts per domain.
* **Anti-Resulting Lists:** Flags **Lucky Bad Process** (`PQ ≤ 2` + good outcome) and **Unlucky Good Process** (`PQ ≥ 4` + bad outcome).

### Rules & Data (Principles, Backups, Export & Reset)
* **Principles:** Create, edit, or delete reusable judgment rules.
* **Create SQLite Backup:** Saves an immediate snapshot (keeps latest 20 routine backups; migration/import/reset snapshots are kept permanently).
* **Download Markdown / JSON:** Plain open formats so your data outlives the app.
* **Import JSON:** Restores/imports a JSON archive (validates first, takes a permanent pre-import backup).
* **Reset All Data:** Requires typing `RESET`; permanently backs up the current DB to `backups/app_reset_*.db` before wiping clean.

---

## 3. Desktop Keyboard Shortcuts

| Key | Action |
| :--- | :--- |
| `T` | Today |
| `N` | Think / New Entry |
| `D` | Due & Open |
| `H` | Habits |
| `A` | Analytics |
| `R` | Rules & Data |
| `/` | Jump to History & focus search |
| `Enter` / `Ctrl+Enter` | Send as **Self** / **Critic** (inside scratchpad) |

---

## 4. Suggested Weekly Ritual (10 Minutes, Sunday)

1. Open **Today** → clear any **Due for Review** items with blind two-step review.
2. Check **Time to Update?** → update open bets where new evidence arrived.
3. Glance at **Habits** → spot repeated miss reasons and simplify your `If [cue]` if needed.
4. Open **History** → promote 1–2 real lessons into **Principles**.
5. Run `python scripts/weekly_digest.py --out <your-vault> --mirror-backup` (or automate it with `launchd`/Task Scheduler).
