import sqlite3
import pytest

from backend.db.repository import delete_draft_entry, get_connection, get_thought_messages
from backend.llm.critic import log_llm_call, parse_critic_response, request_critic_suggestion
from scripts.import_legacy_db import migrate


def test_delete_draft_entry_preserves_locked_children(client):
    """Direct repository call on a locked entry MUST NOT wipe its child rows."""
    eid = client.post(
        "/api/entries",
        json={
            "entry_type": "prediction",
            "statement": "Locked entry with thoughts",
            "resolution_criteria": "Check X",
            "initial_confidence": 0.7,
            "review_date": "2027-01-01",
            "commit_now": False,
        },
    ).json()["entry_id"]
    client.post(f"/api/entries/{eid}/messages", json={"role": "self", "text": "Keep me"})
    client.post(f"/api/entries/{eid}/commit")

    assert delete_draft_entry(eid) is False
    msgs = get_thought_messages(eid)
    assert len(msgs) == 1
    assert msgs[0]["text"] == "Keep me"


def test_delete_draft_with_llm_logs_detaches_fk_instead_of_500(client, temp_db):
    eid = client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Draft with LLM log"},
    ).json()["entry_id"]
    log_id = log_llm_call(eid, "ollama", "llama3.2", "prompt", "{}", "critic_suggest", False)

    resp = client.delete(f"/api/entries/{eid}")
    assert resp.status_code == 200

    conn = get_connection(temp_db)
    try:
        row = conn.execute("SELECT entry_id FROM llm_logs WHERE llm_log_id = ?", (log_id,)).fetchone()
        assert row is not None and row["entry_id"] is None
    finally:
        conn.close()


def test_import_rejects_bad_payload_before_creating_backup(client, tmp_path):
    bdir = tmp_path / "backups"
    before = list(bdir.glob("app_pre_import_*.db")) if bdir.exists() else []

    for bad in [
        {"principles": None, "entries": []},
        {"principles": [], "entries": "not-a-list"},
        {"principles": [{"principle_text": ""}], "entries": []},
        {"principles": [], "entries": [{"entry_type": "bogus", "statement": "Hi"}]},
    ]:
        resp = client.post("/api/import/json", json=bad)
        assert resp.status_code == 400

    after = list(bdir.glob("app_pre_import_*.db")) if bdir.exists() else []
    assert len(after) == len(before)


def test_import_reports_skipped_principle_links_and_handles_nulls(client):
    payload = {
        "principles": [],
        "entries": [
            {
                "entry_type": "prediction",
                "statement": "Valid with nulls",
                "is_locked": None,
                "status": None,
                "thought_messages": None,
                "principles": [{"principle_id": 999}],
                "habit_logs": None,
            }
        ],
    }
    resp = client.post("/api/import/json", json=payload)
    assert resp.status_code == 200
    stats = resp.json()
    assert stats["entries_imported"] == 1
    assert stats["skipped_principle_links"] == 1


def test_parse_critic_response_strips_markdown_code_fences():
    wrapped = """```json
    {"critique": "Watch for optimism bias", "premortem_risks": ["Underestimated effort"], "resolution_feedback": "Add deadline"}
    ```"""
    parsed = parse_critic_response(wrapped)
    assert parsed.critique == "Watch for optimism bias"
    assert parsed.premortem_risks == ["Underestimated effort"]

    with pytest.raises(ValueError, match="Empty"):
        parse_critic_response("")


def test_critic_rejects_non_http_base_url(monkeypatch):
    monkeypatch.setenv("JUDGMENT_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("JUDGMENT_LLM_BASE_URL", "file:///etc/passwd")
    with pytest.raises(RuntimeError, match="http://"):
        request_critic_suggestion({"entry_id": 1, "entry_type": "prediction", "statement": "Test"})


def test_invalid_calendar_dates_return_4xx_not_500(client):
    assert client.get("/api/entries?entry_type=habit&today=2026-02-30").status_code == 400
    assert client.post(
        "/api/entries",
        json={"entry_type": "prediction", "statement": "Bad date", "review_date": "2026-02-30"},
    ).status_code == 422
    eid = client.post(
        "/api/entries",
        json={"entry_type": "habit", "statement": "H", "cue_if": "A", "action_then": "B", "commit_now": True},
    ).json()["entry_id"]
    assert client.post(
        f"/api/entries/{eid}/habit-logs",
        json={"log_date": "2026-13-45", "completed": True},
    ).status_code == 422


def test_legacy_migration_blocks_double_run_without_force(tmp_path):
    legacy = tmp_path / "old.db"
    target = tmp_path / "new.db"
    src = sqlite3.connect(str(legacy))
    src.executescript(
        """
        CREATE TABLE entries (entry_id INTEGER PRIMARY KEY, entry_type TEXT, statement TEXT, confidence REAL, created_at TEXT, review_date TEXT, status TEXT);
        CREATE TABLE reviews (review_id INTEGER PRIMARY KEY, entry_id INTEGER, outcome TEXT, actual_result TEXT, surprise_level INTEGER, reviewed_at TEXT);
        CREATE TABLE bias_checks (bias_check_id INTEGER PRIMARY KEY, entry_id INTEGER, bias_type TEXT, question TEXT, user_response TEXT, note TEXT);
        CREATE TABLE principles (principle_id INTEGER PRIMARY KEY, principle_text TEXT, domain TEXT, created_at TEXT, times_applied INTEGER);
        CREATE TABLE principle_links (entry_id INTEGER, principle_id INTEGER);
        INSERT INTO entries VALUES (1, 'prediction', 'Legacy pred', 0.8, '2025-12-14T00:00:00', '2026-01-14', 'open');
        """
    )
    src.commit()
    src.close()

    first = migrate(legacy, target)
    assert first["entries"] == 1
    with pytest.raises(RuntimeError, match="already contains"):
        migrate(legacy, target)
    second = migrate(legacy, target, force=True)
    assert second["entries"] == 1
