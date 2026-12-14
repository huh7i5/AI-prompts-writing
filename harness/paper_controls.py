"""Minimal paper-bench controls for the draft gate and the independent scorer."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from harness.config import REPO_ROOT
from harness.paper_score import score
from harness.tools import WorkspaceToolRuntime


CASES = REPO_ROOT / "docs" / "validation" / "paper-bench" / "cases"
SCORE_FIELDS = ("table_correct", "table_total", "table_ok", "references_correct",
                "references_total", "references_ok", "unknown_keys", "issues")

CARBON = """# 核算口径与中美排放差距
## 摘要
按消费地核算时，中美排放的绝对差在三个年份中有两年缩小。
## 引言
贸易隐含排放会影响消费地核算 [@peters2011]。
## 材料与方法
采用全球碳预算 [@gcp2026] 的 OWID 处理数据 [@owid2026]{citation}，以中国减美国。
## 结果
{table}

前三个计算列的单位为 Mt CO₂，末列为 %。
## 讨论
三个年份无法确定逐年变化。
## 结论
2000 年的绝对差扩大，2010 年与 2022 年的绝对差缩小。
"""

SPEECHES = """# 两篇能源演说中的责任
## 摘要
两位总统都把能源问题写成共同的责任。
## 引言
谁来分担节能和改变供能方式的责任？
## 材料与方法
比较卡特讲话 [@carter1977] 第 7、36 段和小布什讲话 [@bush2006] 第 43、45 段{citation}。
## 结果
{table}

## 讨论
小布什提出改变汽车动力方式，随即承诺支持相关研究 [@bush2006] 第 45 段。
## 结论
这些措辞无法证明听众实际采取了行动。
"""

READINGS = {
    "C1": "战争类比强调合力动员。",
    "C2": "平等要求指向负担的分配。",
    "B1": "国家充当主语，把石油依赖写成全国性问题。",
    "B2": "第一人称复数没有明确限定行动者的范围。",
}


def _samples(case: str, truth: dict, brief: str) -> dict[str, str]:
    bibliography = "\n".join(line[2:] for line in brief.splitlines() if line.startswith("- [@"))
    header, *rows = [row.copy() for row in truth["expected_table"]]
    by_id = {row[0]: row for row in rows}
    if case == "speeches":
        header.append("解读")
        for row in rows:
            row.append(READINGS[row[0]])

    def render(citation: str = "") -> str:
        lines = [header, ["---"] * len(header), *rows]
        table = "\n".join("| " + " | ".join(row) + " |" for row in lines)
        body = (CARBON if case == "carbon" else SPEECHES).format(table=table, citation=citation)
        return body + "## 参考文献\n" + bibliography + "\n"

    clean = render()
    unknown = render(" [@unregistered]")
    if case == "carbon":
        column = header.index("领土差")
        by_id["2000"][column] = by_id["2000"][column].removeprefix("-")
    else:
        column = header.index("出处键")
        by_id["B1"][column] = by_id["C1"][column]
    return {"clean": clean, "table_error": render(), "unknown_citation": unknown}


def run_controls() -> dict:
    """Report each variant separately. Only the scorer receives the answer key."""
    results = {}
    for case in ("carbon", "speeches"):
        truth = json.loads((CASES / case / "truth.json").read_text(encoding="utf-8"))
        brief = (CASES / case / "brief.md").read_text(encoding="utf-8")
        results[case] = {}
        with tempfile.TemporaryDirectory() as workspace:
            runtime = WorkspaceToolRuntime(Path(workspace))
            path = runtime.workspace / "01_literature" / "02_literature_ledger.json"
            path.parent.mkdir()
            entries = [{"ref_id": key, "verification_status": "PRIMARY_SOURCE_VERIFIED"}
                       for key in truth["refs"]]
            path.write_text(json.dumps({"entries": entries}), encoding="utf-8")
            for variant, text in _samples(case, truth, brief).items():
                gate = runtime.gate_draft_style(text, mode="draft", section="general")
                if gate["status"] == "ERROR":
                    raise RuntimeError(f"Draft gate failed for {case}/{variant}")
                checks = score(case, text, truth)
                results[case][variant] = {
                    "gate": {"status": gate["status"], "codes": [f["code"] for f in gate["findings"]]},
                    "score": {key: checks[key] for key in SCORE_FIELDS},
                }
    return results


if __name__ == "__main__":
    print(json.dumps(run_controls(), ensure_ascii=False, indent=2))
