import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const gates = require("../docs/builder/lib/gates.js");
const xray = require("../docs/builder/lib/logic_xray.js");
const wdiff = require("../docs/builder/lib/wording_diff.js");

globalThis.APW = Object.assign(globalThis.APW || {}, gates, xray, wdiff);

test("Exemplar paper reference corpus extracts domain terms, rhythm range, and clean anchors", () => {
  const topPaper = {
    name: "economic_research_2025.pdf",
    text: [
      "# 信息披露与市场定价效率",
      "本文基于双重差分模型与工具变量法，识别强制性信息披露制度对企业资本配置效率的因果效应。",
      "机制检验表明，强制性信息披露显著缓解了信息不对称并抑制了管理层机会主义行为（p=0.004）。",
      "在替换核心被解释变量与开展安慰剂检验后，双重差分基准回归结果依然高度稳健。",
      "异质性分析显示，资本配置效率的提升在外部监督较弱的企业样本中更为显著。"
    ].join("\n\n")
  };

  const prof = wdiff.buildExemplarProfile([topPaper], { lang: "zh" });
  assert.equal(prof.isCustom, true);
  assert.equal(prof.docCount, 1);
  assert.ok(prof.terms.some((t) => t.includes("双重差分") || t.includes("信息披露")));
  assert.ok(prof.anchors.length >= 2);
  assert.ok(prof.idealLenRange[0] >= 16 && prof.idealLenRange[1] <= 62);

  // Candidate echoing uploaded exemplar terminology scores higher on precision than generic vague phrasing
  const before = "我们想看看信息披露是不是对公司效率有影响。";
  const goodAfter = "本文利用双重差分模型识别强制性信息披露对企业资本配置效率的因果效应。";
  const vagueAfter = "我们想看看信息披露大概对公司效率有一点影响。";
  const sGood = wdiff.scoreWordingCandidate(before, goodAfter, { exemplarProfile: prof, lang: "zh" });
  const sVague = wdiff.scoreWordingCandidate(before, vagueAfter, { exemplarProfile: prof, lang: "zh" });
  assert.ok(sGood.precision > sVague.precision, `Expected exemplar-grounded precision (${sGood.precision}) > vague (${sVague.precision})`);
  assert.ok(sGood.total > sVague.total);
});

test("paginateManuscript supports chapter mode (isolating non-body) and page mode (PDF anchors + A4 chunking)", () => {
  const md = [
    "# 硕博大论文",
    "",
    "## 第一章 绪论",
    "a".repeat(520),
    "",
    "b".repeat(520),
    "",
    "## 第二章 方法",
    "c".repeat(520),
    "",
    "## 参考文献",
    "[1] Ref one."
  ].join("\n");

  const rep = xray.analyzeLogicLocal(md, { lang: "zh" });
  const chUnits = wdiff.paginateManuscript(rep, "chapter");
  assert.equal(chUnits.length, 2, "References must be skipped in chapter mode");
  assert.equal(chUnits[0].total, 2);

  const pgUnits = wdiff.paginateManuscript(rep, "page", { charsPerPage: 800 });
  assert.equal(pgUnits.length, 3, "Three 520-char paragraphs at 800/page should produce 3 pages");

  // PDF anchored pagination
  const pdfMd = "## 正文\n\n[paper.pdf, p.1]\n第一页内容测试段落。\n\n[paper.pdf, p.2]\n第二页内容测试段落。";
  const pdfRep = xray.analyzeLogicLocal(pdfMd, { lang: "zh" });
  const pdfPages = wdiff.paginateManuscript(pdfRep, "page");
  assert.equal(pdfPages.length, 2);
  assert.ok(pdfPages[0].label.includes("第 1 页"));
  assert.ok(pdfPages[1].label.includes("第 2 页"));
});

test("0-Token wording scan generates Top-3 strictly descending candidates, defaults #1, and blocks numeric drift", () => {
  const md = [
    "# 测试稿",
    "",
    "## 1 引言",
    "很多学者对本科生写作进行了系统的分析，本文并不声称能解决所有问题，这只是一次粗浅的尝试，我们想看看显式约束或许可能在一定程度上降低 18.4% 的数字误改率 [1]。"
  ].join("\n");

  const rep = xray.analyzeLogicLocal(md, { lang: "zh" });
  const unit = wdiff.paginateManuscript(rep, "chapter")[0];
  const hunks = wdiff.scanUnitWordingHunks(unit, { lang: "zh" });

  assert.ok(hunks.length >= 4, `Expected >= 4 wording hunks, got ${hunks.length}`);
  for (const h of hunks) {
    assert.equal(h.selectedIndex, 0, "Default candidate must be #1 (index 0)");
    assert.equal(h.candidates.length, 3, `Expected Top-3 candidates for ${h.code}`);
    assert.ok(h.candidates[0].score.total >= h.candidates[1].score.total, "Candidate #1 must >= #2");
    assert.ok(h.candidates[1].score.total >= h.candidates[2].score.total, "Candidate #2 must >= #3");
    assert.equal(h.candidates[0].score.lockOk, true, "Top local candidate must preserve all numbers & citations");
  }

  // Numeric/citation mutation hard safety cap
  const orig = "实验组均分 81.7（SD=7.9），误改率 3.1% [1]。";
  const faithful = "实验组均分为 81.7（SD=7.9），误改率为 3.1% [1]。";
  const drifted = "实验组均分为 92.4（SD=7.9），误改率为 3.1%。";
  const sOk = wdiff.scoreWordingCandidate(orig, faithful, { lang: "zh" });
  const sBad = wdiff.scoreWordingCandidate(orig, drifted, { lang: "zh" });
  assert.equal(sOk.lockOk, true);
  assert.equal(sBad.lockOk, false);
  assert.ok(sBad.total <= 54, "Number/citation mutation must be capped <= 54");
  assert.ok(sOk.total > sBad.total);
});

test("Multi-hunk non-destructive reconstruction and quantitative dashboard metrics remain exact across toggles", () => {
  const para = "很多学者进行了深入的分析，想看看结果变化。";
  const md = `## 1 引言\n\n${para}`;
  const rep = xray.analyzeLogicLocal(md, { lang: "zh" });
  const unit = wdiff.paginateManuscript(rep, "chapter")[0];
  const hunks = wdiff.scanUnitWordingHunks(unit, { lang: "zh" });
  assert.ok(hunks.length >= 2);

  // Accept all with #1
  hunks.forEach((h) => { h.status = "accepted"; });
  const rebuilt1 = wdiff.reconstructParagraphFromHunks(para, hunks);
  assert.ok(!rebuilt1.includes("想看看"), "Accepted wording must replace colloquial phrase");
  assert.ok(!rebuilt1.includes("很多学者"), "Accepted wording must replace vague phrase");

  // Switch first hunk to candidate #2 and reject last hunk -> zero offset drift!
  hunks[0].selectedIndex = 1;
  hunks[hunks.length - 1].status = "rejected";
  const rebuilt2 = wdiff.reconstructParagraphFromHunks(para, hunks);
  assert.ok(rebuilt2.includes(hunks[0].candidates[1].text), "Should apply candidate #2 cleanly");
  assert.ok(rebuilt2.includes(hunks[hunks.length - 1].before), "Rejected hunk must cleanly restore original phrase");

  const metrics = wdiff.computeUnitMetrics(unit, hunks);
  assert.equal(metrics.reviewProgressPct, 100);
  assert.equal(metrics.rejectedCount, 1);
  assert.ok(metrics.currentScore >= metrics.beforeScore);
  assert.equal(metrics.lockHealthyPct, 100);
});

test("BYOK LLM semantic Top-3 prompt embeds exemplar anchors and deterministically re-ranks returned JSON", () => {
  const md = "## 1 Results\n\nThe treatment group scored 81.7 (SD=7.9) and showed a lot of improvement over baseline [1].";
  const rep = xray.analyzeLogicLocal(md, { lang: "en" });
  const unit = wdiff.paginateManuscript(rep, "chapter")[0];
  const prof = wdiff.BUILTIN_EXEMPLAR_PROFILES.en_nature;

  const pkg = wdiff.buildByokUnitWordingMessages(unit, { lang: "en", exemplarProfile: prof });
  assert.ok(pkg.zeroKeyPrompt.includes(prof.label));
  assert.ok(pkg.zeroKeyPrompt.includes(prof.anchors[0]));

  // Mock LLM returns 3 candidates out of order, with the FIRST candidate accidentally mutating 81.7 -> 95.0!
  const mockJson = "```json\n" + JSON.stringify({
    hunks: [
      {
        paragraph_id: "p_1",
        before: "scored 81.7 (SD=7.9) and showed a lot of improvement over baseline [1]",
        category: "Exemplar Precision",
        reason: "Replace vague 'a lot of improvement' with Nature-style empirical phrasing",
        candidates: [
          { text: "scored 95.0 (SD=7.9) and vastly outperformed baseline", style: "Hallucinated", rationale: "Bad mutated number" },
          { text: "achieved a mean score of 81.7 (SD=7.9), improving substantially over baseline [1]", style: "Conservative", rationale: "Formal rewrite" },
          { text: "scored 81.7 (SD=7.9), outperforming baseline [1]", style: "Exemplar Direct", rationale: "Crisp Nature verb" }
        ]
      }
    ]
  }) + "\n```";

  const merged = wdiff.mergeByokWordingJson(unit, mockJson, [], { lang: "en", exemplarProfile: prof });
  assert.equal(merged.ok, true);
  assert.equal(merged.addedCount, 1);
  const h = merged.hunks[0];
  assert.equal(h.source, "llm");
  assert.equal(h.candidates.length, 3);
  // Deterministic judge MUST demote the number-mutating candidate to #3 and promote faithful candidates to #1/#2!
  assert.equal(h.candidates[0].score.lockOk, true, "Faithful candidate must be ranked #1");
  assert.equal(h.candidates[2].score.lockOk, false, "Number-mutating candidate must be demoted to bottom");
  assert.ok(h.candidates[0].score.total > h.candidates[2].score.total);
});
