"""Build a bounded prompt from the writing stations' on-disk ledgers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _read_record(path: Path, warnings: list[str]) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        record = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(record, dict):
            return record
    except (OSError, UnicodeError, ValueError):
        pass
    warnings.append(f"Could not read {path.name}; its evidence is unavailable.")
    return {}


def _records(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def build_workspace_context(workspace: Path, *, max_chars: int = 3600) -> dict[str, Any]:
    ws = workspace.resolve()
    warnings: list[str] = []
    spec = _read_record(ws / "00_project_spec.json", warnings)
    ledger = _read_record(ws / "03_backbone" / "03_claim_ledger.json", warnings)
    literature = _read_record(ws / "01_literature" / "02_literature_ledger.json", warnings)
    time_state = str(spec.get("study_time_state") or "UNKNOWN").upper()
    paradigm = str(spec.get("research_paradigm") or "UNKNOWN").upper()
    preset = str(spec.get("paper_preset") or "general")
    records = list(warnings)
    if spec:
        records.append(f"Project: {spec.get('title_working', '')} | {preset} | {paradigm} | {time_state}")

    evidence = {
        item["evidence_id"]: item for item in _records(ledger.get("evidence_items"))
        if isinstance(item.get("evidence_id"), str)
    }
    for claim in _records(ledger.get("claims")):
        statement = claim.get("claim_text") or claim.get("statement")
        if not statement:
            continue
        lines = [
            f"Claim {claim.get('claim_id', '?')} [{claim.get('support_level') or 'UNKNOWN'}]: {statement}",
            f"  Scope: {claim.get('scope_and_limitations') or 'unspecified'}",
        ]
        alternatives = claim.get("unexcluded_alternative_explanations")
        if isinstance(alternatives, list) and alternatives:
            lines.append("  Other explanations: " + "; ".join(map(str, alternatives)))
        cited = claim.get("bound_literature_ref_ids")
        if isinstance(cited, list) and cited:
            lines.append("  Reference IDs: " + ", ".join(map(str, cited)))
        ids = claim.get("bound_evidence_ids")
        for key in ids if isinstance(ids, list) else []:
            item = evidence.get(key, {}) if isinstance(key, str) else {}
            lines.append(f"  {key} [{item.get('recomputation_status') or 'UNKNOWN'}]: "
                         f"{item.get('source_location') or 'no source locator'}")
        records.append("\n".join(lines))

    for entry in _records(literature.get("entries")):
        status = entry.get("verification_status") or "UNKNOWN"
        depth = entry.get("reading_depth") or "UNKNOWN"
        ref = f"Reference {entry.get('ref_id', '?')} [{status}, {depth}]: {entry.get('title', '')}"
        reviewed_online = entry.get("read_locator") and entry.get("url") and not entry.get("fulltext_index")
        if entry.get("needs_recheck") or (depth == "FULLTEXT_READ" and not (entry.get("reading_records") or reviewed_online)):
            ref += " | Legacy reading depth needs checking. Verify the passage before citing."
        if status in {"API_VERIFIED", "PRIMARY_SOURCE_VERIFIED"}:
            ref += f" | Identity checked. Location: {entry.get('read_locator') or 'unspecified'}"
            ref += f" | Evidence notes: {entry.get('supported_claims_notes') or 'none supplied'}"
        else:
            ref += " | Identity unconfirmed; use as a search lead only."
        records.append(ref)

    outline = ws / "03_backbone" / "04_outline.md"
    if outline.is_file():
        excerpt = outline.read_text(encoding="utf-8", errors="replace").strip()
        if excerpt:
            records.append("Outline excerpt: " + (excerpt[:897] + "..." if len(excerpt) > 900 else excerpt))

    # Keep a claim with its qualifications and locators even at the context limit.
    budget = max(0, max_chars)
    summary = "\n\n".join(records)
    if len(summary) > budget:
        marker = "[Some workspace records omitted for length.]"
        kept: list[str] = []
        remaining = budget - len(marker)
        for record in records:
            cost = len(record) + 2
            if cost <= remaining:
                kept.append(record)
                remaining -= cost
        summary = "\n\n".join([*kept, marker]) if budget >= len(marker) else ""
    return {
        "workspace_exists": ws.is_dir(),
        "summary_markdown": summary,
        "study_time_state": time_state,
        "research_paradigm": paradigm,
        "paper_preset": preset,
    }
