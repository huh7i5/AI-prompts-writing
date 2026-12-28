#!/usr/bin/env python3
"""Mid-flight academic paper takeover, gap diagnosis, policy routing, and 3-minute checklist engine.

Zero third-party dependencies (Python 3.10+ standard library only).
Handles messy half-finished paper folders (.md, .txt, .docx, .csv, project.json) read-only,
produces an offline triage report, routes evidence gaps across 3 explicit author-chosen policies:
  - expand_experiment   : stop before drafting and generate a minimal supplemental experiment plan
  - narrow_to_existing  : freeze current data, narrow claims cleanly, finish without fabricating data
  - placeholder_draft   : draft full coherent manuscript with explicit [待补] slots for missing numbers
and supports both HITL (checkpointed) and Fast-Track (one-click zero-interruption) execution modes.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import shutil
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from harness.tools import WorkspaceToolRuntime

EXECUTION_MODES = ("hitl", "fast")
GAP_POLICIES = ("expand_experiment", "narrow_to_existing", "placeholder_draft")

CANONICAL_SECTIONS: tuple[tuple[str, str, str, re.Pattern[str]], ...] = (
    ("abstract", "摘要", "Abstract", re.compile(r"(?:^|\s)(?:摘要|内容提要|abstract)\b", re.I)),
    ("introduction", "引言", "Introduction", re.compile(r"(?:^|\s)(?:引言|绪论|导论|导言|研究背景|introduction)\b", re.I)),
    (
        "related_work",
        "文献综述",
        "Related Work",
        re.compile(r"(?:^|\s)(?:文献综述|相关研究|相关工作|研究综述|literature\s+review|related\s+work)\b", re.I),
    ),
    (
        "methods",
        "材料与方法",
        "Methods",
        re.compile(r"(?:^|\s)(?:材料与方法|研究方法|数据与方法|实验设计|方法论|方法|methods?|methodology|materials?\s+and\s+methods?)\b", re.I),
    ),
    (
        "results",
        "结果",
        "Results",
        re.compile(r"(?:^|\s)(?:研究结果|实验结果|实证结果|实证分析|数据分析|结果|results?|findings?)\b", re.I),
    ),
    ("discussion", "讨论", "Discussion", re.compile(r"(?:^|\s)(?:讨论与限制|讨论|局限性|discussion|limitations?)\b", re.I)),
    ("conclusion", "结论", "Conclusion", re.compile(r"(?:^|\s)(?:结论与展望|结论|结语|总结|conclusions?)\b", re.I)),
    ("references", "参考文献", "References", re.compile(r"(?:^|\s)(?:参考文献|引用文献|references?|bibliography)\b", re.I)),
)

SAMPLE_SIZE_PATTERNS = (
    re.compile(r"\b[nN]\s*[=≈]\s*(\d{2,7})\b"),
    re.compile(r"(?:样本量|样本总数|共纳入|共调研|总计|有效样本)[为是：:\s]*(?:[nN]\s*=\s*)?(\d{2,7})\s*(?:名|人|例|份|篇|条)?"),
)

DOI_PATTERN = re.compile(r"\b(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)")
PLACEHOLDER_PATTERN = re.compile(r"\[(?:待补|待作者确认|待确认|TBD|TODO|AUTHOR CONFIRMATION REQUIRED)[^\]\n]*\]", re.I)
REVIEWER_SIGNAL_PATTERN = re.compile(
    r"(审稿人|审稿意见|修改意见|导师意见|返修|大修|小修|Reviewer\s*#?\d|R[1-4]\s*[:：]|major revision|minor revision)",
    re.I,
)
UNRUN_EXPERIMENT_PATTERN = re.compile(
    r"(尚未运行|尚未开始|未补做|未运行|暂无新实验|实验还没跑|还在跑|数据未出|未完成实验|not yet run|have not run|no results yet)",
    re.I,
)
DEFENSIVE_OR_SLOP_PATTERN = re.compile(
    r"(粗浅的尝试|恳请读者包涵|请读者批评指正|仅(?:仅)?做了初步尝试|只能提供有限参考|仍有很大提升空间|"
    r"本文(?:并不?|无意)(?:声称|试图|宣称|提供)|我们(?:并不?|无意)(?:认为|声称|试图)|这并不是说|这不应被理解为|"
    r"或许[^。；！？!?\n]{0,6}可能|可能[^。；！？!?\n]{0,10}在一定程度上|多维协同|实现了?质的飞跃|全面领先|"
    r"\bthis paper (?:does not|is not intended to) (?:claim|attempt)\b|\bthis is not to say\b|"
    r"\b(?:may|might|could)\s+(?:potentially|possibly)\b|\bdelve into\b|\brich tapestry\b)",
    re.I,
)
HEADING_RE = re.compile(r"^(?:#{1,4}\s+|第[一二三四五六七八九十\d]+[章节部分][\s　.:：]+|[1-9](?:\.\d)?[\s　、.]+)(.+)$")
SKIP_DIRS = {".git", "__pycache__", ".harness", "node_modules", ".venv", "venv", "06_submission"}
MAX_FILE_BYTES = 5 * 1024 * 1024


def extract_docx_text(path: Path) -> str:
    """Extract plain text from a .docx ZIP archive using Python standard library only."""
    with zipfile.ZipFile(path, "r") as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        root = ET.fromstring(zf.read("word/document.xml"))
    paragraphs: list[str] = []
    for p in root.iter():
        if p.tag.endswith("}p"):
            chunks = [el.text for el in p.iter() if el.tag.endswith("}t") and el.text]
            line = "".join(chunks).strip()
            if line:
                paragraphs.append(line)
    return "\n\n".join(paragraphs)


def summarize_csv_text(csv_text: str, filename: str = "data.csv") -> dict[str, Any]:
    """Compute lightweight descriptive stats for a CSV text payload."""
    cleaned = csv_text.lstrip("\ufeff")
    rows = [r for r in csv.reader(io.StringIO(cleaned)) if any(cell.strip() for cell in r)]
    if len(rows) < 2:
        return {"filename": filename, "row_count": max(0, len(rows) - 1), "columns": rows[0] if rows else [], "numeric_columns": []}
    headers = [h.strip() for h in rows[0]]
    data_rows = rows[1:]
    numeric_cols: list[dict[str, Any]] = []
    for idx, col in enumerate(headers):
        vals: list[float] = []
        for r in data_rows:
            if idx >= len(r):
                continue
            raw = r[idx].strip().replace(",", "")
            if not raw:
                continue
            try:
                vals.append(float(raw))
            except ValueError:
                continue
        if len(vals) >= max(2, len(data_rows) // 2):
            mean = sum(vals) / len(vals)
            numeric_cols.append(
                {
                    "column": col,
                    "n": len(vals),
                    "mean": round(mean, 4),
                    "min": min(vals),
                    "max": max(vals),
                }
            )
    return {
        "filename": filename,
        "row_count": len(data_rows),
        "columns": headers,
        "numeric_columns": numeric_cols,
    }


def _detect_sections(text: str) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    lines = text.splitlines()
    current_key: str | None = None
    buckets: dict[str, list[str]] = {}
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        matched_key: str | None = None
        if len(stripped) <= 60:
            hm = HEADING_RE.match(stripped)
            candidate = hm.group(1).strip() if hm else stripped
            if hm or stripped.startswith("**") or len(stripped) <= 18:
                clean_cand = re.sub(
                    r"^(?:第[一二三四五六七八九十\d]+[章节部分]|\d+(?:\.\d+)*)[　\s、.:：]+",
                    "",
                    candidate.strip("*# ：:[]【】"),
                ).strip()
                for key, _zh, _en, pat in CANONICAL_SECTIONS:
                    if pat.search(clean_cand):
                        matched_key = key
                        break
        if matched_key:
            current_key = matched_key
            buckets.setdefault(current_key, [])
        elif current_key:
            buckets[current_key].append(stripped)

    for key, zh_lbl, en_lbl, _ in CANONICAL_SECTIONS:
        if key in buckets:
            body = "\n".join(buckets[key])
            found[key] = {
                "key": key,
                "label_zh": zh_lbl,
                "label_en": en_lbl,
                "chars": len(body),
                "has_body": len(body) >= 25,
                "placeholders": len(PLACEHOLDER_PATTERN.findall(body)),
            }
    return found


def _scan_sample_sizes(text: str) -> list[str]:
    vals: set[str] = set()
    for pat in SAMPLE_SIZE_PATTERNS:
        for m in pat.finditer(text):
            num = int(m.group(1))
            if num >= 10 and not (1900 <= num <= 2099):
                vals.add(str(num))
    return sorted(vals, key=int)


def _extract_dois(text: str) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for m in DOI_PATTERN.finditer(text):
        doi = m.group(1).rstrip(".,;)]")
        low = doi.lower()
        if low not in seen and not doi.endswith("/"):
            seen.add(low)
            out.append(doi)
    return out


def _gap_policy_options(lang: str = "zh", recommended: str = "narrow_to_existing") -> list[dict[str, Any]]:
    is_zh = lang != "en"
    return [
        {
            "id": "expand_experiment",
            "label": "补实验 / 补数据后再写" if is_zh else "Expand Experiments First",
            "summary": (
                "暂不强写缺失结果，先输出最小可执行补做实验/数据清单并保存断点；补回真实新数据后再自动联动更新受影响章节。"
                if is_zh
                else "Pause before drafting unsupported results, generate a minimal supplemental experiment/data plan, and resume once real data arrives."
            ),
            "recommended": recommended == "expand_experiment",
        },
        {
            "id": "narrow_to_existing",
            "label": "仅据现有材料收窄完稿" if is_zh else "Finish Within Current Data (Narrow Scope)",
            "summary": (
                "不补实验、绝不编造新数据；自动把超纲结论收窄到现有材料能稳妥支撑的边界，缺项平静写进方法/讨论局限，直接完稿导出 Word。"
                if is_zh
                else "Freeze current materials with zero fabrication; narrow overbroad claims to supported bounds, place limitations calmly once, and export."
            ),
            "recommended": recommended == "narrow_to_existing",
        },
        {
            "id": "placeholder_draft",
            "label": "留 [待补] 槽位先出完整初稿" if is_zh else "Draft Full Skeleton with [TBD] Slots",
            "summary": (
                "立即生成结构完整、语句自然的整篇初稿，仅在确缺数字或实验处保留显式 [待补] 槽位，适合赶导师/课程初稿后续再补数。"
                if is_zh
                else "Produce a complete, coherent draft right now while marking every missing empirical number as an explicit [TBD] slot for later fill-in."
            ),
            "recommended": recommended == "placeholder_draft",
        },
    ]


def inspect_text_bundle(
    files: list[dict[str, Any]] | None = None,
    *,
    pasted_text: str = "",
    feedback: str = "",
    lang: str = "zh",
) -> dict[str, Any]:
    """Deterministically triage a mid-flight paper bundle with zero API calls."""
    file_items = list(files or [])
    prose_blocks: list[str] = []
    csv_summaries: list[dict[str, Any]] = []
    imported_files: list[dict[str, Any]] = []

    for item in file_items:
        name = str(item.get("name") or "untitled.md")
        kind = str(item.get("kind") or Path(name).suffix.lstrip(".").lower() or "text")
        text = str(item.get("text") or "").strip()
        imported_files.append({"name": name, "kind": kind, "chars": len(text)})
        if kind == "csv":
            csv_summaries.append(summarize_csv_text(text, name))
        elif text:
            prose_blocks.append(f"<!-- source: {name} -->\n{text}")

    if pasted_text.strip():
        prose_blocks.append(pasted_text.strip())

    combined_prose = "\n\n".join(prose_blocks).strip()
    combined_all = "\n\n".join(p for p in (combined_prose, feedback.strip()) if p)

    sections = _detect_sections(combined_prose)
    present_keys = [k for k, *_ in CANONICAL_SECTIONS if k in sections]
    missing_core_keys = [
        k for k in ("abstract", "introduction", "methods", "results", "discussion", "conclusion") if k not in sections
    ]

    sample_sizes = _scan_sample_sizes(combined_prose)
    has_sample_conflict = len(sample_sizes) > 1
    dois = _extract_dois(combined_all)
    placeholders = PLACEHOLDER_PATTERN.findall(combined_prose)
    has_reviewer_feedback = bool(feedback.strip() or REVIEWER_SIGNAL_PATTERN.search(combined_prose))
    has_unrun_experiment = bool(UNRUN_EXPERIMENT_PATTERN.search(combined_all))
    defensive_hits = [m.group(0) for m in DEFENSIVE_OR_SLOP_PATTERN.finditer(combined_prose)]
    has_quantitative_data = bool(csv_summaries) or bool(re.search(r"\b(?:p\s*[<=>]\s*0\.\d|SD\s*=|mean|均分|准确率|延迟)\b", combined_prose, re.I))
    has_results_section = "results" in sections and sections["results"]["has_body"]

    # Determine study time state
    if has_unrun_experiment and not has_results_section and not csv_summaries:
        study_time_state = "PRE_STUDY"
    elif has_results_section or has_quantitative_data:
        study_time_state = "POST_RESULTS"
    elif combined_prose:
        study_time_state = "IN_PROGRESS"
    else:
        study_time_state = "PRE_STUDY"

    # Build structured gaps list
    gaps: list[dict[str, Any]] = []
    if not combined_prose and not csv_summaries:
        gaps.append({"code": "EMPTY_INPUT", "severity": "HIGH", "message": "尚未放入任何草稿、数据或文献材料。"})
    if not has_results_section and not csv_summaries:
        gaps.append(
            {
                "code": "MISSING_EMPIRICAL_RESULTS",
                "severity": "HIGH",
                "message": "未检测到实证结果正文或 CSV 数据表：需决定先补实验/补数据，还是仅据现有材料收窄完稿/留 [待补] 槽位。",
            }
        )
    elif has_unrun_experiment:
        gaps.append(
            {
                "code": "UNRUN_SUPPLEMENTAL_EXPERIMENT",
                "severity": "HIGH",
                "message": "材料中明确提及存在尚未运行的补充实验或检验：严禁写成已完成，需选择补实验或收窄主张并写入局限。",
            }
        )
    if missing_core_keys and combined_prose:
        missing_labels = [
            next(zh for k, zh, _, _ in CANONICAL_SECTIONS if k == mk) for mk in missing_core_keys
        ]
        gaps.append(
            {
                "code": "MISSING_CORE_SECTIONS",
                "severity": "MEDIUM",
                "message": f"尚未检测到以下核心章节：{'、'.join(missing_labels)}。",
            }
        )
    if has_sample_conflict:
        gaps.append(
            {
                "code": "SAMPLE_SIZE_CONFLICT",
                "severity": "HIGH",
                "message": f"检测到多处不同样本量口径（{' vs '.join(sample_sizes)}），HITL 模式需作者确认口径后再统一同步。",
            }
        )
    if placeholders:
        gaps.append(
            {
                "code": "OPEN_PLACEHOLDERS",
                "severity": "MEDIUM",
                "message": f"草稿中已有 {len(placeholders)} 处未填槽位（如 {placeholders[0]}）。",
            }
        )
    if defensive_hits:
        gaps.append(
            {
                "code": "DEFENSIVE_OR_AI_SLOP",
                "severity": "MEDIUM",
                "message": f"检测到 {len(defensive_hits)} 处防御性叠甲或 AI 套话（如“{defensive_hits[0]}”），建议过反防御直陈精修。",
            }
        )

    # Dynamically construct completion pipeline skipping already-solid steps
    steps: list[dict[str, Any]] = []

    def add_step(task_id: str, label_zh: str, label_en: str, section: str, reason_zh: str) -> None:
        if any(s["task_id"] == task_id and s["section"] == section for s in steps):
            return
        steps.append(
            {
                "id": f"step_{len(steps) + 1}_{task_id.replace('.', '_')}",
                "task_id": task_id,
                "label_zh": label_zh,
                "label_en": label_en,
                "section": section,
                "reason": reason_zh,
                "enabled": True,
            }
        )

    if has_reviewer_feedback:
        add_step("7.1", "核对原稿事实与冲突", "Audit facts & conflicts", "audit", "先暴露原稿数字与引文口径冲突。")
        add_step("9.2", "联动改稿（守住未跑实验边界）", "Revise manuscript safely", "revision", "按审稿意见同步修订正文，不编造未做实验。")
        add_step("9.3", "生成逐条审稿回复信", "Draft point-by-point response", "response", "逐条回应已完成修改、补做计划与范围说明。")
        add_step("6.5", "反防御直陈终稿精修", "Anti-defensive final polish", "polish", "清除卑微道歉与叠甲句法，保留必要限制。")
    else:
        if len(present_keys) < 2:
            add_step("3.2", "补齐论文结构与章节大纲", "Build completion outline", "outline", "已有材料较零散，先锁定每节论证职责与证据分配。")
        if "introduction" not in sections:
            add_step("5.3", "补写引言（问题、缺口与贡献）", "Draft Introduction", "introduction", "缺失引言，需开门见山立论并说明缺口。")
        if "methods" not in sections and (csv_summaries or "results" in sections or len(combined_prose) >= 120):
            add_step("5.2", "补写材料与方法（缺项标 [待补]）", "Draft Methods", "methods", "缺失方法说明，按实际材料写清复现路径。")
        if "results" not in sections and (csv_summaries or study_time_state == "POST_RESULTS"):
            add_step("5.4", "据现有数据补写结果", "Draft Results from existing data", "results", "已有数据记录但缺结果章节，需完整保留数值与权衡。")
        if "discussion" not in sections:
            add_step("5.5", "补写讨论与实质局限", "Draft Discussion & Limitations", "discussion", "缺失讨论，需交代替代解释与适用边界。")
        if "conclusion" not in sections:
            add_step("5.6", "补写结论（收束核心发现）", "Draft Conclusion", "conclusion", "缺失结论，需简洁强化有据记忆点且不突发自我否定。")
        if "abstract" not in sections:
            add_step("5.7", "补写摘要（突出核心发现）", "Draft Abstract", "abstract", "缺失摘要，需在所有正文确定后精准提炼。")
        if combined_prose and (defensive_hits or len(present_keys) >= 3):
            add_step("6.3", "全文去 AI 味与反防御直陈精修", "De-slop & Anti-Defensive polish", "polish", "清除套话、叠甲免责与多层保留词，守住原数字。")
        if has_sample_conflict or len(present_keys) >= 2:
            add_step("7.1", "跨章数字与事实终检", "Cross-chapter numeric & fact audit", "audit", "交付前复核数字口径、样本量与引用支撑。")

    if not steps:
        add_step("6.3", "全文去 AI 味与反防御直陈精修", "De-slop & Anti-Defensive polish", "polish", "已有完整章节结构，执行直陈润色与口径核查。")
        add_step("7.1", "跨章数字与事实终检", "Cross-chapter numeric & fact audit", "audit", "交付前确认事实与数字一致性。")

    recommended_policy = "expand_experiment" if (has_unrun_experiment and has_reviewer_feedback) else "narrow_to_existing"
    completion_pct = round((len([k for k in ("abstract", "introduction", "methods", "results", "discussion", "conclusion") if k in sections]) / 6.0) * 100)

    return {
        "schema_version": "1.0",
        "triaged_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
        "study_time_state": study_time_state,
        "completion_pct": completion_pct,
        "total_prose_chars": len(combined_prose),
        "files_ingested": imported_files,
        "csv_summaries": csv_summaries,
        "sections_present": [sections[k] for k in present_keys],
        "sections_missing": [
            {"key": k, "label_zh": next(z for c, z, _, _ in CANONICAL_SECTIONS if c == k), "label_en": next(e for c, _, e, _ in CANONICAL_SECTIONS if c == k)}
            for k in missing_core_keys
        ],
        "sample_sizes": sample_sizes,
        "has_sample_conflict": has_sample_conflict,
        "dois_detected": dois,
        "placeholder_count": len(placeholders),
        "defensive_or_slop_hits": defensive_hits[:12],
        "has_reviewer_feedback": has_reviewer_feedback,
        "has_unrun_experiment": has_unrun_experiment,
        "gaps": gaps,
        "recommended_gap_policy": recommended_policy,
        "gap_policy_options": _gap_policy_options(lang=lang, recommended=recommended_policy),
        "recommended_steps": steps,
    }


def inspect_path(target: Path, *, lang: str = "zh") -> dict[str, Any]:
    """Read a file or half-finished paper folder read-only and run offline triage."""
    root = target.resolve()
    if not root.exists():
        raise FileNotFoundError(f"Input path does not exist: {root}")

    candidates: list[Path] = []
    if root.is_file():
        candidates.append(root)
    else:
        for p in sorted(root.rglob("*")):
            if any(part in SKIP_DIRS for part in p.relative_to(root).parts):
                continue
            if not p.is_file():
                continue
            if p.stat().st_size > MAX_FILE_BYTES:
                continue
            if p.suffix.lower() in (".md", ".txt", ".docx", ".csv", ".json"):
                candidates.append(p)

    files_payload: list[dict[str, Any]] = []
    feedback_chunks: list[str] = []
    for fpath in candidates[:40]:
        rel = fpath.name if root.is_file() else fpath.relative_to(root).as_posix()
        ext = fpath.suffix.lower()
        try:
            if ext == ".docx":
                txt = extract_docx_text(fpath)
                files_payload.append({"name": rel, "kind": "docx", "text": txt, "path": str(fpath)})
            elif ext == ".csv":
                txt = fpath.read_text(encoding="utf-8-sig", errors="replace")
                files_payload.append({"name": rel, "kind": "csv", "text": txt, "path": str(fpath)})
            elif ext == ".json":
                raw_json = json.loads(fpath.read_text(encoding="utf-8", errors="replace"))
                if isinstance(raw_json, dict) and raw_json.get("feedback"):
                    feedback_chunks.append(str(raw_json["feedback"]))
                if isinstance(raw_json, dict) and isinstance(raw_json.get("materials"), dict):
                    mat_txt = "\n\n".join(
                        f"### {k} {v.get('title', '')}\n{v.get('text', '')}"
                        for k, v in raw_json["materials"].items()
                        if isinstance(v, dict)
                    )
                    files_payload.append({"name": rel, "kind": "json", "text": mat_txt, "path": str(fpath)})
            else:
                txt = fpath.read_text(encoding="utf-8", errors="replace")
                if re.search(r"review|feedback|审稿|批注|意见", rel, re.I):
                    feedback_chunks.append(txt)
                else:
                    files_payload.append({"name": rel, "kind": ext.lstrip("."), "text": txt, "path": str(fpath)})
        except Exception:
            continue

    report = inspect_text_bundle(files_payload, feedback="\n\n".join(feedback_chunks), lang=lang)
    report["source_root"] = str(root)
    return report


def build_policy_directive(
    gap_policy: str,
    mode: str = "hitl",
    lang: str = "zh",
    gaps: list[str] | None = None,
) -> str:
    """Build deterministic policy directives injected into drafting/polishing prompts."""
    if gap_policy not in GAP_POLICIES and gap_policy != "require_evidence":
        raise ValueError(f"Unsupported gap_policy: {gap_policy}")
    if mode not in EXECUTION_MODES:
        raise ValueError(f"Unsupported execution mode: {mode}")

    is_zh = lang != "en"
    gap_note = ""
    if gaps:
        joined = "；".join(str(g) for g in gaps[:5])
        gap_note = f"\n已识别缺口：{joined}" if is_zh else f"\nDetected gaps: {joined}"

    if gap_policy in ("expand_experiment", "require_evidence"):
        core = (
            "【缺口策略：补实验 / 补数据后再写】严禁替作者编造未运行的实验、统计检验或缺失样本；"
            "仅输出最小可执行补做方案（明确需补对照/变量、统计步骤与对应待证主张），停在数据补齐前。"
            if is_zh
            else "[Gap Policy: Expand Experiments First] Never fabricate unrun experiments or missing samples; "
            "output only a minimal supplemental experiment/data plan and pause until real outputs are added."
        )
    elif gap_policy == "narrow_to_existing":
        core = (
            "【缺口策略：仅据现有材料收窄完稿】冻结当前提供的材料与数据作为全部证据边界，绝不编造新实验、新数字或假 DOI；"
            "凡现有证据不足以支撑的宽泛推论，自动收窄至材料实际覆盖的对象、时段与条件；缺失实验或对比平静、一次性写入方法/讨论的适用边界，不写空洞道歉，直接输出完整连贯正文。"
            if is_zh
            else "[Gap Policy: Finish Within Current Materials (Narrow Scope)] Freeze supplied materials as the complete evidence boundary; "
            "never fabricate experiments, numbers, or DOIs. Narrow overbroad claims to actual observed conditions, state missing analyses calmly once in Methods/Discussion, and deliver coherent finished prose."
        )
    else:
        core = (
            "【缺口策略：留 [待补] 槽位先出完整初稿】立即写出结构完整、衔接流畅的整篇正文；"
            "凡原始材料未提供的确切数字、样本量、参数或未运行实验结果，一律用显式槽位 `[待补：具体缺失项]` 标出，绝不自行编造数值。"
            if is_zh
            else "[Gap Policy: Full Skeleton Draft with [TBD] Slots] Write a complete, coherent draft now while inserting explicit `[TBD: missing item]` markers wherever empirical numbers or unrun experiments are absent; never invent values."
        )

    mode_line = (
        "【执行模式：一键速成（Fast-Track）】按既定缺口策略直接产出完整可用成品，不在中途反问打断；文末附简明待核对项。"
        if (mode == "fast" and is_zh)
        else (
            "[Execution Mode: Fast-Track] Deliver complete ready-to-use text directly under the selected gap policy without stopping to ask mid-run questions; append concise verification items at the end."
            if mode == "fast"
            else (
                "【执行模式：HITL 人机协同】突出关键论证判断与待作者拍板的口径冲突，保留清晰修改理由供逐关确认。"
                if is_zh
                else "[Execution Mode: HITL] Surface key judgment calls and numeric/scope conflicts clearly for author confirmation at each checkpoint."
            )
        )
    )
    return f"{core}\n{mode_line}{gap_note}"


def build_supplemental_plan(triage: dict[str, Any], *, lang: str = "zh") -> str:
    """Generate a minimal actionable supplemental experiment/data plan when choosing expand_experiment."""
    is_zh = lang != "en"
    lines = [
        "# 最小补实验 / 补数据行动清单" if is_zh else "# Minimal Supplemental Experiment & Data Action Plan",
        "",
        (
            "你选择了 **「补实验 / 补数据后再写」** 路线。当前工作区已保存断点，未强行写入无依据结果。按以下清单补齐真实材料后，可重新运行或仅复查受影响章节。"
            if is_zh
            else "You chose **Expand Experiments First**. Your workspace checkpoint is preserved without fabricating unsupported results. Add the missing items below and resume."
        ),
        "",
        "## 待补缺口与最小动作" if is_zh else "## Missing Evidence & Minimal Actions",
        "",
    ]
    gaps = triage.get("gaps") or []
    if not gaps:
        lines.append("- 当前未检测到硬性数据缺口，可直接进入写作或精修阶段。" if is_zh else "- No blocking evidence gaps detected; ready to draft or revise.")
    else:
        for idx, g in enumerate(gaps, 1):
            msg = g.get("message") if isinstance(g, dict) else str(g)
            code = g.get("code", "GAP") if isinstance(g, dict) else "GAP"
            lines.append(f"{idx}. **[{code}]** {msg}")
    lines.extend(
        [
            "",
            "## 补齐后如何无损继续" if is_zh else "## How to Resume After Adding Data",
            "",
            "- 将新得到的 `.csv` 结果表、实验日志或原文 PDF 放入项目目录；" if is_zh else "- Place the new `.csv` table, experiment logs, or PDFs into your workspace;",
            "- 运行 `python -X utf8 -m harness.chapters recheck --workspace <dir>` 只重查受数据变动影响的章节；" if is_zh else "- Run `python -X utf8 -m harness.chapters recheck --workspace <dir>` to recheck only affected chapters;",
            "- 若决定不再补实验、改用现有数据直接收尾，可切换策略为 `--gap-policy narrow_to_existing`。" if is_zh else "- Or switch to `--gap-policy narrow_to_existing` anytime to finish cleanly within current data.",
        ]
    )
    return "\n".join(lines) + "\n"


def build_3min_checklist(
    triage: dict[str, Any],
    *,
    final_text: str = "",
    gap_policy: str = "narrow_to_existing",
    mode: str = "fast",
    extra_items: list[str] | None = None,
    lang: str = "zh",
) -> str:
    """Generate a concise 1-page pre-submission verification checklist."""
    is_zh = lang != "en"
    placeholders = PLACEHOLDER_PATTERN.findall(final_text)
    sample_sizes = _scan_sample_sizes(final_text) if final_text else list(triage.get("sample_sizes") or [])
    dois = _extract_dois(final_text) if final_text else list(triage.get("dois_detected") or [])

    lines = [
        "# 交稿前 3 分钟必核清单" if is_zh else "# 3-Minute Pre-Submission Author Checklist",
        "",
        f"- **执行模式**：`{mode}` ｜ **缺口策略**：`{gap_policy}`" if is_zh else f"- **Mode**: `{mode}` | **Gap Policy**: `{gap_policy}`",
        f"- **正文字数**：{len(final_text)} 字符" if is_zh else f"- **Draft Length**: {len(final_text)} chars",
        "",
        "## 1. 待补槽位核对" if is_zh else "## 1. Open Placeholder Slots",
    ]
    if placeholders:
        uniq = list(dict.fromkeys(placeholders))
        lines.append(
            f"- 共检测到 **{len(placeholders)}** 处待补标记，请在提交前核实替换：`{'`、`'.join(uniq[:8])}`"
            if is_zh
            else f"- Found **{len(placeholders)}** open slot(s) to fill before submission: `{'`, `'.join(uniq[:8])}`"
        )
    else:
        lines.append("- 未检出 `[待补]` / `[TBD]` 占位符。" if is_zh else "- No `[待补]` / `[TBD]` placeholders remaining.")

    lines.extend(["", "## 2. 样本量与数字口径" if is_zh else "## 2. Sample Sizes & Numeric Consistency"])
    if len(sample_sizes) > 1:
        lines.append(
            f"- **请注意**：文中同时出现多个样本量口径（`{' vs '.join(sample_sizes)}`），请确认是否分别对应“初筛总样本 / 有效主样本”并已在正文中交代清楚。"
            if is_zh
            else f"- **Check**: Multiple sample sizes detected (`{' vs '.join(sample_sizes)}`). Confirm each definition is explicitly explained."
        )
    elif len(sample_sizes) == 1:
        lines.append(f"- 已检测到统一样本量口径：`{sample_sizes[0]}`（请与原始数据表核对一次）。" if is_zh else f"- Single sample size detected: `{sample_sizes[0]}` (verify against source table).")
    else:
        lines.append("- 未检测到显式 `N=` / 样本量数字；若为实证论文请核对是否需补写样本量。" if is_zh else "- No explicit `N=` sample size detected; verify if required for your study type.")

    lines.extend(["", "## 3. 文献与 DOI 核对" if is_zh else "## 3. Citations & DOIs"])
    if dois:
        lines.append(
            f"- 文中检测到 {len(dois)} 个 DOI（前 5 个：`{'`、`'.join(dois[:5])}`），提交前请确认每条文献确与所引论断一一对应。"
            if is_zh
            else f"- Detected {len(dois)} DOI(s) (first 5: `{'`, `'.join(dois[:5])}`). Confirm each source supports the cited claim."
        )
    else:
        lines.append("- 未检测到显式 DOI；请逐条核对参考文献题录的作者、年份与出处真实性。" if is_zh else "- No explicit DOIs detected; verify author, year, and venue for each reference.")

    lines.extend(["", "## 4. 边界与策略说明" if is_zh else "## 4. Scope & Policy Notes"])
    if gap_policy == "narrow_to_existing":
        lines.append(
            "- 本文按「仅据现有材料收窄完稿」策略生成，请快速浏览**摘要、讨论与结论**，确认收窄后的主张与你掌握的证据完全一致。"
            if is_zh
            else "- Drafted under `narrow_to_existing`; skim Abstract, Discussion, and Conclusion to confirm every narrowed claim matches your evidence."
        )
    elif gap_policy == "placeholder_draft":
        lines.append(
            "- 本文按「留 `[待补]` 槽位先出完整初稿」策略生成，补齐实验数据后可重新导入运行局部替换。"
            if is_zh
            else "- Drafted under `placeholder_draft`; once new experimental data arrives, fill the slots and re-audit."
        )
    else:
        lines.append(
            "- 本文按「补实验 / 补数据后再写」策略保留断点，请按补做清单补齐数据后再完成后续章节。"
            if is_zh
            else "- Checkpointed under `expand_experiment`; complete the supplemental experiment plan before finalizing affected chapters."
        )

    for item in extra_items or []:
        if str(item).strip():
            lines.append(f"- {str(item).strip()}")

    return "\n".join(lines) + "\n"


def render_triage_markdown(triage: dict[str, Any], *, lang: str = "zh") -> str:
    """Render an offline takeover triage report to readable Markdown."""
    is_zh = lang != "en"
    present = ", ".join(s["label_zh" if is_zh else "label_en"] for s in triage.get("sections_present") or []) or ("无" if is_zh else "None")
    missing = ", ".join(s["label_zh" if is_zh else "label_en"] for s in triage.get("sections_missing") or []) or ("无" if is_zh else "None")
    lines = [
        "# 半成品论文接手体检报告" if is_zh else "# Mid-Flight Paper Takeover Triage Report",
        "",
        f"- **研究阶段**：`{triage['study_time_state']}` ｜ **核心章节完成度**：`{triage['completion_pct']}%`",
        f"- **已有章节**：{present}",
        f"- **缺失核心章节**：{missing}",
        f"- **已扫描文件**：{len(triage.get('files_ingested') or [])} 个 ｜ **数据表 (CSV)**：{len(triage.get('csv_summaries') or [])} 个 ｜ **已有正文**：{triage['total_prose_chars']} 字符",
        "",
        "## 发现的缺口与风险" if is_zh else "## Detected Gaps & Risks",
    ]
    for g in triage.get("gaps") or []:
        lines.append(f"- **[{g['severity']} · {g['code']}]** {g['message']}")
    if not triage.get("gaps"):
        lines.append("- 未发现硬性缺口，可直接进入精修与终检。" if is_zh else "- No major gaps detected; ready for polish and final audit.")

    lines.extend(["", "## 建议完稿步骤" if is_zh else "## Recommended Completion Steps"])
    for idx, s in enumerate(triage.get("recommended_steps") or [], 1):
        lbl = s["label_zh"] if is_zh else s["label_en"]
        lines.append(f"{idx}. `{s['task_id']}` **{lbl}** — {s['reason']}")

    lines.extend(["", "## 可选缺口处理路线" if is_zh else "## Available Gap Policies"])
    for opt in triage.get("gap_policy_options") or []:
        rec = "（推荐）" if opt.get("recommended") and is_zh else (" (Recommended)" if opt.get("recommended") else "")
        lines.append(f"- **`{opt['id']}` · {opt['label']}{rec}**：{opt['summary']}")
    return "\n".join(lines) + "\n"


def bootstrap_workspace(
    intake_path: Path,
    workspace: Path,
    *,
    mode: str = "hitl",
    gap_policy: str = "narrow_to_existing",
    paper_preset: str = "general",
    title: str = "",
    lang: str = "zh",
) -> dict[str, Any]:
    """Read-only ingest a messy mid-flight paper folder into a structured, resumable workspace."""
    if mode not in EXECUTION_MODES:
        raise ValueError(f"Unsupported mode: {mode}. Expected one of {EXECUTION_MODES}.")
    if gap_policy not in GAP_POLICIES:
        raise ValueError(f"Unsupported gap_policy: {gap_policy}. Expected one of {GAP_POLICIES}.")

    triage = inspect_path(intake_path, lang=lang)
    ws = workspace.resolve()
    rt = WorkspaceToolRuntime(ws)
    for sub in ("01_literature", "02_evidence", "03_backbone", "04_drafts", "05_audit", "06_submission", ".harness"):
        rt.safe_path(sub).mkdir(parents=True, exist_ok=True)

    # Copy raw CSV files read-only into 02_evidence/intake_data/ and collect prose
    src_root = intake_path.resolve()
    prose_parts: list[str] = []
    copied_csvs: list[str] = []
    files_to_read = [src_root] if src_root.is_file() else [
        p for p in sorted(src_root.rglob("*"))
        if p.is_file() and not any(part in SKIP_DIRS for part in p.relative_to(src_root).parts)
        and p.stat().st_size <= MAX_FILE_BYTES
    ]

    for p in files_to_read[:40]:
        ext = p.suffix.lower()
        rel_name = p.name if src_root.is_file() else p.relative_to(src_root).as_posix()
        if ext == ".csv":
            dst_csv = rt.safe_path(f"02_evidence/intake_data/{p.name}")
            dst_csv.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst_csv)
            copied_csvs.append(dst_csv.relative_to(ws).as_posix())
        elif ext == ".docx":
            txt = extract_docx_text(p).strip()
            if txt:
                prose_parts.append(txt)
        elif ext in (".md", ".txt") and not re.search(r"review|feedback|审稿|批注|意见", rel_name, re.I):
            txt = p.read_text(encoding="utf-8", errors="replace").strip()
            if txt:
                prose_parts.append(txt)

    inferred_title = title.strip()
    if not inferred_title and prose_parts:
        first_h1 = re.search(r"(?m)^#\s+(.+)$", prose_parts[0])
        inferred_title = first_h1.group(1).strip() if first_h1 else src_root.stem
    inferred_title = inferred_title or "Mid-Flight Paper Workspace"

    spec = {
        "schema_version": "1.0",
        "title_working": inferred_title,
        "paper_preset": paper_preset,
        "study_time_state": triage["study_time_state"],
        "execution_mode": mode,
        "gap_policy": gap_policy,
        "intake_source": str(src_root),
        "created_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
    }
    rt.safe_path("00_project_spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")
    rt.safe_path("02_evidence/intake_triage.json").write_text(json.dumps(triage, ensure_ascii=False, indent=2), encoding="utf-8")
    rt.safe_path("02_evidence/intake_triage.md").write_text(render_triage_markdown(triage, lang=lang), encoding="utf-8")

    draft_rel = ""
    if prose_parts:
        combined = "\n\n".join(prose_parts)
        if not re.match(r"^#\s+", combined):
            combined = f"# {inferred_title}\n\n{combined}"
        draft_path = rt.safe_path("04_drafts/paper.md")
        draft_path.write_text(combined.rstrip() + "\n", encoding="utf-8")
        draft_rel = "04_drafts/paper.md"

    supplemental_rel = ""
    if gap_policy == "expand_experiment":
        sup_path = rt.safe_path("02_evidence/supplemental_experiment_plan.md")
        sup_path.write_text(build_supplemental_plan(triage, lang=lang), encoding="utf-8")
        supplemental_rel = "02_evidence/supplemental_experiment_plan.md"

    checklist_md = build_3min_checklist(
        triage,
        final_text="\n\n".join(prose_parts),
        gap_policy=gap_policy,
        mode=mode,
        lang=lang,
    )
    rt.safe_path("05_audit/3min_checklist.md").write_text(checklist_md, encoding="utf-8")

    state_doc = {
        "schema_version": 1,
        "mode": mode,
        "gap_policy": gap_policy,
        "paper_preset": paper_preset,
        "policy_directive": build_policy_directive(gap_policy, mode, lang=lang, gaps=[g["message"] for g in triage["gaps"]]),
        "draft_rel": draft_rel,
        "copied_csvs": copied_csvs,
        "supplemental_plan_rel": supplemental_rel,
        "steps": triage["recommended_steps"],
        "completed_step_ids": [],
        "updated_at": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
    }
    rt.safe_path(".harness/takeover.json").write_text(json.dumps(state_doc, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "workspace": str(ws),
        "mode": mode,
        "gap_policy": gap_policy,
        "draft_rel": draft_rel,
        "copied_csvs": copied_csvs,
        "supplemental_plan_rel": supplemental_rel,
        "triage": triage,
        "state": state_doc,
    }
