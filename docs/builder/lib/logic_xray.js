/* Pure-browser Logic X-Ray & Word-Level Diff Engine (Zero-Dependency).
 * Hybrid Zero-Training Architecture:
 *   Layer 1 (0-Token Local): Document H1->H2->H3->Paragraph AST + 4 explainable diagnostic axes
 *     1) Stage alignment & evidence hollowness
 *     2) Suspected fabricated / air-dropped undefined terms (with .bib/.ris whitelist grounding)
 *     3) Adjacent paragraph transition breaks
 *     4) Cross-level parallel enumeration / heading granularity mismatch
 *   Visualization: Bounded explainable y = x deviation curve (HiDPI Canvas, zero <svg>).
 *   Layer 2 (BYOK Optional): Low-token structured JSON refinement + single-point targeted rewrite
 *     with word-level red/green LCS Diff, numeric/citation lock, and incremental evidence backfill.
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

  const CANONICAL_ROLES = [
    { role: "toc", order: -2, idealX: 0.0, re: /^(?:目\s*录|图表目录|插图清单|附表清单|符号说明|主要符号表|缩略词表|table\s+of\s+contents|contents|list\s+of\s+(?:figures|tables)|nomenclature)$/i },
    { role: "abstract", order: 0, idealX: 0.06, re: /^(?:中文摘要|英文摘要|摘要|内容提要|abstract)$/i },
    { role: "introduction", order: 1, idealX: 0.14, re: /(?:引言|绪论|导论|导言|研究背景|问题提出|\bintroduction\b|\bbackground\b)/i },
    { role: "related_work", order: 2, idealX: 0.28, re: /(?:文献综述|相关研究|相关工作|研究综述|理论基础|研究现状|\bliterature\s+review\b|\brelated\s+work\b)/i },
    { role: "methods", order: 3, idealX: 0.46, re: /(?:材料与方法|研究方法|数据与方法|实验设计|研究设计|模型构建|方法论|方法|\bmethods?\b|\bmethodology\b|\bmaterials?\s+and\s+methods?\b)/i },
    { role: "results", order: 4, idealX: 0.66, re: /(?:研究结果|实验结果|实证结果|实证分析|数据分析|结果与分析|仿真实验|案例分析|结果|\bresults?\b|\bfindings?\b)/i },
    { role: "discussion", order: 5, idealX: 0.83, re: /(?:讨论与限制|讨论与局限|讨论|局限性|\bdiscussion\b|\blimitations?\b)/i },
    { role: "conclusion", order: 6, idealX: 0.94, re: /(?:结论与展望|研究结论|总结与展望|结论|结语|总结|\bconclusions?\b)/i },
    { role: "references", order: 7, idealX: 0.98, re: /(?:参考文献|引用文献|\breferences?\b|\bbibliography\b)/i },
    { role: "acknowledgements", order: 8, idealX: 0.99, re: /(?:致\s*谢|鸣谢|后记|攻读[\u4e00-\u9fff]{0,6}(?:期间|学位)[\u4e00-\u9fff]{0,8}成果|发表论文|个人简历|\backnowledgements?\b|\backnowledgments?\b)/i },
    { role: "appendix", order: 9, idealX: 0.99, re: /^(?:附\s*录|\bappendix\b|\bappendices\b|\bsupplementary\b)/i }
  ];

  const NON_BODY_ROLES = new Set(["toc", "references", "acknowledgements", "appendix"]);

  const COMMON_ACRONYMS = new Set([
    "API", "AI", "LLM", "LLMS", "NLP", "GPU", "CPU", "TPU", "RAM", "CSV", "PDF", "XML", "JSON",
    "HTML", "CSS", "DOI", "URL", "URI", "HTTP", "HTTPS", "IEEE", "APA", "MLA", "ANOVA", "MANOVA",
    "RMSE", "MSE", "MAE", "AUC", "ROC", "PCA", "SVM", "CNN", "RNN", "LSTM", "GRU", "BERT", "GPT",
    "RAG", "SQL", "NOSQL", "SD", "SE", "CI", "OR", "HR", "RR", "IQR", "BMI", "DNA", "RNA", "PCR",
    "MRI", "FMRI", "CT", "EEG", "ECG", "GDPR", "IRB", "RCT", "WHO", "OECD", "GDP", "GNP", "CPI",
    "ESG", "CO2", "GHG", "PM2", "IMRAD", "MECE", "HITL", "BYOK", "LCS", "UTF", "SHA", "ZIP",
    "DOCX", "RIS", "BIB", "OCR", "CDN", "DOM", "SSE", "CSRF", "XSS", "REST", "SDK", "CLI", "IDE",
    "UI", "UX", "UUID", "ISO", "IEC", "UNESCO", "UN", "EU", "US", "USA", "UK", "CN", "RMB", "USD",
    "CNY", "STEM", "MOOC", "KPI", "ROI", "SaaS", "B2B", "B2C", "NLP", "CV", "RL", "RLHF", "SFT",
    "DPO", "LORA", "VLM", "MLLM", "OCR", "ASR", "TTS", "TBD", "TODO", "NA", "NS", "DF", "F1", "BLEU",
    "ROUGE", "METEOR", "BERTScore", "MMLU", "GSM8K", "MATH", "DID", "IV", "OLS", "GLS", "FE", "RE",
    "GMM", "VAR", "ARIMA", "SEM", "CFA", "EFA", "IRT", "HLM", "MCMC", "MAP", "MLE", "KL", "JS"
  ]);

  const ZH_STOP_BIGRAMS = new Set([
    "我们", "本文", "研究", "进行", "可以", "通过", "以及", "但是", "然而", "因此", "因为", "所以",
    "如果", "虽然", "主要", "其中", "对于", "关于", "作为", "具有", "一个", "一种", "这些", "那些",
    "不同", "相关", "重要", "情况", "方面", "过程", "问题", "结果", "方法", "数据", "分析", "显示",
    "表明", "需要", "应当", "同时", "此外", "另外", "目前", "现有", "进一步", "一定", "程度"
  ]);

  const EN_STOP_WORDS = new Set([
    "the", "and", "for", "that", "this", "with", "from", "are", "was", "were", "have", "has", "had",
    "not", "but", "can", "may", "will", "into", "over", "under", "between", "through", "such", "also",
    "than", "more", "most", "some", "many", "each", "both", "these", "those", "their", "there", "which",
    "while", "where", "when", "what", "study", "paper", "results", "data", "using", "based", "used"
  ]);

  const PLACEHOLDER_RE = /\[(?:待补|待作者确认|待确认|TBD|TODO|AUTHOR CONFIRMATION REQUIRED)[^\]\n]*\]/gi;
  const CITATION_RE = /(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|\([A-Z][A-Za-z-]+(?:\s+et\s+al\.?)?(?:,\s*|\s+)(?:19|20)\d{2}[a-z]?\)|\\cite[a-z]*\{[^}]+\}|10\.\d{4,9}\/[-._;()/:A-Za-z0-9]+)/g;
  const NUMBER_EVIDENCE_RE = /(?<![A-Za-z0-9_])(?:\d+(?:\.\d+)?\s*(?:%|个百分点|ms|s|Hz|kg|km|年|天|小时|分钟|人|份|例|组|条|项)|(?:n|N|p|SD|SE|R2|R²|F|t|χ2)\s*[=<>≤≥]\s*\d+(?:\.\d+)?|\d+\.\d+)(?![A-Za-z0-9_])/g;

  const PREMATURE_CONCLUSION_RE =
    /(综上所述|总而言之|由此充分证明|彻底解决了?所有|全面领先|显著优于所有|填补了[\u4e00-\u9fff]{0,8}空白|必将颠覆|完美解决了|proves beyond doubt|completely solves all|outperforms all existing|definitively establishes that|revolutionizes the entire)/gi;

  const AI_COINED_ZH_RE =
    /(?:多维|全息|动态|立体|全域|智慧|非线性|跨界|生态|协同|深度|自适应|元宇宙|量子化|泛在|超融合|数字孪生|高阶|全景)(?:[\u4e00-\u9fff]{1,6})(?:范式|生态|矩阵|引擎|赋能|底座|闭环|耦合机制|框架体系|治理架构|跃升|中枢|图谱)/g;

  const AI_COINED_EN_RE =
    /\b(?:hyper|meta|omni|multi|cross|neuro|quantum|synergistic|holistic|paradigmatic)[-\s](?:[a-z]+[-\s]){1,3}(?:paradigm|ecosystem|matrix|engine|synergy|nexus|architecture|substrate)\b/gi;

  const QUOTED_ZH_TERM_RE = /[“「]([\u4e00-\u9fff]{4,12})[”」]/g;
  const NOVEL_ACRONYM_RE = /\b([A-Z]{3,7})\b/g;

  const BRIDGE_START_RE =
    /^(?:因此|因而|所以|由此|基于上述|在此基础上|针对上述|针对这一|针对该|为此|然而|但是|不过|相比之下|与之相比|进一步|此外|同时|相反|具体而言|具体来说|换言之|上述|该|这一|这种|这表明|这说明|据此|随之|进而|除了|与前文|回到|接续|综上|总结而言|however|therefore|thus|consequently|building on|to address|in contrast|by contrast|furthermore|moreover|specifically|in particular|this suggests|these findings|accordingly|similarly|nevertheless|nonetheless|given this|despite this|alongside|following)/i;

  const MECHANICAL_STARTER_RE =
    /^(此外|另外|值得注意的是|同时|需要注意的是|另一方面|总而言之|综上所述|furthermore|moreover|notably|it is worth noting|in addition|additionally)[，,：:\s]/i;

  const PROCESS_HEADING_RE =
    /(?:写作思路|和前文衔接|与前文衔接|逻辑过渡|本节目的|段落安排|待补充章节|writing plan|how this links|transition notes)/i;

  const FACET_PATTERNS = {
    cause: /(?:因为|由于|源于|源自|归因于|缺乏|缺少|不足|导致|造成|引发|制约|受限于|根源在于|due to|because|caused by|lack of|stemming from|driven by|insufficient)/i,
    action: /(?:应当|应该|需要|建议|通过|采用|建立|构建|完善|优化|加强|推行|部署|引入|实施|制定|提升|改造|should|must|recommend|implement|adopt|establish|optimize|deploy|enforce)/i,
    metric: /(?:\d+(?:\.\d+)?\s*(?:%|个百分点|ms|分钟|分|人|例|倍)|(?:p|SD|SE|n|N)\s*[=<>]|表现为|呈现|达到|均值|均分|误差率|准确率|误改率|observed|reached|scored|achieved|decreased by|increased by)/i,
    definition: /(?:是指|指的是|定义为|指代|包括|涵盖|属于|概念上|refers to|is defined as|consists of|encompasses)/i
  };

  const SAMPLE_XRAY_MANUSCRIPT = {
    zh:
      "# 面向高校写作课堂的分段式提示约束效果研究\n\n" +
      "## 1 引言\n" +
      "高校本科生在使用大语言模型改写论文时，常出现关键数字漂移与语气失真。综上所述，本文彻底解决了所有学术写作中的幻觉问题，并在所有任务上全面领先，填补了国内研究空白。\n\n" +
      "本研究引入了一套“全息生态协同赋能范式”与自研的 ZQXF 协议，用来统一管理写作质量。\n\n" +
      "## 2 研究方法\n" +
      "### 2.1 样本与实验流程\n" +
      "我们招募了 4 所高校共 n=288 名本科生，随机均分为实验组（144 人）与对照组（144 人）。两组完成相同的学术改写任务，并在提交前记录数字误改率与修改耗时。\n\n" +
      "食堂早餐窗口在秋季学期新增了两种全麦面包套餐，使排队时长出现季节性波动。\n\n" +
      "### 2.2 影响质量的关键因素（罗列层级混排示例）\n" +
      "- 一是由于学生缺乏系统核对训练，导致直接复制模型输出；\n" +
      "- 二是实验组平均分为 81.7 分（SD=7.9），数字误改率降至 3.1%（p=0.008）；\n" +
      "- 三是学校应当立即完善课程大纲并部署自动化查重接口。\n\n" +
      "## 3 研究结果\n" +
      "### 3.1 写作思路与前文衔接\n" +
      "本文并不声称能解决所有学术写作问题，这只是一次粗浅的尝试，只能提供有限参考。总体来看，分段式约束或许可能在一定程度上带来某种积极变化，具体对比表格与稳健性检验数据 [待补：跨学科稳健性检验 CSV 指标]。\n\n" +
      "## 4 讨论与结论\n" +
      "实验组首次准备耗时增加约 6 分钟，提示教学部署需平衡准备成本与准确度收益。受限于单学期横断面观察，长期迁移效果仍需后续追踪。",
    en:
      "# Effect of Staged Writing Constraints on Undergraduate Manuscript Revision\n\n" +
      "## 1 Introduction\n" +
      "Undergraduate students revising drafts with large language models frequently encounter numeric drift. In conclusion, our method completely solves all academic hallucination issues and outperforms all existing workflows.\n\n" +
      "To unify prose rigor, we introduce a hyper-synergistic cognitive paradigm together with the ZQXF protocol.\n\n" +
      "## 2 Methods\n" +
      "### 2.1 Sample and Experimental Design\n" +
      "We recruited n=288 undergraduates across 4 universities and assigned them equally to treatment (144) and control (144) cohorts. Both cohorts revised identical empirical abstracts while logging numeric error rates.\n\n" +
      "Campus dining halls introduced two seasonal pastry counters during autumn, shifting morning queue wait times.\n\n" +
      "### 2.2 Key Quality Dimensions\n" +
      "- First, because students lack verification habits, unedited generations enter drafts;\n" +
      "- Second, the treatment cohort scored 81.7 (SD=7.9) with 3.1% numeric drift (p=0.008);\n" +
      "- Third, universities should mandate rubric training and deploy automated check plugins.\n\n" +
      "## 3 Results\n" +
      "### 3.1 Writing Plan and Transition Notes\n" +
      "This paper does not claim to solve every problem and humbly attempts to explore staged scaffolds. The approach may potentially suggest positive shifts, while cross-discipline robustness metrics remain [TBD: cross-discipline CSV robustness results].\n\n" +
      "## 4 Discussion and Conclusion\n" +
      "Initial setup time increased by 6 minutes in the treatment cohort, indicating a clear speed-accuracy tradeoff within this single-term study."
  };

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function inferCanonicalRole(title) {
    const clean = String(title || "")
      .replace(/^(?:第[一二三四五六七八九十\d]+[章节部分]|[\d]+(?:\.[\d]+)*|[一二三四五六七八九十]+[、.．])[　\s、.:：-]*/, "")
      .trim();
    for (const spec of CANONICAL_ROLES) {
      if (spec.re.test(clean)) return spec;
    }
    return { role: "other", order: -1, idealX: null };
  }

  function detectHeadingLine(rawLine) {
    const line = String(rawLine || "").trim();
    if (!line || line.length > 96) return null;
    // Markdown headings
    const md = /^(#{1,4})\s+(.+?)\s*#*$/.exec(line);
    if (md) {
      return { rawLevel: md[1].length, title: md[2].trim(), style: "md" };
    }
    // Ignore Table-of-Contents entries with dot leaders or trailing page numbers
    if (/(?:\.{2,}|…+|·{2,}|\t)\s*[ivxlcdm\d]*\s*$/i.test(line) || /\s{2,}\d{1,4}\s*$/.test(line) || /^(?:第[一二三四五六七八九十\d]+[章节]|\d+(?:\.\d+)*)[\s　]+.+\s+\d{1,4}$/.test(line)) {
      return null;
    }
    // Plain Chinese chapter/section styles
    if (/^第[一二三四五六七八九十\d]+章[\s　.:：]+/.test(line)) {
      return { rawLevel: 1, title: line, style: "plain" };
    }
    if (/^第[一二三四五六七八九十\d]+节[\s　.:：]+/.test(line)) {
      return { rawLevel: 2, title: line, style: "plain" };
    }
    // Numeric hierarchy: 1.1.1 -> L3, 1.1 -> L2, 1 引言 -> L1 (short line without ending period)
    if (!/[。；;!?！？]$/.test(line)) {
      if (/^\d+\.\d+\.\d+[\s　.:：]+.{2,50}$/.test(line)) return { rawLevel: 3, title: line, style: "num" };
      if (/^\d+\.\d+[\s　.:：]+.{2,50}$/.test(line)) return { rawLevel: 2, title: line, style: "num" };
      if (/^(?:[1-9]|1[0-2])[\s　、.]+[\u4e00-\u9fffA-Za-z].{1,42}$/.test(line) && !/[,，]/.test(line)) {
        return { rawLevel: 1, title: line, style: "num" };
      }
      if (/^[一二三四五六七八九十]+[、.．][\s　]*.{2,36}$/.test(line) && !/[,，]/.test(line)) {
        return { rawLevel: 1, title: line, style: "zh_num" };
      }
      if (/^（[一二三四五六七八九十]+）.{2,36}$/.test(line) && !/[,，]/.test(line)) {
        return { rawLevel: 2, title: line, style: "zh_sub" };
      }
      // Standalone canonical section heading (e.g. "引言" or "Methods")
      if (line.length <= 24 && inferCanonicalRole(line).role !== "other") {
        return { rawLevel: 1, title: line, style: "canonical" };
      }
    }
    return null;
  }

  function parseDocumentTree(text) {
    const rawText = String(text || "");
    const lines = rawText.split(/\r?\n/);

    // Pass 1: inspect Markdown heading levels to see if a single top H1 is the paper title
    const mdHeadings = [];
    let inFence = false;
    for (let i = 0; i < lines.length; i++) {
      const t = lines[i].trim();
      if (/^(`{3,}|~{3,})/.test(t)) { inFence = !inFence; continue; }
      if (inFence) continue;
      const h = detectHeadingLine(t);
      if (h) mdHeadings.push({ lineIdx: i, ...h });
    }

    const mdL1s = mdHeadings.filter((h) => h.style === "md" && h.rawLevel === 1);
    const mdL2s = mdHeadings.filter((h) => h.style === "md" && h.rawLevel === 2);
    let docTitle = "";
    let titleLineIdx = -1;
    let shiftMd = 0;

    if (mdL1s.length === 1 && mdL1s[0].lineIdx <= 4 && mdL2s.length >= 1 && inferCanonicalRole(mdL1s[0].title).role === "other") {
      docTitle = mdL1s[0].title;
      titleLineIdx = mdL1s[0].lineIdx;
      shiftMd = 1; // ## becomes L1 chapter, ### becomes L2 section, #### becomes L3 subsection
    }

    const h1Nodes = [];
    const allNodes = [];
    const paragraphs = [];
    let curH1 = null;
    let curH2 = null;
    let curH3 = null;

    function ensureDefaultH1(lineIdx) {
      if (curH1) return curH1;
      curH1 = {
        id: "h1_1",
        level: 1,
        title: docTitle || "正文草稿",
        canonicalRole: "other",
        canonicalOrder: -1,
        startLine: lineIdx,
        endLine: lineIdx,
        parentId: null,
        children: [],
        paragraphs: []
      };
      h1Nodes.push(curH1);
      allNodes.push(curH1);
      return curH1;
    }

    let bufLines = [];
    let bufStart = -1;

    function flushParagraph(endLineIdx) {
      if (!bufLines.length) return;
      const joined = bufLines.join("\n").trim();
      if (!joined) {
        bufLines = [];
        bufStart = -1;
        return;
      }
      const parent = curH3 || curH2 || ensureDefaultH1(bufStart);
      const pIdx = paragraphs.length + 1;
      const nonEmptyLines = bufLines.map((l) => l.trim()).filter(Boolean);
      const isTableBlock = nonEmptyLines.length >= 2 && nonEmptyLines.every((l) => l.includes("|"));
      const isListBlock = nonEmptyLines.length >= 2 && nonEmptyLines.every((l) => /^(?:[-*•]\s+|\d+[.)、]\s+|（[一二三四五六七八九十\d]+）|\(\d+\)\s*)/.test(l));
      const pNode = {
        id: `p_${pIdx}`,
        index: pIdx - 1,
        level: 4,
        title: joined.replace(/\s+/g, " ").slice(0, 34) + (joined.length > 34 ? "…" : ""),
        text: joined,
        startLine: bufStart,
        endLine: endLineIdx,
        parentId: parent.id,
        h1Id: (curH1 && curH1.id) || parent.id,
        h2Id: curH2 ? curH2.id : null,
        h3Id: curH3 ? curH3.id : null,
        canonicalRole: (curH1 && curH1.canonicalRole) || "other",
        charCount: joined.replace(/\s+/g, "").length,
        isTableBlock,
        isListBlock,
        hasNumbers: NUMBER_EVIDENCE_RE.test(joined),
        hasCitation: CITATION_RE.test(joined),
        placeholderCount: (joined.match(PLACEHOLDER_RE) || []).length
      };
      NUMBER_EVIDENCE_RE.lastIndex = 0;
      CITATION_RE.lastIndex = 0;
      PLACEHOLDER_RE.lastIndex = 0;

      paragraphs.push(pNode);
      allNodes.push(pNode);
      parent.paragraphs.push(pNode);
      if (curH1) curH1.endLine = Math.max(curH1.endLine, endLineIdx);
      if (curH2) curH2.endLine = Math.max(curH2.endLine, endLineIdx);
      if (curH3) curH3.endLine = Math.max(curH3.endLine, endLineIdx);

      bufLines = [];
      bufStart = -1;
    }

    inFence = false;
    for (let i = 0; i < lines.length; i++) {
      const raw = lines[i];
      const trimmed = raw.trim();
      if (i === titleLineIdx) continue;
      if (/^(`{3,}|~{3,})/.test(trimmed)) {
        flushParagraph(i - 1);
        inFence = !inFence;
        continue;
      }
      if (inFence) continue;
      if (!trimmed) {
        flushParagraph(i - 1);
        continue;
      }

      const h = detectHeadingLine(trimmed);
      if (h) {
        flushParagraph(i - 1);
        let effLevel = h.rawLevel;
        if (h.style === "md" && shiftMd > 0) effLevel = Math.max(1, h.rawLevel - shiftMd);
        effLevel = clamp(effLevel, 1, 3);
        const roleSpec = inferCanonicalRole(h.title);

        if (effLevel === 1) {
          curH1 = {
            id: `h1_${h1Nodes.length + 1}`,
            level: 1,
            title: h.title,
            canonicalRole: roleSpec.role,
            canonicalOrder: roleSpec.order,
            startLine: i,
            endLine: i,
            parentId: null,
            children: [],
            paragraphs: []
          };
          curH2 = null;
          curH3 = null;
          h1Nodes.push(curH1);
          allNodes.push(curH1);
        } else if (effLevel === 2) {
          const p1 = ensureDefaultH1(i);
          curH2 = {
            id: `${p1.id}_h2_${p1.children.length + 1}`,
            level: 2,
            title: h.title,
            canonicalRole: roleSpec.role !== "other" ? roleSpec.role : p1.canonicalRole,
            canonicalOrder: roleSpec.order >= 0 ? roleSpec.order : p1.canonicalOrder,
            startLine: i,
            endLine: i,
            parentId: p1.id,
            h1Id: p1.id,
            children: [],
            paragraphs: []
          };
          curH3 = null;
          p1.children.push(curH2);
          allNodes.push(curH2);
        } else {
          const p1 = ensureDefaultH1(i);
          const p2 = curH2 || p1;
          curH3 = {
            id: `${p2.id}_h3_${p2.children.length + 1}`,
            level: 3,
            title: h.title,
            canonicalRole: roleSpec.role !== "other" ? roleSpec.role : p2.canonicalRole,
            canonicalOrder: roleSpec.order >= 0 ? roleSpec.order : p2.canonicalOrder,
            startLine: i,
            endLine: i,
            parentId: p2.id,
            h1Id: p1.id,
            h2Id: curH2 ? curH2.id : null,
            children: [],
            paragraphs: []
          };
          p2.children.push(curH3);
          allNodes.push(curH3);
        }
        continue;
      }

      if (bufStart < 0) bufStart = i;
      bufLines.push(raw);
    }
    flushParagraph(lines.length - 1);

    // Compute normalized narrative positions x in [0.06, 0.94]
    const totalChars = Math.max(1, paragraphs.reduce((s, p) => s + Math.max(20, p.charCount), 0));
    let acc = 0;
    paragraphs.forEach((p, idx) => {
      const w = Math.max(20, p.charCount);
      const mid = (acc + w / 2) / totalChars;
      acc += w;
      p.x = paragraphs.length === 1 ? 0.5 : clamp(0.06 + mid * 0.88, 0.06, 0.94);
      p.seq = idx;
    });

    function assignStructuralX(node) {
      const descParas = collectDescendantParagraphs(node);
      if (descParas.length) {
        node.x = descParas.reduce((s, p) => s + p.x, 0) / descParas.length;
        node.charCount = descParas.reduce((s, p) => s + p.charCount, 0);
      } else {
        node.x = 0.5;
        node.charCount = 0;
      }
      for (const ch of node.children || []) assignStructuralX(ch);
    }
    h1Nodes.forEach(assignStructuralX);

    return {
      docTitle,
      lines,
      h1Nodes,
      allNodes,
      paragraphs,
      totalChars
    };
  }

  function collectDescendantParagraphs(node) {
    if (!node) return [];
    if (node.level === 4) return [node];
    const out = (node.paragraphs || []).slice();
    for (const ch of node.children || []) {
      out.push(...collectDescendantParagraphs(ch));
    }
    return out;
  }

  function splitSentences(text) {
    return String(text || "")
      .replace(/\s+/g, " ")
      .split(/(?<=[。！？!?；;.]\s*|\.\s+)/)
      .map((s) => s.trim())
      .filter((s) => s.length >= 4);
  }

  function extractContentTokens(text) {
    const s = String(text || "");
    const set = new Set();
    // Latin technical words & numbers
    const en = s.match(/[A-Za-z][A-Za-z0-9_-]{2,}|\d+(?:\.\d+)?%?/g) || [];
    for (const w of en) {
      const low = w.toLowerCase();
      if (!EN_STOP_WORDS.has(low)) set.add(low);
    }
    // Chinese 2-grams inside continuous CJK runs
    const zhRuns = s.match(/[\u4e00-\u9fff]{2,}/g) || [];
    for (const run of zhRuns) {
      for (let i = 0; i < run.length - 1; i++) {
        const bg = run.slice(i, i + 2);
        if (!ZH_STOP_BIGRAMS.has(bg)) set.add(bg);
      }
    }
    return set;
  }

  function tokenOverlapDice(setA, setB) {
    if (!setA.size || !setB.size) return 0;
    let inter = 0;
    for (const tok of setA) {
      if (setB.has(tok)) inter++;
    }
    return (2 * inter) / (setA.size + setB.size);
  }

  function extractParallelItems(pNode) {
    const text = pNode.text;
    if (pNode.isListBlock) {
      const items = text
        .split(/\r?\n/)
        .map((l) => l.trim().replace(/^(?:[-*•]\s+|\d+[.)、]\s+|（[一二三四五六七八九十\d]+）|\(\d+\)\s*)/, "").trim())
        .filter((l) => l.length >= 4);
      if (items.length >= 3) return { kind: "list_block", items };
    }
    // Inline markers: 首先...其次...最后 / 第一...第二...第三 / 一是...二是...三是
    const inlineGroups = [
      /(?:首先|第一|一是|其一|First(?:ly)?)[，,：:\s]([^；;。\n]{4,140})[；;。\n]\s*(?:其次|第二|二是|其二|Second(?:ly)?)[，,：:\s]([^；;。\n]{4,140})[；;。\n]\s*(?:最后|再次|第三|三是|其三|Third(?:ly)?|Finally)[，,：:\s]([^；;。\n]{4,140})/i
    ];
    for (const re of inlineGroups) {
      const m = re.exec(text);
      if (m) return { kind: "inline_enum", items: [m[1].trim(), m[2].trim(), m[3].trim()] };
    }
    // Semicolon parallel clauses (3+ substantial clauses)
    const semi = text.split(/[；;]/).map((s) => s.trim()).filter((s) => s.length >= 8);
    if (semi.length >= 3 && semi.length <= 7) {
      return { kind: "semicolon_series", items: semi };
    }
    return null;
  }

  function classifyItemFacet(itemText) {
    const s = String(itemText || "");
    if (FACET_PATTERNS.action.test(s)) return "action";
    if (FACET_PATTERNS.metric.test(s)) return "metric";
    if (FACET_PATTERNS.cause.test(s)) return "cause";
    if (FACET_PATTERNS.definition.test(s)) return "definition";
    return "descriptive";
  }

  function facetLabel(facet, lang) {
    const zh = { cause: "原因/归因", action: "对策/建议", metric: "数据/现象指标", definition: "概念定义", descriptive: "一般陈述" };
    const en = { cause: "Cause", action: "Recommendation", metric: "Empirical Metric", definition: "Definition", descriptive: "Description" };
    return (lang === "en" ? en : zh)[facet] || facet;
  }

  function isTermWhitelisted(term, whitelistSet) {
    if (!term) return false;
    const low = String(term).trim().toLowerCase();
    if (!low) return false;
    if (whitelistSet.has(low) || whitelistSet.has(term)) return true;
    for (const w of whitelistSet) {
      if (w.length >= 4 && (low.includes(w) || w.includes(low))) return true;
    }
    return false;
  }

  function isTermDefinedInText(term, fullText) {
    const escaped = term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const defRe = new RegExp(
      `(?:${escaped}[”」"'\\s]{0,3}(?:是指|指的是|定义为|简称|即|记为|is defined as|refers to|stands for)|(?:简称|称为|定义为|defined as|referred to as|known as)[^。；;\\n]{0,16}${escaped}|\\(${escaped}\\)|（${escaped}）)`,
      "i"
    );
    return defRe.test(fullText);
  }

  function countOccurrences(needle, fullText) {
    const escaped = needle.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const m = fullText.match(new RegExp(escaped, "g"));
    return m ? m.length : 0;
  }

  function hasAdjacentCitation(term, pText) {
    const idx = pText.indexOf(term);
    if (idx < 0) return false;
    const win = pText.slice(Math.max(0, idx - 12), Math.min(pText.length, idx + term.length + 34));
    CITATION_RE.lastIndex = 0;
    return CITATION_RE.test(win);
  }

  function extractSelfReferenceTerms(tree) {
    const terms = new Set();
    for (const h1 of tree.h1Nodes || []) {
      if (h1.canonicalRole !== "references") continue;
      for (const p of collectDescendantParagraphs(h1)) {
        const txt = String(p.text || "");
        const en = txt.match(/\b[A-Za-z][A-Za-z0-9-]{2,}\b/g) || [];
        for (const tok of en) {
          const low = tok.toLowerCase();
          if (/^[A-Z][A-Z0-9-]{1,7}$/.test(tok)) terms.add(low);
          else if (low.length >= 4 && !EN_STOP_WORDS.has(low)) terms.add(low);
        }
        const zh = txt.match(/[\u4e00-\u9fff]{2,12}/g) || [];
        for (const chunk of zh) {
          terms.add(chunk);
          if (chunk.length > 4) {
            for (let i = 0; i <= chunk.length - 4; i++) terms.add(chunk.slice(i, i + 4));
          }
        }
      }
    }
    return Array.from(terms);
  }

  function buildCurveSeries(tree, findings, zoomLevel, opts) {
    const o = opts || {};
    const scopeH1Id = o.scopeH1Id || "";
    const levelMap = { h1: 1, h2: 2, h3: 3, p: 4 };
    const targetLevel = levelMap[zoomLevel] || 1;
    const bodyH1s = (tree.h1Nodes || []).filter((h) => !NON_BODY_ROLES.has(h.canonicalRole));
    const scopedH1s = scopeH1Id && targetLevel !== 1
      ? bodyH1s.filter((h) => h.id === scopeH1Id)
      : bodyH1s;
    const activeH1s = scopedH1s.length ? scopedH1s : bodyH1s;
    let nodes = [];

    if (targetLevel === 1) {
      nodes = activeH1s.slice();
    } else if (targetLevel === 2) {
      for (const h1 of activeH1s) {
        if (h1.children.length) nodes.push(...h1.children);
        else nodes.push(h1);
      }
    } else if (targetLevel === 3) {
      for (const h1 of activeH1s) {
        if (!h1.children.length) { nodes.push(h1); continue; }
        for (const h2 of h1.children) {
          if (h2.children.length) nodes.push(...h2.children);
          else nodes.push(h2);
        }
      }
    } else {
      const allowedH1Ids = new Set(activeH1s.map((h) => h.id));
      nodes = tree.paragraphs.filter((p) => !NON_BODY_ROLES.has(p.canonicalRole) && (!allowedH1Ids.size || allowedH1Ids.has(p.h1Id)));
    }

    if (!nodes.length) nodes = tree.paragraphs.length ? tree.paragraphs.slice() : tree.h1Nodes.slice();

    const scaleByLevel = { 1: 0.30, 2: 0.38, 3: 0.44, 4: 0.55 };
    const scale = scaleByLevel[targetLevel] || 0.42;
    const renormalizeLocal = Boolean(scopeH1Id && targetLevel !== 1 && nodes.length > 1);

    const points = nodes.map((node, idx) => {
      const descIds = new Set([node.id]);
      for (const p of collectDescendantParagraphs(node)) descIds.add(p.id);
      for (const ch of node.children || []) {
        descIds.add(ch.id);
        for (const gch of ch.children || []) descIds.add(gch.id);
      }
      const nodeFindings = findings.filter((f) => descIds.has(f.paragraphId) || descIds.has(f.nodeId));
      const overshootWeight = nodeFindings.filter((f) => f.direction === "overshoot").reduce((s, f) => s + f.weight, 0);
      const dipWeight = nodeFindings.filter((f) => f.direction === "dip").reduce((s, f) => s + f.weight, 0);
      const up = 0.24 * Math.tanh(scale * overshootWeight);
      const down = 0.24 * Math.tanh(scale * dipWeight);
      const delta = Number((up - down).toFixed(4));
      let x;
      if (nodes.length === 1) {
        x = 0.5;
      } else if (renormalizeLocal) {
        x = Number((0.08 + (idx / Math.max(1, nodes.length - 1)) * 0.84).toFixed(4));
      } else {
        x = Number(clamp(typeof node.x === "number" ? node.x : 0.08 + (idx / Math.max(1, nodes.length - 1)) * 0.84, 0.06, 0.94).toFixed(4));
      }
      const y = Number(clamp(x + delta, 0.04, 0.96).toFixed(4));
      const tension = overshootWeight >= 0.8 && dipWeight >= 0.8;
      const healthLoss = Math.tanh(scale * (overshootWeight + dipWeight));

      return {
        nodeId: node.id,
        h1Id: node.h1Id || (node.level === 1 ? node.id : null),
        level: node.level,
        title: node.title,
        canonicalRole: node.canonicalRole || "other",
        x,
        idealY: x,
        y,
        delta,
        overshootWeight: Number(overshootWeight.toFixed(2)),
        dipWeight: Number(dipWeight.toFixed(2)),
        tension,
        healthLoss,
        overshootCount: nodeFindings.filter((f) => f.direction === "overshoot").length,
        dipCount: nodeFindings.filter((f) => f.direction === "dip").length,
        findingIds: nodeFindings.map((f) => f.id)
      };
    });

    // Adaptive horizontal separation so 200+ paragraph long theses NEVER pile up at x=0.95
    if (points.length > 1) {
      const minGap = Math.min(0.014, 0.82 / points.length);
      for (let i = 1; i < points.length; i++) {
        if (points[i].x <= points[i - 1].x + minGap * 0.7) {
          points[i].x = Number(clamp(points[i - 1].x + minGap, 0.05, 0.96).toFixed(4));
        }
      }
      const lastX = points[points.length - 1].x;
      if (lastX > 0.94 && points.length > 2) {
        const firstX = points[0].x;
        const span = Math.max(0.01, lastX - firstX);
        for (let i = 0; i < points.length; i++) {
          points[i].x = Number((0.06 + ((points[i].x - firstX) / span) * 0.88).toFixed(4));
        }
      }
      for (const pt of points) {
        pt.idealY = pt.x;
        pt.y = Number(clamp(pt.x + pt.delta, 0.04, 0.96).toFixed(4));
      }
    }

    const avgLoss = points.length
      ? points.reduce((s, pt) => s + pt.healthLoss, 0) / points.length
      : 0;
    const alignmentScore = clamp(Math.round(100 * (1 - avgLoss)), 0, 100);

    return {
      zoomLevel,
      scopeH1Id,
      points,
      alignmentScore
    };
  }

  function analyzeLogicLocal(text, opts) {
    const o = opts || {};
    const lang = o.lang === "en" ? "en" : "zh";
    const fullText = String(text || "");
    const tree = parseDocumentTree(fullText);
    const findings = [];
    const candidateTerms = [];
    const parallelLists = [];
    const boundaryPairs = [];

    const whitelistSet = new Set();
    for (const t of o.whitelistTerms || []) {
      const s = String(t || "").trim();
      if (s) {
        whitelistSet.add(s);
        whitelistSet.add(s.toLowerCase());
      }
    }
    // Automatically ground terminology from the manuscript's own References section
    const selfRefTerms = extractSelfReferenceTerms(tree);
    for (const t of selfRefTerms) {
      whitelistSet.add(t);
      whitelistSet.add(t.toLowerCase());
    }

    let fid = 1;
    function pushFinding(f) {
      findings.push(Object.assign({ id: `fx_${fid++}`, verifiedByLlm: false, source: "local" }, f));
    }

    // 1. Macro Chapter Order & Heading Granularity checks (skipping non-body sections & allowing multi-empirical chapters)
    let sawConclusion = false;
    let sawEmpirical = false;
    for (const h1 of tree.h1Nodes) {
      if (NON_BODY_ROLES.has(h1.canonicalRole)) continue;
      if (h1.canonicalRole === "conclusion") {
        sawConclusion = true;
      } else if (["methods", "results", "discussion"].includes(h1.canonicalRole)) {
        sawEmpirical = true;
        if (sawConclusion) {
          pushFinding({
            nodeId: h1.id,
            paragraphId: (collectDescendantParagraphs(h1)[0] || {}).id || h1.id,
            axis: "stage_alignment",
            direction: "dip",
            severity: "high",
            weight: 1.15,
            code: "STAGE_ORDER_DRIFT",
            title: lang === "en" ? `Section order inversion: ${h1.title}` : `章节推进顺序倒置：${h1.title}`,
            detail: lang === "en"
              ? `This section (${h1.canonicalRole}) appears after Conclusion, causing narrative backtracking.`
              : `该章（${h1.canonicalRole}）出现在结论章之后，导致读者阅读主线回退。`,
            snippet: h1.title,
            suggestion: lang === "en" ? "Move empirical/method sections before Conclusion." : "建议把方法/结果/讨论章调整至结论章之前。"
          });
        }
      } else if (h1.canonicalRole === "introduction" && (sawEmpirical || sawConclusion)) {
        pushFinding({
          nodeId: h1.id,
          paragraphId: (collectDescendantParagraphs(h1)[0] || {}).id || h1.id,
          axis: "stage_alignment",
          direction: "dip",
          severity: "high",
          weight: 1.15,
          code: "STAGE_ORDER_DRIFT",
          title: lang === "en" ? `Introduction placed late: ${h1.title}` : `引言/绪论位置滞后：${h1.title}`,
          detail: lang === "en" ? "Introduction appears after empirical/conclusion sections." : "引言/绪论出现在方法或结果章之后。",
          snippet: h1.title,
          suggestion: lang === "en" ? "Move Introduction to the opening of the manuscript." : "建议将引言/绪论前移至论文开篇。"
        });
      }
      // Check process-style headings in H2/H3
      const checkSubHeadings = (parent) => {
        for (const ch of parent.children || []) {
          if (PROCESS_HEADING_RE.test(ch.title)) {
            const firstP = collectDescendantParagraphs(ch)[0];
            pushFinding({
              nodeId: ch.id,
              paragraphId: firstP ? firstP.id : ch.id,
              axis: "level_mismatch",
              direction: "dip",
              severity: "medium",
              weight: 0.9,
              code: "HEADING_PROCESS_META",
              title: lang === "en" ? `Process-note heading instead of substance: ${ch.title}` : `把写作过程当成了标题：${ch.title}`,
              detail: lang === "en"
                ? "This heading describes writing workflow rather than substantive research content, breaking sibling hierarchy."
                : "标题写成“写作思路/前文衔接”等过程说明，与同级内容型标题不在同一抽象层次。",
              snippet: ch.title,
              suggestion: lang === "en" ? "Rename to reflect the actual empirical finding or analysis object." : "改为反映该节具体分析对象或核心发现的内容型标题。"
            });
          }
          checkSubHeadings(ch);
        }
      };
      checkSubHeadings(h1);
    }

    // 2. Paragraph-level 4-Axis Diagnostics (skip non-body sections like TOC / References / Acknowledgements)
    const seenTermKey = new Set();
    const gatesApi = root.APW && typeof root.APW.gateDraftStyle === "function" ? root.APW : null;

    for (let i = 0; i < tree.paragraphs.length; i++) {
      const p = tree.paragraphs[i];
      if (p.isTableBlock || NON_BODY_ROLES.has(p.canonicalRole)) continue;

      // Axis 1A: Premature conclusion / overclaim in early stages (Overshoot)
      if (["abstract", "introduction", "related_work", "methods"].includes(p.canonicalRole)) {
        PREMATURE_CONCLUSION_RE.lastIndex = 0;
        const pm = PREMATURE_CONCLUSION_RE.exec(p.text);
        if (pm) {
          pushFinding({
            nodeId: p.h3Id || p.h2Id || p.h1Id,
            paragraphId: p.id,
            axis: "stage_alignment",
            direction: "overshoot",
            severity: "high",
            weight: 1.25,
            code: "STAGE_JUMP",
            title: lang === "en" ? `Premature overclaim in ${p.canonicalRole}` : `前置章节超前下结论/越界拔高`,
            detail: lang === "en"
              ? `Found premature conclusion or unsupported absolute claim ("${pm[0]}") before Results/Discussion.`
              : `在尚未呈现数据结果前出现终结性或绝对化论断（“${pm[0]}”），论证走势提前凸出越界。`,
            snippet: pm[0],
            suggestion: lang === "en" ? "Narrow to the research question/scope here; move verified findings to Results." : "此处仅交代研究问题与边界，把有数据支撑的发现留到结果与讨论段。"
          });
        }
      }

      // Axis 1B: Evidence hollowness / placeholders / defensive fluff (Dip)
      if (p.placeholderCount > 0) {
        pushFinding({
          nodeId: p.h3Id || p.h2Id || p.h1Id,
          paragraphId: p.id,
          axis: "stage_alignment",
          direction: "dip",
          severity: "high",
          weight: 1.05,
          code: "EVIDENCE_HOLLOW",
          title: lang === "en" ? `Unfilled evidence slot (${p.placeholderCount})` : `存在未填补的证据槽位（${p.placeholderCount} 处）`,
          detail: lang === "en"
            ? "This paragraph still holds [TBD] placeholders, leaving an evidence dip in the narrative arc."
            : "该段仍含 [待补]/[TBD] 占位符，尚未补入真实数据或实验结果，形成论证凹陷。",
          snippet: (p.text.match(PLACEHOLDER_RE) || [""])[0],
          suggestion: lang === "en" ? "Backfill real CSV/experiment metrics here or narrow the claim to available evidence." : "可在下方直接补录新实验数据回填此段，或将主张收窄至现有已验证数据。"
        });
        PLACEHOLDER_RE.lastIndex = 0;
      } else if (["results", "methods"].includes(p.canonicalRole) && p.charCount >= 130 && !p.hasNumbers && !p.hasCitation && !p.isListBlock) {
        pushFinding({
          nodeId: p.h3Id || p.h2Id || p.h1Id,
          paragraphId: p.id,
          axis: "stage_alignment",
          direction: "dip",
          severity: "medium",
          weight: 0.85,
          code: "EVIDENCE_HOLLOW",
          title: lang === "en" ? `Numeric/evidence gap in ${p.canonicalRole}` : `方法/结果段缺少具体数值或引文支撑`,
          detail: lang === "en"
            ? `Paragraph has ${p.charCount} chars in ${p.canonicalRole} without concrete numbers, units, or citations.`
            : `该段位于方法/结果部分且超过 ${p.charCount} 字，但缺少具体样本量、指标数值、单位或文献依据。`,
          snippet: p.title,
          suggestion: lang === "en" ? "Add concrete metrics/parameters or verify if this belongs in background." : "补充实际参数、样本量或对比指标；若属背景说明建议前移。"
        });
      }

      // Reuse anti-defensive style gate for defensive hollow sag & unsupported overclaim
      if (gatesApi) {
        const g = gatesApi.gateDraftStyle(p.text, { mode: "draft" });
        const defHit = (g.findings || []).find((f) =>
          ["OVERT_DEFENSIVE_DISAVOWAL", "DEFENSIVE_HOLLOW_APOLOGY", "STACKED_HEDGE_SLOP"].includes(f.code)
        );
        if (defHit) {
          pushFinding({
            nodeId: p.h3Id || p.h2Id || p.h1Id,
            paragraphId: p.id,
            axis: "stage_alignment",
            direction: "dip",
            severity: "medium",
            weight: 0.85,
            code: defHit.code,
            title: lang === "en" ? "Defensive hedging / hollow disclaimer sag" : "防御腔叠甲或空洞自谦拖慢论证推进",
            detail: defHit.message,
            snippet: defHit.match || p.title,
            suggestion: lang === "en" ? "Delete pre-emptive disclaimers and stacked hedges; state the scope directly once." : "删去预判免责与多层保留词，改为正向直陈研究范围与发现。"
          });
        }
      }

      // Axis 2A: Suspected AI-coined buzzword jargon (Overshoot)
      AI_COINED_ZH_RE.lastIndex = 0;
      let cm;
      while ((cm = AI_COINED_ZH_RE.exec(p.text)) !== null) {
        const term = cm[0];
        if (isTermWhitelisted(term, whitelistSet)) continue;
        const key = `${p.id}::${term}`;
        if (seenTermKey.has(key)) continue;
        seenTermKey.add(key);
        candidateTerms.push({ term, paragraphId: p.id, snippet: p.title });
        pushFinding({
          nodeId: p.h3Id || p.h2Id || p.h1Id,
          paragraphId: p.id,
          axis: "ungrounded_term",
          direction: "overshoot",
          severity: "high",
          weight: 1.15,
          code: "UNGROUNDED_TERM",
          term,
          title: lang === "en" ? `Suspected coined jargon: "${term}"` : `疑似编造/堆砌抽象黑话：“${term}”`,
          detail: lang === "en"
            ? `"${term}" stacks abstract modifiers without a definition or imported bibliography match.`
            : `“${term}”属于高频 AI 抽象拼装名词，未在文中界定且未见于已导入文献白名单。`,
          snippet: term,
          suggestion: lang === "en" ? "Replace with concrete domain wording or define with a verified citation." : "改用学科内可核查的具体表述；若确为特定概念，请补充明确定义与参考文献。"
        });
      }

      AI_COINED_EN_RE.lastIndex = 0;
      while ((cm = AI_COINED_EN_RE.exec(p.text)) !== null) {
        const term = cm[0];
        if (isTermWhitelisted(term, whitelistSet)) continue;
        const key = `${p.id}::${term.toLowerCase()}`;
        if (seenTermKey.has(key)) continue;
        seenTermKey.add(key);
        candidateTerms.push({ term, paragraphId: p.id, snippet: p.title });
        pushFinding({
          nodeId: p.h3Id || p.h2Id || p.h1Id,
          paragraphId: p.id,
          axis: "ungrounded_term",
          direction: "overshoot",
          severity: "high",
          weight: 1.15,
          code: "UNGROUNDED_TERM",
          term,
          title: lang === "en" ? `Suspected coined jargon: "${term}"` : `疑似生造英文大词：“${term}”`,
          detail: lang === "en"
            ? `"${term}" matches stacked buzzword construction and is absent from imported references.`
            : `“${term}”疑似多层抽象词拼装，未定义且不在已导入文献库术语白名单中。`,
          snippet: term,
          suggestion: lang === "en" ? "Replace with plain, standard domain terminology." : "替换为该领域公认的标准术语或具体操作描述。"
        });
      }

      // Axis 2B: Air-dropped undefined novel acronyms & quoted singleton concepts (Overshoot)
      NOVEL_ACRONYM_RE.lastIndex = 0;
      while ((cm = NOVEL_ACRONYM_RE.exec(p.text)) !== null) {
        const acr = cm[1];
        if (COMMON_ACRONYMS.has(acr) || isTermWhitelisted(acr, whitelistSet)) continue;
        if (isTermDefinedInText(acr, fullText) || hasAdjacentCitation(acr, p.text)) continue;
        const key = `${p.id}::${acr}`;
        if (seenTermKey.has(key)) continue;
        seenTermKey.add(key);
        candidateTerms.push({ term: acr, paragraphId: p.id, snippet: p.title });
        pushFinding({
          nodeId: p.h3Id || p.h2Id || p.h1Id,
          paragraphId: p.id,
          axis: "ungrounded_term",
          direction: "overshoot",
          severity: "medium",
          weight: 0.95,
          code: "UNGROUNDED_AIRDROP_TERM",
          term: acr,
          title: lang === "en" ? `Undefined air-dropped acronym: ${acr}` : `空降未定义缩写/专有名词：${acr}`,
          detail: lang === "en"
            ? `Acronym "${acr}" appears without expansion, citation, or bibliography grounding.`
            : `缩写“${acr}”在全文首次出现时未展开全称、无邻近引文，也未出现在已导入文献库中，疑似空降或编造术语。`,
          snippet: acr,
          suggestion: lang === "en" ? "Expand full name on first mention with citation, or remove if invented." : "首次出现请补全全称并附来源；若属模型臆造缩写请删除。"
        });
      }

      QUOTED_ZH_TERM_RE.lastIndex = 0;
      while ((cm = QUOTED_ZH_TERM_RE.exec(p.text)) !== null) {
        const qTerm = cm[1];
        if (isTermWhitelisted(qTerm, whitelistSet)) continue;
        if (seenTermKey.has(`${p.id}::${qTerm}`)) continue;
        if (isTermDefinedInText(qTerm, fullText) || hasAdjacentCitation(qTerm, p.text)) continue;
        if (countOccurrences(qTerm, fullText) === 1 && /(?:范式|机制|框架|模型|体系|生态|协议|指数|法则|效应|路径)/.test(qTerm)) {
          seenTermKey.add(`${p.id}::${qTerm}`);
          candidateTerms.push({ term: qTerm, paragraphId: p.id, snippet: p.title });
          pushFinding({
            nodeId: p.h3Id || p.h2Id || p.h1Id,
            paragraphId: p.id,
            axis: "ungrounded_term",
            direction: "overshoot",
            severity: "medium",
            weight: 0.95,
            code: "UNGROUNDED_AIRDROP_TERM",
            term: qTerm,
            title: lang === "en" ? `Singleton undefined concept: "${qTerm}"` : `孤现未定义概念：“${qTerm}”`,
            detail: lang === "en"
              ? `Quoted concept "${qTerm}" appears only once without definition or citation.`
              : `带引号的新概念“${qTerm}”在全文仅孤现一次且无定义或文献来源。`,
            snippet: qTerm,
            suggestion: lang === "en" ? "Define clearly with source or rewrite in plain terms." : "补充定义与出处，或改用平实准确的直白表述。"
          });
        }
      }

      // Axis 3: Adjacent paragraph transition break (Dip)
      if (i > 0) {
        const prev = tree.paragraphs[i - 1];
        if (!prev.isTableBlock && prev.parentId === p.parentId && !prev.isListBlock && !p.isListBlock) {
          const prevSents = splitSentences(prev.text);
          const curSents = splitSentences(p.text);
          const prevTail = prevSents.slice(-2).join(" ") || prev.text.slice(-90);
          const curHead = curSents.slice(0, 2).join(" ") || p.text.slice(0, 90);
          const sim = tokenOverlapDice(extractContentTokens(prevTail), extractContentTokens(curHead));
          const hasBridge = BRIDGE_START_RE.test(p.text.trim());

          boundaryPairs.push({
            prevId: prev.id,
            curId: p.id,
            overlap: Number(sim.toFixed(3)),
            hasBridge,
            prevTail: prevTail.slice(-140),
            curHead: curHead.slice(0, 140)
          });

          if (prev.charCount >= 40 && p.charCount >= 32 && sim < 0.045 && !hasBridge) {
            pushFinding({
              nodeId: p.h3Id || p.h2Id || p.h1Id,
              paragraphId: p.id,
              axis: "transition_gap",
              direction: "dip",
              severity: "high",
              weight: 1.15,
              code: "TRANSITION_GAP",
              title: lang === "en" ? "Abrupt paragraph jump (missing transition)" : "段落之间承接断层（缺少逻辑过渡）",
              detail: lang === "en"
                ? `Lexical overlap with previous paragraph is ${(sim * 100).toFixed(1)}% with no discourse bridge; topic appears to jump abruptly.`
                : `与上一段尾句核心词重叠仅 ${(sim * 100).toFixed(1)}% 且段首无承接桥，主题出现明显跳崖。`,
              snippet: `${prevTail.slice(-46)} || ${curHead.slice(0, 46)}`,
              suggestion: lang === "en" ? "Add a causal/contrastive bridge sentence linking back to the previous point, or move this paragraph to its proper section." : "在段首补一句因果/递进/转折承接句；若内容与本节主题无关，建议删去或移至合适章节。"
            });
          } else {
            const mPrev = MECHANICAL_STARTER_RE.exec(prev.text.trim());
            const mCur = MECHANICAL_STARTER_RE.exec(p.text.trim());
            if (mPrev && mCur && mPrev[1].toLowerCase() === mCur[1].toLowerCase()) {
              pushFinding({
                nodeId: p.h3Id || p.h2Id || p.h1Id,
                paragraphId: p.id,
                axis: "transition_gap",
                direction: "dip",
                severity: "low",
                weight: 0.65,
                code: "MECHANICAL_TRANSITION_REPEAT",
                title: lang === "en" ? `Repeated mechanical opener ("${mCur[1]}")` : `连续段落机械重复过渡词（“${mCur[1]}”）`,
                detail: lang === "en"
                  ? "Consecutive paragraphs reuse the same boilerplate opener without articulating the real logical link."
                  : "相邻两段重复使用相同的套话起手词，掩盖了真实的因果或递进关系。",
                snippet: mCur[0],
                suggestion: lang === "en" ? "Replace with content-driven topic linkage." : "用紧扣上段核心概念的实质承接句替代机械连接词。"
              });
            }
          }
        }
      }

      // Axis 4: Parallel enumeration level mismatch (Dip)
      const listObj = extractParallelItems(p);
      if (listObj && listObj.items.length >= 3) {
        const classified = listObj.items.map((item, idx) => ({
          index: idx + 1,
          text: item,
          facet: classifyItemFacet(item),
          len: item.replace(/\s+/g, "").length
        }));
        parallelLists.push({ paragraphId: p.id, kind: listObj.kind, items: classified });
        const concreteFacets = new Set(classified.map((c) => c.facet).filter((f) => f !== "descriptive"));
        const lens = classified.map((c) => c.len);
        const lenRatio = Math.max(...lens) / Math.max(6, Math.min(...lens));

        if (concreteFacets.size >= 2) {
          const facetDesc = classified
            .slice(0, 4)
            .map((c) => `#${c.index}[${facetLabel(c.facet, lang)}]`)
            .join(" / ");
          pushFinding({
            nodeId: p.h3Id || p.h2Id || p.h1Id,
            paragraphId: p.id,
            axis: "level_mismatch",
            direction: "dip",
            severity: "high",
            weight: 1.2,
            code: "LEVEL_MISMATCH",
            title: lang === "en" ? "Parallel list mixes incompatible abstraction levels" : "罗列内容不在同一逻辑层次（维度混排）",
            detail: lang === "en"
              ? `Items mix ${concreteFacets.size} distinct logical categories in one list: ${facetDesc}.`
              : `同一组并列项混杂了 ${concreteFacets.size} 种不同逻辑维度：${facetDesc}，违反并列同层（MECE）原则。`,
            snippet: listObj.items.slice(0, 3).map((s) => s.slice(0, 26)).join(" | "),
            suggestion: lang === "en" ? "Split causes, empirical metrics, and recommendations into separate logically uniform groups." : "将“原因归因 / 实证结果指标 / 对策建议”拆分归位，确保同一组并列项处于同一抽象层级。"
          });
        } else if (lenRatio >= 4.2) {
          pushFinding({
            nodeId: p.h3Id || p.h2Id || p.h1Id,
            paragraphId: p.id,
            axis: "level_mismatch",
            direction: "dip",
            severity: "low",
            weight: 0.65,
            code: "LEVEL_GRANULARITY_SKEW",
            title: lang === "en" ? "Unbalanced parallel item granularity" : "并列条目颗粒度显著失衡",
            detail: lang === "en"
              ? `Longest and shortest list items differ by ${lenRatio.toFixed(1)}x in length, suggesting uneven detail levels.`
              : `同组并列项最长与最短字数相差 ${lenRatio.toFixed(1)} 倍，可能混入了展开程度不一致的子项。`,
            snippet: listObj.items[0].slice(0, 48),
            suggestion: lang === "en" ? "Harmonize syntactic parallelism and abstraction granularity across items." : "统一各并列项的表述颗粒度与句式结构。"
          });
        }
      }
    }

    const series = {
      h1: buildCurveSeries(tree, findings, "h1"),
      h2: buildCurveSeries(tree, findings, "h2"),
      h3: buildCurveSeries(tree, findings, "h3"),
      p: buildCurveSeries(tree, findings, "p")
    };

    return {
      lang,
      docTitle: tree.docTitle,
      tree,
      findings,
      series,
      alignmentScore: series.p.alignmentScore,
      summary: {
        h1Count: tree.h1Nodes.filter((h) => !NON_BODY_ROLES.has(h.canonicalRole)).length,
        totalH1Count: tree.h1Nodes.length,
        skippedNonBodyCount: tree.h1Nodes.filter((h) => NON_BODY_ROLES.has(h.canonicalRole)).length,
        paragraphCount: tree.paragraphs.filter((p) => !NON_BODY_ROLES.has(p.canonicalRole)).length,
        totalChars: tree.totalChars,
        overshootCount: findings.filter((f) => f.direction === "overshoot").length,
        dipCount: findings.filter((f) => f.direction === "dip").length,
        totalFindings: findings.length,
        whitelistCount: whitelistSet.size,
        selfRefTermsCount: selfRefTerms.length
      },
      packets: {
        candidateTerms: candidateTerms.slice(0, 20),
        parallelLists: parallelLists.slice(0, 12),
        boundaryPairs: boundaryPairs.slice(0, 24)
      }
    };
  }

  /* ================= Word / Token-Level Inline LCS Diff & Numeric Lock ================= */
  function tokenizeForDiff(text) {
    const s = String(text || "");
    const re = /(?:\[\s*\d+(?:\s*[-–,，]\s*\d+)*\s*\]|10\.\d{4,9}\/[-._;()/:A-Za-z0-9]+|[A-Za-z]+=[0-9.]+|\d+(?:\.\d+)?%?(?:ms|Hz|kg|km)?|[A-Za-z0-9_-]+|[\u4e00-\u9fff]|\s+|[^\sA-Za-z0-9_\u4e00-\u9fff])/g;
    return s.match(re) || [];
  }

  function lcsTokens(a, b) {
    const m = a.length;
    const n = b.length;
    if (m * n > 420000) {
      // Fallback sentence-split chunking for ultra-long paragraphs
      const sa = splitSentences(a.join(""));
      const sb = splitSentences(b.join(""));
      const maxLen = Math.max(sa.length, sb.length);
      const chunks = [];
      for (let k = 0; k < maxLen; k++) {
        if (k < sa.length && k < sb.length) {
          if (sa[k] === sb[k]) chunks.push({ type: "equal", text: sa[k] });
          else chunks.push(...lcsTokens(tokenizeForDiff(sa[k]), tokenizeForDiff(sb[k])));
        } else if (k < sa.length) {
          chunks.push({ type: "del", text: sa[k] });
        } else {
          chunks.push({ type: "add", text: sb[k] });
        }
      }
      return chunks;
    }

    const dp = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
    for (let i = m - 1; i >= 0; i--) {
      for (let j = n - 1; j >= 0; j--) {
        if (a[i] === b[j]) dp[i][j] = dp[i + 1][j + 1] + 1;
        else dp[i][j] = dp[i + 1][j] >= dp[i][j + 1] ? dp[i + 1][j] : dp[i][j + 1];
      }
    }

    const raw = [];
    let i = 0;
    let j = 0;
    while (i < m && j < n) {
      if (a[i] === b[j]) { raw.push({ type: "equal", text: a[i] }); i++; j++; }
      else if (dp[i + 1][j] >= dp[i][j + 1]) { raw.push({ type: "del", text: a[i++] }); }
      else { raw.push({ type: "add", text: b[j++] }); }
    }
    while (i < m) raw.push({ type: "del", text: a[i++] });
    while (j < n) raw.push({ type: "add", text: b[j++] });

    // Coalesce adjacent same-type spans
    const merged = [];
    for (const seg of raw) {
      if (merged.length && merged[merged.length - 1].type === seg.type) {
        merged[merged.length - 1].text += seg.text;
      } else {
        merged.push({ type: seg.type, text: seg.text });
      }
    }
    return merged;
  }

  function computeInlineDiff(oldText, newText) {
    const a = tokenizeForDiff(oldText);
    const b = tokenizeForDiff(newText);
    const segments = lcsTokens(a, b);
    let delChars = 0;
    let addChars = 0;
    for (const seg of segments) {
      const len = seg.text.replace(/\s+/g, "").length;
      if (seg.type === "del") delChars += len;
      if (seg.type === "add") addChars += len;
    }
    return {
      segments,
      delChars,
      addChars,
      changed: delChars > 0 || addChars > 0
    };
  }

  function extractLockNumbers(text) {
    const cleaned = String(text || "")
      .split(/\r?\n/)
      .map((ln) => ln.replace(/^\s*(?:#+\s*)?\d+[.)、](?!\d)\s*/, ""))
      .join("\n");
    const out = new Set();
    const re = /(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)(?![A-Za-z0-9_])/g;
    let m;
    while ((m = re.exec(cleaned)) !== null) {
      const val = m[1];
      const n = Number(val);
      if (!val.includes(".") && n >= 1900 && n <= 2099) continue;
      if (!val.includes(".") && n <= 3) continue;
      out.add(val);
    }
    return out;
  }

  function extractCitationsSet(text) {
    CITATION_RE.lastIndex = 0;
    const out = new Set();
    let m;
    while ((m = CITATION_RE.exec(String(text || ""))) !== null) {
      out.add(m[0].replace(/\s+/g, " ").trim());
    }
    return out;
  }

  function verifyNumericAndCitationLock(oldText, newText, extraEvidenceText) {
    const allowedNumbers = extractLockNumbers(oldText);
    if (extraEvidenceText) {
      for (const n of extractLockNumbers(extraEvidenceText)) allowedNumbers.add(n);
    }
    const oldNums = extractLockNumbers(oldText);
    const newNums = extractLockNumbers(newText);
    const missingNumbers = Array.from(oldNums).filter((n) => !newNums.has(n));
    const addedNumbers = Array.from(newNums).filter((n) => !allowedNumbers.has(n));

    const oldCites = extractCitationsSet(oldText);
    const newCites = extractCitationsSet(newText);
    const missingCitations = Array.from(oldCites).filter((c) => !newCites.has(c));

    const gatesApi = root.APW && typeof root.APW.gateDraftStyle === "function" ? root.APW : null;
    const styleGate = gatesApi ? gatesApi.gateDraftStyle(newText, { mode: "polish", sourceText: oldText }) : null;

    return {
      locked: missingNumbers.length === 0 && addedNumbers.length === 0 && missingCitations.length === 0,
      missingNumbers,
      addedNumbers,
      missingCitations,
      styleGate
    };
  }

  function applyParagraphPatch(manuscript, paragraphId, revisedText) {
    const tree = parseDocumentTree(manuscript);
    const target = tree.paragraphs.find((p) => p.id === paragraphId);
    if (!target) return { ok: false, manuscript: String(manuscript || ""), error: `Paragraph ${paragraphId} not found.` };
    const lines = tree.lines.slice();
    const replacementLines = String(revisedText || "").trim().split(/\r?\n/);
    lines.splice(target.startLine, target.endLine - target.startLine + 1, ...replacementLines);
    return {
      ok: true,
      manuscript: lines.join("\n"),
      oldText: target.text,
      newText: replacementLines.join("\n")
    };
  }

  /* ================= Layer 2: BYOK Structured JSON Deep Audit & Single-Point Fix ================= */
  function buildDeepAuditMessages(report, opts) {
    const lang = (opts && opts.lang) || report.lang || "zh";
    const isZh = lang !== "en";
    const outline = report.tree.h1Nodes.map((h1) => ({
      id: h1.id,
      title: h1.title,
      role: h1.canonicalRole,
      chars: h1.charCount,
      children: (h1.children || []).map((h2) => ({
        id: h2.id,
        title: h2.title,
        chars: h2.charCount,
        children: (h2.children || []).map((h3) => ({ id: h3.id, title: h3.title, chars: h3.charCount }))
      }))
    }));

    const payload = {
      doc_title: report.docTitle,
      outline,
      local_findings: report.findings.slice(0, 24).map((f) => ({
        id: f.id,
        paragraph_id: f.paragraphId,
        code: f.code,
        term: f.term || "",
        snippet: f.snippet
      })),
      candidate_terms: report.packets.candidateTerms,
      parallel_lists: report.packets.parallelLists,
      paragraph_boundaries: report.packets.boundaryPairs
    };

    const system = isZh
      ? "你是严谨的学术论文逻辑审稿引擎。请仅基于输入的压缩结构包返回严格合法的 JSON（不要输出解释性散文），完成三件事：" +
        "1) 复核 candidate_terms 中每个词：若是该学科公认真实术语，列入 dismissed_ids（填入对应的 local_findings.id）以消除误报；若确属未定义/AI 自造黑话，给平实替换词；" +
        "2) 复核 parallel_lists 是否跨抽象层级（如原因/指标/对策或宏观/微观混排）；" +
        "3) 复核 paragraph_boundaries 相邻段尾首句是否逻辑断层，以及 outline 是否存在章节阶段越界或跑题。" +
        "严格返回 JSON Schema：{\"dismissed_ids\":[\"fx_1\"],\"extra_findings\":[{\"paragraph_id\":\"p_2\",\"axis\":\"transition_gap|level_mismatch|ungrounded_term|stage_alignment\",\"direction\":\"overshoot|dip\",\"severity\":\"high|medium|low\",\"title\":\"...\",\"detail\":\"...\",\"snippet\":\"...\",\"suggestion\":\"...\"}]}"
      : "You are a rigorous academic discourse auditor. Return STRICT valid JSON only (no prose outside JSON) based on the compact manuscript skeleton: " +
        "1) Adjudicate candidate_terms: dismiss genuine discipline-standard terms via dismissed_ids (local_findings.id) to eliminate false positives; " +
        "2) Check parallel_lists for MECE / abstraction-level mismatches; " +
        "3) Check paragraph_boundaries for semantic transition breaks and outline for stage jumps. " +
        "Schema: {\"dismissed_ids\":[\"fx_1\"],\"extra_findings\":[{\"paragraph_id\":\"p_2\",\"axis\":\"transition_gap|level_mismatch|ungrounded_term|stage_alignment\",\"direction\":\"overshoot|dip\",\"severity\":\"high|medium|low\",\"title\":\"...\",\"detail\":\"...\",\"snippet\":\"...\",\"suggestion\":\"...\"}]}";

    const user = JSON.stringify(payload, null, 2);
    return {
      system,
      user,
      messages: [
        { role: "system", content: system },
        { role: "user", content: user }
      ],
      estTokens: Math.ceil((system.length + user.length) / 3)
    };
  }

  function extractJsonBlock(rawText) {
    const s = String(rawText || "").trim();
    const fenced = /```(?:json)?\s*([\s\S]*?)```/i.exec(s);
    const body = fenced ? fenced[1].trim() : s;
    const first = body.indexOf("{");
    const last = body.lastIndexOf("}");
    if (first < 0 || last <= first) return null;
    try {
      return JSON.parse(body.slice(first, last + 1));
    } catch (e) {
      return null;
    }
  }

  function mergeDeepAuditJson(localReport, rawResponseText) {
    const parsed = typeof rawResponseText === "object" && rawResponseText !== null
      ? rawResponseText
      : extractJsonBlock(rawResponseText);
    if (!parsed || typeof parsed !== "object") {
      return { ok: false, report: localReport, error: "未能解析模型返回的结构化 JSON。" };
    }

    const dismissed = new Set(Array.isArray(parsed.dismissed_ids) ? parsed.dismissed_ids.map(String) : []);
    const mergedFindings = localReport.findings
      .filter((f) => !dismissed.has(f.id))
      .map((f) => Object.assign({}, f, { verifiedByLlm: true }));

    const pById = new Map(localReport.tree.paragraphs.map((p) => [p.id, p]));
    const sevWeight = { high: 1.2, medium: 0.95, low: 0.65 };
    let extraSeq = 1;
    for (const ef of Array.isArray(parsed.extra_findings) ? parsed.extra_findings : []) {
      if (!ef || typeof ef !== "object") continue;
      const pNode = pById.get(String(ef.paragraph_id || ef.paragraphId || "")) || localReport.tree.paragraphs[0];
      if (!pNode) continue;
      const dir = ef.direction === "overshoot" ? "overshoot" : "dip";
      const sev = ["high", "medium", "low"].includes(ef.severity) ? ef.severity : "medium";
      mergedFindings.push({
        id: `llm_${extraSeq++}`,
        nodeId: pNode.h3Id || pNode.h2Id || pNode.h1Id,
        paragraphId: pNode.id,
        axis: String(ef.axis || (dir === "overshoot" ? "stage_alignment" : "transition_gap")),
        direction: dir,
        severity: sev,
        weight: sevWeight[sev],
        code: "LLM_SEMANTIC_AUDIT",
        title: String(ef.title || "深度逻辑复诊发现"),
        detail: String(ef.detail || ""),
        snippet: String(ef.snippet || pNode.title),
        suggestion: String(ef.suggestion || ""),
        verifiedByLlm: true,
        source: "llm"
      });
    }

    const series = {
      h1: buildCurveSeries(localReport.tree, mergedFindings, "h1"),
      h2: buildCurveSeries(localReport.tree, mergedFindings, "h2"),
      h3: buildCurveSeries(localReport.tree, mergedFindings, "h3"),
      p: buildCurveSeries(localReport.tree, mergedFindings, "p")
    };

    return {
      ok: true,
      dismissedCount: dismissed.size,
      addedCount: extraSeq - 1,
      report: Object.assign({}, localReport, {
        findings: mergedFindings,
        series,
        alignmentScore: series.p.alignmentScore,
        llmAudited: true,
        summary: Object.assign({}, localReport.summary, {
          overshootCount: mergedFindings.filter((f) => f.direction === "overshoot").length,
          dipCount: mergedFindings.filter((f) => f.direction === "dip").length,
          totalFindings: mergedFindings.length
        })
      })
    };
  }

  function buildSingleFixMessages(manuscript, report, finding, opts) {
    const o = opts || {};
    const lang = o.lang || report.lang || "zh";
    const isZh = lang !== "en";
    const paras = report.tree.paragraphs;
    const pIdx = paras.findIndex((p) => p.id === finding.paragraphId);
    const target = pIdx >= 0 ? paras[pIdx] : paras[0];
    const prevP = pIdx > 0 ? paras[pIdx - 1] : null;
    const nextP = pIdx >= 0 && pIdx + 1 < paras.length ? paras[pIdx + 1] : null;
    const extraEvidence = String(o.extraEvidence || "").trim();

    const system = isZh
      ? "你是精确的学术段落单点精修引擎。硬性约束：" +
        "1) 仅输出修订后的目标段落正文（不要输出标题、解释、代码块或 Markdown 围栏）；" +
        "2) 严格保留原段中所有已核实数字、单位、样本量、统计值与引文编号，绝不编造新数字或新文献；" +
        "3) 默认执行反防御直陈：删去预判否定免责、多层叠甲保留词与空洞自谦，直陈研究范围与发现；" +
        "4) 仅修复指出的逻辑病灶（过渡承接 / 同层并列 / 去黑话 / 阶段归位 / 填入提供的新真实数据）。"
      : "You are a surgical academic paragraph revision engine. Hard constraints: " +
        "1) Output ONLY the revised target paragraph prose (no headings, commentary, or markdown fences); " +
        "2) Preserve every existing number, unit, sample size, statistic, and citation verbatim; never invent data or citations; " +
        "3) Apply anti-defensive directness by default (no pre-emptive disclaimers or stacked hedges); " +
        "4) Resolve ONLY the diagnosed logical defect (or integrate the supplied real evidence).";

    const parts = [];
    if (prevP) parts.push(isZh ? `【上一段尾句（只作衔接参考，不要重写）】\n${splitSentences(prevP.text).slice(-2).join(" ")}` : `[Previous paragraph tail (context only)]\n${splitSentences(prevP.text).slice(-2).join(" ")}`);
    parts.push(isZh ? `【待修改目标段落（${target ? target.id : "p_1"}）】\n${target ? target.text : ""}` : `[Target paragraph (${target ? target.id : "p_1"})]\n${target ? target.text : ""}`);
    if (nextP) parts.push(isZh ? `【下一段首句（只作衔接参考，不要重写）】\n${splitSentences(nextP.text).slice(0, 2).join(" ")}` : `[Next paragraph opener (context only)]\n${splitSentences(nextP.text).slice(0, 2).join(" ")}`);
    parts.push(
      isZh
        ? `【诊断病灶】\n类型：${finding.title}\n说明：${finding.detail}\n建议：${finding.suggestion}`
        : `[Diagnosed Issue]\nType: ${finding.title}\nDetail: ${finding.detail}\nSuggestion: ${finding.suggestion}`
    );
    if (extraEvidence) {
      parts.push(isZh ? `【作者新补录的真实实验/数据材料（可据实填入并替换对应 [待补] 槽位）】\n${extraEvidence}` : `[Newly Supplied Real Evidence (integrate faithfully into [TBD] slots)]\n${extraEvidence}`);
    }
    if (o.userNote) {
      parts.push(isZh ? `【作者补充要求】\n${o.userNote}` : `[Author Note]\n${o.userNote}`);
    }

    const user = parts.join("\n\n");
    return {
      targetParagraph: target,
      system,
      user,
      messages: [
        { role: "system", content: system },
        { role: "user", content: user }
      ],
      zeroKeyPrompt: `${system}\n\n---\n\n${user}`
    };
  }

  function matchBackfillTargets(report, newEvidenceText) {
    const ev = String(newEvidenceText || "").trim();
    const evTokens = extractContentTokens(ev);
    const targets = [];

    for (const p of report.tree.paragraphs) {
      const pFindings = report.findings.filter((f) => f.paragraphId === p.id);
      const hasPlaceholder = p.placeholderCount > 0;
      const isHollow = pFindings.some((f) => f.code === "EVIDENCE_HOLLOW");
      if (!hasPlaceholder && !isHollow && !["results", "methods", "discussion"].includes(p.canonicalRole)) continue;

      const sim = ev ? tokenOverlapDice(evTokens, extractContentTokens(p.text)) : 0;
      const score = (hasPlaceholder ? 3.0 : 0) + (isHollow ? 2.0 : 0) + (p.canonicalRole === "results" ? 1.0 : 0.4) + sim * 4;
      targets.push({
        paragraphId: p.id,
        nodeId: p.h3Id || p.h2Id || p.h1Id,
        canonicalRole: p.canonicalRole,
        title: p.title,
        placeholderCount: p.placeholderCount,
        isHollow,
        relevanceScore: Number(score.toFixed(2)),
        reason: hasPlaceholder
          ? `含 ${p.placeholderCount} 处 [待补] 槽位`
          : isHollow
          ? "证据空心凹陷段"
          : `位于 ${p.canonicalRole} 章节`
      });
    }
    targets.sort((a, b) => b.relevanceScore - a.relevanceScore);
    return targets.slice(0, 8);
  }

  /* ================= HiDPI Canvas y=x Narrative Curve Renderer ================= */
  function readCanvasPalette() {
    let cs = null;
    if (typeof window !== "undefined" && window.getComputedStyle && typeof document !== "undefined") {
      cs = window.getComputedStyle(document.documentElement);
    }
    const isNight = typeof document !== "undefined" && document.documentElement.getAttribute("data-kraft-theme") === "night";
    const pick = (v, fb) => (cs && cs.getPropertyValue(v).trim()) || fb;
    return {
      isNight,
      bg: pick("--kraft-sheet", isNight ? "#2b241d" : "#fbf7ee"),
      grid: pick("--kraft-line", isNight ? "#493e31" : "#d9ccb1"),
      ink: pick("--kraft-ink", isNight ? "#efe6d3" : "#2a2219"),
      muted: pick("--kraft-text-faint-paper", isNight ? "#9a8d77" : "#72654f"),
      overshoot: pick("--kraft-red", isNight ? "#d97757" : "#b94832"),
      overshootFill: isNight ? "rgba(217, 119, 87, 0.20)" : "rgba(185, 72, 50, 0.14)",
      dip: isNight ? "#6fa3c7" : "#355873",
      dipFill: isNight ? "rgba(111, 163, 199, 0.20)" : "rgba(53, 88, 115, 0.14)",
      ok: pick("--kraft-green", isNight ? "#82b380" : "#3d6b4a"),
      monoFont: pick("--kraft-font-mono", "ui-monospace, monospace"),
      sansFont: pick("--kraft-font-sans", "sans-serif")
    };
  }

  function renderLogicCurveCanvas(canvas, seriesObj, opts) {
    if (!canvas || typeof canvas.getContext !== "function") return [];
    const o = opts || {};
    const lang = o.lang === "en" ? "en" : "zh";
    const pal = readCanvasPalette();
    const dpr = (typeof window !== "undefined" && window.devicePixelRatio) || 1;
    const compact = Boolean(o.compact);
    const rect = canvas.getBoundingClientRect ? canvas.getBoundingClientRect() : { width: compact ? 360 : 720, height: compact ? 240 : 360 };
    const width = Math.max(260, Math.round(rect.width || canvas.width || (compact ? 360 : 720)));
    const height = Math.max(compact ? 210 : 300, Math.round(rect.height || canvas.height || (compact ? 240 : 360)));

    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const pad = compact
      ? { left: 32, right: 16, top: 26, bottom: 30 }
      : { left: 54, right: 28, top: 34, bottom: 42 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;
    const toX = (nx) => pad.left + clamp(nx, 0, 1) * plotW;
    const toY = (ny) => pad.top + (1 - clamp(ny, 0, 1)) * plotH;

    // 1. Paper card background
    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, width, height);

    // 2. Archival grid lines
    ctx.strokeStyle = pal.grid;
    ctx.lineWidth = 1;
    for (let g = 0; g <= 4; g++) {
      const frac = g / 4;
      const gx = toX(frac);
      const gy = toY(frac);
      ctx.beginPath();
      ctx.moveTo(pad.left, gy);
      ctx.lineTo(pad.left + plotW, gy);
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(gx, pad.top);
      ctx.lineTo(gx, pad.top + plotH);
      ctx.stroke();
    }

    // 3. Axes labels
    ctx.fillStyle = pal.muted;
    ctx.font = `${compact ? 11.5 : 13}px ${pal.sansFont}`;
    ctx.textAlign = "center";
    ctx.fillText(lang === "en" ? "Start" : (compact ? "开篇" : "开篇 / 引言"), toX(0.10), height - (compact ? 10 : 14));
    ctx.fillText(lang === "en" ? (compact ? "Mid" : "Methods & Results") : (compact ? "中段" : "方法 / 结果"), toX(0.5), height - (compact ? 10 : 14));
    ctx.fillText(lang === "en" ? "End" : (compact ? "结语" : "讨论 / 结论"), toX(0.90), height - (compact ? 10 : 14));

    if (!compact) {
      ctx.save();
      ctx.translate(18, pad.top + plotH / 2);
      ctx.rotate(-Math.PI / 2);
      ctx.textAlign = "center";
      ctx.fillText(lang === "en" ? "Logic Progression y" : "逻辑推进度 y", 0, 0);
      ctx.restore();
    }

    // 4. Ideal y = x diagonal dashed baseline
    ctx.save();
    ctx.setLineDash([6, 5]);
    ctx.strokeStyle = pal.muted;
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.moveTo(toX(0), toY(0));
    ctx.lineTo(toX(1), toY(1));
    ctx.stroke();
    ctx.restore();

    ctx.fillStyle = pal.muted;
    ctx.font = `12.5px ${pal.monoFont}`;
    ctx.textAlign = "right";
    ctx.fillText(lang === "en" ? "y = x ideal" : "y = x 理想线", toX(0.98), toY(0.96) + 14);

    const pts = (seriesObj && seriesObj.points) || [];
    if (!pts.length) return [];

    const coords = pts.map((pt) => ({
      pt,
      cx: toX(pt.x),
      cy: toY(pt.y),
      iy: toY(pt.idealY)
    }));

    // 5. Shaded overshoot (vermilion) & dip (indigo) polygons between curve and y=x
    for (let i = 0; i + 1 < coords.length; i++) {
      const a = coords[i];
      const b = coords[i + 1];
      const avgDelta = (a.pt.delta + b.pt.delta) / 2;
      if (Math.abs(avgDelta) < 0.004) continue;
      ctx.beginPath();
      ctx.moveTo(a.cx, a.iy);
      ctx.lineTo(a.cx, a.cy);
      ctx.lineTo(b.cx, b.cy);
      ctx.lineTo(b.cx, b.iy);
      ctx.closePath();
      ctx.fillStyle = avgDelta > 0 ? pal.overshootFill : pal.dipFill;
      ctx.fill();
    }

    // 6. Vertical deviation stems to y=x diagonal
    for (const c of coords) {
      if (Math.abs(c.pt.delta) < 0.008) continue;
      ctx.beginPath();
      ctx.moveTo(c.cx, c.iy);
      ctx.lineTo(c.cx, c.cy);
      ctx.strokeStyle = c.pt.delta > 0 ? pal.overshoot : pal.dip;
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }

    // 7. Smooth actual trajectory ink spline
    ctx.beginPath();
    ctx.moveTo(coords[0].cx, coords[0].cy);
    for (let i = 0; i + 1 < coords.length; i++) {
      const cur = coords[i];
      const nxt = coords[i + 1];
      const midX = (cur.cx + nxt.cx) / 2;
      ctx.bezierCurveTo(midX, cur.cy, midX, nxt.cy, nxt.cx, nxt.cy);
    }
    ctx.strokeStyle = pal.ink;
    ctx.lineWidth = 2.4;
    ctx.stroke();

    // 8. Interactive data nodes & labels
    const selectedId = o.selectedNodeId || "";
    const hoveredId = o.hoveredNodeId || "";
    const hitTargets = [];

    for (const c of coords) {
      const isSelected = c.pt.nodeId === selectedId;
      const isHovered = c.pt.nodeId === hoveredId;
      const r = isSelected ? 8.5 : isHovered ? 7.5 : 6;
      const fill =
        c.pt.delta > 0.015 ? pal.overshoot
        : c.pt.delta < -0.015 ? pal.dip
        : pal.ok;

      // Tension dual halo when node has both significant overshoot and dip
      if (c.pt.tension) {
        ctx.beginPath();
        ctx.arc(c.cx, c.cy, r + 5, 0, Math.PI * 2);
        ctx.strokeStyle = pal.overshoot;
        ctx.lineWidth = 1.6;
        ctx.stroke();
      }
      if (isSelected || isHovered) {
        ctx.beginPath();
        ctx.arc(c.cx, c.cy, r + 4, 0, Math.PI * 2);
        ctx.strokeStyle = pal.ink;
        ctx.lineWidth = 1.8;
        ctx.stroke();
      }

      ctx.beginPath();
      ctx.arc(c.cx, c.cy, r, 0, Math.PI * 2);
      ctx.fillStyle = fill;
      ctx.fill();
      ctx.strokeStyle = pal.bg;
      ctx.lineWidth = 2;
      ctx.stroke();

      hitTargets.push({ nodeId: c.pt.nodeId, cx: c.cx, cy: c.cy, r: Math.max(15, r + 8), point: c.pt });
    }

    // 9. Callout label for active/hovered node (or top deviant node)
    let focusCoord = coords.find((c) => c.pt.nodeId === hoveredId) || coords.find((c) => c.pt.nodeId === selectedId);
    if (!focusCoord) {
      focusCoord = coords.slice().sort((a, b) => Math.abs(b.pt.delta) - Math.abs(a.pt.delta))[0];
    }
    if (focusCoord) {
      const lbl = focusCoord.pt.title.slice(0, 16) + (focusCoord.pt.title.length > 16 ? "…" : "");
      const tag = focusCoord.pt.delta > 0.015
        ? (lang === "en" ? "Overshoot" : "凸出")
        : focusCoord.pt.delta < -0.015
        ? (lang === "en" ? "Dip" : "凹陷")
        : (lang === "en" ? "Aligned" : "贴合");
      const text = `${lbl} · ${tag}`;
      ctx.font = `600 13.5px ${pal.sansFont}`;
      const tw = ctx.measureText(text).width + 18;
      let bx = focusCoord.cx - tw / 2;
      bx = clamp(bx, pad.left + 4, width - pad.right - tw - 4);
      const above = focusCoord.cy > pad.top + 42;
      const by = above ? focusCoord.cy - 38 : focusCoord.cy + 16;
      ctx.fillStyle = pal.bg;
      ctx.strokeStyle = pal.ink;
      ctx.lineWidth = 1.2;
      ctx.fillRect(bx, by, tw, 27);
      ctx.strokeRect(bx, by, tw, 27);
      ctx.fillStyle = pal.ink;
      ctx.textAlign = "left";
      ctx.fillText(text, bx + 9, by + 18);
    }

    return hitTargets;
  }

  return {
    NON_BODY_ROLES,
    SAMPLE_XRAY_MANUSCRIPT,
    parseDocumentTree,
    extractSelfReferenceTerms,
    analyzeLogicLocal,
    buildCurveSeries,
    computeInlineDiff,
    verifyNumericAndCitationLock,
    applyParagraphPatch,
    buildDeepAuditMessages,
    mergeDeepAuditJson,
    buildSingleFixMessages,
    matchBackfillTargets,
    renderLogicCurveCanvas
  };
});
