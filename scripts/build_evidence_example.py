"""Recompute the published study and prepare an isolated example. No credentials or network."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from harness.evidence import CLAIMS, LITERATURE, MAP, fingerprint, sentences
from harness.evidence_store import encode
from harness.run_record import save_checked_run

STUDY = ROOT / "docs/examples/capital-bikeshare"
DAY = ROOT / "docs/validation/runs/2026-11-25-bike-sharing/workspace/02_evidence/day.csv"
PUBLIC = ROOT / "docs/builder/examples/evidence.json"
BASE = "https://github.com/huh7i5/AI-prompts-writing/blob/main/docs/examples/capital-bikeshare/"
QUOTE = "More than half (56%) of respondents’ recent bikeshare trips were made for non-work purposes"
PDF_HASH = "6aa8a54696bee100a4fd2cd2a2d164674fed1a5efab6f488706640dc8b1b6787"


def prepare(ws, timestamp):
    ws.mkdir(parents=True, exist_ok=True)
    if any(ws.iterdir()):
        raise ValueError("Please select a new, empty workspace.")
    for source, target in [(DAY, "02_evidence/day.csv"), (STUDY / "hour.csv.gz", "02_evidence/hour.csv.gz"),
                           (STUDY / "day-results.json", "02_evidence/day-results.json"),
                           (STUDY / "hour-results.json", "02_evidence/hour-results.json"),
                           (STUDY / "monthly-contrasts.png", "04_drafts/monthly-contrasts.png"),
                           (STUDY / "hour-profiles.png", "04_drafts/hour-profiles.png"),
                           (STUDY / "README.md", "04_drafts/README.md"),
                           (STUDY / "sources.md", "04_drafts/sources.md"),
                           (STUDY / "sources.json", LITERATURE), (STUDY / "claims.json", CLAIMS),
                           (STUDY / "paper.md", "04_drafts/paper.md")]:
        (ws / target).parent.mkdir(exist_ok=True)
        shutil.copyfile(source, ws / target)
    ledger = json.loads((ws / LITERATURE).read_bytes())
    ref = next(r for r in ledger["entries"] if r["ref_id"] == "lda2012survey")
    excerpt = "01_literature/lda2012survey.txt"
    (ws / excerpt).write_bytes((QUOTE + "\n").encode())
    paper = (ws / "04_drafts/paper.md").read_text(encoding="utf-8")
    lines = [line for line, _ in sentences(paper)]

    def containing(marker):
        item, = (line for line in lines if marker in line)
        return item

    abstract = containing("早晚六个小时均有记录")
    survey = containing("56% 的回答")
    common = dict(path="02_evidence/hour-results.json", sha256=fingerprint(ws / "02_evidence/hour-results.json"),
                  script="python docs/examples/capital-bikeshare/hour_analysis.py --check",
                  inputs=[dict(path="02_evidence/" + name, sha256=fingerprint(ws / "02_evidence" / name))
                          for name in ("day.csv", "hour.csv.gz")], recomputed_at=timestamp, unit="次/日")
    base = "/six_hour_days/periods/both_windows/registered/"
    h01 = dict(**common, id="H01", title="表 3 · 两个时段合计，注册用户列", location="工作日均值减非工作日均值",
               url=BASE + "paper.md#L95", group="注册用户，7–9 时和 16–18 时的六个整点",
               counts=["/six_hour_days/n_working_days", "/six_hour_days/n_nonworking_days"],
               expected_counts=[495, 230], denominator="495 个工作日 + 230 个非工作日，共 725 天",
               scope="先用两组未舍入均值相减，再保留一位小数。窗口外同期少 187.1 次。",
               pointer=base+"working_minus_nonworking", subtract=[base+"working_mean", base+"nonworking_mean"])
    h02 = dict(**common, id="H02", title="图 2 · 工作日 8 时", location="工作日注册用户的小时均值",
               group="注册用户，8 时", url=BASE+"hour-results.json", denominator="全天完整的 655 天中有 443 个工作日",
               counts=["/full_days/n_working_days", "/full_days/n_nonworking_days"], expected_counts=[443, 212],
               scope="只核对 8 时这一项。其他时点须另查。", pointer="/full_day_hourly_means/8/registered")
    cite = dict(id=ref["ref_id"], ref_id=ref["ref_id"], title=ref["title"], location="PDF 第 4 页（印刷页 iii），Bikeshare Use Characteristics",
                url=ref["url"]+"#page=4", quote=QUOTE, scope=ref["limits"], path=excerpt,
                read_locator="PDF 第 2、4 页。原件 SHA-256 " + PDF_HASH, reading_depth="仅附第 4 页摘录",
                sha256=fingerprint(ws / excerpt), verification_status=ref["verification_status"],
                reason="受访会员报告最近一次出行。核对原文后再确认这句中文转述。")
    bindings = [
        dict(claim_id="C04", sentence=abstract, sources=[h01], example_sentence=abstract.replace("725", "655"),
             checks=[dict(required=["725 天"], reason="分母变化。表 3 用 725 天，655 天是全天小时齐全的另一组日期。"),
                     dict(required=["多 1232.3 次"], reason="方向或数值变化。注册用户在这六小时日均多 1232.3 次。"),
                     dict(required=["少 187.1 次"], reason="其余时段的差值为负。")]),
        dict(claim_id="lda2012survey", sentence=survey, sources=[cite], locator="56%",
             example_sentence="全系统 56% 的租借属于非工作出行。",
             checks=[dict(required=["受访者最近一次"], reason="分母变化。每名受访者回答一次，运营记录会重复计入同一人的多次租借。")]),
        dict(claim_id="C04", sentence=containing("两段合计多租"), sources=[h01]),
        dict(claim_id="C04", sentence=containing("480.3 次"), sources=[h02])]
    (ws / MAP).write_bytes(encode(dict(schema_version=1, bindings=bindings)))
    receipt = save_checked_run(ws, task_id="6.2", output=paper, source=paper, model="offline-example",
                               gate={"status": "SKIPPED"}, best_round=1, rolled_back=False, rounds=[])
    data = json.loads((ws / receipt["evidence_rel_path"]).read_bytes())
    data["run_id"] = "capital-bikeshare"
    if [row["status"] for row in data["links"][:4]] != ["supports", "pending", "supports", "supports"]:
        raise ValueError("Example verification failed")
    # The public tour covers only the selected questions. Keep other citations in the local run.
    data["links"] = data["links"][:4]
    data["reading"] = [
        {"title": title, "link": i,
         "paragraph": next(line for line in paper.splitlines() if data["links"][i]["sentence"] in line)}
        for title, i in (("摘要", 0), ("讨论", 1))]
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--workspace", type=Path)
    actions.add_argument("--publish-example", action="store_true")
    actions.add_argument("--check", action="store_true")
    args = parser.parse_args()
    subprocess.run([sys.executable, str(STUDY / "hour_analysis.py"), "--check"], check=True)
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if args.workspace:
        prepare(args.workspace.resolve(), timestamp)
        print("Local example ready:", args.workspace)
        return
    if args.check:
        expected = json.loads(PUBLIC.read_bytes())
        timestamp = expected["links"][0]["sources"][0]["calculation"]["recomputed_at"]
    with tempfile.TemporaryDirectory() as tmp:
        packet = prepare(Path(tmp), timestamp)
    if args.check:
        if packet != expected:
            raise SystemExit("Public evidence does not match the local study.")
        print("Verified four links in the published example.")
    else:
        PUBLIC.parent.mkdir(parents=True, exist_ok=True)
        PUBLIC.write_bytes(encode(packet))


if __name__ == "__main__":
    main()
