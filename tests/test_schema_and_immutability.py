import sqlite3
import pytest

from backend.core.lifecycle import commit_entry_safe, create_entry_safe
from backend.db.repository import get_connection


def test_locked_entry_blocks_core_mutation_at_db_level(temp_db):
    eid = create_entry_safe(
        entry_type="prediction",
        statement="Feature ships on time",
        resolution_criteria="Merged to main by June 1",
        base_rate=0.4,
        initial_confidence=0.7,
        review_date="2027-06-01",
        commit_now=True,
    )
    conn = get_connection(temp_db)
    try:
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute(
                "UPDATE entries SET initial_confidence = 0.2 WHERE entry_id = ?",
                (eid,),
            )
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute(
                "UPDATE entries SET statement = 'Edited' WHERE entry_id = ?",
                (eid,),
            )
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            conn.execute(
                "UPDATE entries SET is_locked = 0 WHERE entry_id = ?",
                (eid,),
            )
    finally:
        conn.close()


def test_commit_requires_resolution_criteria_for_prediction(temp_db):
    eid = create_entry_safe(
        entry_type="prediction",
        statement="Rain tomorrow",
        initial_confidence=0.6,
        review_date="2027-01-02",
        commit_now=False,
    )
    with pytest.raises(ValueError, match="resolution_criteria"):
        commit_entry_safe(eid)


def test_habit_requires_if_then(temp_db):
    with pytest.raises(ValueError, match="cue_if"):
        create_entry_safe(
            entry_type="habit",
            statement="Daily reading",
            commit_now=True,
        )
