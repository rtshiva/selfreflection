import json
import os
import re
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict, Field

from backend.db.repository import get_connection, utc_now_iso

_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


class CriticSuggestion(BaseModel):
    """Strict JSON contract for LLM Critic output (no confidence/outcome/principles allowed)."""

    model_config = ConfigDict(extra="forbid")

    critique: str = Field(..., min_length=1)
    premortem_risks: list[str] = Field(default_factory=list, max_length=3)
    resolution_feedback: str | None = None


def log_llm_call(
    entry_id: int | None,
    provider: str,
    model: str,
    prompt: str,
    response: str,
    purpose: str,
    is_valid: bool,
) -> int:
    conn = get_connection()
    try:
        cur = conn.execute(
            """
            INSERT INTO llm_logs (entry_id, provider, model, prompt, response, purpose, is_valid, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry_id,
                provider,
                model,
                prompt,
                str(response if response is not None else ""),
                purpose,
                1 if is_valid else 0,
                utc_now_iso(),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)
    finally:
        conn.close()


def _safe_log_llm_call(
    entry_id: int | None,
    provider: str,
    model: str,
    prompt: str,
    response: Any,
    purpose: str,
    is_valid: bool,
) -> int | None:
    try:
        return log_llm_call(entry_id, provider, model, prompt, str(response or ""), purpose, is_valid)
    except Exception:
        return None


def get_llm_config() -> dict[str, str]:
    provider = os.environ.get("JUDGMENT_LLM_PROVIDER", "").strip().lower()
    base_url = os.environ.get("JUDGMENT_LLM_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    model = os.environ.get("JUDGMENT_LLM_MODEL", "llama3.2").strip()
    api_key = os.environ.get("JUDGMENT_LLM_API_KEY", "").strip()
    return {
        "provider": provider,
        "base_url": base_url,
        "model": model,
        "api_key": api_key,
    }


def parse_critic_response(raw_text: str) -> CriticSuggestion:
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ValueError("Empty LLM response")
    cleaned = raw_text.strip()
    fence = _CODE_FENCE_RE.match(cleaned)
    if fence:
        cleaned = fence.group(1).strip()
    data = json.loads(cleaned)
    return CriticSuggestion.model_validate(data)


def build_critic_prompt(entry: dict[str, Any]) -> str:
    return (
        "You are a skeptical, constructive Devil's Advocate for a personal judgment journal. "
        "Do NOT assign probabilities, confidence scores, or outcomes. "
        "Respond with STRICT JSON only matching this schema: "
        '{"critique": "...", "premortem_risks": ["...", "..."], "resolution_feedback": "... or null"}.\n\n'
        f"Type: {entry['entry_type']}\n"
        f"Statement: {entry['statement']}\n"
        f"Resolution Criteria: {entry.get('resolution_criteria') or '(missing)'}\n"
        f"Premortem so far: {entry.get('premortem_text') or '(empty)'}\n"
    )


def request_critic_suggestion(entry: dict[str, Any]) -> dict[str, Any]:
    cfg = get_llm_config()
    provider = cfg["provider"]
    if not provider:
        raise RuntimeError(
            "No LLM configured. Set JUDGMENT_LLM_PROVIDER=ollama (or openai_compat) "
            "and JUDGMENT_LLM_MODEL to enable optional Critic suggestions."
        )
    if not cfg["base_url"].startswith(("http://", "https://")):
        raise RuntimeError("JUDGMENT_LLM_BASE_URL must start with http:// or https://")

    entry_id = entry.get("entry_id")
    prompt = build_critic_prompt(entry)
    raw = ""

    try:
        if provider == "ollama":
            resp = httpx.post(
                f"{cfg['base_url']}/api/generate",
                json={"model": cfg["model"], "prompt": prompt, "stream": False, "format": "json"},
                timeout=30.0,
            )
            resp.raise_for_status()
            raw = str(resp.json().get("response") or "")
        elif provider == "openai_compat":
            headers = {"Content-Type": "application/json"}
            if cfg["api_key"]:
                headers["Authorization"] = f"Bearer {cfg['api_key']}"
            resp = httpx.post(
                f"{cfg['base_url']}/v1/chat/completions",
                headers=headers,
                json={
                    "model": cfg["model"],
                    "messages": [{"role": "user", "content": prompt}],
                    "response_format": {"type": "json_object"},
                    "temperature": 0.2,
                },
                timeout=30.0,
            )
            resp.raise_for_status()
            choices = resp.json().get("choices") or []
            if not choices or not isinstance(choices[0], dict):
                raise RuntimeError("Invalid OpenAI-compatible response: missing choices")
            msg = choices[0].get("message") or {}
            raw = str(msg.get("content") or "")
        else:
            raise RuntimeError(f"Unsupported JUDGMENT_LLM_PROVIDER: {provider}")
    except Exception as exc:
        _safe_log_llm_call(entry_id, provider, cfg["model"], prompt, str(exc), "critic_suggest", False)
        raise RuntimeError(f"LLM request failed: {exc}") from exc

    try:
        parsed = parse_critic_response(raw)
    except Exception as exc:
        _safe_log_llm_call(entry_id, provider, cfg["model"], prompt, raw, "critic_suggest", False)
        raise ValueError(f"LLM returned invalid JSON contract: {exc}") from exc

    log_id = _safe_log_llm_call(entry_id, provider, cfg["model"], prompt, raw, "critic_suggest", True)
    return {
        "llm_log_id": log_id,
        "provider": provider,
        "model": cfg["model"],
        "suggestion": parsed.model_dump(),
    }
