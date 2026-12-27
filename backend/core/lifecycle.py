from typing import Any

from backend.db import repository

VALID_ENTRY_TYPES = ("prediction", "decision", "habit")
VALID_ROLES = ("self", "critic")
VALID_RESOLUTIONS = ("true", "false", "ambiguous", "cancelled")
VALID_OUTCOMES = ("better", "same", "worse")
VALID_BIAS_RESPONSES = ("yes", "no", "unsure")
VALID_AMENDMENT_TARGETS = ("statement", "resolution_criteria", "premortem_text", "review", "note")
VALID_UPDATE_REASON_TYPES = ("new_evidence", "time_decay", "base_rate_shift", "gut_check")
VALID_HABIT_STATUSES = ("done", "missed", "skipped")
VALID_PREMORTEM_HITS = ("yes", "no", "na")
VALID_ERROR_CATEGORIES = ("bad_info", "ignored_base_rate", "model_error", "timing", "pure_luck", "other")


def _validate_prob(val: float | None, name: str) -> None:
    if val is not None and not (0.0 <= val <= 1.0):
        raise ValueError(f"{name} must be between 0 and 1")


def create_entry_safe(
    entry_type: str,
    statement: str,
    domain: str | None = None,
    resolution_criteria: str | None = None,
    base_rate: float | None = None,
    initial_confidence: float | None = None,
    premortem_text: str | None = None,
    falsification_trigger: str | None = None,
    cue_if: str | None = None,
    action_then: str | None = None,
    options_considered: str | None = None,
    is_reversible: int | None = None,
    review_date: str | None = None,
    commit_now: bool = False,
) -> int:
    if entry_type not in VALID_ENTRY_TYPES:
        raise ValueError(f"entry_type must be one of {VALID_ENTRY_TYPES}")
    if not statement or not statement.strip():
        raise ValueError("Statement cannot be empty")
    if is_reversible is not None and is_reversible not in (0, 1):
        raise ValueError("is_reversible must be 0 or 1")
    _validate_prob(base_rate, "base_rate")
    _validate_prob(initial_confidence, "initial_confidence")

    if commit_now:
        _validate_commit_requirements(
            entry_type=entry_type,
            resolution_criteria=resolution_criteria,
            initial_confidence=initial_confidence,
            review_date=review_date,
            cue_if=cue_if,
            action_then=action_then,
        )

    return repository.create_entry(
        entry_type=entry_type,
        domain=domain.strip() if domain else None,
        statement=statement.strip(),
        resolution_criteria=resolution_criteria.strip() if resolution_criteria else None,
        base_rate=base_rate,
        initial_confidence=initial_confidence,
        premortem_text=premortem_text.strip() if premortem_text else None,
        falsification_trigger=falsification_trigger.strip() if falsification_trigger else None,
        cue_if=cue_if.strip() if cue_if else None,
        action_then=action_then.strip() if action_then else None,
        options_considered=options_considered.strip() if options_considered else None,
        is_reversible=is_reversible,
        review_date=review_date,
        status="open" if commit_now else "draft",
        is_locked=1 if commit_now else 0,
    )


def _validate_commit_requirements(
    entry_type: str,
    resolution_criteria: str | None,
    initial_confidence: float | None,
    review_date: str | None,
    cue_if: str | None,
    action_then: str | None,
) -> None:
    if entry_type in ("prediction", "decision"):
        if not review_date:
            raise ValueError("review_date is required before committing")
        if initial_confidence is None:
            raise ValueError("initial_confidence is required before committing")
        if entry_type == "prediction" and (not resolution_criteria or not resolution_criteria.strip()):
            raise ValueError("resolution_criteria is required to commit a prediction")
    elif entry_type == "habit":
        if not cue_if or not cue_if.strip() or not action_then or not action_then.strip():
            raise ValueError("Habits require both cue_if ('If...') and action_then ('then...')")


def update_draft_safe(entry_id: int, fields: dict[str, Any]) -> dict[str, Any]:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["is_locked"] == 1:
        raise ValueError("Cannot edit a locked/committed entry. Use confidence updates or amendments instead.")
    _validate_prob(fields.get("base_rate"), "base_rate")
    _validate_prob(fields.get("initial_confidence"), "initial_confidence")
    if "statement" in fields and (not fields["statement"] or not fields["statement"].strip()):
        raise ValueError("Statement cannot be empty")
    repository.update_draft_entry(entry_id, fields)
    updated = repository.get_entry(entry_id)
    assert updated is not None
    return updated


def delete_draft_safe(entry_id: int) -> None:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["is_locked"] == 1:
        raise ValueError("Cannot delete a locked/committed entry; archive it instead")
    repository.delete_draft_entry(entry_id)


def commit_entry_safe(entry_id: int) -> dict[str, Any]:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["is_locked"] == 1:
        raise ValueError("Entry is already committed and locked")
    _validate_commit_requirements(
        entry_type=entry["entry_type"],
        resolution_criteria=entry["resolution_criteria"],
        initial_confidence=entry["initial_confidence"],
        review_date=entry["review_date"],
        cue_if=entry["cue_if"],
        action_then=entry["action_then"],
    )
    repository.commit_entry(entry_id)
    updated = repository.get_entry(entry_id)
    assert updated is not None
    return updated


def archive_entry_safe(entry_id: int, reason: str | None = None) -> dict[str, Any]:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["status"] == "draft":
        raise ValueError("Draft entries should be deleted, not archived")
    if entry["status"] == "archived":
        raise ValueError("Entry is already archived")
    repository.set_entry_status(entry_id, "archived")
    if reason and reason.strip():
        repository.add_amendment(entry_id, "note", "Entry archived", reason.strip())
    updated = repository.get_entry(entry_id)
    assert updated is not None
    return updated


def add_amendment_safe(entry_id: int, target_field: str, note: str, reason: str) -> int:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["is_locked"] != 1:
        raise ValueError("Amendments are for locked entries; edit the draft directly instead")
    if target_field not in VALID_AMENDMENT_TARGETS:
        raise ValueError(f"target_field must be one of {VALID_AMENDMENT_TARGETS}")
    if not note or not note.strip():
        raise ValueError("Amendment note cannot be empty")
    if not reason or not reason.strip():
        raise ValueError("A reason is required for amendments")
    return repository.add_amendment(entry_id, target_field, note.strip(), reason.strip())


def add_thought_message_safe(entry_id: int, role: str, text: str) -> int:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if role not in VALID_ROLES:
        raise ValueError(f"role must be one of {VALID_ROLES}")
    if not text or not text.strip():
        raise ValueError("Message text cannot be empty")
    return repository.add_thought_message(entry_id, role, text.strip())


def toggle_thought_message_safe(message_id: int) -> dict[str, Any]:
    msg = repository.get_thought_message(message_id)
    if not msg:
        raise LookupError("Message not found")
    entry = repository.get_entry(msg["entry_id"])
    if entry and entry["is_locked"] == 1:
        raise ValueError("Cannot alter thought messages on a locked entry")
    updated = repository.toggle_thought_message_role(message_id)
    assert updated is not None
    return updated


def delete_thought_message_safe(message_id: int) -> None:
    msg = repository.get_thought_message(message_id)
    if not msg:
        raise LookupError("Message not found")
    entry = repository.get_entry(msg["entry_id"])
    if entry and entry["is_locked"] == 1:
        raise ValueError("Cannot delete thought messages on a locked entry")
    repository.delete_thought_message(message_id)


def add_confidence_update_safe(
    entry_id: int,
    new_confidence: float,
    reason: str,
    reason_type: str | None = None,
) -> int:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["status"] != "open":
        raise ValueError("Confidence updates are only allowed on open entries")
    _validate_prob(new_confidence, "new_confidence")
    if not reason or not reason.strip():
        raise ValueError("A reason is required when updating confidence")
    if reason_type is not None and reason_type not in VALID_UPDATE_REASON_TYPES:
        raise ValueError(f"reason_type must be one of {VALID_UPDATE_REASON_TYPES}")
    return repository.add_confidence_update(entry_id, new_confidence, reason.strip(), reason_type=reason_type)


def review_entry_safe(
    entry_id: int,
    resolution: str | None = None,
    subjective_outcome: str | None = None,
    process_quality: int | None = None,
    actual_result: str | None = None,
    surprise_level: int | None = None,
    premortem_hit: str | None = None,
    error_category: str | None = None,
) -> int:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["status"] == "draft":
        raise ValueError("Commit the entry before reviewing it")
    if entry["status"] == "archived":
        raise ValueError("Cannot review an archived entry")
    if repository.get_review(entry_id) is not None:
        raise ValueError("Entry has already been reviewed")
    if resolution is not None and resolution not in VALID_RESOLUTIONS:
        raise ValueError(f"resolution must be one of {VALID_RESOLUTIONS}")
    if subjective_outcome is not None and subjective_outcome not in VALID_OUTCOMES:
        raise ValueError(f"subjective_outcome must be one of {VALID_OUTCOMES}")
    if process_quality is not None and not (1 <= process_quality <= 5):
        raise ValueError("process_quality must be 1–5")
    if surprise_level is not None and not (1 <= surprise_level <= 5):
        raise ValueError("surprise_level must be 1–5")
    if premortem_hit is not None and premortem_hit not in VALID_PREMORTEM_HITS:
        raise ValueError(f"premortem_hit must be one of {VALID_PREMORTEM_HITS}")
    if error_category is not None and error_category not in VALID_ERROR_CATEGORIES:
        raise ValueError(f"error_category must be one of {VALID_ERROR_CATEGORIES}")
    if entry["entry_type"] == "prediction" and resolution is None:
        raise ValueError("Predictions require a resolution (true/false/ambiguous/cancelled)")
    if entry["entry_type"] == "decision" and (subjective_outcome is None and resolution is None):
        raise ValueError("Decisions require a subjective_outcome or resolution")

    return repository.create_review(
        entry_id=entry_id,
        resolution=resolution,
        subjective_outcome=subjective_outcome,
        process_quality=process_quality,
        actual_result=actual_result.strip() if actual_result else None,
        surprise_level=surprise_level,
        premortem_hit=premortem_hit,
        error_category=error_category,
    )


def log_habit_safe(
    entry_id: int,
    log_date: str,
    completed: bool | None = None,
    note: str | None = None,
    status: str | None = None,
    miss_reason: str | None = None,
) -> int:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["entry_type"] != "habit":
        raise ValueError("Habit logs are only valid for habit entries")
    if entry["status"] != "open":
        raise ValueError("Habit logs are only allowed on open habits")
    if status is None and completed is None:
        raise ValueError("Either 'status' or 'completed' must be provided")
    if status is not None and status not in VALID_HABIT_STATUSES:
        raise ValueError(f"status must be one of {VALID_HABIT_STATUSES}")
    resolved_status = status if status is not None else ("done" if completed else "missed")
    resolved_completed = 1 if resolved_status == "done" else 0
    return repository.upsert_habit_log(
        entry_id=entry_id,
        log_date=log_date,
        completed=resolved_completed,
        note=note.strip() if note else None,
        status=resolved_status,
        miss_reason=miss_reason.strip() if (miss_reason and resolved_status == "missed") else None,
    )


def add_assumption_safe(entry_id: int, text: str, confidence: float | None = None) -> int:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["is_locked"] == 1:
        raise ValueError("Cannot add assumptions retroactively to a locked entry")
    if not text or not text.strip():
        raise ValueError("Assumption cannot be empty")
    _validate_prob(confidence, "confidence")
    return repository.add_assumption(entry_id, text.strip(), confidence)


def add_reason_safe(entry_id: int, text: str, weight: float | None = None) -> int:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["is_locked"] == 1:
        raise ValueError("Cannot add reasons retroactively to a locked entry")
    if not text or not text.strip():
        raise ValueError("Reason cannot be empty")
    _validate_prob(weight, "weight")
    return repository.add_reason(entry_id, text.strip(), weight)


def add_bias_check_safe(
    entry_id: int,
    bias_type: str,
    question: str,
    user_response: str,
    note: str | None = None,
) -> int:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["is_locked"] == 1:
        raise ValueError("Cannot add bias checks retroactively to a locked entry")
    if user_response not in VALID_BIAS_RESPONSES:
        raise ValueError(f"user_response must be one of {VALID_BIAS_RESPONSES}")
    return repository.add_bias_check(entry_id, bias_type, question, user_response, note)


def add_learning_safe(entry_id: int, text: str, category: str | None = None) -> int:
    if not repository.get_entry(entry_id):
        raise LookupError("Entry not found")
    if repository.get_review(entry_id) is None:
        raise ValueError("Learnings require a completed review")
    if not text or not text.strip():
        raise ValueError("Learning cannot be empty")
    return repository.add_learning(entry_id, text.strip(), category)


def create_principle_safe(text: str, domain: str | None = None) -> int:
    if not text or not text.strip():
        raise ValueError("Principle cannot be empty")
    return repository.create_principle(text.strip(), domain.strip() if domain else None)


def update_principle_safe(principle_id: int, text: str | None = None, domain: str | None = None) -> dict[str, Any]:
    if not repository.get_principle(principle_id):
        raise LookupError("Principle not found")
    if text is not None and not text.strip():
        raise ValueError("Principle cannot be empty")
    repository.update_principle(
        principle_id,
        text=text.strip() if text is not None else None,
        domain=domain.strip() if domain is not None else None,
    )
    updated = repository.get_principle(principle_id)
    assert updated is not None
    return updated


def delete_principle_safe(principle_id: int) -> None:
    if not repository.delete_principle(principle_id):
        raise LookupError("Principle not found")


def apply_principle_safe(entry_id: int, principle_id: int) -> None:
    if not repository.get_entry(entry_id):
        raise LookupError("Entry not found")
    if not repository.get_principle(principle_id):
        raise LookupError("Principle not found")
    repository.link_principle(entry_id, principle_id, increment=True)


def unapply_principle_safe(entry_id: int, principle_id: int) -> None:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise LookupError("Entry not found")
    if entry["is_locked"] == 1:
        raise ValueError("Cannot unlink principles from a locked entry")
    repository.unlink_principle(entry_id, principle_id)


def reset_all_safe(confirm: str) -> dict[str, Any]:
    if confirm != "RESET":
        raise ValueError('Confirmation must be exactly "RESET"')
    backup_path = repository.reset_database()
    return {"reset": True, "backup_path": str(backup_path) if backup_path else None}


def get_entry_detail(entry_id: int) -> dict[str, Any] | None:
    entry = repository.get_entry(entry_id)
    if not entry:
        return None
    updates = repository.get_confidence_updates(entry_id)
    latest_conf = updates[-1]["new_confidence"] if updates else entry["initial_confidence"]
    return {
        **entry,
        "latest_confidence": latest_conf,
        "thought_messages": repository.get_thought_messages(entry_id),
        "confidence_updates": updates,
        "amendments": repository.get_amendments(entry_id),
        "assumptions": repository.get_assumptions(entry_id),
        "reasons": repository.get_reasons(entry_id),
        "bias_checks": repository.get_bias_checks(entry_id),
        "review": repository.get_review(entry_id),
        "habit_logs": repository.get_habit_logs(entry_id),
        "learnings": repository.get_learnings(entry_id),
        "principles": repository.get_linked_principles(entry_id),
    }


def render_markdown_export(data: dict[str, Any]) -> str:
    lines: list[str] = [
        "# Judgment & Forecasting Archive",
        "",
        f"Schema version: `{data.get('schema_version', 1)}` | Exported at: `{data['exported_at']}`",
        "",
    ]
    if data.get("principles"):
        lines.append("## Principles")
        lines.append("")
        for p in data["principles"]:
            domain = f" ({p['domain']})" if p.get("domain") else ""
            lines.append(f"- **{p['principle_text']}**{domain} — applied {p['times_applied']}x")
        lines.append("")

    lines.append("## Entries")
    lines.append("")
    for e in data.get("entries", []):
        lines.append(f"### #{e['entry_id']} [{e['entry_type'].upper()}] {e['statement']}")
        lines.append(f"- Status: `{e['status']}` | Locked: `{bool(e['is_locked'])}` | Created: `{e['created_at']}`")
        if e.get("domain"):
            lines.append(f"- Domain: `{e['domain']}`")
        if e.get("initial_confidence") is not None:
            base = f" | Base rate: `{e['base_rate']:.2f}`" if e.get("base_rate") is not None else ""
            lines.append(f"- Initial confidence: `{e['initial_confidence']:.2f}`{base}")
        if e.get("resolution_criteria"):
            lines.append(f"- Resolution criteria: {e['resolution_criteria']}")
        if e.get("premortem_text"):
            lines.append(f"- Premortem: {e['premortem_text']}")
        if e.get("falsification_trigger"):
            lines.append(f"- Falsification trigger: {e['falsification_trigger']}")
        if e.get("cue_if") or e.get("action_then"):
            lines.append(f"- Habit intention: If *{e.get('cue_if','')}*, then *{e.get('action_then','')}*")
        if e.get("options_considered"):
            lines.append(f"- Options considered: {e['options_considered']}")
        if e.get("is_reversible") is not None:
            lines.append(f"- Reversible: `{'yes' if e['is_reversible'] == 1 else 'no'}`")
        if e.get("confidence_updates"):
            lines.append("- Confidence updates:")
            for u in e["confidence_updates"]:
                lines.append(f"  - `{u['updated_at']}` → `{u['new_confidence']:.2f}` ({u['reason']})")
        if e.get("amendments"):
            lines.append("- Amendments:")
            for a in e["amendments"]:
                lines.append(f"  - `{a['amended_at']}` [{a['target_field']}]: {a['note']} (*Reason:* {a['reason']})")
        if e.get("thought_messages"):
            lines.append("- Thinking thread:")
            for m in e["thought_messages"]:
                lines.append(f"  - **{m['role']}**: {m['text']}")
        if e.get("review"):
            r = e["review"]
            lines.append(
                f"- Review (`{r['reviewed_at']}`): resolution=`{r.get('resolution')}`, "
                f"outcome=`{r.get('subjective_outcome')}`, process_quality=`{r.get('process_quality')}`, "
                f"surprise=`{r.get('surprise_level')}`, premortem_hit=`{r.get('premortem_hit')}`, "
                f"error_category=`{r.get('error_category')}`"
            )
            if r.get("actual_result"):
                lines.append(f"  - Actual: {r['actual_result']}")
        if e.get("learnings"):
            lines.append("- Learnings:")
            for l in e["learnings"]:
                lines.append(f"  - {l['learning_text']}")
        lines.append("")

    return "\n".join(lines)
