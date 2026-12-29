import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const gates = require("../docs/builder/lib/gates.js");
const ingest = require("../docs/builder/lib/file_ingest.js");
const xray = require("../docs/builder/lib/logic_xray.js");

// Ensure global APW wiring mirrors browser execution
globalThis.APW = Object.assign(globalThis.APW || {}, gates, ingest, xray);

test("parseDocumentTree normalizes single top doc title and builds H1->H2->H3->P hierarchy", () => {
  const md = [
    "# 论文主标题",
    "",
    "## 1 引言",
    "引言第一段内容，介绍研究背景与核心问题。",
    "",
    "### 1.1 具体子问题",
    "二级标题下的段落内容。",
    "",
    "#### 1.1.1 细分维度",
    "三级标题下的段落内容。"
  ].join("\n");

  const tree = xray.parseDocumentTree(md);
  assert.equal(tree.docTitle, "论文主标题");
  assert.equal(tree.h1Nodes.length, 1);
  assert.equal(tree.h1Nodes[0].canonicalRole, "introduction");
  assert.equal(tree.h1Nodes[0].children.length, 1);
  assert.equal(tree.h1Nodes[0].children[0].children.length, 1);
  assert.equal(tree.paragraphs.length, 3);
  assert.ok(tree.paragraphs[0].x < tree.paragraphs[2].x);
});

test("parseDocumentTree handles plain headingless prose gracefully", () => {
  const tree = xray.parseDocumentTree("第一段正文内容。\n\n第二段正文内容。");
  assert.equal(tree.h1Nodes.length, 1);
  assert.equal(tree.paragraphs.length, 2);
});

test("analyzeLogicLocal detects all 4 axes on ZH and EN sample manuscripts", () => {
  const zhReport = xray.analyzeLogicLocal(xray.SAMPLE_XRAY_MANUSCRIPT.zh, { lang: "zh" });
  const zhCodes = new Set(zhReport.findings.map((f) => f.code));
  assert.ok(zhCodes.has("STAGE_JUMP"), "Expected STAGE_JUMP in ZH sample");
  assert.ok(zhCodes.has("UNGROUNDED_TERM"), "Expected UNGROUNDED_TERM in ZH sample");
  assert.ok(zhCodes.has("UNGROUNDED_AIRDROP_TERM"), "Expected UNGROUNDED_AIRDROP_TERM (ZQXF) in ZH sample");
  assert.ok(zhCodes.has("TRANSITION_GAP"), "Expected TRANSITION_GAP in ZH sample");
  assert.ok(zhCodes.has("LEVEL_MISMATCH"), "Expected LEVEL_MISMATCH in ZH sample");
  assert.ok(zhCodes.has("HEADING_PROCESS_META"), "Expected HEADING_PROCESS_META in ZH sample");
  assert.ok(zhCodes.has("EVIDENCE_HOLLOW"), "Expected EVIDENCE_HOLLOW in ZH sample");
  assert.ok(zhReport.summary.overshootCount >= 3);
  assert.ok(zhReport.summary.dipCount >= 4);
  assert.ok(zhReport.alignmentScore < 85);

  const enReport = xray.analyzeLogicLocal(xray.SAMPLE_XRAY_MANUSCRIPT.en, { lang: "en" });
  const enCodes = new Set(enReport.findings.map((f) => f.code));
  assert.ok(enCodes.has("STAGE_JUMP"), "Expected STAGE_JUMP in EN sample");
  assert.ok(enCodes.has("UNGROUNDED_TERM"), "Expected UNGROUNDED_TERM in EN sample");
  assert.ok(enCodes.has("UNGROUNDED_AIRDROP_TERM"), "Expected UNGROUNDED_AIRDROP_TERM in EN sample");
  assert.ok(enCodes.has("TRANSITION_GAP"), "Expected TRANSITION_GAP in EN sample");
  assert.ok(enCodes.has("LEVEL_MISMATCH"), "Expected LEVEL_MISMATCH in EN sample");
});

test("BibTeX and RIS parsing builds whitelist that eliminates false-positive term flags", () => {
  const bib = `
@article{zhang2025zqxf,
  title = {Evaluation of the {ZQXF} Protocol and {全息生态协同赋能范式} in Higher Education},
  author = {Zhang, Wei and Li, Ming},
  year = {2025},
  journal = {Journal of Educational Computing},
  keywords = {ZQXF, staged prompts, academic integrity},
  doi = {https://doi.org/10.1234/jec.2025.001}
}
`;
  const parsedBib = ingest.parseBibliography(bib, "refs.bib");
  assert.equal(parsedBib.format, "bib");
  assert.equal(parsedBib.count, 1);
  assert.equal(parsedBib.entries[0].doi, "10.1234/jec.2025.001");
  assert.ok(parsedBib.whitelistTerms.includes("zqxf"));

  const ris = [
    "TY  - JOUR",
    "TI  - Longitudinal Analysis of ZQXF Scaffolding",
    "AU  - Chen, L.",
    "PY  - 2024",
    "DO  - 10.5678/ris.2024.09",
    "KW  - ZQXF",
    "ER  - "
  ].join("\n");
  const parsedRis = ingest.parseBibliography(ris, "zotero.ris");
  assert.equal(parsedRis.format, "ris");
  assert.equal(parsedRis.count, 1);
  assert.equal(parsedRis.entries[0].year, "2024");
  assert.ok(parsedRis.whitelistTerms.includes("zqxf"));

  const withoutWl = xray.analyzeLogicLocal(xray.SAMPLE_XRAY_MANUSCRIPT.zh, { lang: "zh" });
  const withWl = xray.analyzeLogicLocal(xray.SAMPLE_XRAY_MANUSCRIPT.zh, {
    lang: "zh",
    whitelistTerms: parsedBib.whitelistTerms
  });
  assert.ok(withoutWl.findings.some((f) => f.term === "ZQXF"));
  assert.ok(!withWl.findings.some((f) => f.term === "ZQXF"), "Whitelisted ZQXF must not be flagged");
  assert.ok(!withWl.findings.some((f) => f.term === "全息生态协同赋能范式"), "Whitelisted phrase must not be flagged");
});

test("y = x mathematical invariants: clean paper scores 100, mixed tension cannot cancel to 100, patching pulls curve closer", () => {
  const cleanMd = [
    "# 干净论文",
    "",
    "## 1 引言",
    "本研究考察显式约束提示对本科生论文修改准确度的影响，并限定于单学期写作课程场景。",
    "",
    "## 2 研究方法",
    "我们招募 4 所高校共 n=288 名本科生（实验组 144 人、对照组 144 人），比较改写后的数字一致率。",
    "",
    "## 3 研究结果",
    "实验组均分 81.7（SD=7.9），数字误改率 3.1%，低于对照组 18.4%（p=0.008）；首次准备耗时增加 6 分钟。",
    "",
    "## 4 结论",
    "在本次单学期课程样本内，显式约束提示降低数字误改率，但需权衡约 6 分钟的初始准备成本。"
  ].join("\n");

  const cleanReport = xray.analyzeLogicLocal(cleanMd, { lang: "zh" });
  assert.equal(cleanReport.findings.length, 0);
  assert.equal(cleanReport.alignmentScore, 100);
  for (const pt of cleanReport.series.h1.points) {
    assert.equal(pt.delta, 0);
    assert.equal(pt.y, pt.x);
  }

  // Mixed tension: single paragraph with both overshoot (STAGE_JUMP + ZQXF) and dip ([待补])
  const mixedMd = "## 1 引言\n综上所述，本文全面领先并提出 ZQXF 协议，具体对比数据 [待补：表格]。";
  const mixedReport = xray.analyzeLogicLocal(mixedMd, { lang: "zh" });
  const p0 = mixedReport.series.p.points[0];
  assert.equal(p0.tension, true, "Mixed overshoot + dip must trigger tension flag");
  assert.ok(mixedReport.alignmentScore < 70, "Canceling overshoot & dip must NOT produce fake 100% score");
  assert.ok(p0.delta >= -0.24 && p0.delta <= 0.24);
  assert.ok(p0.y >= 0.04 && p0.y <= 0.96);

  // Patching a defective paragraph pulls alignment score strictly up
  const before = xray.analyzeLogicLocal(xray.SAMPLE_XRAY_MANUSCRIPT.zh, { lang: "zh" });
  const p1 = before.tree.paragraphs[0];
  const patched = xray.applyParagraphPatch(
    xray.SAMPLE_XRAY_MANUSCRIPT.zh,
    p1.id,
    "高校本科生在使用大语言模型改写论文时，常出现关键数字漂移与语气失真。本研究考察分段式约束提示在该场景下的改写保真度。"
  );
  assert.equal(patched.ok, true);
  const after = xray.analyzeLogicLocal(patched.manuscript, { lang: "zh" });
  assert.ok(after.alignmentScore > before.alignmentScore, "Fixing STAGE_JUMP must increase alignment score");
  assert.ok(after.summary.overshootCount < before.summary.overshootCount);
});

test("computeInlineDiff and verifyNumericAndCitationLock protect numbers and citations", () => {
  const orig = "实验组均分 81.7（SD=7.9），数字误改率降至 3.1%（p=0.008）[1]，但耗时增加 6 分钟。";
  const goodRev = "实验组均分为 81.7（SD=7.9），数字误改率为 3.1%（p=0.008）[1]，首次准备耗时增加 6 分钟。";
  const diff = xray.computeInlineDiff(orig, goodRev);
  assert.equal(diff.changed, true);
  assert.ok(diff.segments.some((s) => s.type === "del"));
  assert.ok(diff.segments.some((s) => s.type === "add"));

  const lockOk = xray.verifyNumericAndCitationLock(orig, goodRev);
  assert.equal(lockOk.locked, true);

  const badRev = "实验组均分为 89.5（SD=7.9），数字误改率为 3.1%（p=0.008），耗时增加 6 分钟。";
  const lockBad = xray.verifyNumericAndCitationLock(orig, badRev);
  assert.equal(lockBad.locked, false);
  assert.ok(lockBad.missingNumbers.includes("81.7"));
  assert.ok(lockBad.addedNumbers.includes("89.5"));
  assert.ok(lockBad.missingCitations.includes("[1]"));

  // Backfilling new verified metrics via extraEvidenceText is allowed
  const backfillOrig = "跨学科稳健性指标 [待补：CSV 结果]。";
  const backfillNew = "跨学科稳健性检验（n=160）显示实验组误改率为 4.2%。";
  const lockWithEv = xray.verifyNumericAndCitationLock(backfillOrig, backfillNew, "跨学科样本 n=160，误改率 4.2%");
  assert.equal(lockWithEv.locked, true);
});

test("Layer 2 deep audit merge, single-fix prompt, backfill target matching, and Canvas renderer", () => {
  const local = xray.analyzeLogicLocal(xray.SAMPLE_XRAY_MANUSCRIPT.zh, { lang: "zh" });
  const deepPkg = xray.buildDeepAuditMessages(local, { lang: "zh" });
  assert.equal(deepPkg.messages.length, 2);
  assert.ok(deepPkg.estTokens > 50);

  const zqxfFinding = local.findings.find((f) => f.term === "ZQXF");
  assert.ok(zqxfFinding);
  const mockLlmReply = "```json\n" + JSON.stringify({
    dismissed_ids: [zqxfFinding.id],
    extra_findings: [
      {
        paragraph_id: "p_7",
        axis: "stage_alignment",
        direction: "dip",
        severity: "medium",
        title: "结论未呼应样本边界",
        detail: "讨论段缺少对基线可比性的说明。",
        snippet: "单学期横断面观察",
        suggestion: "补充对照组基线说明。"
      }
    ]
  }) + "\n```";

  const merged = xray.mergeDeepAuditJson(local, mockLlmReply);
  assert.equal(merged.ok, true);
  assert.equal(merged.dismissedCount, 1);
  assert.equal(merged.addedCount, 1);
  assert.ok(!merged.report.findings.some((f) => f.id === zqxfFinding.id));
  assert.ok(merged.report.findings.some((f) => f.code === "LLM_SEMANTIC_AUDIT"));

  // Backfill target matching ranks [待补] paragraph first
  const targets = xray.matchBackfillTargets(local, "跨学科稳健性检验 CSV 指标：n=160, 误改率 4.2%");
  assert.ok(targets.length >= 1);
  assert.ok(targets[0].placeholderCount >= 1);

  // Single-point fix prompt builder
  const fixPkg = xray.buildSingleFixMessages(xray.SAMPLE_XRAY_MANUSCRIPT.zh, local, local.findings[0], {
    lang: "zh",
    extraEvidence: "n=160, 4.2%"
  });
  assert.ok(fixPkg.zeroKeyPrompt.includes("n=160, 4.2%"));
  assert.equal(fixPkg.messages.length, 2);

  // Canvas renderer smoke test with mock 2D context
  const ops = [];
  const mockCtx = {
    setTransform() {},
    fillRect() { ops.push("fillRect"); },
    strokeRect() {},
    beginPath() {},
    moveTo() {},
    lineTo() {},
    bezierCurveTo() { ops.push("bezier"); },
    arc() { ops.push("arc"); },
    closePath() {},
    fill() {},
    stroke() {},
    save() {},
    restore() {},
    translate() {},
    rotate() {},
    setLineDash() {},
    fillText() {},
    measureText(s) { return { width: String(s).length * 7 }; }
  };
  const mockCanvas = {
    width: 600,
    height: 280,
    getBoundingClientRect: () => ({ width: 600, height: 280 }),
    getContext: () => mockCtx
  };
  const hits = xray.renderLogicCurveCanvas(mockCanvas, local.series.h1, { lang: "zh" });
  assert.equal(hits.length, local.series.h1.points.length);
  assert.ok(ops.includes("bezier") && ops.includes("arc"));

  const compactHits = xray.renderLogicCurveCanvas(mockCanvas, local.series.h1, { lang: "zh", compact: true });
  assert.equal(compactHits.length, local.series.h1.points.length);
});

test("Long thesis: Word Heading .docx restoration, non-body isolation, self-reference whitelist, 120-para spacing & chapter scope", async () => {
  const exporter = require("../docs/builder/lib/export_docx_tex.js");

  // 1) Round-trip DOCX preserves Word Heading 1/2/3 styles as Markdown headings
  const md = "# 第一章 绪论\n\n## 1.1 研究背景\n\n正文样本量 n=288。\n\n### 1.1.1 核心问题\n\n具体子问题说明。";
  const docxBytes = exporter.buildDocxBytes({ title: "硕博大论文测试", markdown: md });
  const extracted = await ingest.extractDocxText(docxBytes);
  assert.ok(extracted.includes("# 第一章 绪论") || extracted.includes("## 第一章 绪论"), "Expected restored H1 heading");
  assert.ok(extracted.includes("1.1 研究背景"), "Expected restored H2 heading");
  assert.ok(extracted.includes("288"), "Expected preserved numeric body");

  // 2) Full 6-chapter + 120-paragraph thesis with TOC, References (containing KQXZ), and Acknowledgements
  const parts = ["# 面向大规模实证写作的博士学位论文测试", "", "## 目录", "第一章 绪论 ...... 1", "第二章 文献综述 ...... 10", ""];
  const chapters = [
    ["## 第一章 绪论", "introduction"],
    ["## 第二章 文献综述", "related_work"],
    ["## 第三章 模型构建与方法", "methods"],
    ["## 第四章 实证分析与结果", "results"],
    ["## 第五章 拓展实验与稳健性检验", "results"],
    ["## 第六章 结论与展望", "conclusion"]
  ];
  chapters.forEach(([h, role], ci) => {
    parts.push(h);
    parts.push(`### ${ci + 1}.1 本章核心分析`);
    for (let k = 1; k <= 20; k++) {
      // Include a real acronym KQXZ that appears in the thesis's own References section below!
      const extra = ci === 2 && k === 1 ? " 本文采用 KQXZ 协议对样本进行分组测量（n=288，均分 81.7）。" : "";
      parts.push(`第 ${ci + 1} 章第 ${k} 段围绕实验组（n=288）的指标（81.${k}%）展开延续分析，承接前文核心变量。${extra}`);
    }
    parts.push("");
  });
  parts.push("## 参考文献");
  for (let r = 1; r <= 30; r++) {
    parts.push(`[${r}] Zhang W, Li M. Longitudinal Validation of KQXZ Protocol in Academic Writing (${2000 + r}). Journal of Studies.`);
  }
  parts.push("", "## 致谢", "感谢导师三年来的悉心指导与家人的支持，论文写作期间获益良多。");

  const thesisMd = parts.join("\n\n");
  const rep = xray.analyzeLogicLocal(thesisMd, { lang: "zh" });

  // Non-body chapters (TOC, References, Acknowledgements) must be isolated & zero findings inside them
  assert.equal(rep.summary.h1Count, 6, "Only 6 body chapters should count as body H1");
  assert.equal(rep.summary.skippedNonBodyCount, 3, "TOC, References, Acknowledgements must be isolated");
  assert.ok(rep.summary.selfRefTermsCount > 0, "Should extract self-reference whitelist terms");
  assert.ok(!rep.findings.some((f) => f.term === "KQXZ"), "KQXZ in thesis References must be auto-whitelisted");
  assert.ok(!rep.findings.some((f) => f.code === "STAGE_ORDER_DRIFT"), "Multi-empirical thesis must not false-fire stage order drift");

  // 120 body paragraphs must spread monotonically across x without piling up at x=0.95
  const pPts = rep.series.p.points;
  assert.equal(pPts.length, 120);
  for (let i = 1; i < pPts.length; i++) {
    assert.ok(pPts[i].x > pPts[i - 1].x, `Paragraph point ${i} must have strictly increasing x`);
  }
  assert.ok(pPts[pPts.length - 1].x <= 0.96);
  assert.ok(pPts[0].x >= 0.05 && pPts[0].x < 0.2);

  // Single-chapter focus (scopeH1Id) isolates strictly that chapter's 20 paragraphs
  const ch3 = rep.tree.h1Nodes.find((h) => h.title.includes("第三章"));
  assert.ok(ch3);
  const scoped = xray.buildCurveSeries(rep.tree, rep.findings, "p", { scopeH1Id: ch3.id });
  assert.equal(scoped.points.length, 20);
  assert.ok(scoped.points[0].x <= 0.1 && scoped.points[19].x >= 0.9);
});
