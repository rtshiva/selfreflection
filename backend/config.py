import os
import sys
from pathlib import Path


def get_default_data_dir() -> Path:
    """Return an OS-standard user data directory (never relative to cwd)."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "judgment_app"
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "judgment_app"
        return Path.home() / "AppData" / "Local" / "judgment_app"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "judgment_app"
    return Path.home() / ".local" / "share" / "judgment_app"


def get_db_path() -> Path:
    override = os.environ.get("JUDGMENT_DB_PATH")
    if override:
        return Path(override).expanduser().resolve()
    return get_default_data_dir() / "app.db"


def get_backup_dir() -> Path:
    override = os.environ.get("JUDGMENT_BACKUP_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return get_db_path().parent / "backups"


def get_lan_pin() -> str | None:
    pin = os.environ.get("JUDGMENT_PIN", "").strip()
    return pin or None
