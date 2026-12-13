"""Write a separate local receipt for each explicitly saved writing run."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from harness import evidence, evidence_store
from harness.tools import WorkspaceToolRuntime


def _gate_summary(gate: dict[str, Any]) -> dict[str, Any]:
    status = gate.get("status")
    summary = {"status": status if status in ("PASS", "WARN", "BLOCKED", "SKIPPED", "ERROR") else "UNKNOWN"}
    for key in ("blocker_count", "warn_count"):
        if type(gate.get(key)) is int and gate[key] >= 0:
            summary[key] = gate[key]
    codes = {
        f["code"] for f in gate.get("findings", []) if isinstance(f, dict)
        and isinstance(f.get("code"), str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,79}", f["code"])
    }
    summary["finding_codes"] = sorted(codes)
    fidelity = gate.get("table_fidelity")
    if isinstance(fidelity, dict):
        summary["table_fidelity"] = {
            key: fidelity[key]
            for key in ("source_tables", "matched_tables", "source_numeric_cells", "compared_cells")
            if type(fidelity.get(key)) is int and fidelity[key] >= 0
        }
    return summary


def save_checked_run(
    workspace: Path, *, task_id: str, output: str, source: str, model: str,
    gate: dict[str, Any], best_round: int, rolled_back: bool, rounds: list[dict[str, Any]],
    previous_run_id: str = "",
) -> dict[str, str]:
    """Publish draft and receipt together; round entries contain round, model and gate."""
    # Resolve existing components to avoid Windows path aliases during concurrent first saves.
    workspace.mkdir(parents=True, exist_ok=True)
    runtime = WorkspaceToolRuntime(workspace)
    (runtime.workspace / ".harness").mkdir(exist_ok=True)
    archive = runtime.safe_path(".harness")
    (archive / "runs").mkdir(exist_ok=True)
    runs = runtime.safe_path(archive / "runs")
    run_id = uuid.uuid4().hex
    destination = runs / run_id
    draft_bytes = output.encode("utf-8")
    report = {
        "schema_version": 1,
        "run_id": run_id,
        "recorded_at": datetime.now(timezone.utc).isoformat(),
        "task_id": task_id,
        "model": model,
        "draft_sha256": hashlib.sha256(draft_bytes).hexdigest(),
        "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        "best_round": best_round,
        "rolled_back": rolled_back,
        "gate": _gate_summary(gate),
        "rounds": [{"round": entry["round"], "model": entry["model"], "gate": _gate_summary(entry["gate"])}
                   for entry in rounds],
    }
    extra = {}
    packet = None
    if task_id in {"6.2", "7.4"}:
        # An audit result is a report about the submitted manuscript.
        audit = task_id == "7.4" and bool(source.strip())
        subject = source if audit else output
        try:
            packet = evidence.build(runtime, subject, run_id, subject="source" if audit else "draft",
                                    draft_sha256=report["draft_sha256"])
            if previous_run_id:
                prior = evidence_store.load(runtime, previous_run_id)
                evidence_store.transfer(prior, packet, subject)
                packet["previous_run_id"] = previous_run_id
        except (KeyError, AttributeError, TypeError, IndexError, ValueError, OSError, evidence_store.RevisionConflict) as exc:
            # A bad optional ledger must not destroy a completed draft or suggest a clean check.
            packet = None
            report["evidence_error"] = type(exc).__name__
            extra["evidence_error"] = "Check the evidence map, source files and previous run."
    with tempfile.TemporaryDirectory(dir=runs, prefix=".pending-") as tmp:
        staged = Path(tmp) / "record"
        staged.mkdir()
        (staged / "draft.md").write_bytes(draft_bytes)
        if packet and (packet["links"] or packet["index_status"] != "MISSING_INDEX"):
            (staged / "evidence.json").write_bytes(evidence_store.encode(packet))
            extra["evidence_rel_path"] = (destination.relative_to(runtime.workspace) / "evidence.json").as_posix()
        (staged / "report.json").write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        staged.rename(destination)
    relative = destination.relative_to(runtime.workspace)
    return {
        "run_id": run_id,
        "draft_rel_path": (relative / "draft.md").as_posix(),
        "report_rel_path": (relative / "report.json").as_posix(),
        **extra,
    }


def main():
    """Index an existing draft without invoking a provider or touching the user's manuscript."""
    import argparse

    parser = argparse.ArgumentParser(description="Save a local draft and link its evidence offline.")
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--draft", default="04_drafts/paper.md", help="Path inside the workspace")
    parser.add_argument("--previous-run", default="", help="Reuse decisions only for unchanged evidence")
    args = parser.parse_args()
    runtime = WorkspaceToolRuntime(args.workspace)
    try:
        draft = runtime.safe_path(args.draft)
        if draft.suffix.lower() not in (".md", ".txt"):
            parser.error("Select a Markdown or plain text manuscript.")
        text = draft.read_text(encoding="utf-8-sig")
        if not text.strip():
            parser.error("Empty manuscript.")
        result = save_checked_run(runtime.workspace, task_id="6.2", source=text, output=text,
                                  model="offline", gate={"status": "SKIPPED"}, best_round=1,
                                  rolled_back=False, rounds=[], previous_run_id=args.previous_run)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(json.dumps(result, indent=2))
    if "evidence_rel_path" not in result:
        raise SystemExit("Draft saved without evidence. Check the index, citations and evidence map.")


if __name__ == "__main__":
    main()
