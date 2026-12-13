"""Private run snapshots and atomic, revision-checked author decisions."""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from harness.evidence import STALE, digest, fingerprint, locate
from harness.tools import WorkspaceToolRuntime


class RevisionConflict(Exception):
    pass


def encode(packet):
    return (json.dumps(packet, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()


def _directory(rt, run_id):
    if not re.fullmatch("[0-9a-f]{32}", run_id):
        raise ValueError("Invalid run ID")
    path = rt.workspace / ".harness" / "runs" / run_id
    if rt.safe_path(path) != path:
        raise ValueError("Unexpected run directory")
    return path


def list_runs(rt):
    root = rt.safe_path(".harness/runs")
    if not root.exists():
        return []
    result = []
    for path in root.iterdir():
        if not re.fullmatch("[0-9a-f]{32}", path.name):
            continue
        try:
            folder = _directory(rt, path.name)
            if not rt.safe_path(folder / "evidence.json").is_file():
                continue
            report = json.loads(rt.safe_path(folder / "report.json").read_bytes())
            if report["run_id"] == path.name:
                result.append({k: report[k] for k in ("run_id", "task_id", "recorded_at")})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(result, key=lambda r: r["recorded_at"], reverse=True)


def _source_valid(rt, source, hashes):
    files = list(source.get("calculation", {}).get("inputs", []))
    if source.get("path"):
        files.append(source)
    for dep in files:
        path = rt.safe_path(dep["path"])
        if path not in hashes:
            hashes[path] = fingerprint(path) if path.is_file() else ""
        if not hashes[path] or hashes[path] != dep["sha256"]:
            return False
    return True


def load(rt: WorkspaceToolRuntime, run_id):
    folder = _directory(rt, run_id)
    packet = json.loads(rt.safe_path(folder / "evidence.json").read_bytes())
    if packet["run_id"] != run_id or packet["schema_version"] != 1:
        raise ValueError("Evidence record version or ID mismatch")
    draft = rt.safe_path(folder / "draft.md").read_bytes()
    if digest(draft) != packet["draft_sha256"]:
        raise RevisionConflict("Archived draft changed. Save a new run.")
    hashes = {}
    for row in packet["links"]:
        for source in row["sources"]:
            if not _source_valid(rt, source, hashes):
                source.update(status="stale", reason=STALE)
                if source["id"] == row["source_id"] and row["status"] not in ("stale", "ambiguous"):
                    row.update(status="stale", decision=None, reason=STALE)
    return packet


def transfer(previous, packet, text):
    """Carry only unique, unchanged selections into a new immutable draft."""
    for old in previous["links"]:
        if not old.get("history"):
            continue
        position, issue, reason = locate(text, old)
        if not position and issue != "ambiguous":
            continue
        candidates = [r for r in packet["links"] if r["claim_id"] == old["claim_id"]
                      and r["start"] == position.get("start", -1)
                      and (not issue or r.get("original_sentence") == old["sentence"])
                      and any(s["id"] == old["source_id"] for s in r["sources"])]
        if len(candidates) != 1:
            continue
        for row in candidates:
            row["history"] = old["history"].copy()
            before = next(s for s in old["sources"] if s["id"] == old["source_id"])
            after = next(s for s in row["sources"] if s["id"] == old["source_id"])
            if issue or before != after or after["status"] == "stale":
                row.update(decision=None, status=issue or "stale", reason=reason or STALE)
            elif row["status"] not in ("stale", "ambiguous"):
                row.update(decision=old["decision"], source_id=old["source_id"],
                           status=old["status"], reason=old["reason"])


def review(rt, run_id, link_id, body):
    """A per-run exclusive file prevents two processes from winning the same revision."""
    folder = _directory(rt, run_id)
    lock = folder / ".review.lock"
    try:
        handle = lock.open("xb")
    except FileExistsError as exc:
        raise RevisionConflict("Another review is being saved.") from exc
    try:
        packet = load(rt, run_id)
        if type(body.get("revision")) is not int or body["revision"] != packet["revision"]:
            raise RevisionConflict("Review changed. Reload before editing.")
        row = next((r for r in packet["links"] if r["id"] == link_id), None)
        if row is None:
            raise ValueError("Unknown link")
        action = body.get("action")
        source_id = body.get("source_id", row["source_id"])
        selected = next((s for s in row["sources"] if s["id"] == source_id), None)
        if action not in ("locate", "replace", "confirmed", "pending") or (not selected and action != "pending"):
            raise ValueError("Invalid action or source")
        if action != "replace" and source_id != row["source_id"]:
            raise ValueError("Select source before reviewing")
        if action == "confirmed" and (row["status"] not in ("supports", "pending")
                                     or selected["status"] not in ("supports", "pending")
                                     or not selected.get("quote")):
            raise RevisionConflict("Recheck the source or sentence first.")
        if action == "locate":
            start = body.get("start")
            choice = next((p for p in row.get("positions", []) if p["start"] == start), None)
            if type(start) is not int or not choice or row["status"] != "ambiguous":
                raise ValueError("Select a recorded occurrence")
            row.update(choice)
            row.pop("positions")
            row.pop("original_sentence", None)
            row.update(status=selected["status"], reason=selected["reason"])
        elif action == "replace":
            row["source_id"] = source_id
            if row["status"] not in ("stale", "ambiguous") or (row["reason"] == STALE and not row.get("original_sentence")):
                row.update(status=selected["status"], reason=selected["reason"])
        row["decision"] = action if action in ("pending", "confirmed") else None
        row["history"].append(dict(at=datetime.now(timezone.utc).isoformat(), actor="author",
                                   action=action, source_id=source_id, run_id=run_id, start=row["start"],
                                   subject_sha256=packet["subject_sha256"],
                                   sha256=(selected or {}).get("sha256", "")))
        packet["revision"] += 1
        staged = tempfile.NamedTemporaryFile(dir=folder, delete=False)
        temp = Path(staged.name)
        try:
            with staged:
                staged.write(encode(packet))
                staged.flush()
                os.fsync(staged.fileno())
            temp.replace(folder / "evidence.json")
        finally:
            temp.unlink(missing_ok=True)
        return packet
    finally:
        handle.close()
        lock.unlink(missing_ok=True)
