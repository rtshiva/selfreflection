"""Quick connectivity & JSON-contract check for the optional local/cloud LLM Critic.

Usage:
    JUDGMENT_LLM_PROVIDER=ollama JUDGMENT_LLM_MODEL=llama3.2 python scripts/check_llm.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.llm.critic import get_llm_config, request_critic_suggestion


def main() -> int:
    cfg = get_llm_config()
    if not cfg["provider"]:
        print("LLM not configured. Set JUDGMENT_LLM_PROVIDER=ollama (or openai_compat) and JUDGMENT_LLM_MODEL.")
        return 1
    sample = {
        "entry_id": None,
        "entry_type": "prediction",
        "statement": "Release completes within 2 weeks",
        "resolution_criteria": "Tagged v1.0 by target date",
        "premortem_text": "Integration bugs delay release",
    }
    try:
        res = request_critic_suggestion(sample)
        print(f"OK ({res['provider']} / {res['model']}):", res["suggestion"])
        return 0
    except Exception as exc:
        print(f"FAILED: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
