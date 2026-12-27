PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS entries (
    entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_type TEXT CHECK(entry_type IN ('prediction','decision','habit')) NOT NULL,
    domain TEXT,
    statement TEXT NOT NULL,
    resolution_criteria TEXT,
    base_rate REAL CHECK(base_rate BETWEEN 0 AND 1),
    initial_confidence REAL CHECK(initial_confidence BETWEEN 0 AND 1),
    premortem_text TEXT,
    falsification_trigger TEXT,
    cue_if TEXT,
    action_then TEXT,
    created_at TEXT NOT NULL,
    committed_at TEXT,
    review_date TEXT,
    status TEXT CHECK(status IN ('draft','open','reviewed','archived')) NOT NULL DEFAULT 'draft',
    is_locked INTEGER CHECK(is_locked IN (0,1)) NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS thought_messages (
    message_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    role TEXT CHECK(role IN ('self','critic')) NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);

CREATE TABLE IF NOT EXISTS confidence_updates (
    update_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    new_confidence REAL CHECK(new_confidence BETWEEN 0 AND 1) NOT NULL,
    reason TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);

CREATE TABLE IF NOT EXISTS assumptions (
    assumption_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    assumption_text TEXT NOT NULL,
    confidence REAL CHECK(confidence BETWEEN 0 AND 1),
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);

CREATE TABLE IF NOT EXISTS reasons (
    reason_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    reason_text TEXT NOT NULL,
    weight REAL CHECK(weight BETWEEN 0 AND 1),
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);

CREATE TABLE IF NOT EXISTS bias_checks (
    bias_check_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    bias_type TEXT NOT NULL,
    question TEXT NOT NULL,
    user_response TEXT CHECK(user_response IN ('yes','no','unsure')),
    note TEXT,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);

CREATE TABLE IF NOT EXISTS reviews (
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

CREATE TABLE IF NOT EXISTS habit_logs (
    habit_log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    log_date TEXT NOT NULL,
    completed INTEGER CHECK(completed IN (0,1)) NOT NULL,
    note TEXT,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id),
    UNIQUE(entry_id, log_date)
);

CREATE TABLE IF NOT EXISTS learnings (
    learning_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    learning_text TEXT NOT NULL,
    category TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);

CREATE TABLE IF NOT EXISTS principles (
    principle_id INTEGER PRIMARY KEY AUTOINCREMENT,
    principle_text TEXT NOT NULL,
    domain TEXT,
    created_at TEXT NOT NULL,
    times_applied INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS principle_links (
    entry_id INTEGER NOT NULL,
    principle_id INTEGER NOT NULL,
    PRIMARY KEY (entry_id, principle_id),
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id),
    FOREIGN KEY(principle_id) REFERENCES principles(principle_id)
);

CREATE TABLE IF NOT EXISTS llm_logs (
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

-- Enforce immutability of core commitment fields once locked.
CREATE TRIGGER IF NOT EXISTS prevent_locked_entry_core_edit
BEFORE UPDATE ON entries
WHEN OLD.is_locked = 1 AND (
    NEW.statement != OLD.statement OR
    COALESCE(NEW.resolution_criteria, '') != COALESCE(OLD.resolution_criteria, '') OR
    COALESCE(NEW.base_rate, -1) != COALESCE(OLD.base_rate, -1) OR
    COALESCE(NEW.initial_confidence, -1) != COALESCE(OLD.initial_confidence, -1) OR
    NEW.created_at != OLD.created_at OR
    NEW.entry_type != OLD.entry_type OR
    NEW.is_locked = 0
)
BEGIN
    SELECT RAISE(ABORT, 'Cannot modify immutable fields of a locked entry');
END;
