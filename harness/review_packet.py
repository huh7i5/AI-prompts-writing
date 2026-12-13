"""Offline handoff of relevant passages only. Agent advice never changes an author decision."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from harness.evidence import digest
from harness.evidence_store import encode, load
from harness.tools import WorkspaceToolRuntime


def questions(packet):
    result = []
    for link in packet["links"]:
        if link["status"] not in ("supports", "pending", "contradicts"):
            continue
        passages = [{"source_id": s["id"], "quote": s.get("quote", ""), "scope": s.get("scope", "")}
                    for s in link["sources"] if s.get("quote") and s["status"] != "stale" and not s.get("calculation")]
        if passages:
            item = dict(sentence=link["sentence"], candidates=passages[:3])
            key = digest(encode([packet["run_id"], packet["revision"], link["id"], item]))
            result.append(dict(id=key, **item))
    return result


def annotate(packet, reviews):
    if not isinstance(reviews, list) or not reviews:
        raise ValueError("Expected an array of suggestions")
    marks = {}
    for item in questions(packet):
        marks[item["id"]] = item
    labels = {"supports": "原文支持", "contradicts": "与原文冲突", "insufficient": "证据不足"}
    suggestions = {}
    for review in reviews:
        if not isinstance(review, dict):
            raise ValueError("Invalid suggestion")
        key = review.get("id")
        item = marks.pop(key, None)
        choice = review.get("candidate")
        reason = review.get("reason")
        outcome = review.get("relation")
        if (not item or outcome not in labels or not isinstance(reason, str) or not 0 < len(reason.strip()) <= 1000
                or (outcome != "insufficient" and choice is None)
                or (choice is not None and (type(choice) is not int or not 1 <= choice <= len(item["candidates"])))):
            raise ValueError("Invalid or out-of-date suggestion. Export the current questions again.")
        candidate = item["candidates"][choice-1]["source_id"] if choice else ""
        suggestions[key] = f"{labels[outcome]} {candidate} · {reason.strip()}"
    for link in packet["links"]:
        for item in questions(dict(packet, links=[link])):
            if item["id"] in suggestions:
                link["model_suggestion"] = suggestions[item["id"]]
    return packet


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--run", required=True)
    parser.add_argument("--answers", type=Path, help="Attach answers to a new private copy")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    packet = load(WorkspaceToolRuntime(args.workspace), args.run)
    result = annotate(packet, json.loads(args.answers.read_bytes())) if args.answers else questions(packet)
    with args.out.open("xb") as file:
        file.write(encode(result))


if __name__ == "__main__":
    main()
