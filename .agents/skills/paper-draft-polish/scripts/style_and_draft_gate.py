#!/usr/bin/env python3
"""Deterministic quality, style, and numeric-fidelity gate for Station 03 (paper-draft-polish).

Checks:
1. AI-slop & outline-colon templating linter (blocks childish clichés like '万能钥匙', '赋能...跃升',
   colloquial asides, dense '短标签：' bullet-prose, mechanical '首先...其次...最后' chains).
2. Defensive apology & unsupported absolute overclaim guard (blocks hollow apologies like '粗浅的尝试/请读者包涵'
   and ungrounded '全面领先/彻底解决', with same-clause negation & quotation safety).
3. Source-text numeric fidelity guard (--source-text): verifies all numbers/units in the original paragraph
   are preserved during polishing/editing/translation (6.2, 6.3, 6.5, 6.6).
4. Pipeline ledger locks (--claim-ledger / --lit-ledger): blocks drafting completed Results/Conclusion
   when study_time_state == PRE_STUDY, and blocks orphan [@cite_key] citations.
5. Grammar-only strictness guard (--mode grammar-only): flags full-paragraph rewrites when no error table
   or standard '未发现语法、拼写或格式错误' verdict is present.

Exit codes:
  0 -> PASS or WARN
  2 -> BLOCKED
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

NEGATION_CORE = (
    r"(不|未|并非|不能|不可|切勿|严禁|避免|删去|删除|去掉|去除|剔除|原句|原文|改为|替换为|"
    r"不足以|尚不能|无法|未采纳|不采用|不保留|"
    r"removed|deleted|avoid|do not|cannot|instead of|original)"
)
NEGATION_WINDOW_REGEX = re.compile(NEGATION_CORE + r"[^。；！？!?\n]{0,22}$", re.IGNORECASE)
NEGATION_ANYWHERE_REGEX = re.compile(NEGATION_CORE, re.IGNORECASE)

AI_SLOP_BLOCKERS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "AI_CLICHE_METAPHOR",
        re.compile(r"(万能钥匙|定海神针|这下可省心了|插上了腾飞的翅膀)"),
        "Remove colloquial/childish cliché or aside.",
    ),
    (
        "AI_BUZZWORD_STACK",
        re.compile(r"(赋能.{0,10}跃升|构建了?多维协同|多维协同(?:机制|优化|赋能|体系|框架)|全方位多层次赋能|实现了?质的飞跃)"),
        "Replace hollow buzzword stacking with concrete operational description.",
    ),
    (
        "DEFENSIVE_HOLLOW_APOLOGY",
        re.compile(
            r"(粗浅的尝试|恳请读者包涵|请读者批评指正|由于(?:作者|笔者|本人)水平有限|抛砖引玉|"
            r"仅(?:仅)?做了初步尝试|只能提供有限参考|仍有很大提升空间|"
            r"遗憾的是[^。；！？!?\n]{0,18}(?:落后|有限|不足)|"
            r"\bhumbly attempts? to explore\b|\bstill has much room for improvement\b)",
            re.IGNORECASE,
        ),
        "Remove hollow defensive apology or habitual modesty; state directly what was done and observed.",
    ),
    (
        "OVERT_DEFENSIVE_DISAVOWAL",
        re.compile(
            r"(本文(?:并不?|无意)(?:声称|试图|宣称|提供|旨在)|我们(?:并不?|无意)(?:认为|声称|试图|宣称)|"
            r"这并不是说|这不应被理解为|这并不意味着[^。；！？!?\n]{0,12}(?:能够|可以|单独)|需要说明的是[，,]本文并无意|"
            r"\bthis paper (?:does not|is not intended to) (?:claim|attempt|provide)\b|"
            r"\bwe (?:do not (?:claim|attempt)|are not (?:claiming|arguing))\b|"
            r"\bthis is not to say\b|\bthis should not be taken to mean\b|"
            r"\bwe make no claim\b|\bwhile no study is perfect\b)",
            re.IGNORECASE,
        ),
        "Replace defensive self-disavowal ('does not claim / is not to say') with positive scope stating what the study examines or shows.",
    ),
    (
        "STACKED_HEDGE_SLOP",
        re.compile(
            r"(或许[^。；！？!?\n]{0,6}可能|可能[^。；！？!?\n]{0,6}或许|"
            r"可能[^。；！？!?\n]{0,10}在一定程度上|在一定程度上[^。；！？!?\n]{0,10}(?:可能|或许|潜在)|"
            r"在某种程度上[^。；！？!?\n]{0,8}(?:可能|或许|暗示)|或许[^。；！？!?\n]{0,12}潜在|"
            r"\b(?:may|might|could)\s+(?:potentially|possibly)\b|"
            r"\bpotentially\s+(?:suggests?|indicates?|implies?)\b|"
            r"\bpossibly\s+(?:suggests?|indicates?)\b|"
            r"\bmay\s+suggest\s+that\b[^.;!?\n]{0,45}\bcould\s+possibly\b)",
            re.IGNORECASE,
        ),
        "Collapse stacked epistemic hedges into a single accurate qualifier warranted by the evidence.",
    ),
    (
        "UNSUPPORTED_ABSOLUTE_OVERCLAIM",
        re.compile(
            r"(在所有任务上全面领先|全面领先|彻底解决了?所有|彻底解决.{0,8}问题|填补了.{0,8}空白|"
            r"\boutperforms in all tasks\b|\bcompletely solves all\b|\buniversal transformative impact\b)",
            re.IGNORECASE,
        ),
        "Narrow absolute superiority/completion claim to actual measured conditions.",
    ),
    (
        "AI_ENGLISH_SLOP_CLICHE",
        re.compile(
            r"\b(delve into|rich tapestry|serves as a testament|testament to the|"
            r"in today's fast-paced|ever-evolving landscape)\b",
            re.IGNORECASE,
        ),
        "Replace recognizable LLM cliché with direct academic wording.",
    ),
]

AI_SLOP_WARNINGS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "BOILERPLATE_OPENING_CLOSING",
        re.compile(
            r"(在当今.{0,16}(?:飞速发展|日新月异)的背景下|综上所述，总而言之|具有很重要的重要意义|"
            r"\bplays a (?:pivotal|crucial) role\b|\bmyriad of\b|\bshed light on\b|\bit is worth noting that\b)",
            re.IGNORECASE,
        ),
        "Trim empty transitional boilerplate or redundant repetition.",
    ),
    (
        "RIGID_FIRST_SECOND_FINALLY",
        re.compile(r"首先[，,].{4,120}其次[，,].{4,120}(?:最后|再次)[，,]"),
        "Avoid mechanical '首先—其次—最后' triad within a single paragraph; connect via real logic.",
    ),
    (
        "REFLEXIVE_NOT_X_BUT_Y",
        re.compile(
            r"(目标不是[^。；！？!?\n]{1,28}而是|本文并非论证[^。；！？!?\n]{1,28}而是|"
            r"与其说[^。；！？!?\n]{1,24}不如说|需要澄清的是|必须指出的是|"
            r"\bthe goal is not\b[^.;!?\n]{1,40}\bbut\b|\brather than arguing\b|"
            r"\bto be clear,\s|\bit should be noted that\b)",
            re.IGNORECASE,
        ),
        "Advance the claim directly; drop reflexive 'not X, but Y' or throat-clearing framing unless the contrast is part of the argument.",
    ),
    (
        "BUREAUCRATIC_VERB_OR_ADMONITION",
        re.compile(r"(进行[\u4e00-\u9fff]{2,8}的(?:测量|分析|评估|表征|检验|比较)|切记)"),
        "Prefer direct technical verbs (e.g. '测量……' instead of '进行……的测量') and remove admonitory filler.",
    ),
]

DISAVOWAL_SENTENCE_REGEX = re.compile(
    r"(并不(?:等于|意味着|代表|保证|能证明)|不足以(?:证明|说明|断定)|"
    r"不能(?:证明|断定|保证|代表)|无法(?:证明|保证|涵盖所有)|并非[^。；！？!?\n]{0,8}(?:万能|完整|全面)|"
    r"\bcannot (?:prove|guarantee|capture every)\b|"
    r"\bdoes not (?:prove|necessarily (?:mean|imply)|guarantee|fully capture)\b|"
    r"\binsufficient to (?:prove|establish)\b|\bmerely suggests?\b)",
    re.IGNORECASE,
)

EPISTEMIC_HEDGE_REGEX = re.compile(
    r"(仅(?:在|限|针对|适用于|代表|覆盖|反映|为)?|可能|初步|尚未|有限|局限于|在一定条件下|尚不能|未能|不一定|"
    r"\b(?:only|may|might|could|preliminary|tentative|limited to|within this|appears to|suggests? that|not yet)\b)",
    re.IGNORECASE,
)

DENSE_LABEL_COLON_REGEX = re.compile(r"(?:^|[。；！\n])\s*[\u4e00-\u9fff]{2,5}：")
CITE_KEY_REGEX = re.compile(r"\[@([A-Za-z0-9_:-]+)\]")
NUMBER_TOKEN_REGEX = re.compile(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?(?:\s*(?:%|ms|s|kg|Hz|万元|元|人|封|个百分点))?)")

PROSE_SECTION_STOP_HEADERS = re.compile(
    r"^(?:#{1,3}|\*\*)\s*(?:(?:[二三四234][、.\s]|第[二三四]部分[：:\s])\s*)?"
    r"(?:关键修改|修改对照|修改说明|主要修改|关键写作判断|所用证据|来源与|待作者|待核实|术语与歧义|"
    r"Key Changes|Revision Notes|Verification|Items to Confirm)",
    re.IGNORECASE,
)


def _extract_primary_prose_zone(full_text: str) -> list[tuple[int, str]]:
    """Separate Section 1 (deliverable prose/revision) from Section 2+ (audit/explanation notes)
    so quoted original errors in '原句 -> 改句' tables never trigger false positives on clean revisions.
    """
    zone: list[tuple[int, str]] = []
    for idx, line in enumerate(full_text.splitlines(), start=1):
        if idx > 1 and PROSE_SECTION_STOP_HEADERS.search(line.strip()):
            break
        zone.append((idx, line))
    return zone


def _is_inside_quotes_or_code(line: str, match_start: int, match_end: int) -> bool:
    before = line[:match_start]
    after = line[match_end:]
    if before.count("`") % 2 == 1 and "`" in after:
        return True
    for open_q, close_q in (("“", "”"), ("「", "」"), ("‘", "’"), ('"', '"'), ("'", "'")):
        if open_q in before and close_q in after:
            return True
    return False


def _is_negated_or_meta(line: str, match_start: int, match_end: int) -> bool:
    # Skip markdown table rows comparing 原句 | 改句 when cell 1 quotes the bad original
    if line.lstrip().startswith("|") and ("原句" in line or line.count("|") >= 3):
        first_pipe = line.find("|")
        second_pipe = line.find("|", first_pipe + 1)
        if 0 <= first_pipe < match_start < second_pipe:
            return True
    if re.match(r"^\s*[-*]?\s*\**(?:原句|原文|问题|Original)\**[:：]", line):
        return True
    same_sentence = re.split(r"[。；！？!?\n]", line[:match_start])[-1]
    same_subclause = re.split(r"[。；！？!?，,\n]", line[:match_start])[-1]
    if NEGATION_WINDOW_REGEX.search(same_subclause[-24:]):
        return True
    if _is_inside_quotes_or_code(line, match_start, match_end):
        if NEGATION_ANYWHERE_REGEX.search(same_sentence):
            return True
    return False


def _extract_core_numbers(text: str) -> set[str]:
    nums: set[str] = set()
    # Strip markdown headers/numbering like "1. " or "## 1" at line starts first
    cleaned_lines = [re.sub(r"^\s*(?:#+\s*)?\d+[.)、](?!\d)\s*", "", ln) for ln in text.splitlines()]
    body = "\n".join(cleaned_lines).replace("−", "-")
    for raw in re.findall(r"(?<![A-Za-z0-9_.])\d+(?:\.\d+)?%?", body):
        nums.add(raw)
    return nums


TableRows = list[tuple[int, list[str]]]
NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
TABLE_NUMBER = re.compile(rf"{NUMBER}(?:/{NUMBER}|%)?")


def _cell_text(cell: str) -> str:
    cell = cell.strip().replace("\\|", "|")
    if (cell.startswith("**") and cell.endswith("**")) or (cell.startswith("__") and cell.endswith("__")):
        return cell[2:-2].strip()
    return cell


def _numeric_cell(cell: str) -> str | None:
    value = re.sub(r"\s*([/%])\s*", r"\1", cell.replace("−", "-"))
    return value.lstrip("+") if TABLE_NUMBER.fullmatch(value) else None


def _tables(text: str) -> list[tuple[list[str], TableRows]]:
    """Read simple pipe tables outside fenced code, retaining manuscript line numbers."""
    lines: list[list[str]] = []
    fence = ""
    for raw in text.splitlines():
        line = raw.strip()
        marker = re.match(r"^(`{3,}|~{3,})", line)
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = ""
            lines.append([])
        elif marker:
            fence = marker[1]
            lines.append([])
        elif "|" in line:
            cells = re.split(r"(?<!\\)\|", line)
            if cells[0] == "":
                cells.pop(0)
            if cells and cells[-1] == "":
                cells.pop()
            lines.append([_cell_text(cell) for cell in cells])
        else:
            lines.append([])

    tables = []
    i = 0
    while i + 1 < len(lines):
        header, divider = lines[i:i + 2]
        if (len(header) < 2
                or len(divider) != len(header) or not all(re.fullmatch(r":?-+:?", c) for c in divider)):
            i += 1
            continue
        rows: TableRows = []
        i += 2
        while i < len(lines) and len(lines[i]) == len(header):
            rows.append((i + 1, lines[i]))
            i += 1
        if rows:
            tables.append((header, rows))
    return tables


def _check_table_values(source: str, draft: str, findings: list[dict[str, Any]]) -> dict[str, int]:
    sources = _tables(source)
    by_header: dict[tuple[str, ...], list[tuple[list[str], TableRows]]] = {}
    for header, rows in _tables(draft):
        by_header.setdefault(tuple(sorted(header)), []).append((header, rows))
    signatures = [tuple(sorted(header)) for header, _ in sources]
    # The first column identifies rows. Any further key columns are categorical.
    numeric_cells = sum(_numeric_cell(cell) is not None for _, rows in sources for _, cells in rows for cell in cells[1:])
    coverage = {"source_tables": len(sources), "matched_tables": 0,
                "source_numeric_cells": numeric_cells, "compared_cells": 0}
    for (header, rows), signature in zip(sources, signatures):
        matches = by_header.get(signature, [])
        if not all(header) or len(set(header)) != len(header) or len(matches) != 1 or signatures.count(signature) != 1:
            continue
        new_header, new_rows = matches[0]
        order = [new_header.index(column) for column in header]
        # A repeated year/group needs an additional categorical column to identify each row.
        key_width = 1
        while len({tuple(cells[:key_width]) for _, cells in rows}) < len(rows):
            if key_width == len(header) - 1 or any(_numeric_cell(c[key_width]) is not None for _, c in rows):
                break
            key_width += 1
        old = {tuple(c[:key_width]): c for _, c in rows}
        if len(old) != len(rows) or any(not all(key) for key in old):
            continue
        new = {}
        for line, cells in new_rows:
            aligned = [cells[j] for j in order]
            key = tuple(aligned[:key_width])
            new[key] = None if key in new else (line, aligned)
        before = coverage["compared_cells"]
        for key, cells in old.items():
            if not new.get(key):
                continue
            line, aligned = new[key]
            for j in range(key_width, len(header)):
                expected = _numeric_cell(cells[j])
                if expected is None:
                    continue
                coverage["compared_cells"] += 1
                if _numeric_cell(aligned[j]) != expected:
                    row = " / ".join(key)
                    findings.append({
                        "severity": "BLOCKER", "code": "TABLE_VALUE_CHANGED", "line": line,
                        "row": row, "column": header[j], "expected": cells[j], "actual": aligned[j],
                        "detail": f"Table row '{row}', column '{header[j]}': expected '{cells[j]}', found '{aligned[j]}'.",
                    })
        if coverage["compared_cells"] > before:
            coverage["matched_tables"] += 1
    if coverage["compared_cells"] < numeric_cells:
        findings.append({
            "severity": "WARN", "code": "TABLE_COMPARISON_PARTIAL", "line": None,
            "detail": f"Compared {coverage['compared_cells']} of {numeric_cells} source numeric cells. "
                      "Review omitted rows or tables and changed or ambiguous labels separately.",
        })
    return coverage


def run_style_and_draft_gate(
    draft_text: str,
    mode: str,
    section: str,
    source_text: str | None,
    claim_ledger: dict[str, Any] | None,
    lit_ledger: dict[str, Any] | None,
) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    table_coverage = None
    prose_lines = _extract_primary_prose_zone(draft_text)
    prose_only_text = "\n".join(ln for _, ln in prose_lines)

    # Mode 6.4 grammar-only check
    if mode == "grammar-only":
        no_err_phrase = "未发现语法、拼写或格式错误" in draft_text or "No grammar, spelling, or formatting errors" in draft_text
        has_err_columns = ("修正句" in draft_text and "错误类型" in draft_text) or ("Correction" in draft_text and "Error" in draft_text)
        if not no_err_phrase and not has_err_columns:
            findings.append(
                {
                    "severity": "BLOCKER",
                    "code": "GRAMMAR_ONLY_SCOPE_VIOLATION",
                    "line": 1,
                    "detail": (
                        "Task 6.4 (grammar-only) must either reply '未发现语法、拼写或格式错误' or list "
                        "'原句 | 修正句 | 错误类型 | 说明' without stylistic rewriting."
                    ),
                }
            )
        return _finalize(mode, findings)

    # 1. Pipeline Claim Ledger lock check
    if claim_ledger is not None:
        t_state = (claim_ledger.get("study_time_state") or "").upper().replace("-", "_")
        # A pre-study outline is useful only if every substantive line is still an open slot.
        body = [line for _, line in prose_lines if line.strip() and not line.lstrip().startswith("#")]
        slots_only = bool(body) and all(
            re.search(r"\[(?:待补|TBD)\]", line, re.I)
            and not re.search(r"结果表明|显著|结果显示|results? (?:show|demonstrate)|\d\s*[%％]|p\s*[<=]", line, re.I)
            for line in body
        )
        if t_state == "PRE_STUDY" and section.lower() in ("results", "discussion", "conclusion") and not slots_only:
            findings.append(
                {
                    "severity": "BLOCKER",
                    "code": "PRE_STUDY_SECTION_LOCK",
                    "line": None,
                    "detail": (
                        f"Workspace is in PRE_STUDY state; drafting completed '{section}' prose is blocked "
                        "until empirical results exist."
                    ),
                }
            )

    # 2. Pipeline Literature Ledger citation whitelist check
    if lit_ledger is not None:
        references = {
            e["ref_id"]: e for e in (lit_ledger.get("entries") or []) if isinstance(e, dict) and e.get("ref_id")
        }
        for line_no, line in prose_lines:
            for ckey in CITE_KEY_REGEX.findall(line):
                if ckey not in references:
                    findings.append(
                        {
                            "severity": "BLOCKER",
                            "code": "UNREGISTERED_DRAFT_CITATION",
                            "line": line_no,
                            "detail": f"Citation '[@{ckey}]' in prose is not in 02_literature_ledger.json.",
                        }
                    )
                    continue
                status = references[ckey].get("verification_status")
                if status in ("NOT_FOUND", "REJECTED_FAKE_PREFIX", "USER_UNVERIFIED"):
                    findings.append({
                        "severity": "WARN" if status == "USER_UNVERIFIED" else "BLOCKER",
                        "code": "UNCONFIRMED_DRAFT_CITATION",
                        "line": line_no,
                        "detail": f"Check the identity of [@{ckey}] before citing it. Ledger status: {status}.",
                    })

    # 3. Scan primary deliverable prose zone for AI-slop, defensive apologies, and absolute overclaims
    dense_colon_hits = 0
    for line_no, line in prose_lines:
        for code, pattern, hint in AI_SLOP_BLOCKERS:
            for m in pattern.finditer(line):
                if not _is_negated_or_meta(line, m.start(), m.end()):
                    findings.append(
                        {
                            "severity": "BLOCKER",
                            "code": code,
                            "line": line_no,
                            "detail": f"Found '{m.group(0)}' in deliverable prose. {hint}",
                        }
                    )
        for code, pattern, hint in AI_SLOP_WARNINGS:
            for m in pattern.finditer(line):
                if not _is_negated_or_meta(line, m.start(), m.end()):
                    findings.append(
                        {
                            "severity": "WARN",
                            "code": code,
                            "line": line_no,
                            "detail": f"Found '{m.group(0)}'. {hint}",
                        }
                    )
        if not line.lstrip().startswith(("#", "-", "*", "|")):
            dense_colon_hits += len(DENSE_LABEL_COLON_REGEX.findall(line))

    if mode in ("polish", "anti-slop", "anti-defensive") and dense_colon_hits >= 2:
        findings.append(
            {
                "severity": "BLOCKER",
                "code": "OUTLINE_COLON_PROSE_SLOP",
                "line": None,
                "detail": (
                    f"Detected {dense_colon_hits} '短标签：' outline-style headers inside body prose; "
                    "rewrite into connected sentences with explicit logical relations."
                ),
            }
        )

    # 3b. Paragraph-level negative disavowal cluster check (2+ separate disavowal sentences in one paragraph)
    if mode in ("draft", "structure", "polish", "anti-slop", "anti-defensive", "translate"):
        paragraphs: list[tuple[int, str]] = []
        buf_lines: list[str] = []
        buf_start = 1
        for line_no, line in prose_lines:
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", "|", "```", "~~~")):
                if buf_lines:
                    paragraphs.append((buf_start, " ".join(buf_lines)))
                    buf_lines = []
                continue
            if not buf_lines:
                buf_start = line_no
            buf_lines.append(stripped)
        if buf_lines:
            paragraphs.append((buf_start, " ".join(buf_lines)))

        for p_line, p_text in paragraphs:
            if "[待补" in p_text or "[TBD" in p_text:
                continue
            sents = [s.strip() for s in re.split(r"[。！？!?]+|(?<!\d)\.(?!\d)\s+", p_text) if s.strip()]
            hit_phrases: list[str] = []
            for sent in sents:
                m_dis = DISAVOWAL_SENTENCE_REGEX.search(sent)
                if m_dis and not _is_negated_or_meta(sent, m_dis.start(), m_dis.end()):
                    hit_phrases.append(m_dis.group(0))
            if len(hit_phrases) >= 2:
                sev = "BLOCKER" if mode in ("polish", "anti-slop", "anti-defensive") else "WARN"
                findings.append(
                    {
                        "severity": sev,
                        "code": "NEGATIVE_DISAVOWAL_CLUSTER",
                        "line": p_line,
                        "detail": (
                            f"Paragraph stacks {len(hit_phrases)} negative disavowal sentences ({hit_phrases[:4]}). "
                            "State positive scope once and keep only one necessary methodological boundary."
                        ),
                    }
                )

    # 4. Source numeric fidelity & epistemic hedge-stripping check for revision modes (6.2, 6.3, 6.5, 6.6)
    if source_text and mode in ("polish", "anti-slop", "anti-defensive", "translate"):
        src_nums = _extract_core_numbers(source_text)
        dst_nums = _extract_core_numbers(prose_only_text)
        missing_nums = sorted(src_nums - dst_nums)
        if missing_nums:
            findings.append(
                {
                    "severity": "BLOCKER",
                    "code": "SOURCE_NUMBER_DROPPED_OR_ALTERED",
                    "line": None,
                    "detail": (
                        f"Original numbers {missing_nums} from source text are missing in revised prose; "
                        "never silently alter or drop empirical numbers during revision/translation."
                    ),
                }
            )
        if mode in ("polish", "anti-slop", "anti-defensive"):
            table_coverage = _check_table_values(source_text, prose_only_text, findings)
            src_hedges = EPISTEMIC_HEDGE_REGEX.findall(source_text)
            dst_hedges = EPISTEMIC_HEDGE_REGEX.findall(prose_only_text)
            if len(src_hedges) >= 2 and len(dst_hedges) == 0:
                findings.append(
                    {
                        "severity": "BLOCKER",
                        "code": "HEDGE_STRIPPING_RISK",
                        "line": None,
                        "detail": (
                            f"Source text contained {len(src_hedges)} epistemic qualifiers ({src_hedges[:4]}), "
                            "all of which were stripped during revision. Restore necessary scope caveats."
                        ),
                    }
                )
            elif len(src_hedges) >= 3 and (len(dst_hedges) / len(src_hedges)) <= 0.30:
                findings.append(
                    {
                        "severity": "WARN",
                        "code": "HEDGE_STRIPPING_RISK",
                        "line": None,
                        "detail": (
                            f"Epistemic qualifier density dropped sharply ({len(src_hedges)} -> {len(dst_hedges)}); "
                            "verify that scientific scope caveats were not silently removed."
                        ),
                    }
                )

    report = _finalize(mode, findings)
    if table_coverage is not None:
        report["table_fidelity"] = table_coverage
    return report


def _finalize(mode: str, findings: list[dict[str, Any]]) -> dict[str, Any]:
    blockers = sum(1 for f in findings if f["severity"] == "BLOCKER")
    warns = sum(1 for f in findings if f["severity"] == "WARN")
    status = "BLOCKED" if blockers > 0 else ("WARN" if warns > 0 else "PASS")
    return {
        "station": "03_draft_polish",
        "mode": mode,
        "status": status,
        "blocker_count": blockers,
        "warn_count": warns,
        "findings": findings,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Station 03 deterministic style, anti-slop & numeric fidelity gate.")
    parser.add_argument("--draft", required=True, help="Path to drafted/revised Markdown output.")
    parser.add_argument(
        "--mode",
        default="polish",
        choices=["draft", "structure", "polish", "anti-slop", "grammar-only", "anti-defensive", "translate", "worklog"],
    )
    parser.add_argument(
        "--section",
        default="general",
        help="Target manuscript section when --mode draft (e.g., intro, methods, results, discussion, conclusion, abstract).",
    )
    parser.add_argument("--source-text", default="", help="Optional path to original unedited text to verify number preservation.")
    parser.add_argument("--source-inline", default="", help="Optional inline original text string to verify number preservation.")
    parser.add_argument("--claim-ledger", default="", help="Optional path to 03_claim_ledger.json.")
    parser.add_argument("--lit-ledger", default="", help="Optional path to 02_literature_ledger.json.")
    parser.add_argument("--json-out", default="", help="Optional JSON report path.")
    args = parser.parse_args()

    draft_text = Path(args.draft).read_text(encoding="utf-8")
    source_text = (
        Path(args.source_text).read_text(encoding="utf-8")
        if args.source_text
        else (args.source_inline if args.source_inline else None)
    )
    claim_ledger = json.loads(Path(args.claim_ledger).read_text(encoding="utf-8")) if args.claim_ledger else None
    lit_ledger = json.loads(Path(args.lit_ledger).read_text(encoding="utf-8")) if args.lit_ledger else None

    report = run_style_and_draft_gate(
        draft_text=draft_text,
        mode=args.mode.lower(),
        section=args.section.lower(),
        source_text=source_text,
        claim_ledger=claim_ledger,
        lit_ledger=lit_ledger,
    )
    if args.json_out:
        out_p = Path(args.json_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 2 if report["status"] == "BLOCKED" else 0


if __name__ == "__main__":
    raise SystemExit(main())
