"""Sync the local SQLite database to an Obsidian / plain-Markdown vault (1 file per entry).

Deterministic filenames ensure re-runs update in place with zero duplicates.

Usage:
    python scripts/vault_sync.py --out ~/Documents/Obsidian/Judgment
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.db.repository import export_all_data, init_db

_INVALID_CHARS = re.compile(r'[\\/:*?"<>|\r\n]+')


def slugify(text: str, max_len: int = 48) -> str:
    cleaned = _INVALID_CHARS.sub(" ", text or "").strip()
    cleaned = re.sub(r"\s+", "-", cleaned).strip("-.").lower()
    return (cleaned[:max_len].rstrip("-")) or "entry"


def _yaml_str(val: object) -> str:
    if val is None:
        return "null"
    s = str(val).replace('"', '\\"').replace("\n", " ")
    return f'"{s}"'


def render_entry_markdown(e: dict) -> str:
    lines = [
        "---",
        f"id: {e['entry_id']}",
        f"type: {e['entry_type']}",
        f"status: {e['status']}",
        f"domain: {_yaml_str(e.get('domain'))}",
        f"initial_confidence: {e.get('initial_confidence') if e.get('initial_confidence') is not None else 'null'}",
        f"base_rate: {e.get('base_rate') if e.get('base_rate') is not None else 'null'}",
        f"is_reversible: {e.get('is_reversible') if e.get('is_reversible') is not None else 'null'}",
        f"review_date: {_yaml_str(e.get('review_date'))}",
        f"created_at: {_yaml_str(e.get('created_at'))}",
        "---",
        "",
        f"# {e['statement']}",
        "",
    ]
    if e.get("resolution_criteria"):
        lines.extend(["## Resolution Criteria", e["resolution_criteria"], ""])
    if e.get("options_considered"):
        lines.extend(["## Options Considered", e["options_considered"], ""])
    if e.get("premortem_text"):
        lines.extend(["## Premortem", e["premortem_text"], ""])
    if e.get("thought_messages"):
        lines.append("## Thinking Thread")
        for m in e["thought_messages"]:
            lines.append(f"- **{m['role'].title()}**: {m['text']}")
        lines.append("")
    if e.get("confidence_updates"):
        lines.append("## Confidence Updates")
        for u in e["confidence_updates"]:
            rt = f" [{u['reason_type']}]" if u.get("reason_type") else ""
            lines.append(f"- `{u['updated_at']}` → **{u['new_confidence']:.2f}**{rt}: {u['reason']}")
        lines.append("")
    if e.get("review"):
        r = e["review"]
        lines.extend([
            "## Review",
            f"- Resolution: `{r.get('resolution')}` | Outcome: `{r.get('subjective_outcome')}`",
            f"- Process Quality: `{r.get('process_quality')}` | Surprise: `{r.get('surprise_level')}`",
            f"- Premortem Hit: `{r.get('premortem_hit')}` | Error Category: `{r.get('error_category')}`",
            "",
        ])
        if r.get("actual_result"):
            lines.extend([r["actual_result"], ""])
    if e.get("learnings"):
        lines.append("## Learnings")
        for l in e["learnings"]:
            lines.append(f"- {l['learning_text']}")
        lines.append("")
    if e.get("principles"):
        lines.append("## Linked Principles")
        for p in e["principles"]:
            lines.append(f"- [[principles/{p['principle_id']:04d}-{slugify(p['principle_text'])}|{p['principle_text']}]]")
        lines.append("")
    return "\n".join(lines)


def sync_vault(out_dir: Path, db_path: Path | None = None) -> dict[str, int]:
    init_db(db_path)
    data = export_all_data()
    entries_dir = out_dir / "entries"
    principles_dir = out_dir / "principles"
    entries_dir.mkdir(parents=True, exist_ok=True)
    principles_dir.mkdir(parents=True, exist_ok=True)

    for e in data["entries"]:
        fname = f"{e['entry_id']:04d}-{slugify(e['statement'])}.md"
        (entries_dir / fname).write_text(render_entry_markdown(e), encoding="utf-8")

    for p in data["principles"]:
        fname = f"{p['principle_id']:04d}-{slugify(p['principle_text'])}.md"
        content = "\n".join([
            "---",
            f"id: {p['principle_id']}",
            f"domain: {_yaml_str(p.get('domain'))}",
            f"times_applied: {p.get('times_applied', 0)}",
            "---",
            "",
            f"# {p['principle_text']}",
            "",
        ])
        (principles_dir / fname).write_text(content, encoding="utf-8")

    return {"entries_written": len(data["entries"]), "principles_written": len(data["principles"])}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, help="Target Obsidian / Markdown folder")
    args = parser.parse_args()
    stats = sync_vault(Path(args.out).expanduser())
    print("Vault sync complete:", stats)
