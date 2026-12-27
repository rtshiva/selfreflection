"""Smart morning due-review alert script (zero spam when nothing is due).

Works directly against the local SQLite database—even if the web server is stopped.
Optional iOS push via ntfy: set JUDGMENT_NTFY_URL=https://ntfy.sh/your-private-topic
"""
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.db.repository import get_connection, init_db


def find_due_entries(today_str: str | None = None, db_path: Path | None = None) -> list[dict]:
    today = today_str or date.today().isoformat()
    path = init_db(db_path)
    conn = get_connection(path)
    try:
        rows = conn.execute(
            """
            SELECT entry_id, entry_type, statement, review_date
            FROM entries
            WHERE status = 'open'
              AND entry_type != 'habit'
              AND review_date IS NOT NULL
              AND review_date <= ?
            ORDER BY review_date ASC
            """,
            (today,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def format_alert_message(due: list[dict]) -> str:
    if not due:
        return ""
    sample = "; ".join(d["statement"][:48] for d in due[:3])
    more = f" (+{len(due) - 3} more)" if len(due) > 3 else ""
    return f"{len(due)} review(s) due: {sample}{more}"


def send_notification(title: str, message: str) -> None:
    ntfy_url = os.environ.get("JUDGMENT_NTFY_URL", "").strip()
    if ntfy_url and ntfy_url.startswith(("http://", "https://")):
        httpx.post(ntfy_url, content=message.encode("utf-8"), headers={"Title": title}, timeout=10.0)

    if sys.platform == "darwin":
        safe_title = title.replace('"', "'")
        safe_msg = message.replace('"', "'")
        subprocess.run(
            ["osascript", "-e", f'display notification "{safe_msg}" with title "{safe_title}"'],
            check=False,
        )
    else:
        print(f"[{title}] {message}")


def main() -> int:
    due = find_due_entries()
    if not due:
        return 0
    send_notification("Judgment Reviews Due", format_alert_message(due))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
