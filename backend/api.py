from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from backend.analytics.queries import analytics_dashboard
from backend.config import get_db_path
from backend.core.bias_engine import PREMORTEM_PROMPT, get_default_bias_questions
from backend.core.lifecycle import (
    add_assumption_safe,
    add_bias_check_safe,
    add_confidence_update_safe,
    add_learning_safe,
    add_reason_safe,
    add_thought_message_safe,
    apply_principle_safe,
    commit_entry_safe,
    create_entry_safe,
    create_principle_safe,
    get_entry_detail,
    log_habit_safe,
    render_markdown_export,
    review_entry_safe,
    update_draft_safe,
)
from backend.db import repository

router = APIRouter(prefix="/api")


# ---------------- Schemas ----------------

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
    review_date: Optional[str] = None
    commit_now: bool = False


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
    review_date: Optional[str] = None


class ThoughtMessageCreate(BaseModel):
    role: str = Field(..., pattern="^(self|critic)$")
    text: str


class ConfidenceUpdateCreate(BaseModel):
    new_confidence: float = Field(..., ge=0.0, le=1.0)
    reason: str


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


class HabitLogCreate(BaseModel):
    log_date: str
    completed: bool
    note: Optional[str] = None


class LearningCreate(BaseModel):
    learning_text: str
    category: Optional[str] = None


class PrincipleCreate(BaseModel):
    principle_text: str
    domain: Optional[str] = None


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
        "db_path": str(get_db_path()),
        "premortem_prompt": PREMORTEM_PROMPT,
        "bias_questions": get_default_bias_questions(5),
    }


# ---------------- Entries ----------------

@router.get("/entries")
def list_entries(
    status: Optional[str] = Query(default=None),
    entry_type: Optional[str] = Query(default=None),
    domain: Optional[str] = Query(default=None),
) -> list[dict[str, Any]]:
    rows = repository.list_entries(status=status, entry_type=entry_type, domain=domain)
    # Enrich with latest confidence & habit count for fast list rendering
    enriched = []
    for r in rows:
        updates = repository.get_confidence_updates(r["entry_id"])
        r["latest_confidence"] = updates[-1]["new_confidence"] if updates else r["initial_confidence"]
        r["update_count"] = len(updates)
        if r["entry_type"] == "habit":
            logs = repository.get_habit_logs(r["entry_id"])
            r["habit_logs"] = logs[:14]
        enriched.append(r)
    return enriched


@router.post("/entries", status_code=201)
def create_entry(payload: EntryCreate) -> dict[str, Any]:
    try:
        eid = create_entry_safe(**payload.model_dump())
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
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


@router.post("/entries/{entry_id}/commit")
def commit_entry(entry_id: int) -> dict[str, Any]:
    try:
        commit_entry_safe(entry_id)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    detail = get_entry_detail(entry_id)
    assert detail is not None
    return detail


# ---------------- Thought Messages (Monologue Scratchpad) ----------------

@router.post("/entries/{entry_id}/messages", status_code=201)
def add_message(entry_id: int, payload: ThoughtMessageCreate) -> dict[str, Any]:
    try:
        mid = add_thought_message_safe(entry_id, payload.role, payload.text)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"message_id": mid, "entry_id": entry_id, "role": payload.role, "text": payload.text.strip()}


@router.post("/messages/{message_id}/toggle")
def toggle_message(message_id: int) -> dict[str, Any]:
    updated = repository.toggle_thought_message_role(message_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Message not found")
    return updated


@router.delete("/messages/{message_id}")
def delete_message(message_id: int) -> dict[str, bool]:
    deleted = repository.delete_thought_message(message_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Message not found")
    return {"deleted": True}


# ---------------- Updates, Assumptions, Reasons, Biases ----------------

@router.post("/entries/{entry_id}/confidence-updates", status_code=201)
def add_confidence_update(entry_id: int, payload: ConfidenceUpdateCreate) -> dict[str, Any]:
    try:
        uid = add_confidence_update_safe(entry_id, payload.new_confidence, payload.reason)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"update_id": uid, "entry_id": entry_id, "new_confidence": payload.new_confidence}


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
    try:
        lid = log_habit_safe(entry_id, payload.log_date, payload.completed, payload.note)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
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


@router.post("/entries/{entry_id}/principles/{principle_id}")
def link_principle(entry_id: int, principle_id: int) -> dict[str, bool]:
    try:
        apply_principle_safe(entry_id, principle_id)
    except (ValueError, LookupError) as exc:
        _handle_err(exc)
    return {"linked": True}


# ---------------- Analytics & Export ----------------

@router.get("/analytics")
def get_analytics(domain: Optional[str] = Query(default=None)) -> dict[str, Any]:
    return analytics_dashboard(domain=domain)


@router.get("/export/json")
def export_json() -> dict[str, Any]:
    return repository.export_all_data()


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
