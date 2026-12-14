"""One independent, anonymous reading per selected manuscript. No access to the writing session."""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import subprocess
import time
from pathlib import Path

from harness.paper_bench import (EFFORT, PREFIX, ROOT, call_codex, common_request, load,
                                 metering, read, save, schedule, sha)

DIMENSIONS = ("support", "logic", "contribution", "style")


def review_prompt(case, draft):
    common, _ = common_request(case)
    truth = read(ROOT / "cases" / case / "truth.json")
    return (PREFIX + read(ROOT / "review.md") + "\n\n【任务与材料】\n" + common +
            "\n\n【核对答案】\n" + truth + "\n\n【匿名稿件】\n" + draft)


def validate(result):
    def nonempty(value):
        return isinstance(value, str) and value.strip()

    def valid_error(item):
        return (isinstance(item, dict) and set(item) == {"quote", "problem", "basis"}
                and all(nonempty(v) for v in item.values()))

    if (not isinstance(result, dict) or set(result) != {*DIMENSIONS, "errors", "strength", "revision"}
            or any(type(result[k]) is not int or result[k] not in range(3) for k in DIMENSIONS)
            or not isinstance(result["errors"], list)
            or not all(valid_error(error) for error in result["errors"])
            or not all(nonempty(result[k]) for k in ("strength", "revision"))):
        raise ValueError("invalid_review")
    return result


def review_one(folder, call=call_codex):
    path = folder / "review.json"
    if path.exists():
        raise FileExistsError(path)
    record = load(folder / "record.json")
    turn = record["turns"][record["best_round"] - 1]
    draft = read(folder / turn["file"])
    if sha(draft) != turn["output_sha256"]:
        raise ValueError("draft_changed")
    prompt = review_prompt(record["case"], draft)
    model = record["model"]
    receipt = dict(model=model, effort=EFFORT, prompt_sha256=sha(prompt), draft_sha256=sha(draft))
    started = time.monotonic()
    try:
        raw, usage = call(prompt, model)
        receipt["usage"] = metering(usage)
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
        receipt["review"] = validate(json.loads(raw))
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        receipt["failure"] = str(exc) if str(exc) in {
            "usage_limit", "unexpected_tool", "cli_failure", "cli_unavailable", "provider_failure",
            "incomplete_turn", "invalid_review"} else type(exc).__name__
        if "usage" in receipt:
            save(folder / "unparsed-review.txt", raw)
        raise
    finally:
        receipt["seconds"] = round(time.monotonic() - started, 2)
        save(path, receipt)
    print(folder.name, "reviewed", receipt["seconds"], flush=True)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, required=True)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=2)
    parser.add_argument("--live", action="store_true", help="Uses your signed-in Codex quota")
    args = parser.parse_args()
    if not args.live:
        parser.error("Review requires --live. Use harness.paper_report for offline checks.")
    folders = [args.runs / name for name, *_ in schedule()]
    pending = [f for f in folders if (f / "record.json").exists() and not (f / "review.json").exists()
               and "best_round" in load(f / "record.json")]
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        for i in range(0, len(pending), args.jobs):
            list(pool.map(review_one, pending[i:i + args.jobs]))


if __name__ == "__main__":
    main()
