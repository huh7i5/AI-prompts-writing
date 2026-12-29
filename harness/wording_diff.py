#!/usr/bin/env python3
"""Zero-dependency Python Quantified Wording Diff & Exemplar Style Corpus Engine.

Mirrors `docs/builder/lib/wording_diff.js` for CLI, Agent Skills, and server parity:
- Builds Exemplar Paper Style Profiles from uploaded top papers or built-in discipline baselines.
- Paginates manuscripts by chapter or by page (honoring PDF `[file.pdf, p.X]` anchors or ~900-char A4 pages).
- Scores every wording candidate transparently across 4 deterministic dimensions
  (Fidelity 35% + Directness 25% + Exemplar Precision 25% + Economy 15%) with hard numeric/citation lock.
- Generates Top-3 ranked candidates (descending, #1 default), merges LLM JSON suggestions,
  and reconstructs paragraphs non-destructively from base snapshots.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from harness import logic_xray

BUILTIN_EXEMPLAR_PROFILES: dict[str, dict[str, Any]] = {
    "zh_thesis": {
        "id": "zh_thesis",
        "lang": "zh",
        "label": "中文硕博学位论文",
        "idealLenRange": [22, 46],
        "terms": [
            "研究问题", "实证检验", "显著差异", "对照组", "稳健性检验", "边界条件", "样本量",
            "效应量", "异质性", "机制分析", "信效度", "误差率", "统计显著", "因果推断",
            "测量口径", "局限性", "实证结果", "对比分析", "回归模型", "基准模型",
        ],
        "verbs": ["考察", "验证", "表明", "比较", "评估", "测量", "识别", "抑制", "降低", "提升", "收窄", "构建", "揭示"],
        "anchors": [
            "本研究基于 4 所高校 288 份有效样本，考察分段式写作约束对数字保真度的影响。",
            "对比结果显示，实验组数字误改率为 3.1%，显著低于对照组的 18.4%（p=0.008）。",
        ],
    },
    "zh_social": {
        "id": "zh_social",
        "lang": "zh",
        "label": "中文社科/经管顶刊",
        "idealLenRange": [24, 48],
        "terms": [
            "内生性", "工具变量", "双重差分", "稳健性", "异质性", "传导机制", "边际效应",
            "政策冲击", "样本选择偏误", "安慰剂检验", "准自然实验", "因果识别", "面板数据",
        ],
        "verbs": ["识别", "检验", "缓解", "抑制", "促进", "驱动", "刻画", "剖析", "验证", "厘清"],
        "anchors": [
            "本文利用准自然实验与双重差分模型，识别信息披露制度对市场定价效率的因果效应。",
        ],
    },
    "en_nature": {
        "id": "en_nature",
        "lang": "en",
        "label": "Nature / Science 英文理工",
        "idealLenRange": [14, 26],
        "terms": [
            "cohort", "baseline", "robustness", "mechanism", "tradeoff", "uncertainty",
            "confidence interval", "variance", "effect size", "longitudinal", "empirical",
            "calibration", "sensitivity", "constraint", "fidelity", "protocol",
        ],
        "verbs": ["demonstrates", "reveals", "reduces", "increases", "isolates", "constrains", "indicates", "modulates", "quantifies"],
        "anchors": [
            "Staged writing constraints reduced numeric drift from 18.4% to 3.1% across 288 undergraduate drafts (p = 0.008).",
        ],
    },
    "en_cs": {
        "id": "en_cs",
        "lang": "en",
        "label": "计算机 / AI 顶会",
        "idealLenRange": [13, 25],
        "terms": [
            "ablation", "generalization", "latency", "throughput", "benchmark", "baseline",
            "overhead", "pipeline", "deterministic", "verification", "hallucination", "precision",
        ],
        "verbs": ["evaluates", "outperforms", "reduces", "mitigates", "preserves", "enforces", "achieves", "detects"],
        "anchors": [
            "Our deterministic verification gate cuts ungrounded numeric edits by 83.2% while adding 6 minutes of setup overhead.",
        ],
    },
}

EN_STOP = logic_xray.EN_STOP_WORDS | {"about", "after", "before"}
ZH_STOP = logic_xray.ZH_STOP_BIGRAMS | {"什么"}
VAGUE_ZH_RE = re.compile(r"(想看看|搞清楚|非常明显|很明显|特别明显|很多学者|不少学者|越来越|大大提高|大大降低|非常好|挺好|有点|基本解决|大概|差不多|然后就)")
VAGUE_EN_RE = re.compile(r"\b(a lot of|lots of|very obvious|pretty much|kind of|sort of|really good|super fast|tons of|get rid of|figure out)\b", re.I)
SLOP_BLOCKER_RE = re.compile(
    r"(本文(?:并不?|无意)(?:声称|试图|宣称)|这只是?一次粗浅的尝试|只能提供有限参考|或许[^。；！？!?\n]{0,4}可能|可能[^。；！？!?\n]{0,8}在一定程度上|彻底解决了?所有|在所有任务上全面领先|全面领先|填补了[\u4e00-\u9fff]{0,8}空白|\b(?:may|might|could)\s+(?:potentially|possibly)\b|\bdelve into\b|\bcompletely solves all\b|\bthis paper does not claim\b|\bhumbly attempts? to explore\b)",
    re.I,
)
SLOP_WARN_RE = re.compile(
    r"(进行[\u4e00-\u9fff]{2,8}的(?:分析|测量|评估|比较|检验|探讨|表征)|在当今[\u4e00-\u9fff]{0,14}(?:飞速发展|日新月异)的背景下|值得注意的是|综上所述[，,]?总而言之|\b(?:conduct|perform|carry out)\s+an?\s+(?:analysis|evaluation|assessment)\s+of\b|\bplays a (?:pivotal|crucial) role\b|\bit is worth noting that\b)",
    re.I,
)
HEDGE_RE = re.compile(r"(仅|可能|初步|尚未|有限|在一定条件下|\b(?:only|may|might|could|preliminary|tentative|limited to|within)\b)", re.I)
PDF_PAGE_RE = re.compile(r"^\[([^\]\n]+),\s*p\.(\d+)\]\s*", re.I)


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _count_sentence_length(text: str, lang: str) -> int:
    s = (text or "").strip()
    if not s:
        return 0
    cjk = len(re.findall(r"[\u4e00-\u9fff]", s))
    if lang == "zh" or cjk >= len(s) * 0.25:
        return len(re.sub(r"\s+", "", s))
    return len(re.findall(r"[A-Za-z0-9_-]+", s))


def _split_sentences_offsets(text: str) -> list[dict[str, Any]]:
    src = text or ""
    out: list[dict[str, Any]] = []
    for m in re.finditer(r"[^。！？!?\n]+(?:[。！？!?]+|$)", src):
        seg = m.group(0)
        trimmed = seg.strip()
        if not trimmed:
            continue
        lead = seg.index(trimmed)
        out.append({"text": trimmed, "start": m.start() + lead, "end": m.start() + lead + len(trimmed)})
    return out or [{"text": src, "start": 0, "end": len(src)}]


def _containing_sentence(paragraph: str, start: int) -> dict[str, Any]:
    for s in _split_sentences_offsets(paragraph):
        if s["start"] <= start < s["end"]:
            return s
    return {"text": paragraph, "start": 0, "end": len(paragraph)}


def build_exemplar_profile(docs: list[dict[str, str]], *, base_profile_id: str = "", lang: str = "zh") -> dict[str, Any]:
    bid = base_profile_id if base_profile_id in BUILTIN_EXEMPLAR_PROFILES else ("en_nature" if lang == "en" else "zh_thesis")
    base = dict(BUILTIN_EXEMPLAR_PROFILES[bid])
    valid = [d for d in (docs or []) if d and len(str(d.get("text") or "").strip()) >= 40]
    if not valid:
        base.update({"isCustom": False, "docCount": 0, "docNames": []})
        return base

    combined = "\n\n".join(str(d["text"]) for d in valid)
    cjk = len(re.findall(r"[\u4e00-\u9fff]", combined))
    eff_lang = "zh" if cjk >= len(combined) * 0.18 else "en"

    all_sents: list[tuple[str, int]] = []
    for d in valid:
        for para in re.split(r"\n{2,}", str(d["text"])):
            pt = para.strip()
            if not pt or pt.startswith(("#", "|")) or re.match(r"^\[[^\]]+,\s*p\.\d+\]$", pt):
                continue
            for s in _split_sentences_offsets(pt):
                ln = _count_sentence_length(s["text"], eff_lang)
                if (eff_lang == "zh" and 16 <= ln <= 85) or (eff_lang == "en" and 10 <= ln <= 42):
                    all_sents.append((s["text"], ln))

    freq: Counter[str] = Counter()
    if eff_lang == "zh":
        for run in re.findall(r"[\u4e00-\u9fff]{2,8}", combined):
            if len(run) <= 4 and run not in ZH_STOP:
                freq[run] += 1
            for sz in (2, 3, 4):
                for i in range(max(0, len(run) - sz + 1)):
                    sub = run[i : i + sz]
                    if sub not in ZH_STOP:
                        freq[sub] += 2 if sz >= 3 else 1
        for tok in re.findall(r"\b[A-Za-z][A-Za-z0-9-]{2,}\b", combined):
            if tok.lower() not in EN_STOP:
                freq[tok] += 2
    else:
        words = [w.lower() for w in re.findall(r"\b[A-Za-z][A-Za-z-]{3,}\b", combined)]
        for i, w in enumerate(words):
            if w not in EN_STOP:
                freq[w] += 1
            if i + 1 < len(words) and w not in EN_STOP and words[i + 1] not in EN_STOP:
                freq[f"{w} {words[i + 1]}"] += 2

    top_terms = [t for t, c in freq.most_common(48) if c >= 2]
    merged_terms = list(dict.fromkeys(top_terms + list(base["terms"])))[:64]

    lens = sorted(ln for _, ln in all_sents)
    med = lens[len(lens) // 2] if lens else (34 if eff_lang == "zh" else 20)
    ideal_range = (
        [max(16, round(med * 0.68)), min(62, round(med * 1.38))]
        if eff_lang == "zh"
        else [max(10, round(med * 0.68)), min(34, round(med * 1.38))]
    )

    top_set = {t.lower() for t in top_terms[:25]}
    scored_anchors = []
    for txt, ln in all_sents:
        sc = (3 if ideal_range[0] <= ln <= ideal_range[1] else 0) + (2 if re.search(r"\d+(?:\.\d+)?%?", txt) else 0)
        low = txt.lower()
        sc += sum(1 for t in top_set if t in low)
        if SLOP_BLOCKER_RE.search(txt):
            sc -= 10
        scored_anchors.append((sc, txt))
    anchors: list[str] = []
    for sc, txt in sorted(scored_anchors, key=lambda x: x[0], reverse=True):
        if len(anchors) >= 6:
            break
        if sc >= 1 and txt not in anchors:
            anchors.append(txt)

    doc_names = [str(d.get("name") or "范文").strip() for d in valid]
    return {
        "id": f"custom_{len(doc_names)}",
        "lang": eff_lang,
        "isCustom": True,
        "docCount": len(doc_names),
        "docNames": doc_names,
        "label": f"自定义范文库（{len(doc_names)} 篇）" if eff_lang == "zh" else f"Custom Exemplar Corpus ({len(doc_names)})",
        "idealLenRange": ideal_range,
        "medianLen": med,
        "terms": merged_terms,
        "verbs": list(base["verbs"]),
        "anchors": anchors or list(base["anchors"]),
    }


def paginate_manuscript(text_or_tree: str | dict[str, Any], mode: str = "chapter", *, chars_per_page: int = 900) -> list[dict[str, Any]]:
    tree = logic_xray.parse_document_tree(text_or_tree) if isinstance(text_or_tree, str) else text_or_tree
    m = "page" if mode == "page" else "chapter"
    non_body = logic_xray.NON_BODY_ROLES
    body_h1s = [h for h in tree["h1Nodes"] if h.get("canonicalRole") not in non_body]
    h1_titles = {h["id"]: h["title"] for h in tree["h1Nodes"]}
    body_paras = [p for p in tree["paragraphs"] if p.get("canonicalRole") not in non_body]

    if m == "chapter":
        chs = body_h1s or tree["h1Nodes"]
        units = []
        for idx, h1 in enumerate(chs):
            ps = [p for p in body_paras if p["h1Id"] == h1["id"]]
            units.append(
                {
                    "id": f"ch_{h1['id']}",
                    "index": idx,
                    "total": len(chs),
                    "mode": "chapter",
                    "h1Id": h1["id"],
                    "label": h1["title"],
                    "paragraphs": ps,
                    "charCount": sum(p["charCount"] for p in ps),
                }
            )
        return units

    pdf_anchored = [p for p in body_paras if PDF_PAGE_RE.match(p["text"])]
    if len(pdf_anchored) >= 2:
        groups: list[dict[str, Any]] = []
        cur: dict[str, Any] | None = None
        for p in body_paras:
            pm = PDF_PAGE_RE.match(p["text"])
            if pm:
                key = f"{pm.group(1)}#p{pm.group(2)}"
                if not cur or cur["key"] != key:
                    cur = {"key": key, "pageNo": pm.group(2), "paragraphs": []}
                    groups.append(cur)
            elif cur is None:
                cur = {"key": "p1", "pageNo": "1", "paragraphs": []}
                groups.append(cur)
            cur["paragraphs"].append(p)
        return [
            {
                "id": f"pg_{idx + 1}",
                "index": idx,
                "total": len(groups),
                "mode": "page",
                "h1Id": g["paragraphs"][0]["h1Id"] if g["paragraphs"] else "",
                "label": f"第 {g['pageNo']} 页" + (f" · {h1_titles.get(g['paragraphs'][0]['h1Id'], '')}" if g["paragraphs"] else ""),
                "paragraphs": g["paragraphs"],
                "charCount": sum(p["charCount"] for p in g["paragraphs"]),
            }
            for idx, g in enumerate(groups)
        ]

    pages: list[list[dict[str, Any]]] = []
    cur_p: list[dict[str, Any]] = []
    cur_c = 0
    for p in body_paras:
        w = max(40, p["charCount"])
        if cur_p and cur_c + w > chars_per_page:
            pages.append(cur_p)
            cur_p = []
            cur_c = 0
        cur_p.append(p)
        cur_c += w
    if cur_p:
        pages.append(cur_p)

    return [
        {
            "id": f"pg_{idx + 1}",
            "index": idx,
            "total": len(pages),
            "mode": "page",
            "h1Id": ps[0]["h1Id"] if ps else "",
            "label": f"第 {idx + 1} 页" + (f" · {h1_titles.get(ps[0]['h1Id'], '')}" if ps else ""),
            "paragraphs": ps,
            "charCount": sum(p["charCount"] for p in ps),
        }
        for idx, ps in enumerate(pages)
    ]


def score_wording_candidate(
    before_sentence: str,
    after_sentence: str,
    *,
    exemplar_profile: dict[str, Any] | None = None,
    whitelist_terms: list[str] | None = None,
    lang: str | None = None,
) -> dict[str, Any]:
    before = (before_sentence or "").strip()
    after = (after_sentence or "").strip()
    eff_lang = lang or ("zh" if len(re.findall(r"[\u4e00-\u9fff]", before)) >= len(before) * 0.2 else "en")
    profile = exemplar_profile or BUILTIN_EXEMPLAR_PROFILES["en_nature" if eff_lang == "en" else "zh_thesis"]

    lock = logic_xray.verify_numeric_and_citation_lock(before, after)
    if lock["locked"]:
        fidelity = 100
    else:
        fidelity = int(
            _clamp(
                100 - len(lock["missingNumbers"]) * 42 - len(lock["addedNumbers"]) * 36 - len(lock["missingCitations"]) * 46,
                8,
                85,
            )
        )

    b_issues = len(SLOP_BLOCKER_RE.findall(before)) * 2 + len(SLOP_WARN_RE.findall(before))
    a_blockers = len(SLOP_BLOCKER_RE.findall(after))
    a_warns = len(SLOP_WARN_RE.findall(after))
    hedge_stripped = bool(HEDGE_RE.search(before)) and not bool(HEDGE_RE.search(after)) and before != after
    slop_cleared = max(0, b_issues - (a_blockers * 2 + a_warns))
    directness = int(_clamp(76 + slop_cleared * 11 - a_blockers * 20 - a_warns * 8 - (18 if hedge_stripped else 0), 20, 100))

    vague_before = len(VAGUE_ZH_RE.findall(before)) + len(VAGUE_EN_RE.findall(before))
    vague_after = len(VAGUE_ZH_RE.findall(after)) + len(VAGUE_EN_RE.findall(after))
    vague_fixed = max(0, vague_before - vague_after)

    low_after = after.lower()
    vocab_pool = list(dict.fromkeys(list(profile.get("terms") or []) + list(profile.get("verbs") or []) + list((whitelist_terms or [])[:60])))
    vocab_hits = sum(1 for t in vocab_pool if len(str(t).strip()) >= 2 and str(t).strip().lower() in low_after)

    ln_after = _count_sentence_length(after, eff_lang)
    min_i, max_i = profile.get("idealLenRange") or ([22, 46] if eff_lang == "zh" else [14, 26])
    in_range = min_i <= ln_after <= max_i
    dist = 0 if in_range else (min_i - ln_after if ln_after < min_i else ln_after - max_i)
    rhythm = 10 if in_range else max(-10, 8 - dist * 0.6)
    precision = int(_clamp(round(66 + vague_fixed * 12 - vague_after * 14 + min(18, vocab_hits * 4.5) + rhythm), 20, 100))

    cb = len(re.sub(r"\s+", "", before))
    ca = len(re.sub(r"\s+", "", after))
    char_delta = ca - cb
    comp = (cb - ca) / cb if cb > 0 else 0.0
    if before == after:
        economy = 74
    elif 0.06 <= comp <= 0.36:
        economy = round(86 + min(14, comp * 45))
    elif 0 <= comp < 0.06:
        economy = round(78 + comp * 120)
    elif 0.36 < comp <= 0.60:
        economy = round(92 - (comp - 0.36) * 60)
    elif comp > 0.60:
        economy = 58
    else:
        economy = int(_clamp(round(76 + comp * 75), 40, 76))

    total = round(0.35 * fidelity + 0.25 * directness + 0.25 * precision + 0.15 * economy)
    if not lock["locked"]:
        total = min(total, 54)

    return {
        "total": int(_clamp(total, 0, 100)),
        "fidelity": fidelity,
        "directness": directness,
        "precision": precision,
        "economy": int(economy),
        "charDelta": char_delta,
        "compressionPct": round(comp * 100) if cb > 0 else 0,
        "lockOk": lock["locked"],
        "lock": lock,
    }


def _rank_candidates(paragraph: str, start: int, end: int, raw_cands: list[dict[str, Any]], **ctx: Any) -> tuple[str, dict[str, Any], list[dict[str, Any]]]:
    sent = _containing_sentence(paragraph, start)
    ls = int(_clamp(start - sent["start"], 0, len(sent["text"])))
    le = int(_clamp(end - sent["start"], ls, len(sent["text"])))
    before_phrase = paragraph[start:end]
    baseline = score_wording_candidate(sent["text"], sent["text"], **ctx)

    seen = {before_phrase.strip()}
    scored = []
    for c in raw_cands:
        txt = str(c.get("text") or "").strip()
        if not txt or txt in seen:
            continue
        seen.add(txt)
        after_sent = sent["text"][:ls] + txt + sent["text"][le:]
        sc = score_wording_candidate(sent["text"], after_sent, **ctx)
        scored.append(
            {
                "text": txt,
                "style": str(c.get("style") or "建议"),
                "rationale": str(c.get("rationale") or ""),
                "afterSentence": after_sent,
                "score": sc,
                "delta": sc["total"] - baseline["total"],
            }
        )
    scored.sort(key=lambda x: (x["score"]["total"], x["score"]["fidelity"], x["score"]["directness"]), reverse=True)
    return sent["text"], baseline, scored[:3]


LOCAL_RULES: list[tuple[str, str, re.Pattern[str], Any]] = [
    (
        "BUREAUCRATIC_VERB",
        "官僚冗词",
        re.compile(r"进行([\u4e00-\u9fff]{2,8})的(分析|测量|评估|比较|检验|探讨|表征|统计|验证)"),
        lambda m: [
            {"text": f"{m.group(2)}{m.group(1)}", "style": "精准直陈", "rationale": "直接动词替代“进行……的”"},
            {"text": f"对{m.group(1)}开展{m.group(2)}", "style": "保守微调", "rationale": "保留节奏并去冗词"},
            {"text": f"考察并{m.group(2)}{m.group(1)}", "style": "紧凑学术", "rationale": "强化研究动作"},
        ],
    ),
    (
        "STACKED_HEDGE",
        "叠甲保留词",
        re.compile(r"(?:或许[^。；！？!?\n]{0,4}可能[^。；！？!?\n]{0,8}在一定程度上|可能[^。；！？!?\n]{0,8}在一定程度上|或许[^。；！？!?\n]{0,4}可能)"),
        lambda m: [
            {"text": "可能", "style": "精准直陈", "rationale": "保留单层精准限定"},
            {"text": "在一定条件下", "style": "保守微调", "rationale": "以显式条件替代叠甲"},
            {"text": "初步表明", "style": "紧凑学术", "rationale": "标明阶段证据边界"},
        ],
    ),
    (
        "DEFENSIVE_DISCLAIMER",
        "防御免责/空洞自谦",
        re.compile(r"(?:本文(?:并不?|无意)(?:声称|试图|宣称)[^。；！？!?\n]{2,26}[，,]?(?:这只是?一次粗浅的尝试[，,]?)?(?:只能提供有限参考)?|这只是?一次粗浅的尝试[，,]?(?:只能提供有限参考)?|只能提供有限参考)"),
        lambda m: [
            {"text": "本研究聚焦于当前样本与任务边界内的可核查证据", "style": "精准直陈", "rationale": "正向范围替代否定免责"},
            {"text": "本文基于现有实验条件考察核心效应", "style": "保守微调", "rationale": "平静说明实验条件"},
            {"text": "本研究在既定样本范围内检验核心假设", "style": "紧凑学术", "rationale": "简洁锚定实证边界"},
        ],
    ),
    (
        "COLLOQUIAL_VAGUE_ZH",
        "口语/模糊用词",
        re.compile(r"(想看看|非常明显|很多学者|搞清楚|大大提高|大大降低)"),
        lambda m: {
            "想看看": [{"text": "拟考察", "style": "精准直陈"}, {"text": "旨在检验", "style": "保守微调"}, {"text": "重点评估", "style": "紧凑学术"}],
            "非常明显": [{"text": "较为显著", "style": "精准直陈"}, {"text": "差异明显", "style": "保守微调"}, {"text": "呈显著差异", "style": "紧凑学术"}],
            "很多学者": [{"text": "已有研究", "style": "精准直陈"}, {"text": "多项实证研究", "style": "保守微调"}, {"text": "既往文献", "style": "紧凑学术"}],
            "搞清楚": [{"text": "厘清", "style": "精准直陈"}, {"text": "识别", "style": "保守微调"}, {"text": "界定", "style": "紧凑学术"}],
            "大大提高": [{"text": "显著提升", "style": "精准直陈"}, {"text": "大幅提高", "style": "保守微调"}, {"text": "有效改善", "style": "紧凑学术"}],
            "大大降低": [{"text": "显著降低", "style": "精准直陈"}, {"text": "大幅压降", "style": "保守微调"}, {"text": "有效抑制", "style": "紧凑学术"}],
        }[m.group(1)],
    ),
]


def scan_unit_wording_hunks(
    unit: dict[str, Any],
    *,
    exemplar_profile: dict[str, Any] | None = None,
    whitelist_terms: list[str] | None = None,
    lang: str = "zh",
) -> list[dict[str, Any]]:
    ctx = {"exemplar_profile": exemplar_profile, "whitelist_terms": whitelist_terms, "lang": lang}
    hunks: list[dict[str, Any]] = []
    seq = 1
    for p in unit.get("paragraphs") or []:
        if p.get("isTableBlock"):
            continue
        text = str(p.get("text") or "")
        occ: list[tuple[int, int]] = []
        for code, cat, pat, builder in LOCAL_RULES:
            for m in pat.finditer(text):
                s, e = m.start(), m.end()
                if any(not (e <= os or s >= oe) for os, oe in occ):
                    continue
                sent_text, base, cands = _rank_candidates(text, s, e, builder(m), **ctx)
                if not cands:
                    continue
                occ.append((s, e))
                hunks.append(
                    {
                        "id": f"wd_{unit['id']}_{seq}",
                        "unitId": unit["id"],
                        "paragraphId": p["id"],
                        "matchStart": s,
                        "matchEnd": e,
                        "before": m.group(0),
                        "beforeSentence": sent_text,
                        "baselineScore": base,
                        "category": cat,
                        "code": code,
                        "source": "local",
                        "candidates": cands,
                        "selectedIndex": 0,
                        "status": "pending",
                    }
                )
                seq += 1
    return hunks


def merge_byok_wording_json(
    unit: dict[str, Any],
    raw_response: str | dict[str, Any],
    existing_hunks: list[dict[str, Any]] | None = None,
    *,
    exemplar_profile: dict[str, Any] | None = None,
    whitelist_terms: list[str] | None = None,
    lang: str = "zh",
) -> dict[str, Any]:
    if isinstance(raw_response, dict):
        parsed = raw_response
    else:
        s = str(raw_response or "").strip()
        fm = re.search(r"```(?:json)?\s*([\s\S]*?)```", s, re.I)
        body = fm.group(1).strip() if fm else s
        a, b = body.find("{"), body.rfind("}")
        try:
            parsed = json.loads(body[a : b + 1]) if a >= 0 and b > a else None
        except json.JSONDecodeError:
            parsed = None
    if not isinstance(parsed, dict) or not isinstance(parsed.get("hunks"), list):
        return {"ok": False, "addedCount": 0, "hunks": list(existing_hunks or [])}

    ctx = {"exemplar_profile": exemplar_profile, "whitelist_terms": whitelist_terms, "lang": lang}
    p_by_id = {p["id"]: p for p in unit.get("paragraphs") or []}
    occ_by_p: dict[str, list[tuple[int, int]]] = {}
    llm_hunks: list[dict[str, Any]] = []

    for idx_i, item in enumerate(parsed["hunks"], 1):
        if not isinstance(item, dict):
            continue
        before = str(item.get("before") or "").strip()
        if len(before) < 2:
            continue
        p = p_by_id.get(str(item.get("paragraph_id") or item.get("paragraphId") or ""))
        if not p or before not in p["text"]:
            p = next((x for x in (unit.get("paragraphs") or []) if before in x["text"]), None)
        if not p:
            continue
        s = p["text"].find(before)
        e = s + len(before)
        occ = occ_by_p.setdefault(p["id"], [])
        if any(not (e <= os or s >= oe) for os, oe in occ):
            continue
        sent_text, base, cands = _rank_candidates(p["text"], s, e, item.get("candidates") or [], **ctx)
        if not cands:
            continue
        occ.append((s, e))
        llm_hunks.append(
            {
                "id": f"wd_llm_{unit['id']}_{idx_i}",
                "unitId": unit["id"],
                "paragraphId": p["id"],
                "matchStart": s,
                "matchEnd": e,
                "before": before,
                "beforeSentence": sent_text,
                "baselineScore": base,
                "category": str(item.get("category") or "范文语义精修"),
                "code": "LLM_EXEMPLAR_WORDING",
                "source": "llm",
                "candidates": cands,
                "selectedIndex": 0,
                "status": "pending",
            }
        )

    kept = [
        lh
        for lh in (existing_hunks or [])
        if lh.get("status") == "accepted"
        or not any(not (lh["matchEnd"] <= os or lh["matchStart"] >= oe) for os, oe in occ_by_p.get(lh["paragraphId"], []))
    ]
    return {"ok": True, "addedCount": len(llm_hunks), "hunks": llm_hunks + kept}


def reconstruct_paragraph_from_hunks(base_text: str, hunks_for_para: list[dict[str, Any]]) -> str:
    src = base_text or ""
    accepted = sorted(
        [h for h in (hunks_for_para or []) if h.get("status") == "accepted" and h.get("candidates")],
        key=lambda h: h["matchStart"],
        reverse=True,
    )
    out = src
    last_start = len(src) + 1
    for h in accepted:
        s, e = h["matchStart"], h["matchEnd"]
        sel_idx = int(h.get("selectedIndex", 0))
        if s < 0 or e > len(src) or e > last_start or src[s:e] != h["before"]:
            continue
        if not (0 <= sel_idx < len(h["candidates"])):
            continue
        out = out[:s] + h["candidates"][sel_idx]["text"] + out[e:]
        last_start = s
    return out
