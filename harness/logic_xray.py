#!/usr/bin/env python3
"""Zero-dependency Python Logic X-Ray & Discourse Deviation Engine.

Mirrors `docs/builder/lib/logic_xray.js` so CLI, Agent Skills, and local HTTP server
produce identical H1->H2->H3->Paragraph structural diagnostics, BibTeX/RIS terminology
grounding, and explainable y = x deviation series without training a custom model.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

CANONICAL_ROLES: list[tuple[str, int, re.Pattern[str]]] = [
    ("toc", -2, re.compile(r"^(?:目\s*录|图表目录|插图清单|附表清单|符号说明|主要符号表|缩略词表|table\s+of\s+contents|contents|list\s+of\s+(?:figures|tables)|nomenclature)$", re.I)),
    ("abstract", 0, re.compile(r"^(?:中文摘要|英文摘要|摘要|内容提要|abstract)$", re.I)),
    ("introduction", 1, re.compile(r"(?:引言|绪论|导论|导言|研究背景|问题提出|\bintroduction\b|\bbackground\b)", re.I)),
    ("related_work", 2, re.compile(r"(?:文献综述|相关研究|相关工作|研究综述|理论基础|研究现状|\bliterature\s+review\b|\brelated\s+work\b)", re.I)),
    ("methods", 3, re.compile(r"(?:材料与方法|研究方法|数据与方法|实验设计|研究设计|模型构建|方法论|方法|\bmethods?\b|\bmethodology\b|\bmaterials?\s+and\s+methods?\b)", re.I)),
    ("results", 4, re.compile(r"(?:研究结果|实验结果|实证结果|实证分析|数据分析|结果与分析|仿真实验|案例分析|结果|\bresults?\b|\bfindings?\b)", re.I)),
    ("discussion", 5, re.compile(r"(?:讨论与限制|讨论与局限|讨论|局限性|\bdiscussion\b|\blimitations?\b)", re.I)),
    ("conclusion", 6, re.compile(r"(?:结论与展望|研究结论|总结与展望|结论|结语|总结|\bconclusions?\b)", re.I)),
    ("references", 7, re.compile(r"(?:参考文献|引用文献|\breferences?\b|\bbibliography\b)", re.I)),
    ("acknowledgements", 8, re.compile(r"(?:致\s*谢|鸣谢|后记|攻读[\u4e00-\u9fff]{0,6}(?:期间|学位)[\u4e00-\u9fff]{0,8}成果|发表论文|个人简历|\backnowledgements?\b|\backnowledgments?\b)", re.I)),
    ("appendix", 9, re.compile(r"^(?:附\s*录|\bappendix\b|\bappendices\b|\bsupplementary\b)", re.I)),
]

NON_BODY_ROLES = {"toc", "references", "acknowledgements", "appendix"}

COMMON_ACRONYMS = {
    "API", "AI", "LLM", "LLMS", "NLP", "GPU", "CPU", "TPU", "RAM", "CSV", "PDF", "XML", "JSON",
    "HTML", "CSS", "DOI", "URL", "URI", "HTTP", "HTTPS", "IEEE", "APA", "MLA", "ANOVA", "MANOVA",
    "RMSE", "MSE", "MAE", "AUC", "ROC", "PCA", "SVM", "CNN", "RNN", "LSTM", "GRU", "BERT", "GPT",
    "RAG", "SQL", "NOSQL", "SD", "SE", "CI", "OR", "HR", "RR", "IQR", "BMI", "DNA", "RNA", "PCR",
    "MRI", "FMRI", "CT", "EEG", "ECG", "GDPR", "IRB", "RCT", "WHO", "OECD", "GDP", "GNP", "CPI",
    "ESG", "CO2", "GHG", "PM2", "IMRAD", "MECE", "HITL", "BYOK", "LCS", "UTF", "SHA", "ZIP",
    "DOCX", "RIS", "BIB", "OCR", "CDN", "DOM", "SSE", "CSRF", "XSS", "REST", "SDK", "CLI", "IDE",
    "UI", "UX", "UUID", "ISO", "IEC", "UNESCO", "UN", "EU", "US", "USA", "UK", "CN", "RMB", "USD",
    "CNY", "STEM", "MOOC", "KPI", "ROI", "CV", "RL", "RLHF", "SFT", "DPO", "LORA", "VLM", "MLLM",
    "ASR", "TTS", "TBD", "TODO", "NA", "NS", "DF", "F1", "BLEU", "ROUGE", "MMLU", "DID", "IV",
    "OLS", "GLS", "FE", "RE", "GMM", "VAR", "ARIMA", "SEM", "CFA", "EFA", "IRT", "HLM", "MCMC",
}

ZH_STOP_BIGRAMS = {
    "我们", "本文", "研究", "进行", "可以", "通过", "以及", "但是", "然而", "因此", "因为", "所以",
    "如果", "虽然", "主要", "其中", "对于", "关于", "作为", "具有", "一个", "一种", "这些", "那些",
    "不同", "相关", "重要", "情况", "方面", "过程", "问题", "结果", "方法", "数据", "分析", "显示",
    "表明", "需要", "应当", "同时", "此外", "另外", "目前", "现有", "进一步", "一定", "程度",
}

EN_STOP_WORDS = {
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were", "have", "has", "had",
    "not", "but", "can", "may", "will", "into", "over", "under", "between", "through", "such", "also",
    "than", "more", "most", "some", "many", "each", "both", "these", "those", "their", "there", "which",
    "while", "where", "when", "what", "study", "paper", "results", "data", "using", "based", "used",
}

PLACEHOLDER_RE = re.compile(r"\[(?:待补|待作者确认|待确认|TBD|TODO|AUTHOR CONFIRMATION REQUIRED)[^\]\n]*\]", re.I)
CITATION_RE = re.compile(
    r"(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|\([A-Z][A-Za-z-]+(?:\s+et\s+al\.?)?(?:,\s*|\s+)(?:19|20)\d{2}[a-z]?\)|\\cite[a-z]*\{[^}]+\}|10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)"
)
NUMBER_EVIDENCE_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:\d+(?:\.\d+)?\s*(?:%|个百分点|ms|s|Hz|kg|km|年|天|小时|分钟|人|份|例|组|条|项)|(?:n|N|p|SD|SE|R2|R²|F|t|χ2)\s*[=<>≤≥]\s*\d+(?:\.\d+)?|\d+\.\d+)(?![A-Za-z0-9_])"
)
PREMATURE_CONCLUSION_RE = re.compile(
    r"(综上所述|总而言之|由此充分证明|彻底解决了?所有|全面领先|显著优于所有|填补了[\u4e00-\u9fff]{0,8}空白|必将颠覆|完美解决了|proves beyond doubt|completely solves all|outperforms all existing|definitively establishes that|revolutionizes the entire)",
    re.I,
)
DEFENSIVE_SLOP_RE = re.compile(
    r"(本文(?:并不?|无意)(?:声称|试图|宣称|提供|旨在)|粗浅的尝试|只能提供有限参考|或许[^。；！？!?\n]{0,6}可能|可能[^。；！？!?\n]{0,10}在一定程度上|\bthis paper does not claim\b|\bhumbly attempts? to explore\b|\bmay potentially\b)",
    re.I,
)
AI_COINED_ZH_RE = re.compile(
    r"(?:多维|全息|动态|立体|全域|智慧|非线性|跨界|生态|协同|深度|自适应|元宇宙|量子化|泛在|超融合|数字孪生|高阶|全景)(?:[\u4e00-\u9fff]{1,6})(?:范式|生态|矩阵|引擎|赋能|底座|闭环|耦合机制|框架体系|治理架构|跃升|中枢|图谱)"
)
AI_COINED_EN_RE = re.compile(
    r"\b(?:hyper|meta|omni|multi|cross|neuro|quantum|synergistic|holistic|paradigmatic)[-\s](?:[a-z]+[-\s]){1,3}(?:paradigm|ecosystem|matrix|engine|synergy|nexus|architecture|substrate)\b",
    re.I,
)
QUOTED_ZH_TERM_RE = re.compile(r"[“「]([\u4e00-\u9fff]{4,12})[”」]")
NOVEL_ACRONYM_RE = re.compile(r"\b([A-Z]{3,7})\b")
BRIDGE_START_RE = re.compile(
    r"^(?:因此|因而|所以|由此|基于上述|在此基础上|针对上述|针对这一|针对该|为此|然而|但是|不过|相比之下|与之相比|进一步|此外|同时|相反|具体而言|具体来说|换言之|上述|该|这一|这种|这表明|这说明|据此|随之|进而|除了|与前文|回到|接续|综上|总结而言|however|therefore|thus|consequently|building on|to address|in contrast|by contrast|furthermore|moreover|specifically|in particular|this suggests|these findings|accordingly|similarly|nevertheless|nonetheless|given this|despite this|alongside|following)",
    re.I,
)
MECHANICAL_STARTER_RE = re.compile(
    r"^(此外|另外|值得注意的是|同时|需要注意的是|另一方面|总而言之|综上所述|furthermore|moreover|notably|it is worth noting|in addition|additionally)[，,：:\s]",
    re.I,
)
PROCESS_HEADING_RE = re.compile(
    r"(?:写作思路|和前文衔接|与前文衔接|逻辑过渡|本节目的|段落安排|待补充章节|writing plan|how this links|transition notes)",
    re.I,
)

FACET_PATTERNS = {
    "action": re.compile(r"(?:应当|应该|需要|建议|通过|采用|建立|构建|完善|优化|加强|推行|部署|引入|实施|制定|提升|改造|should|must|recommend|implement|adopt|establish|optimize|deploy|enforce)", re.I),
    "metric": re.compile(r"(?:\d+(?:\.\d+)?\s*(?:%|个百分点|ms|分钟|分|人|例|倍)|(?:p|SD|SE|n|N)\s*[=<>]|表现为|呈现|达到|均值|均分|误差率|准确率|误改率|observed|reached|scored|achieved|decreased by|increased by)", re.I),
    "cause": re.compile(r"(?:因为|由于|源于|源自|归因于|缺乏|缺少|不足|导致|造成|引发|制约|受限于|根源在于|due to|because|caused by|lack of|stemming from|driven by|insufficient)", re.I),
    "definition": re.compile(r"(?:是指|指的是|定义为|指代|包括|涵盖|属于|概念上|refers to|is defined as|consists of|encompasses)", re.I),
}


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _clean_bib_value(raw: str) -> str:
    s = re.sub(r'\\["\'`^~=.](?:\{([A-Za-z])\}|([A-Za-z]))', lambda m: m.group(1) or m.group(2) or "", raw or "")
    s = re.sub(r"[{}]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def _extract_whitelist_terms(entries: list[dict[str, Any]]) -> list[str]:
    terms: set[str] = set()
    stop_en = EN_STOP_WORDS | {"approach", "review", "system", "method", "methods", "effect", "effects", "model", "models"}
    for ent in entries:
        for kw in ent.get("keywords") or []:
            c = str(kw).strip()
            if len(c) >= 2:
                terms.add(c.lower())
        corpus = f"{ent.get('title', '')} {ent.get('abstract', '')}"
        for tok in re.findall(r"\b[A-Za-z][A-Za-z0-9-]{2,}\b", corpus):
            low = tok.lower()
            if re.match(r"^[A-Z][A-Z0-9-]{1,7}$", tok):
                terms.add(low)
            elif len(low) >= 4 and low not in stop_en:
                terms.add(low)
        title_tokens = [t for t in re.sub(r"[^A-Za-z0-9\s-]", " ", str(ent.get("title", ""))).split() if len(t) >= 2]
        for i in range(len(title_tokens) - 1):
            terms.add(f"{title_tokens[i]} {title_tokens[i + 1]}".lower())
        for chunk in re.findall(r"[\u4e00-\u9fff]{2,12}", corpus):
            terms.add(chunk)
            if len(chunk) > 4:
                for i in range(len(chunk) - 3):
                    terms.add(chunk[i : i + 4])
    return sorted(terms)


def parse_bibtex(text: str) -> list[dict[str, Any]]:
    src = (text or "").lstrip("\ufeff")
    entries: list[dict[str, Any]] = []
    header_re = re.compile(r"@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,")
    pos_cursor = 0
    while True:
        m = header_re.search(src, pos_cursor)
        if not m:
            break
        etype = m.group(1).lower()
        key = m.group(2).strip()
        i = m.end()
        depth = 1
        body_start = i
        while i < len(src) and depth > 0:
            if src[i] == "{":
                depth += 1
            elif src[i] == "}":
                depth -= 1
            i += 1
        pos_cursor = i
        if etype in {"comment", "preamble", "string"}:
            continue
        body = src[body_start : max(body_start, i - 1)]
        fields: dict[str, str] = {}
        p = 0
        while p < len(body):
            while p < len(body) and body[p] in " \t\r\n,":
                p += 1
            ns = p
            while p < len(body) and (body[p].isalnum() or body[p] in "_-"):
                p += 1
            fname = body[ns:p].lower()
            while p < len(body) and body[p].isspace():
                p += 1
            if not fname or p >= len(body) or body[p] != "=":
                while p < len(body) and body[p] != ",":
                    p += 1
                continue
            p += 1
            while p < len(body) and body[p].isspace():
                p += 1
            val = ""
            if p < len(body) and body[p] == "{":
                p += 1
                d = 1
                vs = p
                while p < len(body) and d > 0:
                    if body[p] == "{":
                        d += 1
                    elif body[p] == "}":
                        d -= 1
                    p += 1
                val = body[vs : max(vs, p - 1)]
            elif p < len(body) and body[p] == '"':
                p += 1
                vs = p
                while p < len(body) and not (body[p] == '"' and body[p - 1] != "\\"):
                    p += 1
                val = body[vs:p]
                if p < len(body) and body[p] == '"':
                    p += 1
            else:
                vs = p
                while p < len(body) and body[p] not in ",\n":
                    p += 1
                val = body[vs:p]
            fields[fname] = _clean_bib_value(val)
        authors = [a.strip() for a in re.split(r"\s+and\s+", fields.get("author") or fields.get("editor") or "", flags=re.I) if a.strip()]
        keywords = [k.strip() for k in re.split(r"[;,，；]", fields.get("keywords") or fields.get("keyword") or "") if k.strip()]
        ym = re.search(r"\b(19|20)\d{2}\b", fields.get("year") or fields.get("date") or "")
        entries.append(
            {
                "key": key,
                "type": etype,
                "title": fields.get("title", ""),
                "authors": authors,
                "year": ym.group(0) if ym else "",
                "journal": fields.get("journal") or fields.get("booktitle") or fields.get("publisher") or "",
                "doi": re.sub(r"^https?://(?:dx\.)?doi\.org/", "", fields.get("doi", ""), flags=re.I).strip(),
                "keywords": keywords,
                "abstract": fields.get("abstract", ""),
            }
        )
    return entries


def parse_ris(text: str) -> list[dict[str, Any]]:
    lines = (text or "").lstrip("\ufeff").splitlines()
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    last_tag = ""

    def flush() -> None:
        nonlocal cur, last_tag
        if cur and (cur["title"] or cur["doi"] or cur["authors"]):
            if not cur["key"]:
                first = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]", "", (cur["authors"][0] if cur["authors"] else "ref").split(",")[0]) or "ref"
                cur["key"] = f"{first.lower()}{cur['year'] or len(entries) + 1}"
            entries.append(cur)
        cur = None
        last_tag = ""

    for raw in lines:
        m = re.match(r"^([A-Z0-9]{2})\s{1,2}-\s?(.*)$", raw)
        if m:
            tag, val = m.group(1), m.group(2).strip()
            last_tag = tag
            if tag == "TY":
                flush()
                cur = {"key": "", "type": val.lower() or "jour", "title": "", "authors": [], "year": "", "journal": "", "doi": "", "keywords": [], "abstract": ""}
                continue
            if tag == "ER":
                flush()
                continue
            if cur is None:
                cur = {"key": "", "type": "jour", "title": "", "authors": [], "year": "", "journal": "", "doi": "", "keywords": [], "abstract": ""}
            if tag in {"TI", "T1"} and not cur["title"]:
                cur["title"] = val
            elif tag in {"AU", "A1"} and val:
                cur["authors"].append(val)
            elif tag in {"PY", "Y1", "DA"} and not cur["year"]:
                ym = re.search(r"\b(19|20)\d{2}\b", val)
                if ym:
                    cur["year"] = ym.group(0)
            elif tag in {"JO", "JF", "T2"} and not cur["journal"]:
                cur["journal"] = val
            elif tag == "DO" and not cur["doi"]:
                cur["doi"] = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", val, flags=re.I).strip()
            elif tag == "KW" and val:
                cur["keywords"].append(val)
            elif tag in {"AB", "N2"}:
                cur["abstract"] = f"{cur['abstract']} {val}".strip()
            elif tag == "ID" and val:
                cur["key"] = val
        elif cur and raw.strip() and last_tag in {"AB", "N2", "TI", "T1"}:
            if last_tag in {"AB", "N2"}:
                cur["abstract"] = f"{cur['abstract']} {raw.strip()}".strip()
            else:
                cur["title"] = f"{cur['title']} {raw.strip()}".strip()
    flush()
    return entries


def parse_bibliography(text: str, filename: str = "") -> dict[str, Any]:
    low = (filename or "").lower()
    is_ris = low.endswith(".ris") or (bool(re.search(r"^TY\s{1,2}-", text or "", re.M)) and not re.search(r"@[A-Za-z]+\s*\{", text or ""))
    entries = parse_ris(text) if is_ris else parse_bibtex(text)
    whitelist = _extract_whitelist_terms(entries)
    return {
        "format": "ris" if is_ris else "bib",
        "count": len(entries),
        "entries": entries,
        "whitelist_terms": whitelist,
    }


def _infer_canonical_role(title: str) -> tuple[str, int]:
    clean = re.sub(r"^(?:第[一二三四五六七八九十\d]+[章节部分]|[\d]+(?:\.[\d]+)*|[一二三四五六七八九十]+[、.．])[　\s、.:：-]*", "", title or "").strip()
    for role, order, pat in CANONICAL_ROLES:
        if pat.search(clean):
            return role, order
    return "other", -1


def _detect_heading(raw_line: str) -> tuple[int, str, str] | None:
    line = (raw_line or "").strip()
    if not line or len(line) > 96:
        return None
    md = re.match(r"^(#{1,4})\s+(.+?)\s*#*$", line)
    if md:
        return len(md.group(1)), md.group(2).strip(), "md"
    if (
        re.search(r"(?:\.{2,}|…+|·{2,}|\t)\s*[ivxlcdm\d]*\s*$", line, re.I)
        or re.search(r"\s{2,}\d{1,4}\s*$", line)
        or re.match(r"^(?:第[一二三四五六七八九十\d]+[章节]|\d+(?:\.\d+)*)[\s　]+.+\s+\d{1,4}$", line)
    ):
        return None
    if re.match(r"^第[一二三四五六七八九十\d]+章[\s　.:：]+", line):
        return 1, line, "plain"
    if re.match(r"^第[一二三四五六七八九十\d]+节[\s　.:：]+", line):
        return 2, line, "plain"
    if not re.search(r"[。；;!?！？]$", line):
        if re.match(r"^\d+\.\d+\.\d+[\s　.:：]+.{2,50}$", line):
            return 3, line, "num"
        if re.match(r"^\d+\.\d+[\s　.:：]+.{2,50}$", line):
            return 2, line, "num"
        if re.match(r"^(?:[1-9]|1[0-2])[\s　、.]+[\u4e00-\u9fffA-Za-z].{1,42}$", line) and "," not in line and "，" not in line:
            return 1, line, "num"
        if re.match(r"^[一二三四五六七八九十]+[、.．][\s　]*.{2,36}$", line) and "," not in line and "，" not in line:
            return 1, line, "zh_num"
        if re.match(r"^（[一二三四五六七八九十]+）.{2,36}$", line) and "," not in line and "，" not in line:
            return 2, line, "zh_sub"
        if len(line) <= 24 and _infer_canonical_role(line)[0] != "other":
            return 1, line, "canonical"
    return None


def _collect_descendant_paragraphs(node: dict[str, Any]) -> list[dict[str, Any]]:
    if node.get("level") == 4:
        return [node]
    out = list(node.get("paragraphs") or [])
    for ch in node.get("children") or []:
        out.extend(_collect_descendant_paragraphs(ch))
    return out


def parse_document_tree(text: str) -> dict[str, Any]:
    lines = (text or "").splitlines()
    md_headings: list[tuple[int, int, str, str]] = []
    in_fence = False
    for i, raw in enumerate(lines):
        t = raw.strip()
        if re.match(r"^(`{3,}|~{3,})", t):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        h = _detect_heading(t)
        if h:
            md_headings.append((i, h[0], h[1], h[2]))

    md_l1 = [h for h in md_headings if h[3] == "md" and h[1] == 1]
    md_l2 = [h for h in md_headings if h[3] == "md" and h[1] == 2]
    doc_title = ""
    title_line = -1
    shift_md = 0
    if len(md_l1) == 1 and md_l1[0][0] <= 4 and len(md_l2) >= 1 and _infer_canonical_role(md_l1[0][2])[0] == "other":
        doc_title = md_l1[0][2]
        title_line = md_l1[0][0]
        shift_md = 1

    h1_nodes: list[dict[str, Any]] = []
    all_nodes: list[dict[str, Any]] = []
    paragraphs: list[dict[str, Any]] = []
    cur_h1: dict[str, Any] | None = None
    cur_h2: dict[str, Any] | None = None
    cur_h3: dict[str, Any] | None = None

    def ensure_h1(line_idx: int) -> dict[str, Any]:
        nonlocal cur_h1
        if cur_h1 is None:
            cur_h1 = {
                "id": "h1_1",
                "level": 1,
                "title": doc_title or "正文草稿",
                "canonicalRole": "other",
                "canonicalOrder": -1,
                "startLine": line_idx,
                "endLine": line_idx,
                "parentId": None,
                "children": [],
                "paragraphs": [],
            }
            h1_nodes.append(cur_h1)
            all_nodes.append(cur_h1)
        return cur_h1

    buf: list[str] = []
    buf_start = -1

    def flush_para(end_idx: int) -> None:
        nonlocal buf, buf_start
        if not buf:
            return
        joined = "\n".join(buf).strip()
        if not joined:
            buf = []
            buf_start = -1
            return
        parent = cur_h3 or cur_h2 or ensure_h1(buf_start)
        p_idx = len(paragraphs) + 1
        non_empty = [ln.strip() for ln in buf if ln.strip()]
        is_table = len(non_empty) >= 2 and all("|" in ln for ln in non_empty)
        is_list = len(non_empty) >= 2 and all(
            bool(re.match(r"^(?:[-*•]\s+|\d+[.)、]\s+|（[一二三四五六七八九十\d]+）|\(\d+\)\s*)", ln)) for ln in non_empty
        )
        flat = re.sub(r"\s+", " ", joined)
        p_node: dict[str, Any] = {
            "id": f"p_{p_idx}",
            "index": p_idx - 1,
            "level": 4,
            "title": flat[:34] + ("…" if len(flat) > 34 else ""),
            "text": joined,
            "startLine": buf_start,
            "endLine": end_idx,
            "parentId": parent["id"],
            "h1Id": cur_h1["id"] if cur_h1 else parent["id"],
            "h2Id": cur_h2["id"] if cur_h2 else None,
            "h3Id": cur_h3["id"] if cur_h3 else None,
            "canonicalRole": cur_h1["canonicalRole"] if cur_h1 else "other",
            "charCount": len(re.sub(r"\s+", "", joined)),
            "isTableBlock": is_table,
            "isListBlock": is_list,
            "hasNumbers": bool(NUMBER_EVIDENCE_RE.search(joined)),
            "hasCitation": bool(CITATION_RE.search(joined)),
            "placeholderCount": len(PLACEHOLDER_RE.findall(joined)),
        }
        paragraphs.append(p_node)
        all_nodes.append(p_node)
        parent["paragraphs"].append(p_node)
        for anc in (cur_h1, cur_h2, cur_h3):
            if anc is not None:
                anc["endLine"] = max(anc["endLine"], end_idx)
        buf = []
        buf_start = -1

    in_fence = False
    for i, raw in enumerate(lines):
        if i == title_line:
            continue
        trimmed = raw.strip()
        if re.match(r"^(`{3,}|~{3,})", trimmed):
            flush_para(i - 1)
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if not trimmed:
            flush_para(i - 1)
            continue
        h = _detect_heading(trimmed)
        if h:
            flush_para(i - 1)
            raw_lvl, title, style = h
            eff = max(1, raw_lvl - shift_md) if style == "md" and shift_md > 0 else raw_lvl
            eff = int(_clamp(eff, 1, 3))
            role, order = _infer_canonical_role(title)
            if eff == 1:
                cur_h1 = {
                    "id": f"h1_{len(h1_nodes) + 1}",
                    "level": 1,
                    "title": title,
                    "canonicalRole": role,
                    "canonicalOrder": order,
                    "startLine": i,
                    "endLine": i,
                    "parentId": None,
                    "children": [],
                    "paragraphs": [],
                }
                cur_h2 = None
                cur_h3 = None
                h1_nodes.append(cur_h1)
                all_nodes.append(cur_h1)
            elif eff == 2:
                p1 = ensure_h1(i)
                cur_h2 = {
                    "id": f"{p1['id']}_h2_{len(p1['children']) + 1}",
                    "level": 2,
                    "title": title,
                    "canonicalRole": role if role != "other" else p1["canonicalRole"],
                    "canonicalOrder": order if order >= 0 else p1["canonicalOrder"],
                    "startLine": i,
                    "endLine": i,
                    "parentId": p1["id"],
                    "h1Id": p1["id"],
                    "children": [],
                    "paragraphs": [],
                }
                cur_h3 = None
                p1["children"].append(cur_h2)
                all_nodes.append(cur_h2)
            else:
                p1 = ensure_h1(i)
                p2 = cur_h2 or p1
                cur_h3 = {
                    "id": f"{p2['id']}_h3_{len(p2['children']) + 1}",
                    "level": 3,
                    "title": title,
                    "canonicalRole": role if role != "other" else p2["canonicalRole"],
                    "canonicalOrder": order if order >= 0 else p2["canonicalOrder"],
                    "startLine": i,
                    "endLine": i,
                    "parentId": p2["id"],
                    "h1Id": p1["id"],
                    "h2Id": cur_h2["id"] if cur_h2 else None,
                    "children": [],
                    "paragraphs": [],
                }
                p2["children"].append(cur_h3)
                all_nodes.append(cur_h3)
            continue
        if buf_start < 0:
            buf_start = i
        buf.append(raw)
    flush_para(len(lines) - 1)

    total_chars = max(1, sum(max(20, p["charCount"]) for p in paragraphs))
    acc = 0
    for idx, p in enumerate(paragraphs):
        w = max(20, p["charCount"])
        mid = (acc + w / 2.0) / total_chars
        acc += w
        p["x"] = 0.5 if len(paragraphs) == 1 else _clamp(0.06 + mid * 0.88, 0.06, 0.94)
        p["seq"] = idx

    def assign_x(node: dict[str, Any]) -> None:
        desc = _collect_descendant_paragraphs(node)
        if desc:
            node["x"] = sum(p["x"] for p in desc) / len(desc)
            node["charCount"] = sum(p["charCount"] for p in desc)
        else:
            node["x"] = 0.5
            node["charCount"] = 0
        for ch in node.get("children") or []:
            assign_x(ch)

    for h1 in h1_nodes:
        assign_x(h1)

    return {
        "docTitle": doc_title,
        "lines": lines,
        "h1Nodes": h1_nodes,
        "allNodes": all_nodes,
        "paragraphs": paragraphs,
        "totalChars": total_chars,
    }


def _split_sentences(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text or "")
    parts = re.split(r"(?<=[。！？!?；;])\s*|(?<=\.)\s+", flat)
    return [p.strip() for p in parts if len(p.strip()) >= 4]


def _extract_tokens(text: str) -> set[str]:
    out: set[str] = set()
    for w in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}|\d+(?:\.\d+)?%?", text or ""):
        low = w.lower()
        if low not in EN_STOP_WORDS:
            out.add(low)
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text or ""):
        for i in range(len(run) - 1):
            bg = run[i : i + 2]
            if bg not in ZH_STOP_BIGRAMS:
                out.add(bg)
    return out


def _dice(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return (2.0 * len(a & b)) / (len(a) + len(b))


def _is_whitelisted(term: str, wl: set[str]) -> bool:
    low = (term or "").strip().lower()
    if not low:
        return False
    if low in wl or term in wl:
        return True
    return any(len(w) >= 4 and (low in w or w in low) for w in wl)


def _is_defined(term: str, full_text: str) -> bool:
    esc = re.escape(term)
    pat = re.compile(
        rf"(?:{esc}[”」\"'\s]{{0,3}}(?:是指|指的是|定义为|简称|即|记为|is defined as|refers to|stands for)|(?:简称|称为|定义为|defined as|referred to as|known as)[^。；;\n]{{0,16}}{esc}|\({esc}\)|（{esc}）)",
        re.I,
    )
    return bool(pat.search(full_text))


def _has_adjacent_citation(term: str, p_text: str) -> bool:
    idx = p_text.find(term)
    if idx < 0:
        return False
    win = p_text[max(0, idx - 12) : min(len(p_text), idx + len(term) + 34)]
    return bool(CITATION_RE.search(win))


def _extract_parallel_items(p_node: dict[str, Any]) -> list[str] | None:
    text = p_node["text"]
    if p_node["isListBlock"]:
        items = [
            re.sub(r"^(?:[-*•]\s+|\d+[.)、]\s+|（[一二三四五六七八九十\d]+）|\(\d+\)\s*)", "", ln.strip()).strip()
            for ln in text.splitlines()
        ]
        items = [it for it in items if len(it) >= 4]
        if len(items) >= 3:
            return items
    m = re.search(
        r"(?:首先|第一|一是|其一|First(?:ly)?)[，,：:\s]([^；;。\n]{4,140})[；;。\n]\s*(?:其次|第二|二是|其二|Second(?:ly)?)[，,：:\s]([^；;。\n]{4,140})[；;。\n]\s*(?:最后|再次|第三|三是|其三|Third(?:ly)?|Finally)[，,：:\s]([^；;。\n]{4,140})",
        text,
        re.I,
    )
    if m:
        return [m.group(1).strip(), m.group(2).strip(), m.group(3).strip()]
    semi = [s.strip() for s in re.split(r"[；;]", text) if len(s.strip()) >= 8]
    if 3 <= len(semi) <= 7:
        return semi
    return None


def _classify_facet(item: str) -> str:
    for facet in ("action", "metric", "cause", "definition"):
        if FACET_PATTERNS[facet].search(item):
            return facet
    return "descriptive"


def _extract_self_reference_terms(tree: dict[str, Any]) -> list[str]:
    terms: set[str] = set()
    for h1 in tree.get("h1Nodes") or []:
        if h1.get("canonicalRole") != "references":
            continue
        for p in _collect_descendant_paragraphs(h1):
            txt = str(p.get("text") or "")
            for tok in re.findall(r"\b[A-Za-z][A-Za-z0-9-]{2,}\b", txt):
                low = tok.lower()
                if re.match(r"^[A-Z][A-Z0-9-]{1,7}$", tok):
                    terms.add(low)
                elif len(low) >= 4 and low not in EN_STOP_WORDS:
                    terms.add(low)
            for chunk in re.findall(r"[\u4e00-\u9fff]{2,12}", txt):
                terms.add(chunk)
                if len(chunk) > 4:
                    for i in range(len(chunk) - 3):
                        terms.add(chunk[i : i + 4])
    return sorted(terms)


def build_curve_series(tree: dict[str, Any], findings: list[dict[str, Any]], zoom_level: str, *, scope_h1_id: str = "") -> dict[str, Any]:
    level_map = {"h1": 1, "h2": 2, "h3": 3, "p": 4}
    target = level_map.get(zoom_level, 1)
    body_h1s = [h for h in tree["h1Nodes"] if h.get("canonicalRole") not in NON_BODY_ROLES]
    scoped_h1s = [h for h in body_h1s if h["id"] == scope_h1_id] if scope_h1_id and target != 1 else body_h1s
    active_h1s = scoped_h1s or body_h1s
    nodes: list[dict[str, Any]] = []
    if target == 1:
        nodes = list(active_h1s)
    elif target == 2:
        for h1 in active_h1s:
            nodes.extend(h1["children"] if h1["children"] else [h1])
    elif target == 3:
        for h1 in active_h1s:
            if not h1["children"]:
                nodes.append(h1)
            else:
                for h2 in h1["children"]:
                    nodes.extend(h2["children"] if h2["children"] else [h2])
    else:
        allowed_ids = {h["id"] for h in active_h1s}
        nodes = [p for p in tree["paragraphs"] if p.get("canonicalRole") not in NON_BODY_ROLES and (not allowed_ids or p.get("h1Id") in allowed_ids)]
    if not nodes:
        nodes = list(tree["paragraphs"] or tree["h1Nodes"])

    scale = {1: 0.30, 2: 0.38, 3: 0.44, 4: 0.55}.get(target, 0.42)
    renorm = bool(scope_h1_id and target != 1 and len(nodes) > 1)
    points: list[dict[str, Any]] = []
    for idx, node in enumerate(nodes):
        desc_ids = {node["id"]}
        for p in _collect_descendant_paragraphs(node):
            desc_ids.add(p["id"])
        for ch in node.get("children") or []:
            desc_ids.add(ch["id"])
            for gch in ch.get("children") or []:
                desc_ids.add(gch["id"])
        nf = [f for f in findings if f["paragraphId"] in desc_ids or f["nodeId"] in desc_ids]
        up_w = sum(f["weight"] for f in nf if f["direction"] == "overshoot")
        dn_w = sum(f["weight"] for f in nf if f["direction"] == "dip")
        delta = round(0.24 * math.tanh(scale * up_w) - 0.24 * math.tanh(scale * dn_w), 4)
        if len(nodes) == 1:
            x = 0.5
        elif renorm:
            x = round(0.08 + (idx / max(1, len(nodes) - 1)) * 0.84, 4)
        else:
            raw_x = node.get("x") if isinstance(node.get("x"), (int, float)) else 0.08 + (idx / max(1, len(nodes) - 1)) * 0.84
            x = round(_clamp(float(raw_x), 0.06, 0.94), 4)
        y = round(_clamp(x + delta, 0.04, 0.96), 4)
        loss = math.tanh(scale * (up_w + dn_w))
        points.append(
            {
                "nodeId": node["id"],
                "h1Id": node.get("h1Id") or (node["id"] if node["level"] == 1 else None),
                "level": node["level"],
                "title": node["title"],
                "canonicalRole": node.get("canonicalRole", "other"),
                "x": x,
                "idealY": x,
                "y": y,
                "delta": delta,
                "overshootWeight": round(up_w, 2),
                "dipWeight": round(dn_w, 2),
                "tension": up_w >= 0.8 and dn_w >= 0.8,
                "healthLoss": round(loss, 4),
                "overshootCount": sum(1 for f in nf if f["direction"] == "overshoot"),
                "dipCount": sum(1 for f in nf if f["direction"] == "dip"),
                "findingIds": [f["id"] for f in nf],
            }
        )

    if len(points) > 1:
        min_gap = min(0.014, 0.82 / len(points))
        for i in range(1, len(points)):
            if points[i]["x"] <= points[i - 1]["x"] + min_gap * 0.7:
                points[i]["x"] = round(_clamp(points[i - 1]["x"] + min_gap, 0.05, 0.96), 4)
        last_x = points[-1]["x"]
        if last_x > 0.94 and len(points) > 2:
            first_x = points[0]["x"]
            span = max(0.01, last_x - first_x)
            for pt in points:
                pt["x"] = round(0.06 + ((pt["x"] - first_x) / span) * 0.88, 4)
        for pt in points:
            pt["idealY"] = pt["x"]
            pt["y"] = round(_clamp(pt["x"] + pt["delta"], 0.04, 0.96), 4)

    avg_loss = sum(pt["healthLoss"] for pt in points) / len(points) if points else 0.0
    score = int(_clamp(round(100.0 * (1.0 - avg_loss)), 0, 100))
    return {"zoomLevel": zoom_level, "scopeH1Id": scope_h1_id, "points": points, "alignmentScore": score}


def analyze_logic_local(text: str, *, lang: str = "zh", whitelist_terms: list[str] | None = None) -> dict[str, Any]:
    lang = "en" if lang == "en" else "zh"
    full_text = text or ""
    tree = parse_document_tree(full_text)
    findings: list[dict[str, Any]] = []
    wl = set()
    for t in whitelist_terms or []:
        s = str(t or "").strip()
        if s:
            wl.add(s)
            wl.add(s.lower())

    self_ref_terms = _extract_self_reference_terms(tree)
    for t in self_ref_terms:
        wl.add(t)
        wl.add(t.lower())

    def push(item: dict[str, Any]) -> None:
        findings.append({"id": f"fx_{len(findings) + 1}", "verifiedByLlm": False, "source": "local", **item})

    saw_conclusion = False
    saw_empirical = False
    for h1 in tree["h1Nodes"]:
        if h1.get("canonicalRole") in NON_BODY_ROLES:
            continue
        role = h1.get("canonicalRole")
        if role == "conclusion":
            saw_conclusion = True
        elif role in {"methods", "results", "discussion"}:
            saw_empirical = True
            if saw_conclusion:
                first_p = (_collect_descendant_paragraphs(h1) or [{}])[0]
                push(
                    {
                        "nodeId": h1["id"],
                        "paragraphId": first_p.get("id", h1["id"]),
                        "axis": "stage_alignment",
                        "direction": "dip",
                        "severity": "high",
                        "weight": 1.15,
                        "code": "STAGE_ORDER_DRIFT",
                        "title": f"章节推进顺序倒置：{h1['title']}" if lang == "zh" else f"Section order inversion: {h1['title']}",
                        "detail": "该章出现在结论章之后，导致叙事主线回退。" if lang == "zh" else "Section appears after Conclusion.",
                        "snippet": h1["title"],
                        "suggestion": "把方法/结果/讨论章调整至结论章之前。" if lang == "zh" else "Move empirical sections before Conclusion.",
                    }
                )
        elif role == "introduction" and (saw_empirical or saw_conclusion):
            first_p = (_collect_descendant_paragraphs(h1) or [{}])[0]
            push(
                {
                    "nodeId": h1["id"],
                    "paragraphId": first_p.get("id", h1["id"]),
                    "axis": "stage_alignment",
                    "direction": "dip",
                    "severity": "high",
                    "weight": 1.15,
                    "code": "STAGE_ORDER_DRIFT",
                    "title": f"引言/绪论位置滞后：{h1['title']}" if lang == "zh" else f"Introduction placed late: {h1['title']}",
                    "detail": "引言/绪论出现在方法或结果章之后。" if lang == "zh" else "Introduction appears after empirical sections.",
                    "snippet": h1["title"],
                    "suggestion": "将引言/绪论前移至论文开篇。" if lang == "zh" else "Move Introduction to the opening.",
                }
            )

        def walk_sub(parent: dict[str, Any]) -> None:
            for ch in parent.get("children") or []:
                if PROCESS_HEADING_RE.search(ch["title"]):
                    fp = (_collect_descendant_paragraphs(ch) or [{}])[0]
                    push(
                        {
                            "nodeId": ch["id"],
                            "paragraphId": fp.get("id", ch["id"]),
                            "axis": "level_mismatch",
                            "direction": "dip",
                            "severity": "medium",
                            "weight": 0.9,
                            "code": "HEADING_PROCESS_META",
                            "title": f"把写作过程当成了标题：{ch['title']}" if lang == "zh" else f"Process-note heading: {ch['title']}",
                            "detail": "过程说明类标题破坏同级标题抽象层次一致性。" if lang == "zh" else "Workflow-note heading breaks sibling hierarchy.",
                            "snippet": ch["title"],
                            "suggestion": "改为内容型标题。" if lang == "zh" else "Rename to reflect substantive content.",
                        }
                    )
                walk_sub(ch)

        walk_sub(h1)

    seen_terms: set[str] = set()
    paras = tree["paragraphs"]
    for i, p in enumerate(paras):
        if p["isTableBlock"] or p.get("canonicalRole") in NON_BODY_ROLES:
            continue
        nid = p["h3Id"] or p["h2Id"] or p["h1Id"]
        if p["canonicalRole"] in {"abstract", "introduction", "related_work", "methods"}:
            pm = PREMATURE_CONCLUSION_RE.search(p["text"])
            if pm:
                push(
                    {
                        "nodeId": nid,
                        "paragraphId": p["id"],
                        "axis": "stage_alignment",
                        "direction": "overshoot",
                        "severity": "high",
                        "weight": 1.25,
                        "code": "STAGE_JUMP",
                        "title": "前置章节超前下结论/越界拔高" if lang == "zh" else f"Premature overclaim in {p['canonicalRole']}",
                        "detail": f"在尚未呈现数据结果前出现终结性论断（“{pm.group(0)}”）。" if lang == "zh" else f"Premature claim '{pm.group(0)}' before Results.",
                        "snippet": pm.group(0),
                        "suggestion": "此处仅交代研究问题与范围，结论留待结果与讨论。" if lang == "zh" else "Narrow scope here; move verified findings to Results.",
                    }
                )

        if p["placeholderCount"] > 0:
            ph = PLACEHOLDER_RE.search(p["text"])
            push(
                {
                    "nodeId": nid,
                    "paragraphId": p["id"],
                    "axis": "stage_alignment",
                    "direction": "dip",
                    "severity": "high",
                    "weight": 1.05,
                    "code": "EVIDENCE_HOLLOW",
                    "title": f"存在未填补的证据槽位（{p['placeholderCount']} 处）" if lang == "zh" else f"Unfilled evidence slot ({p['placeholderCount']})",
                    "detail": "含 [待补]/[TBD] 占位符，形成论证凹陷。" if lang == "zh" else "Contains [TBD] slots creating an evidence dip.",
                    "snippet": ph.group(0) if ph else p["title"],
                    "suggestion": "补录真实实验数据或收窄主张边界。" if lang == "zh" else "Backfill real metrics or narrow claim scope.",
                }
            )
        elif p["canonicalRole"] in {"results", "methods"} and p["charCount"] >= 130 and not p["hasNumbers"] and not p["hasCitation"] and not p["isListBlock"]:
            push(
                {
                    "nodeId": nid,
                    "paragraphId": p["id"],
                    "axis": "stage_alignment",
                    "direction": "dip",
                    "severity": "medium",
                    "weight": 0.85,
                    "code": "EVIDENCE_HOLLOW",
                    "title": "方法/结果段缺少具体数值或引文支撑" if lang == "zh" else f"Numeric/evidence gap in {p['canonicalRole']}",
                    "detail": f"该段超过 {p['charCount']} 字但无数值、单位或引文。" if lang == "zh" else "Long empirical paragraph without numbers or citations.",
                    "snippet": p["title"],
                    "suggestion": "补充具体参数、样本量或对比指标。" if lang == "zh" else "Add concrete metrics or parameters.",
                }
            )

        dm = DEFENSIVE_SLOP_RE.search(p["text"])
        if dm:
            push(
                {
                    "nodeId": nid,
                    "paragraphId": p["id"],
                    "axis": "stage_alignment",
                    "direction": "dip",
                    "severity": "medium",
                    "weight": 0.85,
                    "code": "DEFENSIVE_SLOP_SAG",
                    "title": "防御腔叠甲或空洞自谦拖慢论证推进" if lang == "zh" else "Defensive hedging / hollow disclaimer sag",
                    "detail": f"检测到防御套话或叠甲保留词（“{dm.group(0)}”）。" if lang == "zh" else f"Detected defensive/stacked hedge '{dm.group(0)}'.",
                    "snippet": dm.group(0),
                    "suggestion": "删去预判免责与多层保留词，直陈研究范围与发现。" if lang == "zh" else "State scope directly once without pre-emptive disclaimers.",
                }
            )

        for rx in (AI_COINED_ZH_RE, AI_COINED_EN_RE):
            for cm in rx.finditer(p["text"]):
                term = cm.group(0)
                if _is_whitelisted(term, wl):
                    continue
                k = f"{p['id']}::{term.lower()}"
                if k in seen_terms:
                    continue
                seen_terms.add(k)
                push(
                    {
                        "nodeId": nid,
                        "paragraphId": p["id"],
                        "axis": "ungrounded_term",
                        "direction": "overshoot",
                        "severity": "high",
                        "weight": 1.15,
                        "code": "UNGROUNDED_TERM",
                        "term": term,
                        "title": f"疑似编造/堆砌抽象黑话：“{term}”" if lang == "zh" else f"Suspected coined jargon: '{term}'",
                        "detail": "抽象修饰词多层拼装，且未见于文献术语白名单。" if lang == "zh" else "Stacked abstract buzzword absent from bibliography whitelist.",
                        "snippet": term,
                        "suggestion": "改用学科标准术语或具体操作表述。" if lang == "zh" else "Replace with plain domain wording.",
                    }
                )

        for cm in NOVEL_ACRONYM_RE.finditer(p["text"]):
            acr = cm.group(1)
            if acr in COMMON_ACRONYMS or _is_whitelisted(acr, wl) or _is_defined(acr, full_text) or _has_adjacent_citation(acr, p["text"]):
                continue
            k = f"{p['id']}::{acr}"
            if k in seen_terms:
                continue
            seen_terms.add(k)
            push(
                {
                    "nodeId": nid,
                    "paragraphId": p["id"],
                    "axis": "ungrounded_term",
                    "direction": "overshoot",
                    "severity": "medium",
                    "weight": 0.95,
                    "code": "UNGROUNDED_AIRDROP_TERM",
                    "term": acr,
                    "title": f"空降未定义缩写/专有名词：{acr}" if lang == "zh" else f"Undefined air-dropped acronym: {acr}",
                    "detail": f"缩写“{acr}”首次出现无全称展开、无引文且未见于导入文献。" if lang == "zh" else f"Acronym '{acr}' lacks definition, citation, and bibliography match.",
                    "snippet": acr,
                    "suggestion": "首次出现补全全称与来源，或删除模型臆造缩写。" if lang == "zh" else "Expand with citation or remove.",
                }
            )

        for cm in QUOTED_ZH_TERM_RE.finditer(p["text"]):
            qt = cm.group(1)
            k = f"{p['id']}::{qt}"
            if k in seen_terms or _is_whitelisted(qt, wl) or _is_defined(qt, full_text) or _has_adjacent_citation(qt, p["text"]):
                continue
            if full_text.count(qt) == 1 and re.search(r"(?:范式|机制|框架|模型|体系|生态|协议|指数|法则|效应|路径)", qt):
                seen_terms.add(k)
                push(
                    {
                        "nodeId": nid,
                        "paragraphId": p["id"],
                        "axis": "ungrounded_term",
                        "direction": "overshoot",
                        "severity": "medium",
                        "weight": 0.95,
                        "code": "UNGROUNDED_AIRDROP_TERM",
                        "term": qt,
                        "title": f"孤现未定义概念：“{qt}”" if lang == "zh" else f"Singleton undefined concept: '{qt}'",
                        "detail": f"引号新概念“{qt}”仅孤现一次且无定义或出处。" if lang == "zh" else f"Quoted term '{qt}' appears once without definition.",
                        "snippet": qt,
                        "suggestion": "补充定义与出处或改用平实表达。" if lang == "zh" else "Define clearly or simplify.",
                    }
                )

        if i > 0:
            prev = paras[i - 1]
            if not prev["isTableBlock"] and prev["parentId"] == p["parentId"] and not prev["isListBlock"] and not p["isListBlock"]:
                prev_tail = " ".join(_split_sentences(prev["text"])[-2:]) or prev["text"][-90:]
                cur_head = " ".join(_split_sentences(p["text"])[:2]) or p["text"][:90]
                sim = _dice(_extract_tokens(prev_tail), _extract_tokens(cur_head))
                has_bridge = bool(BRIDGE_START_RE.match(p["text"].strip()))
                if prev["charCount"] >= 40 and p["charCount"] >= 32 and sim < 0.045 and not has_bridge:
                    push(
                        {
                            "nodeId": nid,
                            "paragraphId": p["id"],
                            "axis": "transition_gap",
                            "direction": "dip",
                            "severity": "high",
                            "weight": 1.15,
                            "code": "TRANSITION_GAP",
                            "title": "段落之间承接断层（缺少逻辑过渡）" if lang == "zh" else "Abrupt paragraph jump (missing transition)",
                            "detail": f"与上一段核心词重叠仅 {sim * 100:.1f}% 且段首无过渡桥。" if lang == "zh" else f"Overlap with previous paragraph is {sim * 100:.1f}% with no bridge.",
                            "snippet": f"{prev_tail[-46:]} || {cur_head[:46]}",
                            "suggestion": "在段首补承接桥句，或检查该段是否跑题。" if lang == "zh" else "Add a discourse bridge or relocate off-topic paragraph.",
                        }
                    )
                else:
                    mp = MECHANICAL_STARTER_RE.match(prev["text"].strip())
                    mc = MECHANICAL_STARTER_RE.match(p["text"].strip())
                    if mp and mc and mp.group(1).lower() == mc.group(1).lower():
                        push(
                            {
                                "nodeId": nid,
                                "paragraphId": p["id"],
                                "axis": "transition_gap",
                                "direction": "dip",
                                "severity": "low",
                                "weight": 0.65,
                                "code": "MECHANICAL_TRANSITION_REPEAT",
                                "title": f"连续段落机械重复过渡词（“{mc.group(1)}”）" if lang == "zh" else f"Repeated opener ('{mc.group(1)}')",
                                "detail": "相邻两段重复使用相同套话起手词。" if lang == "zh" else "Consecutive paragraphs repeat the same opener.",
                                "snippet": mc.group(0),
                                "suggestion": "改用内容驱动的实质承接句。" if lang == "zh" else "Use content-driven linkage.",
                            }
                        )

        items = _extract_parallel_items(p)
        if items and len(items) >= 3:
            facets = [_classify_facet(it) for it in items]
            concrete = {f for f in facets if f != "descriptive"}
            lens = [len(re.sub(r"\s+", "", it)) for it in items]
            ratio = max(lens) / max(6, min(lens))
            if len(concrete) >= 2:
                push(
                    {
                        "nodeId": nid,
                        "paragraphId": p["id"],
                        "axis": "level_mismatch",
                        "direction": "dip",
                        "severity": "high",
                        "weight": 1.2,
                        "code": "LEVEL_MISMATCH",
                        "title": "罗列内容不在同一逻辑层次（维度混排）" if lang == "zh" else "Parallel list mixes incompatible levels",
                        "detail": f"同一组并列项混杂了 {len(concrete)} 种不同维度（{', '.join(sorted(concrete))}）。" if lang == "zh" else f"List mixes {len(concrete)} categories ({', '.join(sorted(concrete))}).",
                        "snippet": " | ".join(it[:26] for it in items[:3]),
                        "suggestion": "按原因、指标结果、对策建议分拆归位，保持并列同层。" if lang == "zh" else "Split causes, metrics, and actions into uniform lists.",
                    }
                )
            elif ratio >= 4.2:
                push(
                    {
                        "nodeId": nid,
                        "paragraphId": p["id"],
                        "axis": "level_mismatch",
                        "direction": "dip",
                        "severity": "low",
                        "weight": 0.65,
                        "code": "LEVEL_GRANULARITY_SKEW",
                        "title": "并列条目颗粒度显著失衡" if lang == "zh" else "Unbalanced parallel item granularity",
                        "detail": f"最长与最短条目字数相差 {ratio:.1f} 倍。" if lang == "zh" else f"Item lengths differ by {ratio:.1f}x.",
                        "snippet": items[0][:48],
                        "suggestion": "统一各并列项的表述颗粒度。" if lang == "zh" else "Harmonize item granularity.",
                    }
                )

    series = {z: build_curve_series(tree, findings, z) for z in ("h1", "h2", "h3", "p")}
    return {
        "lang": lang,
        "docTitle": tree["docTitle"],
        "alignmentScore": series["p"]["alignmentScore"],
        "series": series,
        "findings": findings,
        "summary": {
            "h1Count": sum(1 for h in tree["h1Nodes"] if h.get("canonicalRole") not in NON_BODY_ROLES),
            "totalH1Count": len(tree["h1Nodes"]),
            "skippedNonBodyCount": sum(1 for h in tree["h1Nodes"] if h.get("canonicalRole") in NON_BODY_ROLES),
            "paragraphCount": sum(1 for p in paras if p.get("canonicalRole") not in NON_BODY_ROLES),
            "overshootCount": sum(1 for f in findings if f["direction"] == "overshoot"),
            "dipCount": sum(1 for f in findings if f["direction"] == "dip"),
            "totalFindings": len(findings),
            "whitelistCount": len(wl),
            "selfRefTermsCount": len(self_ref_terms),
        },
    }


def verify_numeric_and_citation_lock(old_text: str, new_text: str, extra_evidence: str = "") -> dict[str, Any]:
    def extract_nums(src: str) -> set[str]:
        cleaned = "\n".join(re.sub(r"^\s*(?:#+\s*)?\d+[.)、](?!\d)\s*", "", ln) for ln in (src or "").splitlines())
        nums: set[str] = set()
        for m in re.finditer(r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)(?![A-Za-z0-9_])", cleaned):
            val = m.group(1)
            if "." not in val:
                n = int(val)
                if 1900 <= n <= 2099 or n <= 3:
                    continue
            nums.add(val)
        return nums

    old_nums = extract_nums(old_text)
    allowed = set(old_nums) | extract_nums(extra_evidence)
    new_nums = extract_nums(new_text)
    old_cites = {re.sub(r"\s+", " ", m.group(0)).strip() for m in CITATION_RE.finditer(old_text or "")}
    new_cites = {re.sub(r"\s+", " ", m.group(0)).strip() for m in CITATION_RE.finditer(new_text or "")}
    missing_nums = sorted(old_nums - new_nums)
    added_nums = sorted(new_nums - allowed)
    missing_cites = sorted(old_cites - new_cites)
    return {
        "locked": not missing_nums and not added_nums and not missing_cites,
        "missingNumbers": missing_nums,
        "addedNumbers": added_nums,
        "missingCitations": missing_cites,
    }


def _read_docx_text(path: Path) -> str:
    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    style_map: dict[str, int] = {}
    with zipfile.ZipFile(path, "r") as zf:
        if "word/styles.xml" in zf.namelist():
            s_root = ET.fromstring(zf.read("word/styles.xml"))
            for st in s_root.findall(f".//{w_ns}style"):
                sid = st.attrib.get(f"{w_ns}styleId", "")
                if not sid:
                    continue
                lvl = 0
                ol = st.find(f".//{w_ns}outlineLvl")
                if ol is not None:
                    v = ol.attrib.get(f"{w_ns}val", "")
                    if v.isdigit() and 0 <= int(v) <= 3:
                        lvl = int(v) + 1
                if not lvl:
                    nm = st.find(f"{w_ns}name")
                    if nm is not None:
                        val = nm.attrib.get(f"{w_ns}val", "").strip()
                        hm = re.match(r"^(?:heading|标题|title)\s*([1-4])$", val, re.I)
                        if hm:
                            lvl = int(hm.group(1))
                if 1 <= lvl <= 4:
                    style_map[sid] = lvl
        root = ET.fromstring(zf.read("word/document.xml"))

    body = root.find(f"{w_ns}body")
    children = list(body) if body is not None else list(root.iter(f"{w_ns}p"))
    out_blocks: list[str] = []
    for elem in children:
        if elem.tag == f"{w_ns}p":
            lvl = 0
            ol = elem.find(f".//{w_ns}outlineLvl")
            if ol is not None and ol.attrib.get(f"{w_ns}val", "").isdigit():
                n = int(ol.attrib[f"{w_ns}val"])
                if 0 <= n <= 3:
                    lvl = n + 1
            if not lvl:
                ps = elem.find(f".//{w_ns}pStyle")
                if ps is not None:
                    sid = ps.attrib.get(f"{w_ns}val", "").strip()
                    if sid in style_map:
                        lvl = style_map[sid]
                    else:
                        hm = re.match(r"^(?:heading|标题|h)\s*([1-4])$", sid, re.I)
                        if hm:
                            lvl = int(hm.group(1))
                        elif sid in {"1", "2", "3"}:
                            lvl = int(sid)
            txt = "".join(t.text or "" for t in elem.iter(f"{w_ns}t")).strip()
            if not txt:
                continue
            if 1 <= lvl <= 4 and len(txt) <= 92 and not txt.startswith("#"):
                out_blocks.append(f"{'#' * lvl} {txt}")
            else:
                out_blocks.append(txt)
        elif elem.tag == f"{w_ns}tbl":
            rows = []
            for tr in elem.findall(f"{w_ns}tr"):
                cells = []
                for tc in tr.findall(f"{w_ns}tc"):
                    ct = " ".join("".join(t.text or "" for t in p.iter(f"{w_ns}t")).strip() for p in tc.findall(f"{w_ns}p")).strip()
                    cells.append(ct.replace("|", "\\|"))
                if cells:
                    rows.append(cells)
            if len(rows) >= 2:
                cols = max(len(r) for r in rows)
                norm = ["| " + " | ".join(r + [""] * (cols - len(r))) + " |" for r in rows]
                out_blocks.append("\n".join([norm[0], "| " + " | ".join(["---"] * cols) + " |"] + norm[1:]))
    return "\n\n".join(out_blocks)


def inspect_path(input_path: Path, *, bib_paths: list[Path] | None = None, lang: str = "zh") -> dict[str, Any]:
    path = Path(input_path).resolve()
    if path.suffix.lower() == ".docx":
        text = _read_docx_text(path)
    else:
        text = path.read_text(encoding="utf-8", errors="replace")

    whitelist: list[str] = []
    for bp in bib_paths or []:
        p = Path(bp).resolve()
        parsed = parse_bibliography(p.read_text(encoding="utf-8", errors="replace"), p.name)
        whitelist.extend(parsed["whitelist_terms"])

    report = analyze_logic_local(text, lang=lang, whitelist_terms=whitelist)
    report["inputPath"] = str(path)
    return report


def format_markdown_report(report: dict[str, Any], *, zoom: str = "h1") -> str:
    ser = report["series"].get(zoom) or report["series"]["h1"]
    s = report["summary"]
    lines = [
        f"# Logic X-Ray Report ({report.get('docTitle') or 'Manuscript'})",
        f"- Alignment Score ({zoom}): **{ser['alignmentScore']}%**",
        f"- Structure: {s['h1Count']} H1 sections / {s['paragraphCount']} paragraphs",
        f"- Findings: {s['totalFindings']} total (+{s['overshootCount']} overshoot / -{s['dipCount']} dip, whitelist={s['whitelistCount']})",
        "",
        "## y = x Curve Deviation Table",
        "| Node | x (Ideal) | y (Actual) | Delta | Status |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for pt in ser["points"]:
        status = "OVERSHOOT (+)" if pt["delta"] > 0.015 else ("DIP (-)" if pt["delta"] < -0.015 else "ALIGNED")
        if pt["tension"]:
            status += " [MIXED]"
        lines.append(f"| {pt['title']} | {pt['x']:.2f} | {pt['y']:.2f} | {pt['delta']:+.3f} | {status} |")
    if report["findings"]:
        lines.extend(["", "## Findings"])
        for f in report["findings"]:
            lines.append(f"- **[{f['direction'].upper()}] {f['paragraphId']} · {f['title']}**: {f['detail']} ({f['suggestion']})")
    return "\n".join(lines)
