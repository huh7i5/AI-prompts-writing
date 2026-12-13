"""Offline retrieval benchmark. Never pass reference labels or IDs into search or review."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from harness.evidence import digest
from harness.retrieval import PassageIndex, compare

ROOT = Path(__file__).resolve().parents[1] / 'docs/validation/evidence'


def cases(folder):
    for path in sorted((folder / "materials").glob("*.json")):
        material = json.loads(path.read_bytes())
        ids = {row["id"] for row in material["passages"]}
        labels = sorted(item["relation"] for item in material["cases"])
        if len(ids) != len(material["passages"]) or labels != sorted(["supports", "contradicts", "insufficient"] * 4):
            raise ValueError("Use unique passage IDs and four cases per relation.")
        index = PassageIndex(material["passages"])
        for i, case in enumerate(material["cases"], 1):
            if not set(case["gold"]) <= ids or bool(case["gold"]) == (case["relation"] == "insufficient"):
                raise ValueError("Reference passage missing or unexpected")
            hits = index.search(case["sentence"])
            yield f"{path.stem}-{i:02}", case, hits


def blind(folder):
    data = [{"id": key, "sentence": case["sentence"], "candidates": [s["text"] for s in hits]}
            for key, case, hits in cases(folder)]
    return json.dumps(data, ensure_ascii=False, indent=2).encode()


def evaluate(folder):
    reviews = folder / "judgments.json"
    judgments = json.loads(reviews.read_bytes()) if reviews.exists() else []
    if judgments:
        run = json.loads((folder / "run.json").read_bytes())
        # A candidate number only means something for the exact passages shown to the reviewer.
        if (digest(blind(folder)) != run["questions_sha256"] or digest(reviews.read_bytes()) != run["judgments_sha256"]
                or any(digest((folder / "materials" / path).read_bytes()) != sha for path, sha in run["materials"].items())):
            raise ValueError("The materials, candidates or judgments changed. Do not reuse this review.")
    by_id = {r["id"]: r for r in judgments}
    if judgments and (len(judgments) != 24 or len(by_id) != 24):
        raise ValueError("Expected one independent judgment per question.")
    rows = []
    for key, case, hits in cases(folder):
        ids = [h["id"] for h in hits]
        statuses = {compare(case["sentence"], h["text"])[0] for h in hits}
        certain = statuses & {"supports", "contradicts"}
        literal = next(iter(certain)) if len(certain) == 1 else "pending"
        row = dict(id=key, expected=case["relation"], gold=case["gold"], retrieved=ids,
                   top3=bool(set(ids).intersection(case["gold"])) if case["gold"] else None,
                   literal=literal, model=by_id[key]["relation"] if key in by_id else None)
        choice = by_id[key]["candidate"] if judgments else None
        if choice is not None and (type(choice) is not int or not 1 <= choice <= len(ids)):
            raise ValueError("No such candidate")
        row["model_source"] = ids[choice-1] if choice else None
        rows.append(row)
    if len(rows) != 24:
        raise ValueError("Expected two materials with 12 questions each.")
    summary = {"top3": sum(row["top3"] is True for row in rows),
               "top1": sum(bool(r["retrieved"]) and r["retrieved"][0] in r["gold"] for r in rows),
               "correct_model_source": sum(r["model_source"] in r["gold"] for r in rows),
               "locatable": sum(row["top3"] is not None for row in rows)}
    for method in ("literal", "model"):
        predictions = [r for r in rows if r[method]]
        summary[method] = dict(n=len(predictions),
                               pending=sum(r[method] == "pending" for r in predictions),
                               correct=sum(r[method] == r["expected"] for r in predictions),
                               supported=sum(r[method] == "supports" for r in predictions),
                               false_support=sum(r[method] == "supports" and r["expected"] != "supports"
                                                 for r in predictions))
    return dict(retrieval_sha256=digest(Path(__file__).with_name("retrieval.py").read_bytes()),
                summary=summary, results=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=ROOT)
    parser.add_argument("--blind", type=Path, help="Write questions and candidate passages only")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.blind:
        args.blind.write_bytes(blind(args.folder))
        return
    result = evaluate(args.folder)
    report = args.folder / "results.json"
    if args.check:
        if json.loads(report.read_bytes()) != result:
            raise SystemExit("Results have changed. Inspect the differences before updating the report.")
    else:
        report.write_bytes((json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode())
    print(json.dumps(result["summary"]))


if __name__ == "__main__":
    main()
