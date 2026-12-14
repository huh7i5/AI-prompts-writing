"""Offline verification. Reader saw only statement IDs, source excerpts and sentences."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from harness.claim_flags import warning
from harness.evidence import sentences
from harness.meaning import prompt, question, validate
from harness.reading import parse, read, sha


def check():
    cases = parse(read(HERE / "cases.json"))
    raw = read(HERE / "answers.json")
    meta = parse(read(HERE / "receipt.json"))
    questions = [question(c["sentence"], c["material"], i) for i, c in enumerate(cases)]
    if sha(prompt(questions)) != meta["prompt_sha256"] or sha(raw) != meta["response_sha256"]:
        raise ValueError("Evidence or original reading changed")
    rows = validate(questions, parse(raw))
    errors = [c["id"] for c, row in zip(cases, rows) if c["expected"] != row["relation"]]
    total, hints = 0, []
    files = sorted((HERE.parent / "paper-bench/runs").glob("*/round-1.md"))
    for p in files:
        text = read(p)
        for s, pos in sentences(text):
            total += 1
            if warning(s):
                hints.append((p.parent.name, text.count("\n", 0, pos)+1, s))
    print(f"Model agreement {len(cases)-len(errors)}/{len(cases)}. Mismatches {errors}")
    print(f"Offline hints in {len(files)} papers and {total} segments", hints)
    if errors or len(cases) != 16 or len(files) != 12 or hints != [("carbon-1-harness", 68, cases[0]["sentence"])]:
        raise SystemExit("Unexpected difference in archived results")


if __name__ == "__main__":
    check()
