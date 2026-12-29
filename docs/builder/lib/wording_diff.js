/* Pure-browser Quantified Side-by-Side Wording Diff Engine (Zero-Dependency).
 * Combines:
 *   1) Exemplar Paper Reference Corpus (built-in baselines + user-uploaded 1-5 top journal PDF/DOCX/MD)
 *   2) 0-Token Local Instant Wording Scanner (7 academic weakness families -> Top-3 ranked options)
 *   3) BYOK LLM Semantic Top-3 Chapter/Page Refinement grounded in Exemplar Style Profile
 *   4) Transparent 4-Dimension Deterministic Scorer (Fidelity 35% + Directness 25% + Exemplar Precision 25% + Economy 15%)
 *   5) Conflict-safe, reversible base-snapshot paragraph reconstruction + quantitative dashboard metrics
 */
(function (root, factory) {
  const api = factory(root);
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  root.APW = root.APW || {};
  Object.assign(root.APW, api);
})(typeof globalThis !== "undefined" ? globalThis : this, function (root) {
  "use strict";

  const EXEMPLAR_STORAGE_KEY = "apw-exemplar-corpus-v1";

  const BUILTIN_EXEMPLAR_PROFILES = {
    zh_thesis: {
      id: "zh_thesis",
      lang: "zh",
      label: "中文硕博学位论文",
      shortLabel: "中文硕博基线",
      idealLenRange: [22, 46],
      terms: [
        "研究问题", "实证检验", "显著差异", "对照组", "稳健性检验", "边界条件", "样本量",
        "效应量", "异质性", "机制分析", "信效度", "误差率", "统计显著", "因果推断",
        "测量口径", "局限性", "实证结果", "对比分析", "回归模型", "基准模型"
      ],
      verbs: ["考察", "验证", "表明", "比较", "评估", "测量", "识别", "抑制", "降低", "提升", "收窄", "构建", "揭示"],
      anchors: [
        "本研究基于 4 所高校 288 份有效样本，考察分段式写作约束对数字保真度的影响。",
        "对比结果显示，实验组数字误改率为 3.1%，显著低于对照组的 18.4%（p=0.008）。",
        "受限于单学期横断面观测，该约束方案的长期迁移效果仍需后续追踪检验。"
      ],
      docNames: []
    },
    zh_social: {
      id: "zh_social",
      lang: "zh",
      label: "中文社科/经管顶刊",
      shortLabel: "社科经管顶刊",
      idealLenRange: [24, 48],
      terms: [
        "内生性", "工具变量", "双重差分", "稳健性", "异质性", "传导机制", "边际效应",
        "政策冲击", "样本选择偏误", "安慰剂检验", "准自然实验", "因果识别", "资源配置",
        "制度约束", "治理效能", "显著抑制", "显著促进", "结构性变化", "面板数据", "基准回归"
      ],
      verbs: ["识别", "检验", "缓解", "抑制", "促进", "驱动", "刻画", "剖析", "验证", "厘清", "削弱", "强化"],
      anchors: [
        "本文利用准自然实验与双重差分模型，识别信息披露制度对市场定价效率的因果效应。",
        "机制检验表明，该政策主要通过降低信息不对称与强化外部监督两条路径发挥作用。",
        "剔除极端样本并替换核心被解释变量后，基准回归结论依然稳健。"
      ],
      docNames: []
    },
    en_nature: {
      id: "en_nature",
      lang: "en",
      label: "Nature / Science 英文理工",
      shortLabel: "Nature 理工风",
      idealLenRange: [14, 26],
      terms: [
        "cohort", "baseline", "robustness", "mechanism", "tradeoff", "uncertainty",
        "confidence interval", "variance", "effect size", "longitudinal", "empirical",
        "calibration", "sensitivity", "constraint", "fidelity", "distribution", "protocol"
      ],
      verbs: ["demonstrates", "reveals", "reduces", "increases", "isolates", "constrains", "indicates", "modulates", "quantifies", "establishes"],
      anchors: [
        "Staged writing constraints reduced numeric drift from 18.4% to 3.1% across 288 undergraduate drafts (p = 0.008).",
        "Setup time increased by 6 minutes per draft, defining a clear accuracy-overhead tradeoff within this single-term cohort.",
        "Sensitivity analyses across four institutions confirmed that the reduction persisted after controlling for prior experience."
      ],
      docNames: []
    },
    en_cs: {
      id: "en_cs",
      lang: "en",
      label: "计算机 / AI 顶会 (NeurIPS/ACL)",
      shortLabel: "CS / AI 顶会",
      idealLenRange: [13, 25],
      terms: [
        "ablation", "generalization", "latency", "throughput", "benchmark", "baseline",
        "overhead", "pipeline", "deterministic", "verification", "hallucination", "precision",
        "recall", "calibration", "architecture", "inference", "out-of-distribution", "robustness"
      ],
      verbs: ["evaluates", "outperforms", "reduces", "mitigates", "preserves", "enforces", "achieves", "accelerates", "detects", "eliminates"],
      anchors: [
        "Our deterministic verification gate cuts ungrounded numeric edits by 83.2% while adding 6 minutes of initial setup overhead.",
        "Ablation studies show that isolating repair context prevents quality oscillation across multi-round revisions.",
        "All measurements are bounded to the 288-log benchmark and do not assume cross-domain generalization."
      ],
      docNames: []
    }
  };

  const EN_STOP = new Set([
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were", "have", "has", "had",
    "not", "but", "can", "may", "will", "into", "over", "under", "between", "through", "such", "also",
    "than", "more", "most", "some", "many", "each", "both", "these", "those", "their", "there", "which",
    "while", "where", "when", "what", "study", "paper", "using", "based", "used", "about", "after", "before"
  ]);

  const ZH_STOP = new Set([
    "我们", "本文", "研究", "进行", "可以", "通过", "以及", "但是", "然而", "因此", "因为", "所以",
    "如果", "虽然", "主要", "其中", "对于", "关于", "作为", "具有", "一个", "一种", "这些", "那些",
    "不同", "相关", "重要", "情况", "方面", "过程", "问题", "结果", "方法", "数据", "分析", "显示",
    "表明", "需要", "应当", "同时", "此外", "另外", "目前", "现有", "进一步", "一定", "程度", "什么"
  ]);

  const VAGUE_PATTERNS_ZH = /(想看看|搞清楚|非常明显|很明显|特别明显|很多学者|不少学者|越来越|大大提高|大大降低|非常好|挺好|有点|基本解决|大概|差不多|然后就)/g;
  const VAGUE_PATTERNS_EN = /\b(a lot of|lots of|very obvious|pretty much|kind of|sort of|really good|super fast|tons of|get rid of|figure out)\b/gi;
  const PDF_PAGE_RE = /^\[([^\]\n]+),\s*p\.(\d+)\]\s*/i;

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function countSentenceLength(text, lang) {
    const s = String(text || "").trim();
    if (!s) return 0;
    const cjk = (s.match(/[\u4e00-\u9fff]/g) || []).length;
    if (lang === "zh" || cjk >= s.length * 0.25) {
      return s.replace(/\s+/g, "").length;
    }
    return (s.match(/[A-Za-z0-9_-]+/g) || []).length;
  }

  function splitSentencesWithOffsets(text) {
    const src = String(text || "");
    const out = [];
    const re = /[^。！？!?\n]+(?:[。！？!?]+|$)/g;
    let m;
    while ((m = re.exec(src)) !== null) {
      const seg = m[0];
      const trimmed = seg.trim();
      if (!trimmed) continue;
      const lead = seg.indexOf(trimmed);
      out.push({
        text: trimmed,
        start: m.index + lead,
        end: m.index + lead + trimmed.length
      });
    }
    return out.length ? out : [{ text: src, start: 0, end: src.length }];
  }

  function findContainingSentence(paragraphText, matchStart, matchEnd) {
    const sents = splitSentencesWithOffsets(paragraphText);
    for (const s of sents) {
      if (matchStart >= s.start && matchStart < s.end) return s;
    }
    return { text: String(paragraphText || ""), start: 0, end: String(paragraphText || "").length };
  }

  /* ================= 1. Exemplar Paper Reference Corpus Profiler ================= */
  function buildExemplarProfile(docs, opts) {
    const o = opts || {};
    const baseId = o.baseProfileId && BUILTIN_EXEMPLAR_PROFILES[o.baseProfileId]
      ? o.baseProfileId
      : (o.lang === "en" ? "en_nature" : "zh_thesis");
    const base = BUILTIN_EXEMPLAR_PROFILES[baseId];
    const docList = Array.isArray(docs) ? docs.filter((d) => d && String(d.text || "").trim().length >= 40) : [];

    if (!docList.length) {
      return Object.assign({}, base, {
        isCustom: false,
        docCount: 0,
        docNames: []
      });
    }

    const combined = docList.map((d) => String(d.text || "")).join("\n\n");
    const cjkChars = (combined.match(/[\u4e00-\u9fff]/g) || []).length;
    const lang = cjkChars >= combined.length * 0.18 ? "zh" : "en";

    const gatesApi = root.APW && typeof root.APW.gateDraftStyle === "function" ? root.APW : null;
    const allSents = [];
    for (const doc of docList) {
      const paras = String(doc.text || "").split(/\n{2,}/);
      for (const p of paras) {
        const pt = p.trim();
        if (!pt || pt.startsWith("#") || pt.startsWith("|") || /^\[[^\]]+,\s*p\.\d+\]$/.test(pt)) continue;
        for (const s of splitSentencesWithOffsets(pt)) {
          const len = countSentenceLength(s.text, lang);
          if ((lang === "zh" && len >= 16 && len <= 85) || (lang === "en" && len >= 10 && len <= 42)) {
            allSents.push({ text: s.text, len });
          }
        }
      }
    }

    // Extract frequent domain terms & collocations
    const freq = new Map();
    const bump = (tok, w) => {
      const k = String(tok || "").trim();
      if (!k) return;
      freq.set(k, (freq.get(k) || 0) + (w || 1));
    };

    if (lang === "zh") {
      const runs = combined.match(/[\u4e00-\u9fff]{2,8}/g) || [];
      for (const r of runs) {
        if (r.length <= 4 && !ZH_STOP.has(r)) bump(r, 1);
        for (let size = 2; size <= 4; size++) {
          if (r.length < size) continue;
          for (let i = 0; i <= r.length - size; i++) {
            const sub = r.slice(i, i + size);
            if (!ZH_STOP.has(sub)) bump(sub, size >= 3 ? 1.4 : 0.8);
          }
        }
      }
      const enTerms = combined.match(/\b[A-Za-z][A-Za-z0-9-]{2,}\b/g) || [];
      for (const t of enTerms) {
        const low = t.toLowerCase();
        if (!EN_STOP.has(low)) bump(t, 1.2);
      }
    } else {
      const words = (combined.match(/\b[A-Za-z][A-Za-z-]{3,}\b/g) || []).map((w) => w.toLowerCase());
      for (let i = 0; i < words.length; i++) {
        if (!EN_STOP.has(words[i])) bump(words[i], 1);
        if (i + 1 < words.length && !EN_STOP.has(words[i]) && !EN_STOP.has(words[i + 1])) {
          bump(`${words[i]} ${words[i + 1]}`, 1.5);
        }
      }
    }

    const topTerms = Array.from(freq.entries())
      .filter(([, count]) => count >= 2)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 48)
      .map(([tok]) => tok);

    const mergedTerms = Array.from(new Set([...topTerms, ...base.terms])).slice(0, 64);

    // Median sentence length target range
    const sortedLens = allSents.map((s) => s.len).sort((a, b) => a - b);
    const medianLen = sortedLens.length ? sortedLens[Math.floor(sortedLens.length / 2)] : (lang === "zh" ? 34 : 20);
    const idealLenRange = lang === "zh"
      ? [Math.max(16, Math.round(medianLen * 0.68)), Math.min(62, Math.round(medianLen * 1.38))]
      : [Math.max(10, Math.round(medianLen * 0.68)), Math.min(34, Math.round(medianLen * 1.38))];

    // Pick 5-6 clean, dense representative exemplar anchor sentences
    const topTermSet = new Set(topTerms.slice(0, 25).map((t) => t.toLowerCase()));
    const scoredAnchors = allSents.map((s) => {
      let score = 0;
      if (s.len >= idealLenRange[0] && s.len <= idealLenRange[1]) score += 3;
      if (/\d+(?:\.\d+)?%?/.test(s.text)) score += 2;
      const low = s.text.toLowerCase();
      for (const t of topTermSet) {
        if (low.includes(t)) score += 1;
      }
      if (gatesApi) {
        const g = gatesApi.gateDraftStyle(s.text, { mode: "polish" });
        if (g.blocker_count > 0) score -= 10;
        if (g.warn_count > 0) score -= 3;
      }
      return { text: s.text, score };
    });
    const anchors = [];
    const seenAnchors = new Set();
    for (const item of scoredAnchors.sort((a, b) => b.score - a.score)) {
      if (anchors.length >= 6) break;
      if (item.score < 1 || seenAnchors.has(item.text)) continue;
      seenAnchors.add(item.text);
      anchors.push(item.text);
    }

    const docNames = docList.map((d) => String(d.name || "范文").trim());
    return {
      id: `custom_${docNames.length}`,
      lang,
      isCustom: true,
      docCount: docNames.length,
      docNames,
      label: lang === "zh" ? `自定义范文库（${docNames.length} 篇）` : `Custom Exemplar Corpus (${docNames.length})`,
      shortLabel: lang === "zh" ? `自定义范文 (${docNames.length} 篇)` : `Custom (${docNames.length})`,
      idealLenRange,
      medianLen,
      terms: mergedTerms,
      verbs: base.verbs.slice(),
      anchors: anchors.length ? anchors : base.anchors.slice()
    };
  }

  function saveExemplarProfile(profile) {
    try {
      if (typeof localStorage !== "undefined" && profile) {
        localStorage.setItem(EXEMPLAR_STORAGE_KEY, JSON.stringify(profile));
      }
    } catch (e) {}
  }

  function loadExemplarProfile(lang) {
    try {
      if (typeof localStorage !== "undefined") {
        const raw = localStorage.getItem(EXEMPLAR_STORAGE_KEY);
        if (raw) {
          const parsed = JSON.parse(raw);
          if (parsed && Array.isArray(parsed.terms) && Array.isArray(parsed.idealLenRange)) {
            return parsed;
          }
        }
      }
    } catch (e) {}
    return Object.assign({}, BUILTIN_EXEMPLAR_PROFILES[lang === "en" ? "en_nature" : "zh_thesis"], {
      isCustom: false,
      docCount: 0,
      docNames: []
    });
  }

  /* ================= 2. Chapter / Page Pagination ================= */
  function paginateManuscript(report, mode, opts) {
    const o = opts || {};
    const m = mode === "page" ? "page" : "chapter";
    const nonBody = (root.APW && root.APW.NON_BODY_ROLES) || new Set(["toc", "references", "acknowledgements", "appendix"]);
    const tree = report && report.tree ? report.tree : { h1Nodes: [], paragraphs: [] };
    const bodyH1s = (tree.h1Nodes || []).filter((h) => !nonBody.has(h.canonicalRole));
    const h1TitleById = new Map((tree.h1Nodes || []).map((h) => [h.id, h.title]));
    const bodyParas = (tree.paragraphs || []).filter((p) => !nonBody.has(p.canonicalRole));

    if (m === "chapter") {
      const chapters = bodyH1s.length ? bodyH1s : (tree.h1Nodes || []);
      const units = chapters.map((h1, idx) => {
        const paras = bodyParas.filter((p) => p.h1Id === h1.id);
        return {
          id: `ch_${h1.id}`,
          index: idx,
          mode: "chapter",
          h1Id: h1.id,
          label: h1.title,
          shortLabel: `第 ${idx + 1} 章`,
          paragraphs: paras,
          charCount: paras.reduce((s, p) => s + (p.charCount || 0), 0)
        };
      });
      units.forEach((u) => { u.total = units.length; });
      return units;
    }

    // Page mode: honor [file.pdf, p.X] markers if present on >= 2 paragraphs
    const pdfAnchored = bodyParas.filter((p) => PDF_PAGE_RE.test(p.text));
    if (pdfAnchored.length >= 2) {
      const pageGroups = [];
      let curPage = null;
      for (const p of bodyParas) {
        const pm = PDF_PAGE_RE.exec(p.text);
        if (pm) {
          const pKey = `${pm[1]}#p${pm[2]}`;
          if (!curPage || curPage.key !== pKey) {
            curPage = { key: pKey, pageNo: pm[2], file: pm[1], paragraphs: [] };
            pageGroups.push(curPage);
          }
        } else if (!curPage) {
          curPage = { key: "p1", pageNo: "1", file: "", paragraphs: [] };
          pageGroups.push(curPage);
        }
        curPage.paragraphs.push(p);
      }
      const units = pageGroups.map((pg, idx) => {
        const firstH1 = pg.paragraphs[0] ? h1TitleById.get(pg.paragraphs[0].h1Id) || "" : "";
        return {
          id: `pg_${idx + 1}`,
          index: idx,
          total: pageGroups.length,
          mode: "page",
          h1Id: pg.paragraphs[0] ? pg.paragraphs[0].h1Id : "",
          label: `第 ${pg.pageNo} 页${firstH1 ? " · " + firstH1 : ""}`,
          shortLabel: `P.${pg.pageNo}`,
          paragraphs: pg.paragraphs,
          charCount: pg.paragraphs.reduce((s, p) => s + (p.charCount || 0), 0)
        };
      });
      return units;
    }

    // Standard academic A4 page chunking (~900 CJK chars or ~380 EN words per page)
    const targetBudget = Number(o.charsPerPage || 900);
    const pages = [];
    let cur = [];
    let curChars = 0;

    for (const p of bodyParas) {
      const w = Math.max(40, p.charCount || p.text.length);
      if (cur.length > 0 && curChars + w > targetBudget) {
        pages.push(cur);
        cur = [];
        curChars = 0;
      }
      cur.push(p);
      curChars += w;
    }
    if (cur.length) pages.push(cur);

    return pages.map((paras, idx) => {
      const firstH1 = paras[0] ? h1TitleById.get(paras[0].h1Id) || "" : "";
      return {
        id: `pg_${idx + 1}`,
        index: idx,
        total: pages.length,
        mode: "page",
        h1Id: paras[0] ? paras[0].h1Id : "",
        label: `第 ${idx + 1} 页${firstH1 ? " · " + firstH1 : ""}`,
        shortLabel: `第 ${idx + 1} 页`,
        paragraphs: paras,
        charCount: paras.reduce((s, p) => s + (p.charCount || 0), 0)
      };
    });
  }

  /* ================= 3. Deterministic 4-Dimension Quantitative Scorer ================= */
  function fallbackNumericCitationLock(oldText, newText) {
    if (root.APW && typeof root.APW.verifyNumericAndCitationLock === "function") {
      return root.APW.verifyNumericAndCitationLock(oldText, newText);
    }
    const nums = (s) => new Set((String(s || "").match(/(?<![A-Za-z0-9_])\d+(?:\.\d+)?(?![A-Za-z0-9_])/g) || []).filter((v) => v.includes(".") || (Number(v) > 3 && !(Number(v) >= 1900 && Number(v) <= 2099))));
    const a = nums(oldText);
    const b = nums(newText);
    const missingNumbers = Array.from(a).filter((x) => !b.has(x));
    const addedNumbers = Array.from(b).filter((x) => !a.has(x));
    return { locked: !missingNumbers.length && !addedNumbers.length, missingNumbers, addedNumbers, missingCitations: [] };
  }

  function scoreWordingCandidate(beforeSentence, afterSentence, ctx) {
    const c = ctx || {};
    const before = String(beforeSentence || "").trim();
    const after = String(afterSentence || "").trim();
    const lang = c.lang || ((before.match(/[\u4e00-\u9fff]/g) || []).length >= before.length * 0.2 ? "zh" : "en");
    const profile = c.exemplarProfile || BUILTIN_EXEMPLAR_PROFILES[lang === "en" ? "en_nature" : "zh_thesis"];
    const whitelist = Array.isArray(c.whitelistTerms) ? c.whitelistTerms : [];

    // 1) Fidelity (35%): Hard Numeric & Citation Lock
    const lock = fallbackNumericCitationLock(before, after);
    let fidelity = 100;
    if (!lock.locked) {
      fidelity = clamp(
        100 - lock.missingNumbers.length * 42 - lock.addedNumbers.length * 36 - lock.missingCitations.length * 46,
        8,
        85
      );
    }

    // 2) Directness & Anti-Slop / Anti-Defensive (25%)
    const gatesApi = root.APW && typeof root.APW.gateDraftStyle === "function" ? root.APW : null;
    let directness = 78;
    let slopCleared = 0;
    let hedgeStripped = false;
    if (gatesApi) {
      const gBefore = gatesApi.gateDraftStyle(before, { mode: "polish" });
      const gAfter = gatesApi.gateDraftStyle(after, { mode: "polish", sourceText: before });
      const bIssues = (gBefore.blocker_count || 0) * 2 + (gBefore.warn_count || 0);
      const aBlockers = (gAfter.findings || []).filter((f) => f.severity === "BLOCKER" && f.code !== "NUMBER_DROPPED_OR_ALTERED").length;
      const aWarns = (gAfter.findings || []).filter((f) => f.severity === "WARN").length;
      hedgeStripped = (gAfter.findings || []).some((f) => f.code === "HEDGE_STRIPPING_RISK");
      const aIssues = aBlockers * 2 + aWarns;
      slopCleared = Math.max(0, bIssues - aIssues);
      directness = clamp(
        76 + slopCleared * 11 - aBlockers * 20 - aWarns * 8 - (hedgeStripped ? 18 : 0),
        20,
        100
      );
    }

    // 3) Exemplar & Domain Precision (25%)
    VAGUE_PATTERNS_ZH.lastIndex = 0;
    VAGUE_PATTERNS_EN.lastIndex = 0;
    const vagueBefore = (before.match(VAGUE_PATTERNS_ZH) || []).length + (before.match(VAGUE_PATTERNS_EN) || []).length;
    const vagueAfter = (after.match(VAGUE_PATTERNS_ZH) || []).length + (after.match(VAGUE_PATTERNS_EN) || []).length;
    const vagueFixed = Math.max(0, vagueBefore - vagueAfter);

    const lowAfter = after.toLowerCase();
    const vocabPool = Array.from(new Set([...(profile.terms || []), ...(profile.verbs || []), ...whitelist.slice(0, 60)]));
    let vocabHits = 0;
    for (const term of vocabPool) {
      const t = String(term || "").trim().toLowerCase();
      if (t.length >= 2 && lowAfter.includes(t)) vocabHits++;
    }

    const lenAfter = countSentenceLength(after, lang);
    const [minIdeal, maxIdeal] = profile.idealLenRange || (lang === "zh" ? [22, 46] : [14, 26]);
    const inIdealRange = lenAfter >= minIdeal && lenAfter <= maxIdeal;
    const distToRange = inIdealRange ? 0 : (lenAfter < minIdeal ? minIdeal - lenAfter : lenAfter - maxIdeal);
    const rhythmBonus = inIdealRange ? 10 : Math.max(-10, 8 - distToRange * 0.6);

    const precision = clamp(
      Math.round(66 + vagueFixed * 12 - vagueAfter * 14 + Math.min(18, vocabHits * 4.5) + rhythmBonus),
      20,
      100
    );

    // 4) Information Economy & Compression (15%)
    const charsBefore = before.replace(/\s+/g, "").length;
    const charsAfter = after.replace(/\s+/g, "").length;
    const charDelta = charsAfter - charsBefore;
    const compRatio = charsBefore > 0 ? (charsBefore - charsAfter) / charsBefore : 0;

    let economy = 78;
    if (before === after) {
      economy = 74;
    } else if (compRatio >= 0.06 && compRatio <= 0.36) {
      economy = Math.round(86 + Math.min(14, compRatio * 45));
    } else if (compRatio >= 0 && compRatio < 0.06) {
      economy = Math.round(78 + compRatio * 120);
    } else if (compRatio > 0.36 && compRatio <= 0.60) {
      economy = Math.round(92 - (compRatio - 0.36) * 60);
    } else if (compRatio > 0.60) {
      economy = 58;
    } else {
      // Expansion (negative compression)
      economy = clamp(Math.round(76 + compRatio * 75), 40, 76);
    }

    let total = Math.round(0.35 * fidelity + 0.25 * directness + 0.25 * precision + 0.15 * economy);
    if (!lock.locked) {
      total = Math.min(total, 54);
    }

    return {
      total: clamp(total, 0, 100),
      fidelity: Math.round(fidelity),
      directness: Math.round(directness),
      precision: Math.round(precision),
      economy: Math.round(economy),
      charDelta,
      compressionPct: charsBefore > 0 ? Math.round(compRatio * 100) : 0,
      slopCleared,
      vagueFixed,
      vocabHits,
      hedgeStripped,
      lockOk: lock.locked,
      lock
    };
  }

  /* ================= 4. Layer 1: 0-Token Academic Wording Rules (Top-3 Per Match) ================= */
  const LOCAL_WORDING_RULES = [
    {
      code: "BUREAUCRATIC_VERB",
      categoryZh: "官僚冗词",
      categoryEn: "Wordy Nominalization",
      re: /进行([\u4e00-\u9fff]{2,8})的(分析|测量|评估|比较|检验|探讨|表征|统计|验证)/g,
      reasonZh: "把冗长的“进行……的动作”转为直接学术动词",
      reasonEn: "Convert bureaucratic nominalization to a direct technical verb",
      candidates: (m) => [
        { text: `${m[2]}${m[1]}`, style: "精准直陈", rationale: "直接动词替代“进行……的”" },
        { text: `对${m[1]}开展${m[2]}`, style: "保守微调", rationale: "保留动宾节奏并去除“进行”" },
        { text: `考察并${m[2]}${m[1]}`, style: "紧凑学术", rationale: "强化研究动作指向" }
      ]
    },
    {
      code: "BUREAUCRATIC_VERB_EN",
      categoryZh: "英文冗词动宾",
      categoryEn: "Wordy Nominalization",
      re: /\b(?:conduct|perform|carry out)\s+an?\s+(analysis|evaluation|assessment|comparison|investigation|measurement)\s+of\b/gi,
      reasonZh: "用单一强动词替代冗长的动宾短语",
      reasonEn: "Replace wordy light-verb phrase with a direct academic verb",
      candidates: (m) => {
        const noun = m[1].toLowerCase();
        const direct = {
          analysis: ["analyze", "examine", "evaluate"],
          evaluation: ["evaluate", "assess", "benchmark"],
          assessment: ["assess", "evaluate", "quantify"],
          comparison: ["compare", "contrast", "benchmark"],
          investigation: ["investigate", "examine", "test"],
          measurement: ["measure", "quantify", "record"]
        }[noun] || ["examine", "evaluate", "analyze"];
        return [
          { text: direct[0], style: "Direct", rationale: "Single precise academic verb" },
          { text: direct[1], style: "Conservative", rationale: "Formal analytical equivalent" },
          { text: direct[2], style: "Compact", rationale: "High-density empirical verb" }
        ];
      }
    },
    {
      code: "STACKED_HEDGE",
      categoryZh: "叠甲保留词",
      categoryEn: "Stacked Hedging",
      re: /(?:或许[^。；！？!?\n]{0,4}可能[^。；！？!?\n]{0,8}在一定程度上|可能[^。；！？!?\n]{0,8}在一定程度上|或许[^。；！？!?\n]{0,4}可能|可能[^。；！？!?\n]{0,4}或许)/g,
      reasonZh: "合并多层叠加保留词，只保留一层与证据匹配的精准限定",
      reasonEn: "Collapse stacked hedges into a single calibrated qualifier",
      candidates: () => [
        { text: "可能", style: "精准直陈", rationale: "保留单层科学限定，删去重复叠甲" },
        { text: "在一定条件下", style: "保守微调", rationale: "以显式条件替代模糊叠词" },
        { text: "初步表明", style: "紧凑学术", rationale: "标明阶段性证据边界" }
      ]
    },
    {
      code: "STACKED_HEDGE_EN",
      categoryZh: "英文叠甲词",
      categoryEn: "Stacked Hedging",
      re: /\b(?:may|might|could)\s+(?:potentially|possibly)\s+(suggest|indicate|imply|reduce|improve|show)\b/gi,
      reasonZh: "去除双重情态叠甲，保留单一准确限定",
      reasonEn: "Collapse double hedging into one calibrated verb",
      candidates: (m) => [
        { text: `may ${m[1].toLowerCase()}`, style: "Direct", rationale: "Single calibrated epistemic modal" },
        { text: `tentatively ${m[1].toLowerCase()}s`, style: "Conservative", rationale: "Explicitly signals bounded confidence" },
        { text: `can ${m[1].toLowerCase()}`, style: "Compact", rationale: "Concise capability framing" }
      ]
    },
    {
      code: "DEFENSIVE_DISCLAIMER",
      categoryZh: "防御免责/空洞自谦",
      categoryEn: "Defensive Disclaimer",
      re: /(?:本文(?:并不?|无意)(?:声称|试图|宣称)[^。；！？!?\n]{2,26}[，,]?(?:这只是?一次粗浅的尝试[，,]?)?(?:只能提供有限参考)?|这只是?一次粗浅的尝试[，,]?(?:只能提供有限参考)?|只能提供有限参考|恳请读者批评指正|抛砖引玉)/g,
      reasonZh: "删去预判否定免责与空洞谦辞，直接交代正向研究范围",
      reasonEn: "Replace pre-emptive disclaimer with positive scope",
      candidates: () => [
        { text: "本研究聚焦于当前样本与任务边界内的可核查证据", style: "精准直陈", rationale: "以正向研究范围替代否定叠甲" },
        { text: "本文基于现有实验条件考察核心效应", style: "保守微调", rationale: "平静说明限定条件，不贬低工作" },
        { text: "本研究在既定样本范围内检验核心假设", style: "紧凑学术", rationale: "简洁锚定实证边界" }
      ]
    },
    {
      code: "DEFENSIVE_DISCLAIMER_EN",
      categoryZh: "英文防御免责",
      categoryEn: "Defensive Disclaimer",
      re: /\b(?:this paper does not claim to [^.]{4,45}and humbly attempts? to explore|this paper does not claim to [^.]{4,45}|humbly attempts? to explore)\b/gi,
      reasonZh: "用正向研究目标替代否定免责与自谦",
      reasonEn: "State positive research scope directly without hollow apology",
      candidates: () => [
        { text: "this study examines", style: "Direct", rationale: "Direct active research statement" },
        { text: "this study evaluates within the observed cohort", style: "Conservative", rationale: "Positive scope with explicit boundary" },
        { text: "we test", style: "Compact", rationale: "Concise Nature-style active opening" }
      ]
    },
    {
      code: "AI_SLOP_OPENING",
      categoryZh: "AI 模板套话",
      categoryEn: "AI Cliché / Boilerplate",
      re: /(?:在当今[\u4e00-\u9fff]{0,14}(?:飞速发展|日新月异)的背景下[，,]?|随着相关研究的不断深入[，,]?|值得注意的是[，,]?|综上所述[，,]?总而言之[，,]?)/g,
      reasonZh: "删去零信息量的模板起手或重复总结词",
      reasonEn: "Remove boilerplate filler opening",
      candidates: () => [
        { text: "具体而言，", style: "精准直陈", rationale: "紧贴下文具体事实展开" },
        { text: "进一步地，", style: "保守微调", rationale: "自然承接前文论证脉络" },
        { text: "实证表明，", style: "紧凑学术", rationale: "直入核心观察与证据" }
      ]
    },
    {
      code: "AI_SLOP_EN",
      categoryZh: "英文 AI 模板词",
      categoryEn: "AI Cliché",
      re: /\b(?:delve into|plays a (?:pivotal|crucial) role in|in the rapidly evolving landscape of|it is worth noting that)\b/gi,
      reasonZh: "替换高频 LLM 套话为直白精准的学术表达",
      reasonEn: "Replace high-frequency LLM cliché with concrete academic phrasing",
      candidates: (m) => {
        const low = m[0].toLowerCase();
        if (low.includes("delve")) {
          return [
            { text: "examine", style: "Direct", rationale: "Standard academic verb" },
            { text: "analyze", style: "Conservative", rationale: "Analytical register" },
            { text: "investigate", style: "Compact", rationale: "Empirical inquiry verb" }
          ];
        }
        if (low.includes("role")) {
          return [
            { text: "shapes", style: "Direct", rationale: "Direct causal/structural verb" },
            { text: "contributes substantially to", style: "Conservative", rationale: "Measured academic phrasing" },
            { text: "drives", style: "Compact", rationale: "Concise high-impact verb" }
          ];
        }
        return [
          { text: "notably,", style: "Direct", rationale: "Concise transition without fluff" },
          { text: "specifically,", style: "Conservative", rationale: "Signals concrete detail" },
          { text: "in this setting,", style: "Compact", rationale: "Anchors contextual scope" }
        ];
      }
    },
    {
      code: "OVERCLAIM_ZH",
      categoryZh: "越界绝对化表述",
      categoryEn: "Unsupported Overclaim",
      re: /(?:彻底解决了?所有[\u4e00-\u9fff]{0,12}(?:问题|难题)|在所有任务上全面领先|全面领先|填补了[\u4e00-\u9fff]{0,8}空白)/g,
      reasonZh: "收窄无证据支撑的绝对化夸大，对齐实证边界",
      reasonEn: "Calibrate absolute overclaim to empirical evidence",
      candidates: () => [
        { text: "显著降低了当前实验场景中的核心误差", style: "精准直陈", rationale: "严格限定于实测场景与指标" },
        { text: "在既有测试基准上较对照组表现出优势", style: "保守微调", rationale: "明确比较基准与适用范围" },
        { text: "为该具体问题提供了可核查的实证改进", style: "紧凑学术", rationale: "克制陈述可复现贡献" }
      ]
    },
    {
      code: "OVERCLAIM_EN",
      categoryZh: "英文越界夸大",
      categoryEn: "Unsupported Overclaim",
      re: /\b(?:completely solves all [^.]{2,32}|outperforms all existing [^.]{2,26})\b/gi,
      reasonZh: "收窄绝对化宣称，写明实测对比条件",
      reasonEn: "Narrow absolute overclaim to verified benchmark scope",
      candidates: () => [
        { text: "reduces errors across the evaluated benchmark", style: "Direct", rationale: "Bounded to verified benchmark" },
        { text: "improves upon the tested baseline under current conditions", style: "Conservative", rationale: "Explicit baseline comparison" },
        { text: "lowers error rates in this cohort", style: "Compact", rationale: "Concise scoped claim" }
      ]
    },
    {
      code: "COLLOQUIAL_VAGUE_ZH",
      categoryZh: "口语/模糊用词",
      categoryEn: "Colloquial / Vague Wording",
      re: /(想看看|非常明显|很明显|很多学者|不少学者|越来越(?:多|高|大)|搞清楚|大大提高|大大降低)/g,
      reasonZh: "将口语或模糊形容词替换为规范学术用语",
      reasonEn: "Replace colloquial or vague wording with precise academic phrasing",
      candidates: (m) => {
        const map = {
          "想看看": ["拟考察", "旨在检验", "重点评估"],
          "非常明显": ["较为显著", "差异明显", "呈显著差异"],
          "很明显": ["较为显著", "清晰可见", "呈显著趋势"],
          "很多学者": ["已有研究", "多项实证研究", "既往文献"],
          "不少学者": ["已有研究", "多项文献", "既有研究"],
          "搞清楚": ["厘清", "识别", "界定"],
          "大大提高": ["显著提升", "大幅提高", "有效改善"],
          "大大降低": ["显著降低", "大幅压降", "有效抑制"]
        };
        const hit = map[m[1]] || (m[1].startsWith("越来越") ? ["持续增长的", "日益凸显的", "呈上升趋势的"] : ["显著变化", "明显改善", "有效提升"]);
        return [
          { text: hit[0], style: "精准直陈", rationale: "标准学术书面表达" },
          { text: hit[1], style: "保守微调", rationale: "中性稳健替代词" },
          { text: hit[2], style: "紧凑学术", rationale: "高密度期刊表达" }
        ];
      }
    },
    {
      code: "COINED_JARGON_ZH",
      categoryZh: "疑似堆砌黑话",
      categoryEn: "Abstract Jargon Stack",
      re: /[“「]?(?:多维|全息|动态|立体|全域|智慧|跨界|生态|协同|高阶)(?:[\u4e00-\u9fff]{1,6})(?:范式|生态|矩阵|引擎|赋能|底座|闭环|耦合机制|框架体系)[”」]?/g,
      reasonZh: "将空泛拼装大词替换为可核查的具体方法描述",
      reasonEn: "Replace abstract stacked jargon with concrete method wording",
      candidates: () => [
        { text: "分段式约束流程", style: "精准直陈", rationale: "直指可复现的具体操作机制" },
        { text: "结构化写作约束框架", style: "保守微调", rationale: "保留框架含义同时去除空泛修饰" },
        { text: "显式规则核查方案", style: "紧凑学术", rationale: "聚焦可验证核心要素" }
      ]
    }
  ];

  function rankCandidatesForHunk(paragraphText, matchStart, matchEnd, rawCandidates, ctx) {
    const sent = findContainingSentence(paragraphText, matchStart, matchEnd);
    const localStart = clamp(matchStart - sent.start, 0, sent.text.length);
    const localEnd = clamp(matchEnd - sent.start, localStart, sent.text.length);
    const beforePhrase = paragraphText.slice(matchStart, matchEnd);
    const baseline = scoreWordingCandidate(sent.text, sent.text, ctx);

    const seen = new Set([beforePhrase.trim()]);
    const scored = [];
    for (const cand of rawCandidates || []) {
      const txt = String(cand && cand.text !== undefined ? cand.text : "").trim();
      if (!txt || seen.has(txt)) continue;
      seen.add(txt);
      const afterSentence = sent.text.slice(0, localStart) + txt + sent.text.slice(localEnd);
      const sc = scoreWordingCandidate(sent.text, afterSentence, ctx);
      scored.push({
        text: txt,
        style: String(cand.style || "建议"),
        rationale: String(cand.rationale || ""),
        afterSentence,
        score: sc,
        delta: sc.total - baseline.total
      });
    }

    // Strict descending sort by total quantitative score (then fidelity, then directness)
    scored.sort((a, b) =>
      b.score.total - a.score.total ||
      b.score.fidelity - a.score.fidelity ||
      b.score.directness - a.score.directness
    );

    return {
      beforeSentence: sent.text,
      baselineScore: baseline,
      candidates: scored.slice(0, 3)
    };
  }

  function scanUnitWordingHunks(unit, opts) {
    const o = opts || {};
    const lang = o.lang === "en" ? "en" : "zh";
    const profile = o.exemplarProfile || loadExemplarProfile(lang);
    const whitelist = o.whitelistTerms || [];
    const whitelistLower = new Set(whitelist.map((t) => String(t).toLowerCase()));
    const ctx = { exemplarProfile: profile, whitelistTerms: whitelist, lang };
    const hunks = [];
    let seq = 1;

    for (const p of (unit && unit.paragraphs) || []) {
      if (p.isTableBlock) continue;
      const text = String(p.text || "");
      const occupied = [];

      const overlaps = (s, e) => occupied.some(([os, oe]) => !(e <= os || s >= oe));

      for (const rule of LOCAL_WORDING_RULES) {
        rule.re.lastIndex = 0;
        let m;
        while ((m = rule.re.exec(text)) !== null) {
          const matchStart = m.index;
          const matchEnd = m.index + m[0].length;
          if (overlaps(matchStart, matchEnd)) continue;
          // Respect bibliography whitelist for coined jargon
          if (rule.code === "COINED_JARGON_ZH") {
            const stripped = m[0].replace(/[“”「」]/g, "");
            if (whitelistLower.has(stripped.toLowerCase())) continue;
          }

          const rawCands = rule.candidates(m);
          const ranked = rankCandidatesForHunk(text, matchStart, matchEnd, rawCands, ctx);
          if (!ranked.candidates.length) continue;

          occupied.push([matchStart, matchEnd]);
          hunks.push({
            id: `wd_${unit.id}_${seq++}`,
            unitId: unit.id,
            paragraphId: p.id,
            matchStart,
            matchEnd,
            before: m[0],
            beforeSentence: ranked.beforeSentence,
            baselineScore: ranked.baselineScore,
            category: lang === "en" ? rule.categoryEn : rule.categoryZh,
            code: rule.code,
            reason: lang === "en" ? rule.reasonEn : rule.reasonZh,
            source: "local",
            candidates: ranked.candidates,
            selectedIndex: 0,
            status: "pending"
          });
        }
      }
    }

    // Sort hunks by paragraph order, then matchStart ascending
    const pOrder = new Map(((unit && unit.paragraphs) || []).map((p, idx) => [p.id, idx]));
    hunks.sort((a, b) => (pOrder.get(a.paragraphId) - pOrder.get(b.paragraphId)) || (a.matchStart - b.matchStart));
    return hunks;
  }

  /* ================= 5. Layer 2: BYOK LLM Semantic Top-3 Grounded in Exemplar Corpus ================= */
  function buildByokUnitWordingMessages(unit, opts) {
    const o = opts || {};
    const lang = o.lang === "en" ? "en" : "zh";
    const isZh = lang !== "en";
    const profile = o.exemplarProfile || loadExemplarProfile(lang);
    const paras = ((unit && unit.paragraphs) || []).filter((p) => !p.isTableBlock);

    const exemplarBlock = isZh
      ? [
          `【目标范文风格基线：${profile.label}】`,
          `- 理想句长区间：${profile.idealLenRange[0]}–${profile.idealLenRange[1]} 字`,
          `- 范文高频学术动词：${(profile.verbs || []).slice(0, 12).join("、")}`,
          `- 范文领域核心术语/搭配：${(profile.terms || []).slice(0, 22).join("、")}`,
          `- 高密度范文示范锚句：\n${(profile.anchors || []).slice(0, 4).map((a, i) => `  ${i + 1}. ${a}`).join("\n")}`
        ].join("\n")
      : [
          `[Target Exemplar Style Baseline: ${profile.label}]`,
          `- Target sentence length: ${profile.idealLenRange[0]}-${profile.idealLenRange[1]} words`,
          `- Preferred academic verbs: ${(profile.verbs || []).slice(0, 12).join(", ")}`,
          `- Exemplar domain collocations: ${(profile.terms || []).slice(0, 22).join(", ")}`,
          `- Exemplar anchor sentences:\n${(profile.anchors || []).slice(0, 4).map((a, i) => `  ${i + 1}. ${a}`).join("\n")}`
        ].join("\n");

    const system = isZh
      ? "你是顶刊级学术论文逐句用词精修专家。任务：对照下方「目标范文风格基线」，找出当前章/页中真正影响学术表达精度、逻辑流畅度或带有 AI 腔/防御腔/弱动词的片段（每页精选 4–12 处最具价值的修改，不要为了凑数改写原本已非常规范的句子），并为每一处提供恰好 3 个不同侧重的候选替换：\n" +
        "- 候选 1（style: \"范文直陈\"）：最贴近目标范文语域、精准直陈；\n" +
        "- 候选 2（style: \"保守微调\"）：最小改动保留原句节奏；\n" +
        "- 候选 3（style: \"紧凑高密\"）：压缩冗词、提高信息密度。\n" +
        "硬性底线：\n" +
        "1) `before` 必须是原文中逐字精确出现的连续子串（短语或单句）；\n" +
        "2) 严禁改动原句中的任何数字、单位、样本量、统计值或引文编号；严禁删除必要的单层科学限定词；\n" +
        "3) 严格只输出合法 JSON（不要输出解释散文），Schema：{\"hunks\":[{\"paragraph_id\":\"p_1\",\"before\":\"原文精确片段\",\"category\":\"精准动词|范文搭配|句式压缩|去防御直陈|术语规范\",\"reason\":\"15字内诊断\",\"candidates\":[{\"text\":\"...\",\"style\":\"范文直陈\",\"rationale\":\"...\"},{\"text\":\"...\",\"style\":\"保守微调\",\"rationale\":\"...\"},{\"text\":\"...\",\"style\":\"紧凑高密\",\"rationale\":\"...\"}]}]}"
      : "You are a top-journal academic wording editor. Grounded in the Target Exemplar Style Baseline below, identify 4-12 highest-impact phrasing/sentence improvements in this unit (never rewrite already crisp sentences just to pad edits) and provide exactly 3 ranked alternatives per edit:\n" +
        "- Candidate 1 (style: \"Exemplar Direct\"): closest to target journal register;\n" +
        "- Candidate 2 (style: \"Conservative\"): minimal perturbation;\n" +
        "- Candidate 3 (style: \"Compact\"): tightest information density.\n" +
        "Hard rules: (1) `before` MUST be an exact verbatim substring of the paragraph; (2) NEVER alter numbers, units, statistics, or citations; (3) Return STRICT valid JSON only with schema {\"hunks\":[{\"paragraph_id\":\"p_1\",\"before\":\"...\",\"category\":\"...\",\"reason\":\"...\",\"candidates\":[{\"text\":\"...\",\"style\":\"...\",\"rationale\":\"...\"}]}]}.";

    const docBody = paras.map((p) => `[${p.id}]\n${p.text}`).join("\n\n");
    const user = `${exemplarBlock}\n\n---\n\n【待精修单元：${unit.label}】\n\n${docBody}`;

    return {
      system,
      user,
      messages: [
        { role: "system", content: system },
        { role: "user", content: user }
      ],
      zeroKeyPrompt: `${system}\n\n---\n\n${user}`,
      estTokens: Math.ceil((system.length + user.length) / 3)
    };
  }

  function extractJsonPayload(raw) {
    if (typeof raw === "object" && raw !== null) return raw;
    const s = String(raw || "").trim();
    const fenced = /```(?:json)?\s*([\s\S]*?)```/i.exec(s);
    const body = fenced ? fenced[1].trim() : s;
    const a = body.indexOf("{");
    const b = body.lastIndexOf("}");
    if (a < 0 || b <= a) return null;
    try {
      return JSON.parse(body.slice(a, b + 1));
    } catch (e) {
      return null;
    }
  }

  function mergeByokWordingJson(unit, rawResponse, existingHunks, opts) {
    const o = opts || {};
    const lang = o.lang === "en" ? "en" : "zh";
    const profile = o.exemplarProfile || loadExemplarProfile(lang);
    const whitelist = o.whitelistTerms || [];
    const ctx = { exemplarProfile: profile, whitelistTerms: whitelist, lang };

    const parsed = extractJsonPayload(rawResponse);
    if (!parsed || !Array.isArray(parsed.hunks)) {
      return { ok: false, hunks: existingHunks || [], addedCount: 0, error: "未能解析模型返回的 Top-3 用词 JSON。" };
    }

    const pById = new Map(((unit && unit.paragraphs) || []).map((p) => [p.id, p]));
    const llmHunks = [];
    const occupiedByPara = new Map();
    let seq = 1;

    for (const item of parsed.hunks) {
      if (!item || typeof item !== "object") continue;
      const before = String(item.before || "").trim();
      if (before.length < 2) continue;

      let p = pById.get(String(item.paragraph_id || item.paragraphId || ""));
      if (!p || !p.text.includes(before)) {
        // Fallback: find exact substring in any paragraph of this unit
        p = ((unit && unit.paragraphs) || []).find((x) => String(x.text || "").includes(before));
      }
      if (!p) continue;

      const idx = p.text.indexOf(before);
      if (idx < 0) continue;
      const end = idx + before.length;
      const occ = occupiedByPara.get(p.id) || [];
      if (occ.some(([s, e]) => !(end <= s || idx >= e))) continue;

      const rawCands = Array.isArray(item.candidates) ? item.candidates : [];
      const ranked = rankCandidatesForHunk(p.text, idx, end, rawCands, ctx);
      if (!ranked.candidates.length) continue;

      occ.push([idx, end]);
      occupiedByPara.set(p.id, occ);
      llmHunks.push({
        id: `wd_llm_${unit.id}_${seq++}`,
        unitId: unit.id,
        paragraphId: p.id,
        matchStart: idx,
        matchEnd: end,
        before,
        beforeSentence: ranked.beforeSentence,
        baselineScore: ranked.baselineScore,
        category: String(item.category || (lang === "en" ? "Exemplar Wording" : "范文语义精修")),
        code: "LLM_EXEMPLAR_WORDING",
        reason: String(item.reason || (lang === "en" ? "Context-aware wording upgrade" : "结合上下文与范文风格优化用词")),
        source: "llm",
        candidates: ranked.candidates,
        selectedIndex: 0,
        status: "pending"
      });
    }

    // Keep non-overlapping local hunks (prefer LLM hunks when overlapping)
    const keptLocal = (existingHunks || []).filter((lh) => {
      if (lh.status === "accepted") return true;
      const occ = occupiedByPara.get(lh.paragraphId) || [];
      return !occ.some(([s, e]) => !(lh.matchEnd <= s || lh.matchStart >= e));
    });

    const merged = [...llmHunks, ...keptLocal];
    const pOrder = new Map(((unit && unit.paragraphs) || []).map((p, idx) => [p.id, idx]));
    merged.sort((a, b) => (pOrder.get(a.paragraphId) - pOrder.get(b.paragraphId)) || (a.matchStart - b.matchStart));

    return {
      ok: true,
      addedCount: llmHunks.length,
      hunks: merged
    };
  }

  /* ================= 6. Non-Destructive Multi-Hunk Reconstruction & Metrics ================= */
  function reconstructParagraphFromHunks(baseText, hunksForPara) {
    const src = String(baseText || "");
    const accepted = (hunksForPara || [])
      .filter((h) => h.status === "accepted" && h.candidates && h.candidates[h.selectedIndex])
      .slice()
      .sort((a, b) => b.matchStart - a.matchStart); // Right-to-left prevents any index shift

    let out = src;
    let lastStart = Infinity;
    for (const h of accepted) {
      if (h.matchStart < 0 || h.matchEnd > src.length || h.matchEnd > lastStart) continue;
      if (src.slice(h.matchStart, h.matchEnd) !== h.before) continue;
      const rep = h.candidates[h.selectedIndex].text;
      out = out.slice(0, h.matchStart) + rep + out.slice(h.matchEnd);
      lastStart = h.matchStart;
    }
    return out;
  }

  function computeUnitMetrics(unit, hunks) {
    const list = Array.isArray(hunks) ? hunks : [];
    const totalHunks = list.length;
    const accepted = list.filter((h) => h.status === "accepted");
    const rejected = list.filter((h) => h.status === "rejected");
    const pending = list.filter((h) => h.status === "pending");

    const beforeChars = ((unit && unit.paragraphs) || []).reduce((s, p) => s + String(p.text || "").replace(/\s+/g, "").length, 0);
    let netCharDelta = 0;
    let lockHealthyCount = 0;
    let beforeSum = 0;
    let currentSum = 0;
    let projectedSum = 0;

    for (const h of list) {
      const base = (h.baselineScore && h.baselineScore.total) || 72;
      const sel = h.candidates && h.candidates[h.selectedIndex];
      const top = h.candidates && h.candidates[0];
      beforeSum += base;
      projectedSum += top ? top.score.total : base;
      if (h.status === "accepted" && sel) {
        currentSum += sel.score.total;
        netCharDelta += sel.text.replace(/\s+/g, "").length - h.before.replace(/\s+/g, "").length;
        if (sel.score.lockOk) lockHealthyCount++;
      } else {
        currentSum += base;
      }
    }

    const beforeScore = totalHunks ? Math.round(beforeSum / totalHunks) : 95;
    const currentScore = totalHunks ? Math.round(currentSum / totalHunks) : 95;
    const projectedScore = totalHunks ? Math.round(projectedSum / totalHunks) : 95;
    const decided = accepted.length + rejected.length;

    return {
      totalHunks,
      acceptedCount: accepted.length,
      rejectedCount: rejected.length,
      pendingCount: pending.length,
      reviewProgressPct: totalHunks ? Math.round((decided / totalHunks) * 100) : 100,
      beforeScore,
      currentScore,
      projectedScore,
      scoreDelta: currentScore - beforeScore,
      beforeChars,
      currentChars: Math.max(0, beforeChars + netCharDelta),
      netCharDelta,
      compressionPct: beforeChars > 0 ? Number(((-netCharDelta / beforeChars) * 100).toFixed(1)) : 0,
      lockHealthyPct: accepted.length ? Math.round((lockHealthyCount / accepted.length) * 100) : 100
    };
  }

  return {
    BUILTIN_EXEMPLAR_PROFILES,
    buildExemplarProfile,
    saveExemplarProfile,
    loadExemplarProfile,
    paginateManuscript,
    scoreWordingCandidate,
    scanUnitWordingHunks,
    buildByokUnitWordingMessages,
    mergeByokWordingJson,
    reconstructParagraphFromHunks,
    computeUnitMetrics
  };
});
