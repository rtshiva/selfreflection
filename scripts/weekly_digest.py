"""Generate a weekly Markdown reflection digest (+ optional SQLite backup copy).

Usage:
    python scripts/weekly_digest.py [--out ~/Documents/Obsidian/Judgment] [--mirror-backup]
"""
import argparse
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.analytics.queries import analytics_dashboard, habit_stats
from backend.db.repository import backup_db, get_habit_logs, init_db, list_entries


def build_weekly_digest(today_str: str | None = None, db_path: Path | None = None) -> str:
    today = today_str or date.today().isoformat()
    init_db(db_path)
    week_ago = (date.fromisoformat(today) - timedelta(days=7)).isoformat()

    open_entries = [e for e in list_entries(status="open") if e["entry_type"] != "habit"]
    due_now = [e for e in open_entries if e.get("review_date") and e["review_date"] <= today]
    habits = list_entries(entry_type="habit", status="open")
    reviewed = list_entries(status="reviewed")
    analytics = analytics_dashboard()
    b = analytics["brier"]

    lines = [
        f"# Weekly Judgment Digest — {today}",
        "",
        f"Window: `{week_ago}` → `{today}`",
        "",
        "## Calibration Snapshot",
        f"- **Latest Brier Score:** `{b['latest_brier'] if b['latest_brier'] is not None else 'N/A'}` (baseline `0.25`)",
        f"- **Initial Brier Score:** `{b['initial_brier'] if b['initial_brier'] is not None else 'N/A'}`",
        f"- **Update Delta:** `{b['update_delta'] if b['update_delta'] is not None else 'N/A'}`",
        f"- **Scored Predictions:** `{b['count']}` (excluded `{b['excluded_count']}`)",
        f"- **Total Reviewed:** `{len(reviewed)}` | **Open:** `{len(open_entries)}` | **Due Now:** `{len(due_now)}`",
        "",
    ]

    if due_now:
        lines.append("## Reviews Due")
        for e in due_now:
            lines.append(f"- [ ] **{e['statement']}** (`{e['entry_type']}`, due `{e['review_date']}`)")
        lines.append("")

    if habits:
        lines.append("## Habit Streaks")
        for h in habits:
            st = habit_stats(get_habit_logs(h["entry_id"]), today_str=today)
            lines.append(f"- **{h['statement']}** — `{st['current_streak']}d` streak (`{st['done_last_7']}/7`, `{st['done_last_30']}/30`)")
        lines.append("")

    return "\n".join(lines)


def write_digest(out_dir: Path, mirror_backup: bool = False) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    today = date.today().isoformat()
    digest_path = out_dir / f"judgment_digest_{today}.md"
    digest_path.write_text(build_weekly_digest(today), encoding="utf-8")
    if mirror_backup:
        snap = backup_db()
        if snap and snap.exists():
            shutil.copy2(snap, out_dir / snap.name)
    return digest_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, help="Output folder (e.g. Obsidian vault or iCloud Drive)")
    parser.add_argument("--mirror-backup", action="store_true", help="Also copy a SQLite backup snapshot")
    args = parser.parse_args()
    path = write_digest(Path(args.out).expanduser(), mirror_backup=args.mirror_backup)
    print(f"Wrote digest: {path}")
