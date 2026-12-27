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
    options_considered TEXT,
    is_reversible INTEGER CHECK(is_reversible IN (0,1)),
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
    reason_type TEXT CHECK(reason_type IN ('new_evidence','time_decay','base_rate_shift','gut_check')),
    updated_at TEXT NOT NULL,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);

CREATE TABLE IF NOT EXISTS amendments (
    amendment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    target_field TEXT NOT NULL,
    note TEXT NOT NULL,
    reason TEXT NOT NULL,
    amended_at TEXT NOT NULL,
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
    premortem_hit TEXT CHECK(premortem_hit IN ('yes','no','na')),
    error_category TEXT CHECK(error_category IN ('bad_info','ignored_base_rate','model_error','timing','pure_luck','other')),
    reviewed_at TEXT NOT NULL,
    FOREIGN KEY(entry_id) REFERENCES entries(entry_id)
);

CREATE TABLE IF NOT EXISTS habit_logs (
    habit_log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_id INTEGER NOT NULL,
    log_date TEXT NOT NULL,
    completed INTEGER CHECK(completed IN (0,1)) NOT NULL,
    status TEXT CHECK(status IN ('done','missed','skipped')),
    miss_reason TEXT,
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

CREATE TABLE IF NOT EXISTS processed_mutations (
    client_mutation_id TEXT PRIMARY KEY,
    entity_id INTEGER,
    created_at TEXT NOT NULL
);

-- Enforce strict NULL-safe immutability of committed entries.
DROP TRIGGER IF EXISTS prevent_locked_entry_core_edit;
CREATE TRIGGER prevent_locked_entry_core_edit
BEFORE UPDATE ON entries
WHEN OLD.is_locked = 1 AND (
    NEW.statement IS NOT OLD.statement OR
    NEW.resolution_criteria IS NOT OLD.resolution_criteria OR
    NEW.base_rate IS NOT OLD.base_rate OR
    NEW.initial_confidence IS NOT OLD.initial_confidence OR
    NEW.premortem_text IS NOT OLD.premortem_text OR
    NEW.falsification_trigger IS NOT OLD.falsification_trigger OR
    NEW.cue_if IS NOT OLD.cue_if OR
    NEW.action_then IS NOT OLD.action_then OR
    NEW.options_considered IS NOT OLD.options_considered OR
    NEW.is_reversible IS NOT OLD.is_reversible OR
    NEW.review_date IS NOT OLD.review_date OR
    NEW.domain IS NOT OLD.domain OR
    NEW.committed_at IS NOT OLD.committed_at OR
    NEW.created_at IS NOT OLD.created_at OR
    NEW.entry_type IS NOT OLD.entry_type OR
    NEW.is_locked = 0 OR
    (OLD.status = 'reviewed' AND NEW.status IN ('draft', 'open')) OR
    (OLD.status = 'open' AND NEW.status = 'draft')
)
BEGIN
    SELECT RAISE(ABORT, 'Cannot modify immutable fields of a locked entry');
END;

-- Prevent hard deletion of locked/committed entries.
DROP TRIGGER IF EXISTS prevent_locked_entry_delete;
CREATE TRIGGER prevent_locked_entry_delete
BEFORE DELETE ON entries
WHEN OLD.is_locked = 1
BEGIN
    SELECT RAISE(ABORT, 'Cannot delete a locked entry; archive it instead');
END;
