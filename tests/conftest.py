import pytest
from fastapi.testclient import TestClient

from backend.db.repository import init_db
from backend.main import app


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_judgment.db"
    monkeypatch.setenv("JUDGMENT_DB_PATH", str(db_file))
    monkeypatch.setenv("JUDGMENT_BACKUP_DIR", str(tmp_path / "backups"))
    monkeypatch.delenv("JUDGMENT_PIN", raising=False)
    init_db(db_file)
    return db_file


@pytest.fixture()
def client(temp_db):
    with TestClient(app) as c:
        yield c
