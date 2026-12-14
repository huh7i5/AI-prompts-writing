"""Rebuild the two anonymous requests and locate the reviewer's quotes offline."""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
from harness.independent_review import read, parse, review, sha, summary


for case in ("carbon", "speeches"):
    trial = HERE.parent / "paper-bench"
    folder = trial / f"runs/{case}-1-harness"
    writer = parse(read(folder / "record.json"))["model"]
    manuscript = read(folder / "round-1.md")
    sources = read(trial / f"cases/{case}/brief.md")
    raw = read(HERE / case / "response.json")
    receipt = parse(read(HERE / case / "receipt.json"))

    def replay(prompt, model):
        if sha(prompt) != receipt["prompt_sha256"] or sha(raw) != receipt["response_sha256"]:
            raise ValueError("Review inputs or output changed")
        return raw, receipt

    result = review(manuscript, sources, writer, receipt["model"], invoke=replay)
    if read(HERE / case / "review.md") != summary(result):
        raise ValueError("Displayed findings differ from the review")
    print(case, [(f["line"], f["kind"]) for f in result["review"]["findings"]])
