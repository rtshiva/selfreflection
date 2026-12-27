from datetime import date
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field, field_validator

from backend.analytics.queries import (
    analytics_dashboard,
    calibration_assist,
    counterfactual_dashboard,
    habit_diagnostics,
    habit_stats,
)
from backend.config import get_db_path
from backend.core.bias_engine import PREMORTEM_PROMPT, get_default_bias_questions
from backend.core.lifecycle import (
    add_amendment_safe,
    add_assumption_safe,
    add_bias_check_safe,
    add_confidence_update_safe,
    add_learning_safe,
    add_reason_safe,
    add_thought_message_safe,
    apply_principle_safe,
    archive_entry_safe,
    commit_entry_safe,
    create_entry_safe,
    create_principle_safe,
    delete_draft_safe,
    delete_principle_safe,
    delete_thought_message_safe,
    get_entry_detail,
    log_habit_safe,
    render_markdown_export,
    reset_all_safe,
    review_entry_safe,
    toggle_thought_message_safe,
    unapply_principle_safe,
    update_draft_safe,
    update_principle_safe,
)
from backend.db import repository
from backend.llm.critic import request_critic_suggestion

router = APIRouter(prefix="/api")

ISO_DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"


# ---------------- Schemas ----------------

def _check_calendar_date(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    try:
        date.fromisoformat(val)
    except ValueError as exc:
        raise ValueError(f"Invalid calendar date: {val}") from exc
    return val


class EntryCreate(BaseModel):
    entry_type: str = Field(..., pattern="^(prediction|decision|habit)$")
    statement: str
    domain: Optional[str] = None
    resolution_criteria: Optional[str] = None
    base_rate: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    initial_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    premortem_text: Optional[str] = None
    falsification_trigger: Optional[str] = None
    cue_if: Optional[str] = None
    action_then: Optional[str] = None
    options_considered: Optional[str] = None
    is_reversible: Optional[int] = Field(default=None, ge=0, le=1)
    review_date: Optional[str] = Field(default=None, pattern=ISO_DATE_PATTERN)
    commit_now: bool = False
    client_mutation_id: Optional[str] = None

    @field_validator("review_date")
    @classmethod
    def validate_review_date(cls, v: Optional[str]) -> Optional[str]:
        return _check_calendar_date(v)


class EntryPatch(BaseModel):
    domain: Optional[str] = None
    statement: Optional[str] = None
    resolution_criteria: Optional[str] = None
    base_rate: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    initial_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    premortem_text: Optional[str] = None
    falsification_trigger: Optional[str] = None
    cue_if: Optional[str] = None
    action_then: Optional[str] = None
    options_considered: Optional[str] = None
    is_reversible: Optional[int] = Field(default=None, ge=0, le=1)
    review_date: Optional[str] = Field(default=None, pattern=ISO_DATE_PATTERN)

    @field_validator("review_date")
    @classmethod
    def validate_review_date(cls, v: Optional[str]) -> Optional[str]:
        return _check_calendar_date(v)


class ArchivePayload(BaseModel):
    reason: Optional[str] = None


class AmendmentCreate(BaseModel):
    target_field: str = Field(..., pattern="^(statement|resolution_criteria|premortem_text|review|note)$")
    note: str
    reason: str


class ThoughtMessageCreate(BaseModel):
    role: str = Field(..., pattern="^(self|critic)$")
    text: str
    client_mutation_id: Optional[str] = None


class ConfidenceUpdateCreate(BaseModel):
    new_confidence: float = Field(..., ge=0.0, le=1.0)
    reason: str
    reason_type: Optional[str] = Field(
        default=None,
        pattern="^(new_evidence|time_decay|base_rate_shift|gut_check)$",
    )


class AssumptionCreate(BaseModel):
    assumption_text: str
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class ReasonCreate(BaseModel):
    reason_text: str
    weight: Optional[float] = Field(default=None, ge=0.0, le=1.0)


class BiasCheckCreate(BaseModel):
    bias_type: str
    question: str
    user_response: str = Field(..., pattern="^(yes|no|unsure)$")
    note: Optional[str] = None


class ReviewCreate(BaseModel):
    resolution: Optional[str] = Field(default=None, pattern="^(true|false|ambiguous|cancelled)$")
    subjective_outcome: Optional[str] = Field(default=None, pattern="^(better|same|worse)$")
    process_quality: Optional[int] = Field(default=None, ge=1, le=5)
    actual_result: Optional[str] = None
    surprise_level: Optional[int] = Field(default=None, ge=1, le=5)
    premortem_hit: Optional[str] = Field(default=None, pattern="^(yes|no|na)$")
    error_category: Optional[str] = Field(
        default=None,
        pattern="^(bad_info|ignored_base_rate|model_error|timing|pure_luck|other)$",
    )


class HabitLogCreate(BaseModel):
    log_date: str = Field(..., pattern=ISO_DATE_PATTERN)
    completed: Optional[bool] = None
    status: Optional[str] = Field(default=None, pattern="^(done|missed|skipped)$")
    miss_reason: Optional[str] = None
    note: Optional[str] = None
    client_mutation_id: Optional[str] = None

    @field_validator("log_date")
    @classmethod
    def validate_log_date(cls, v: str) -> str:
        res = _check_calendar_date(v)
        assert res is not None
        return res


class LearningCreate(BaseModel):
    learning_text: str
    category: Optional[str] = None


class PrincipleCreate(BaseModel):
    principle_text: str
    domain: Optional[str] = None


class PrinciplePatch(BaseModel):
    principle_text: Optional[str] = None
    domain: Optional[str] = None


class ResetPayload(BaseModel):
    confirm: str


def _handle_err(exc: Exception) -> None:
    if isinstance(exc, LookupError):
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    raise exc


# ---------------- Meta / Health ----------------

@router.get("/health")
def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "schema_version": repository.CURRENT_SCHEMA_VERSION,
        "db_path": str(get_db_path()),
        "premortem_prompt": PREMORTEM_PROMPT,
        "bias_questions": get_default_bias_questions(5),
    }


# ---------------- Entries ----------------

@router.get("/entries")
def list_entries(
    status: Optional[str] = Query(default=None, pattern="^(draft|open|reviewed|archived)$"),
    entry_type: Optional[str] = Query(default=None, pattern="^(prediction|decision|habit)$"),
    domain: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    today: Optional[str] = Query(default=None, pattern=ISO_DATE_PATTERN),
) -> list[dict[str, Any]]:
    if today is not None:
        try:
            date.fromisoformat(today)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid calendar date for 'today': {today}") from exc
    rows = repository.list_entries(status=status, entry_type=entry_type, domain=domain, search=search)
    for r in rows:
        if r["entry_type"] == "habit":
            logs = repository.get_habit_logs(r["entry_id"])
            r["habit_logs"] = logs[:30]
            r["habit_stats"] = habit_stats(logs, today_str=today)
            r["habit_diagnostics"] = habit_diagnostics(logs, today_str=today)
    return rows


@router.post("/entries", status_code=201)
def create_entry(payload: EntryCreate) -> dict[str, Any]:
    if payload.client_mutation_id:
        existing_id = repository.get_processed_mutation(payload.client_mutation_id)
        if existing_id is not None:
            detail = get_entry_detail(existing_id)
            if detail is not None:
                return detail
    data = payload.model_dump(exclude={"client_mutation_id"})
    try:
        eid = create_entry_safe(**data)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    if payload.client_mutation_id:
        repository.record_processed_mutation(payload.client_mutation_id, eid)
    detail = get_entry_detail(eid)
    assert detail is not None
    return detail


@router.get("/entries/{entry_id}")
def get_entry(entry_id: int) -> dict[str, Any]:
    detail = get_entry_detail(entry_id)
    if not detail:
        raise HTTPException(status_code=404, detail="Entry not found")
    return detail


@router.patch("/entries/{entry_id}")
def patch_entry(entry_id: int, payload: EntryPatch) -> dict[str, Any]:
    try:
        fields = payload.model_dump(exclude_unset=True)
        update_draft_safe(entry_id, fields)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    detail = get_entry_detail(entry_id)
    assert detail is not None
    return detail


@router.delete("/entries/{entry_id}")
def delete_draft(entry_id: int) -> dict[str, bool]:
    try:
        delete_draft_safe(entry_id)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"deleted": True}


@router.post("/entries/{entry_id}/commit")
def commit_entry(entry_id: int) -> dict[str, Any]:
    try:
        commit_entry_safe(entry_id)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    detail = get_entry_detail(entry_id)
    assert detail is not None
    return detail


@router.post("/entries/{entry_id}/archive")
def archive_entry(entry_id: int, payload: ArchivePayload | None = None) -> dict[str, Any]:
    try:
        archive_entry_safe(entry_id, reason=payload.reason if payload else None)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    detail = get_entry_detail(entry_id)
    assert detail is not None
    return detail


@router.post("/entries/{entry_id}/amendments", status_code=201)
def add_amendment(entry_id: int, payload: AmendmentCreate) -> dict[str, Any]:
    try:
        aid = add_amendment_safe(entry_id, payload.target_field, payload.note, payload.reason)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"amendment_id": aid, "entry_id": entry_id}


# ---------------- Thought Messages (Monologue Scratchpad) ----------------

@router.post("/entries/{entry_id}/messages", status_code=201)
def add_message(entry_id: int, payload: ThoughtMessageCreate) -> dict[str, Any]:
    if payload.client_mutation_id:
        existing_id = repository.get_processed_mutation(payload.client_mutation_id)
        if existing_id is not None:
            return {"message_id": existing_id, "entry_id": entry_id, "role": payload.role, "text": payload.text.strip()}
    try:
        mid = add_thought_message_safe(entry_id, payload.role, payload.text)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    if payload.client_mutation_id:
        repository.record_processed_mutation(payload.client_mutation_id, mid)
    return {"message_id": mid, "entry_id": entry_id, "role": payload.role, "text": payload.text.strip()}


@router.post("/messages/{message_id}/toggle")
def toggle_message(message_id: int) -> dict[str, Any]:
    try:
        return toggle_thought_message_safe(message_id)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)


@router.delete("/messages/{message_id}")
def delete_message(message_id: int) -> dict[str, bool]:
    try:
        delete_thought_message_safe(message_id)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"deleted": True}


# ---------------- Updates, Assumptions, Reasons, Biases ----------------

@router.post("/entries/{entry_id}/confidence-updates", status_code=201)
def add_confidence_update(entry_id: int, payload: ConfidenceUpdateCreate) -> dict[str, Any]:
    try:
        uid = add_confidence_update_safe(
            entry_id,
            payload.new_confidence,
            payload.reason,
            reason_type=payload.reason_type,
        )
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {
        "update_id": uid,
        "entry_id": entry_id,
        "new_confidence": payload.new_confidence,
        "reason_type": payload.reason_type,
    }


@router.post("/entries/{entry_id}/assumptions", status_code=201)
def add_assumption(entry_id: int, payload: AssumptionCreate) -> dict[str, Any]:
    try:
        aid = add_assumption_safe(entry_id, payload.assumption_text, payload.confidence)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"assumption_id": aid}


@router.post("/entries/{entry_id}/reasons", status_code=201)
def add_reason(entry_id: int, payload: ReasonCreate) -> dict[str, Any]:
    try:
        rid = add_reason_safe(entry_id, payload.reason_text, payload.weight)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"reason_id": rid}


@router.post("/entries/{entry_id}/bias-checks", status_code=201)
def add_bias_check(entry_id: int, payload: BiasCheckCreate) -> dict[str, Any]:
    try:
        bid = add_bias_check_safe(
            entry_id,
            payload.bias_type,
            payload.question,
            payload.user_response,
            payload.note,
        )
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"bias_check_id": bid}


# ---------------- Review, Habits, Learnings ----------------

@router.post("/entries/{entry_id}/review", status_code=201)
def submit_review(entry_id: int, payload: ReviewCreate) -> dict[str, Any]:
    try:
        rid = review_entry_safe(entry_id, **payload.model_dump())
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"review_id": rid, "entry_id": entry_id}


@router.post("/entries/{entry_id}/habit-logs", status_code=201)
def upsert_habit_log(entry_id: int, payload: HabitLogCreate) -> dict[str, Any]:
    if payload.client_mutation_id:
        existing_id = repository.get_processed_mutation(payload.client_mutation_id)
        if existing_id is not None:
            return {"habit_log_id": existing_id, "entry_id": entry_id}
    try:
        lid = log_habit_safe(
            entry_id,
            payload.log_date,
            completed=payload.completed,
            note=payload.note,
            status=payload.status,
            miss_reason=payload.miss_reason,
        )
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    if payload.client_mutation_id:
        repository.record_processed_mutation(payload.client_mutation_id, lid)
    return {"habit_log_id": lid, "entry_id": entry_id}


@router.post("/entries/{entry_id}/learnings", status_code=201)
def add_learning(entry_id: int, payload: LearningCreate) -> dict[str, Any]:
    try:
        lid = add_learning_safe(entry_id, payload.learning_text, payload.category)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"learning_id": lid}


# ---------------- Principles ----------------

@router.get("/principles")
def list_principles(domain: Optional[str] = Query(default=None)) -> list[dict[str, Any]]:
    return repository.get_principles(domain=domain)


@router.post("/principles", status_code=201)
def create_principle(payload: PrincipleCreate) -> dict[str, Any]:
    try:
        pid = create_principle_safe(payload.principle_text, payload.domain)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"principle_id": pid, "principle_text": payload.principle_text.strip(), "domain": payload.domain}


@router.patch("/principles/{principle_id}")
def patch_principle(principle_id: int, payload: PrinciplePatch) -> dict[str, Any]:
    try:
        return update_principle_safe(principle_id, payload.principle_text, payload.domain)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)


@router.delete("/principles/{principle_id}")
def delete_principle(principle_id: int) -> dict[str, bool]:
    try:
        delete_principle_safe(principle_id)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"deleted": True}


@router.post("/entries/{entry_id}/principles/{principle_id}")
def link_principle(entry_id: int, principle_id: int) -> dict[str, bool]:
    try:
        apply_principle_safe(entry_id, principle_id)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"linked": True}


@router.delete("/entries/{entry_id}/principles/{principle_id}")
def unlink_principle(entry_id: int, principle_id: int) -> dict[str, bool]:
    try:
        unapply_principle_safe(entry_id, principle_id)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"linked": False}


# ---------------- Analytics, Export, Backup & Reset ----------------

@router.get("/analytics")
def get_analytics(
    domain: Optional[str] = Query(default=None),
    today: Optional[str] = Query(default=None, pattern=ISO_DATE_PATTERN),
) -> dict[str, Any]:
    if today is not None:
        try:
            date.fromisoformat(today)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid calendar date for 'today': {today}") from exc
    return analytics_dashboard(domain=domain, today_str=today)


@router.get("/analytics/stale")
def get_stale_entries(
    today: Optional[str] = Query(default=None, pattern=ISO_DATE_PATTERN),
) -> list[dict[str, Any]]:
    from backend.analytics.queries import stale_open_entries

    if today is not None:
        try:
            date.fromisoformat(today)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=f"Invalid calendar date for 'today': {today}") from exc
    return stale_open_entries(today_str=today)


@router.get("/analytics/assist")
def get_calibration_assist(
    entry_type: str = Query(default="prediction", pattern="^(prediction|decision|habit)$"),
    domain: Optional[str] = Query(default=None),
    confidence: Optional[float] = Query(default=None, ge=0.0, le=1.0),
) -> dict[str, Any]:
    return calibration_assist(entry_type=entry_type, domain=domain, confidence=confidence)


@router.get("/analytics/counterfactual")
def get_counterfactual(domain: Optional[str] = Query(default=None)) -> dict[str, Any]:
    return counterfactual_dashboard(domain=domain)


@router.get("/export/json")
def export_json() -> JSONResponse:
    return JSONResponse(
        content=repository.export_all_data(),
        headers={"Content-Disposition": 'attachment; filename="judgment_archive.json"'},
    )


@router.get("/export/markdown", response_class=PlainTextResponse)
def export_markdown() -> PlainTextResponse:
    md = render_markdown_export(repository.export_all_data())
    return PlainTextResponse(
        content=md,
        headers={"Content-Disposition": 'attachment; filename="judgment_archive.md"'},
    )


@router.post("/backup")
def create_backup() -> dict[str, Any]:
    dest = repository.backup_db()
    return {"backup_path": str(dest) if dest else None}


@router.post("/reset")
def reset_all(payload: ResetPayload) -> dict[str, Any]:
    try:
        return reset_all_safe(payload.confirm)
    except ValueError as exc:
        _handle_err(exc)


@router.post("/import/json")
def import_json(payload: dict[str, Any]) -> dict[str, int]:
    try:
        return repository.import_all_data(payload)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Import failed: {exc}") from exc


@router.post("/entries/{entry_id}/critic-suggest")
def critic_suggest(entry_id: int) -> dict[str, Any]:
    entry = repository.get_entry(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Entry not found")
    try:
        return request_critic_suggestion(entry)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
