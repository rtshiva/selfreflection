from pathlib import Path

from scripts.notify_due import find_due_entries, format_alert_message
from scripts.weekly_digest import build_weekly_digest, write_digest


def test_notify_due_silent_when_none_and_formats_when_present(client, temp_db):
    assert find_due_entries("2026-12-27", temp_db) == []
    assert format_alert_message([]) == ""

    client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "statement": "Ship automation scripts",
            "resolution_criteria": "Scripts exist",
            "initial_confidence": 0.8,
            "review_date": "2026-12-27",
            "commit_now": True,
        },
    )
    due = find_due_entries("2026-12-27", temp_db)
    assert len(due) == 1
    msg = format_alert_message(due)
    assert "1 review(s) due" in msg
    assert "Ship automation scripts" in msg


def test_weekly_digest_and_backup_mirror(client, temp_db, tmp_path):
    client.post(
        "/api/entries",
        json={
            "entry_type": "habit",
            "statement": "Evening journal",
            "cue_if": "After dinner",
            "action_then": "Write 3 lines",
            "commit_now": True,
        },
    )
    md = build_weekly_digest("2026-12-27", temp_db)
    assert "# Weekly Judgment Digest" in md
    assert "Evening journal" in md

    out_dir = tmp_path / "obsidian"
    digest_path = write_digest(out_dir, mirror_backup=True)
    assert digest_path.exists()
    assert len(list(out_dir.glob("app_*.db"))) == 1
