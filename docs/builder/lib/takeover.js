/* Pure-browser Mid-Flight Paper Takeover Engine (Zero-Dependency).
 * Performs offline project triage (sections, evidence assets, numeric conflicts, defensive/AI-slop debt),
 * lets authors choose between 3 explicit gap policies (expand_experiment / narrow_to_existing / placeholder_draft)
 * and 2 execution modes (HITL checkpointed vs Fast-Track one-click completion + 3-minute checklist).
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

  const STORAGE_KEY = "apw-takeover-session-v1";

  const CANONICAL_SECTIONS = [
    { key: "abstract", labelZh: "摘要", labelEn: "Abstract", re: /(?:^|\s)(?:摘要|内容提要)(?:$|\s|[：:（(])|\babstract\b/i },
    { key: "introduction", labelZh: "引言", labelEn: "Introduction", re: /(?:^|\s)(?:引言|绪论|导论|导言|研究背景)(?:$|\s|[：:（(])|\bintroduction\b/i },
    { key: "related_work", labelZh: "文献综述", labelEn: "Related Work", re: /(?:^|\s)(?:文献综述|相关研究|相关工作|研究综述)(?:$|\s|[：:（(])|\b(?:literature\s+review|related\s+work)\b/i },
    { key: "methods", labelZh: "材料与方法", labelEn: "Methods", re: /(?:^|\s)(?:材料与方法|研究方法|数据与方法|实验设计|方法论|方法)(?:$|\s|[：:（(])|\b(?:methods?|methodology|materials?\s+and\s+methods?)\b/i },
    { key: "results", labelZh: "结果", labelEn: "Results", re: /(?:^|\s)(?:研究结果|实验结果|实证结果|实证分析|数据分析|结果)(?:$|\s|[：:（(])|\b(?:results?|findings?)\b/i },
    { key: "discussion", labelZh: "讨论", labelEn: "Discussion", re: /(?:^|\s)(?:讨论与限制|讨论|局限性)(?:$|\s|[：:（(])|\b(?:discussion|limitations?)\b/i },
    { key: "conclusion", labelZh: "结论", labelEn: "Conclusion", re: /(?:^|\s)(?:结论与展望|结论|结语|总结)(?:$|\s|[：:（(])|\bconclusions?\b/i },
    { key: "references", labelZh: "参考文献", labelEn: "References", re: /(?:^|\s)(?:参考文献|引用文献)(?:$|\s|[：:（(])|\b(?:references?|bibliography)\b/i }
  ];

  const HEADING_RE = /^(?:#{1,4}\s+|第[一二三四五六七八九十\d]+[章节部分][\s　.:：]+|[1-9](?:\.\d)?[\s　、.]+)(.+)$/;
  const PLACEHOLDER_RE = /\[(?:待补|待作者确认|待确认|TBD|TODO|AUTHOR CONFIRMATION REQUIRED)[^\]\n]*\]/gi;
  const DOI_RE = /\b(10\.\d{4,9}\/[-._;()/:A-Za-z0-9]+)/g;
  const REVIEWER_RE = /(审稿人|审稿意见|修改意见|导师意见|返修|大修|小修|Reviewer\s*#?\d|R[1-4]\s*[:：]|major revision|minor revision)/i;
  const UNRUN_RE = /(尚未运行|尚未开始|未补做|未运行|暂无新实验|实验还没跑|还在跑|数据未出|未完成实验|not yet run|have not run|no results yet)/i;

  const SAMPLE_MIDFLIGHT = {
    zh:
      "# 高校本科生分段式写作提示对数值保真度的影响（半成品草稿）\n\n" +
      "## 1 引言\n" +
      "本文并不声称能解决所有学术写作问题，这只是一次粗浅的尝试，只能提供有限参考。" +
      "我们调研了 4 所高校共 N=320 名本科生的论文修改记录，想看看显式约束提示或许可能在一定程度上减少 AI 改稿时的数字漂移。\n\n" +
      "## 2 材料与方法\n" +
      "剔除缺失问卷后进入主分析的有效样本为 n=288（实验组 144 人、对照组 144 人）。\n" +
      "已有测量摘要：对照组均分 75.2（SD=8.4），数值误改率 18.4%；实验组均分 81.7（SD=7.9），数值误改率 3.1%，差值 6.5 个百分点（p=0.008）；但实验组首次准备耗时增加约 6 分钟。\n" +
      "注：导师建议补充的跨学科稳健性检验尚未运行；目前还缺结果、讨论、结论与摘要。",
    en:
      "# Effect of Staged Writing Scaffolds on Numeric Fidelity (Mid-Flight Draft)\n\n" +
      "## 1 Introduction\n" +
      "This paper does not claim to solve every writing challenge, and humbly attempts to explore staged scaffolds. " +
      "Across 4 universities (N=320 surveyed), these prompts may potentially suggest that explicit constraints could possibly reduce numeric drift.\n\n" +
      "## 2 Methods\n" +
      "After removing incomplete rows, n=288 valid logs entered the main analysis (144 treatment, 144 control).\n" +
      "Observed metrics: Control mean 75.2 (SD=8.4), numeric drift 18.4%; Treatment mean 81.7 (SD=7.9), drift 3.1%, +6.5 percentage points (p=0.008); setup time rose by ~6 minutes.\n" +
      "Note: Cross-discipline robustness check requested by advisor has not yet run; Results, Discussion, Conclusion, and Abstract are not written yet."
  };

  function detectSections(text) {
    const lines = String(text || "").split(/\r?\n/);
    const buckets = {};
    let curKey = null;

    for (const raw of lines) {
      const stripped = raw.trim();
      if (!stripped) continue;
      let matched = null;
      if (stripped.length <= 60) {
        const hm = HEADING_RE.exec(stripped);
        const cand = (hm ? hm[1] : stripped)
          .replace(/^[*# ：:[\]【】]+|[*# ：:[\]【】]+$/g, "")
          .replace(/^(?:第[一二三四五六七八九十\d]+[章节部分]|[\d]+(?:\.[\d]+)*)[　\s、.:：]+/, "")
          .trim();
        if (hm || stripped.startsWith("**") || stripped.length <= 18) {
          for (const sec of CANONICAL_SECTIONS) {
            if (sec.re.test(cand)) {
              matched = sec.key;
              break;
            }
          }
        }
      }
      if (matched) {
        curKey = matched;
        if (!buckets[curKey]) buckets[curKey] = [];
      } else if (curKey) {
        buckets[curKey].push(stripped);
      }
    }

    const found = {};
    for (const sec of CANONICAL_SECTIONS) {
      if (buckets[sec.key]) {
        const body = buckets[sec.key].join("\n");
        found[sec.key] = {
          key: sec.key,
          labelZh: sec.labelZh,
          labelEn: sec.labelEn,
          chars: body.length,
          hasBody: body.length >= 25,
          placeholders: (body.match(PLACEHOLDER_RE) || []).length
        };
      }
    }
    return found;
  }

  function extractDois(text) {
    const seen = new Set();
    const out = [];
    DOI_RE.lastIndex = 0;
    let m;
    while ((m = DOI_RE.exec(String(text || ""))) !== null) {
      const doi = m[1].replace(/[.,;)\]]+$/, "");
      if (!doi.endsWith("/") && !seen.has(doi.toLowerCase())) {
        seen.add(doi.toLowerCase());
        out.push(doi);
      }
    }
    return out;
  }

  function getGapPolicyOptions(lang, recommended) {
    const isZh = lang !== "en";
    const rec = recommended || "narrow_to_existing";
    return [
      {
        id: "expand_experiment",
        label: isZh ? "补实验 / 补数据后再写" : "Expand Experiments First",
        summary: isZh
          ? "暂不强写无依据结果，输出最小可执行补做清单并存断点；补齐数据后再续写。"
          : "Pause before drafting unsupported results, emit a minimal experiment checklist, and resume once real data arrives.",
        recommended: rec === "expand_experiment"
      },
      {
        id: "narrow_to_existing",
        label: isZh ? "仅据现有材料收窄完稿" : "Finish Within Current Data",
        summary: isZh
          ? "不补实验、不编造数据；自动将超纲主张收窄至现有材料边界，缺项平静写入局限，直出完稿。"
          : "Freeze current materials with zero fabrication; narrow claims to observed bounds, place limitations calmly once, and finish.",
        recommended: rec === "narrow_to_existing"
      },
      {
        id: "placeholder_draft",
        label: isZh ? "留 [待补] 槽位先出完整初稿" : "Full Skeleton with [TBD] Slots",
        summary: isZh
          ? "立即生成流畅完整的全篇稿件，仅在确缺数字/实验处保留显式 [待补] 槽位，后续有数直接替换。"
          : "Deliver a complete coherent draft now while marking every missing empirical value as an explicit [TBD] slot.",
        recommended: rec === "placeholder_draft"
      }
    ];
  }

  function analyzeMidflightProject(opts) {
    const o = opts || {};
    const gates = o.gatesLib || root.APW;
    const lang = o.lang === "en" ? "en" : "zh";
    const files = Array.isArray(o.files) ? o.files : [];
    const pastedText = String(o.pastedText || "").trim();
    const feedback = String(o.feedback || "").trim();
    const notes = Array.isArray(o.notes) ? o.notes : [];

    const proseBlocks = [];
    const csvFiles = [];
    for (const f of files) {
      const txt = String(f.text || "").trim();
      if (!txt) continue;
      if (f.kind === "csv") csvFiles.push({ name: f.name || "data.csv", summary: txt });
      proseBlocks.push(txt);
    }
    if (pastedText) proseBlocks.push(pastedText);
    for (const n of notes) {
      if (n && String(n.content || "").trim()) proseBlocks.push(`## ${n.taskId} ${n.title}\n${n.content}`);
    }

    const combinedProse = proseBlocks.join("\n\n").trim();
    const combinedAll = [combinedProse, feedback].filter(Boolean).join("\n\n");
    const sections = detectSections(combinedProse);
    const presentKeys = CANONICAL_SECTIONS.map((s) => s.key).filter((k) => Boolean(sections[k]));
    const coreOrder = ["abstract", "introduction", "methods", "results", "discussion", "conclusion"];
    const missingCore = coreOrder
      .filter((k) => !sections[k])
      .map((k) => {
        const meta = CANONICAL_SECTIONS.find((s) => s.key === k);
        return { key: k, labelZh: meta.labelZh, labelEn: meta.labelEn };
      });

    const scan = gates && typeof gates.scanNumbers === "function"
      ? gates.scanNumbers(combinedProse)
      : { distinct_sample_sizes: [], alerts: [] };
    const sampleSizes = scan.distinct_sample_sizes || [];
    const hasSampleConflict = sampleSizes.length > 1;

    const styleScan = combinedProse && gates && typeof gates.gateDraftStyle === "function"
      ? gates.gateDraftStyle(combinedProse, { mode: "polish" })
      : { findings: [] };
    const defensiveHits = (styleScan.findings || [])
      .filter((f) => ["DEFENSIVE_HOLLOW_APOLOGY", "OVERT_DEFENSIVE_DISAVOWAL", "STACKED_HEDGE_SLOP", "NEGATIVE_DISAVOWAL_CLUSTER", "AI_BUZZWORD_STACK", "AI_CLICHE_METAPHOR", "AI_ENGLISH_SLOP_CLICHE", "REFLEXIVE_NOT_X_BUT_Y"].includes(f.code))
      .map((f) => f.match || f.code);

    const dois = extractDois(combinedAll);
    const placeholders = combinedProse.match(PLACEHOLDER_RE) || [];
    const hasReviewerFeedback = Boolean(feedback || REVIEWER_RE.test(combinedProse));
    const hasUnrunExperiment = UNRUN_RE.test(combinedAll);
    const hasQuantData = csvFiles.length > 0 || /\b(?:p\s*[<=>]\s*0\.\d|SD\s*=|mean|均分|准确率|延迟)\b/i.test(combinedProse);
    const hasResultsBody = Boolean(sections.results && sections.results.hasBody);

    let studyTimeState = "PRE_STUDY";
    if (hasUnrunExperiment && !hasResultsBody && !hasQuantData) studyTimeState = "PRE_STUDY";
    else if (hasResultsBody || hasQuantData) studyTimeState = "POST_RESULTS";
    else if (combinedProse) studyTimeState = "IN_PROGRESS";

    const gaps = [];
    if (!combinedProse) {
      gaps.push({ code: "EMPTY_INPUT", severity: "HIGH", message: lang === "en" ? "No draft, notes, or data supplied yet." : "尚未放入任何草稿、数据或文献材料。" });
    }
    if (!hasResultsBody && !hasQuantData && combinedProse) {
      gaps.push({
        code: "MISSING_EMPIRICAL_RESULTS",
        severity: "HIGH",
        message: lang === "en"
          ? "No results section or quantitative CSV found: choose whether to run experiments first, narrow to current materials, or draft with [TBD] slots."
          : "未检测到实证结果正文或 CSV 数据：请决定先补实验，还是仅据现有材料收窄完稿或留 [待补] 槽位。"
      });
    } else if (hasUnrunExperiment) {
      gaps.push({
        code: "UNRUN_SUPPLEMENTAL_EXPERIMENT",
        severity: "HIGH",
        message: lang === "en"
          ? "Unrun supplemental experiment noted: never write it as completed; choose expand plan or narrow scope cleanly."
          : "材料提及存在尚未运行的补充实验/检验：严禁写成已完成，请选择补实验方案或据现有数据收窄完稿。"
      });
    }
    if (missingCore.length && combinedProse) {
      const names = missingCore.map((m) => (lang === "en" ? m.labelEn : m.labelZh)).join(lang === "en" ? ", " : "、");
      gaps.push({
        code: "MISSING_CORE_SECTIONS",
        severity: "MEDIUM",
        message: lang === "en" ? `Missing core sections: ${names}.` : `尚未检测到以下核心章节：${names}。`
      });
    }
    if (hasSampleConflict) {
      gaps.push({
        code: "SAMPLE_SIZE_CONFLICT",
        severity: "HIGH",
        message: lang === "en"
          ? `Multiple sample sizes detected (${sampleSizes.join(" vs ")}): confirm definitions before unifying.`
          : `检测到多处不同样本量口径（${sampleSizes.join(" vs ")}），建议确认口径或保留明确说明。`
      });
    }
    if (placeholders.length) {
      gaps.push({
        code: "OPEN_PLACEHOLDERS",
        severity: "MEDIUM",
        message: lang === "en"
          ? `${placeholders.length} open placeholder slot(s) found.`
          : `草稿中已有 ${placeholders.length} 处未填槽位（如 ${placeholders[0]}）。`
      });
    }
    if (defensiveHits.length) {
      gaps.push({
        code: "DEFENSIVE_OR_AI_SLOP",
        severity: "MEDIUM",
        message: lang === "en"
          ? `${defensiveHits.length} defensive/AI-slop pattern(s) detected; default anti-defensive polish recommended.`
          : `检测到 ${defensiveHits.length} 处防御性叠甲或 AI 套话（如“${defensiveHits[0]}”），将自动按反防御直陈精修。`
      });
    }

    const steps = [];
    const addStep = (taskId, labelZh, labelEn, section, reasonZh, reasonEn) => {
      if (steps.some((s) => s.taskId === taskId && s.section === section)) return;
      steps.push({
        id: `step_${steps.length + 1}_${taskId.replace(".", "_")}`,
        taskId,
        labelZh,
        labelEn,
        section,
        reason: lang === "en" ? reasonEn : reasonZh,
        enabled: true
      });
    };

    if (hasReviewerFeedback) {
      addStep("7.1", "核对原稿事实与冲突", "Audit facts & conflicts", "audit", "先暴露原稿数字与引文冲突。", "Surface numeric and citation conflicts first.");
      addStep("9.2", "联动改稿（守住未跑实验边界）", "Revise manuscript safely", "revision", "按审稿意见修订正文，不编造未跑实验。", "Revise text without inventing unrun experiments.");
      addStep("9.3", "生成逐条审稿回复信", "Draft point-by-point response", "response", "区分已改、待补实验与范围说明。", "Separate completed edits from planned experiments.");
      addStep("6.5", "反防御直陈终稿精修", "Anti-defensive final polish", "polish", "清除谦辞叠甲，守住数字与限定。", "Strip defensive hedging while keeping limits.");
    } else {
      if (presentKeys.length < 2) {
        addStep("3.2", "补齐论文结构与章节大纲", "Build completion outline", "outline", "已有材料较散，先锁定章节结构与证据分配。", "Map each section's claim and evidence first.");
      }
      if (!sections.introduction) {
        addStep("5.3", "补写引言（问题、缺口与贡献）", "Draft Introduction", "introduction", "缺失引言，需开门见山立论。", "Draft direct problem-gap-contribution opening.");
      }
      if (!sections.methods && (hasQuantData || sections.results || combinedProse.length >= 120)) {
        addStep("5.2", "补写材料与方法", "Draft Methods", "methods", "缺失方法说明，按实际记录写清复现步骤。", "Document actual materials and procedure.");
      }
      if (!sections.results && (hasQuantData || studyTimeState === "POST_RESULTS")) {
        addStep("5.4", "据现有数据补写结果", "Draft Results from existing data", "results", "已有数据记录但缺结果章节。", "Draft results preserving exact values and tradeoffs.");
      }
      if (!sections.discussion) {
        addStep("5.5", "补写讨论与实质局限", "Draft Discussion & Limitations", "discussion", "缺失讨论，交代替代解释与适用边界。", "Explain findings, alternatives, and scope bounds.");
      }
      if (!sections.conclusion) {
        addStep("5.6", "补写结论（收束核心发现）", "Draft Conclusion", "conclusion", "缺失结论，简洁强化有据记忆点。", "Reinforce verified takeaways without self-undermining.");
      }
      if (!sections.abstract) {
        addStep("5.7", "补写摘要（突出核心发现）", "Draft Abstract", "abstract", "缺失摘要，待核心正文齐备后精准提炼。", "Distill core findings and scope.");
      }
      if (combinedProse && (defensiveHits.length || presentKeys.length >= 3)) {
        addStep("6.3", "全文去 AI 味与反防御直陈精修", "De-slop & Anti-Defensive polish", "polish", "清除套话、预判免责与多层保留词。", "Remove AI clichés, overt disavowals, and stacked hedges.");
      }
      if (hasSampleConflict || presentKeys.length >= 2) {
        addStep("7.1", "跨章数字与事实终检", "Cross-chapter numeric audit", "audit", "交付前复核数字口径与引用支撑。", "Verify cross-chapter numbers before export.");
      }
    }

    if (!steps.length) {
      addStep("6.3", "全文去 AI 味与反防御直陈精修", "De-slop & Anti-Defensive polish", "polish", "已有完整章节，执行直陈润色。", "Apply direct anti-defensive polish.");
      addStep("7.1", "跨章数字与事实终检", "Cross-chapter numeric audit", "audit", "交付前复核事实一致性。", "Verify numeric consistency before export.");
    }

    const recommendedPolicy = hasUnrunExperiment && hasReviewerFeedback ? "expand_experiment" : "narrow_to_existing";
    const completionPct = Math.round(((6 - missingCore.length) / 6) * 100);

    return {
      studyTimeState,
      completionPct,
      totalChars: combinedProse.length,
      fileCount: files.length,
      csvCount: csvFiles.length,
      sectionsPresent: presentKeys.map((k) => sections[k]),
      sectionsMissing: missingCore,
      sampleSizes,
      hasSampleConflict,
      dois,
      placeholderCount: placeholders.length,
      defensiveCount: defensiveHits.length,
      defensiveSamples: defensiveHits.slice(0, 6),
      hasReviewerFeedback,
      hasUnrunExperiment,
      gaps,
      recommendedGapPolicy: recommendedPolicy,
      gapPolicyOptions: getGapPolicyOptions(lang, recommendedPolicy),
      recommendedSteps: steps,
      combinedSourceText: combinedAll
    };
  }

  function buildPolicyDirective(gapPolicy, mode, lang, gaps) {
    const isZh = lang !== "en";
    const gapText = Array.isArray(gaps) && gaps.length
      ? (isZh ? `\n已识别缺口：${gaps.slice(0, 5).map((g) => g.message || g).join("；")}` : `\nDetected gaps: ${gaps.slice(0, 5).map((g) => g.message || g).join("; ")}`)
      : "";

    let policyLine = "";
    if (gapPolicy === "expand_experiment") {
      policyLine = isZh
        ? "【缺口策略：补实验 / 补数据后再写】严禁编造未运行的实验或缺失样本；只输出最小可执行补做方案，停在数据补齐前。"
        : "[Gap Policy: Expand Experiments First] Never fabricate unrun experiments or missing samples; output only a minimal supplemental experiment plan.";
    } else if (gapPolicy === "placeholder_draft") {
      policyLine = isZh
        ? "【缺口策略：留 [待补] 槽位先出完整初稿】立即写出结构完整、衔接流畅的正文；凡材料未提供的确切数字、样本量或未运行实验，一律标为 `[待补：具体缺失项]`，绝不编造数值。"
        : "[Gap Policy: Full Skeleton with [TBD] Slots] Write complete coherent prose now; mark every missing empirical value or unrun test explicitly as `[TBD: specific item]`.";
    } else {
      policyLine = isZh
        ? "【缺口策略：仅据现有材料收窄完稿】冻结现有材料作为全部证据边界，绝不编造新实验、新数字或假 DOI；将超纲推论收窄至材料实际覆盖条件，缺失对比平静一次性写入局限，直接输出完整连贯正文。"
        : "[Gap Policy: Finish Within Current Data] Freeze supplied materials as the complete boundary with zero fabrication; narrow overbroad claims to observed conditions, state missing analyses calmly once, and output coherent prose.";
    }

    const modeLine = mode === "fast"
      ? (isZh
        ? "【执行模式：一键速成（Fast-Track）】按既定缺口策略直接产出完整可用成品，不在中途反问打断。"
        : "[Mode: Fast-Track] Produce complete ready-to-use text directly under the chosen policy without mid-run interruption.")
      : (isZh
        ? "【执行模式：HITL 人机协同】突出关键判断与待作者确认的口径冲突，保留清晰修改理由。"
        : "[Mode: HITL] Surface key judgment calls and numeric/scope conflicts clearly for author confirmation.");

    return `${policyLine}\n${modeLine}${gapText}`;
  }

  function buildSupplementalPlan(triage, lang) {
    const isZh = lang !== "en";
    const lines = [
      isZh ? "# 最小补实验 / 补数据行动清单" : "# Minimal Supplemental Experiment & Data Action Plan",
      "",
      isZh
        ? "已按「补实验 / 补数据后再写」暂停正文强写。请先补齐下方关键材料，再把新数据导入工作台续写；若决定不再补做，可随时切换为「仅据现有材料收窄完稿」。"
        : "Drafting paused under Expand Experiments First. Supply the missing items below and resume, or switch to Finish Within Current Data anytime.",
      ""
    ];
    const gaps = (triage && triage.gaps) || [];
    if (!gaps.length) {
      lines.push(isZh ? "- 当前未发现阻塞性实验缺口，可直接切换收窄/一键模式完稿。" : "- No blocking evidence gaps found; ready to proceed.");
    } else {
      gaps.forEach((g, idx) => {
        lines.push(`${idx + 1}. **[${g.code || "GAP"}]** ${g.message || g}`);
      });
    }
    return lines.join("\n");
  }

  function buildStepPrompt(opts) {
    const o = opts || {};
    const step = o.step;
    const isZh = o.lang !== "en";
    const label = isZh ? step.labelZh : step.labelEn;
    const policy = buildPolicyDirective(o.gapPolicy || "narrow_to_existing", o.mode || "hitl", o.lang, o.gaps);
    const parts = [policy];
    if (o.presetPrefix) parts.push(o.presetPrefix);
    parts.push(
      isZh
        ? `当前接手步骤：任务 ${step.taskId} · ${label}。\n请基于下方半成品材料与已定稿章节上下文完成本步写作/修改，默认遵守反防御直陈原则（直接立论、正向界定范围、删去预判否定免责与叠加保留词，完整保留原数字、不利权衡与单层必要限定词）。请直接给出清晰的二级标题与正文。`
        : `Active Takeover Step: Task ${step.taskId} · ${label}.\nComplete this step from the mid-flight materials and saved chapter context below. Apply anti-defensive directness by default (advance claims with positive scope, drop overt disclaimers and stacked hedges, preserve exact numbers, tradeoffs, and warranted single hedges). Output clean Markdown headings and prose.`
    );
    if (o.extraInstruction && String(o.extraInstruction).trim()) {
      parts.push((isZh ? "作者补充要求：" : "Author follow-up instruction: ") + String(o.extraInstruction).trim());
    }
    parts.push((isZh ? "=== 半成品原始材料 ===\n" : "=== Mid-Flight Source Materials ===\n") + String(o.sourceText || "").trim());
    return parts.join("\n\n---\n\n");
  }

  function buildZeroKeyPromptPack(opts) {
    const o = opts || {};
    const triage = o.triage || {};
    const isZh = o.lang !== "en";
    const steps = (o.steps || triage.recommendedSteps || []).filter((s) => s.enabled !== false);
    const stepList = steps.map((s, i) => `${i + 1}. [${s.taskId}] ${isZh ? s.labelZh : s.labelEn} — ${s.reason}`).join("\n");
    const present = (triage.sectionsPresent || []).map((s) => (isZh ? s.labelZh : s.labelEn)).join(isZh ? "、" : ", ") || (isZh ? "无" : "None");
    const missing = (triage.sectionsMissing || []).map((s) => (isZh ? s.labelZh : s.labelEn)).join(isZh ? "、" : ", ") || (isZh ? "无" : "None");
    const policy = buildPolicyDirective(o.gapPolicy || "narrow_to_existing", o.mode || "hitl", o.lang, triage.gaps);

    const header = isZh
      ? `请接手我写到一半的学术论文项目并按计划完稿。\n\n【本机体检摘要】\n- 当前状态：${triage.studyTimeState || "IN_PROGRESS"}（核心章节完成度 ${triage.completionPct || 0}%）\n- 已有章节：${present}\n- 缺失章节：${missing}\n- 样本量口径：${(triage.sampleSizes || []).join(" / ") || "未检测到"}\n\n${policy}\n\n【执行步骤】\n${stepList}\n\n【默认反防御与防幻觉要求】\n直接说清立论与正向范围，删去预判否定免责（如“本文并不声称/这并不是说”）与多层叠加保留词；不编造数据、文献、DOI 或未运行实验；完整保留原数字、不利指标权衡与单层必要限定词；完成后在文末附一份简短的《交稿前 3 分钟必核清单》。`
      : `Please take over my mid-flight academic paper project and complete it cleanly.\n\n[Local Triage Summary]\n- State: ${triage.studyTimeState || "IN_PROGRESS"} (Core section coverage ${triage.completionPct || 0}%)\n- Existing sections: ${present}\n- Missing sections: ${missing}\n- Sample sizes detected: ${(triage.sampleSizes || []).join(" / ") || "none"}\n\n${policy}\n\n[Planned Steps]\n${stepList}\n\n[Default Anti-Defensive & Integrity Rules]\nAdvance claims directly with positive scope; cut pre-emptive disclaimers and stacked hedges; never fabricate data, citations, DOIs, or unrun experiments; preserve exact numbers, unfavorable tradeoffs, and warranted single hedges; append a brief 3-Minute Author Checklist at the end.`;

    const parts = [header];
    if (o.presetPrefix) parts.push(o.presetPrefix);
    parts.push((isZh ? "=== 我的半成品材料 ===\n" : "=== My Mid-Flight Materials ===\n") + String(o.sourceText || triage.combinedSourceText || "").trim());
    return parts.join("\n\n---\n\n");
  }

  function build3MinChecklist(opts) {
    const o = opts || {};
    const triage = o.triage || {};
    const finalText = String(o.finalText || "");
    const gapPolicy = o.gapPolicy || "narrow_to_existing";
    const mode = o.mode || "fast";
    const isZh = o.lang !== "en";
    const completed = Array.isArray(o.completedSteps) ? o.completedSteps : [];

    const placeholders = finalText.match(PLACEHOLDER_RE) || [];
    const gates = o.gatesLib || root.APW;
    const scan = finalText && gates && typeof gates.scanNumbers === "function"
      ? gates.scanNumbers(finalText)
      : { distinct_sample_sizes: triage.sampleSizes || [] };
    const sampleSizes = scan.distinct_sample_sizes || [];
    const dois = finalText ? extractDois(finalText) : (triage.dois || []);

    const items = [];
    if (placeholders.length) {
      const uniq = Array.from(new Set(placeholders)).slice(0, 6).join("、");
      items.push(isZh ? `待补槽位（${placeholders.length} 处）：提交前请核实替换 ${uniq}` : `Open slots (${placeholders.length}): fill ${uniq} before submission.`);
    } else {
      items.push(isZh ? "待补槽位：未检出 [待补] / [TBD] 占位符。" : "Open slots: none remaining.");
    }

    if (sampleSizes.length > 1) {
      items.push(isZh ? `样本量口径冲突（${sampleSizes.join(" vs ")}）：请核实是否在正文交代清楚各口径定义。` : `Multiple sample sizes (${sampleSizes.join(" vs ")}): verify definitions are explicit.`);
    } else if (sampleSizes.length === 1) {
      items.push(isZh ? `样本量统一为 ${sampleSizes[0]}，请与原始表复核一次。` : `Unified sample size ${sampleSizes[0]}; double-check against raw table.`);
    }

    if (dois.length) {
      items.push(isZh ? `文中含 ${dois.length} 个 DOI，请点顶栏「文献核验」核实题录与引用支撑。` : `${dois.length} DOI(s) detected; verify via the DOI verifier.`);
    } else {
      items.push(isZh ? "文中未检出显式 DOI，请人工核对参考文献出处。" : "No explicit DOIs detected; verify reference entries manually.");
    }

    if (gapPolicy === "narrow_to_existing") {
      items.push(isZh ? "已按「仅据现有材料收窄完稿」处理：请快速核对摘要、讨论与结论的范围收窄是否符合预期。" : "Finished under Narrow-to-Existing: verify Abstract, Discussion, and Conclusion bounds.");
    } else if (gapPolicy === "placeholder_draft") {
      items.push(isZh ? "已按「留 [待补] 槽位先出完整初稿」处理：补回实验数字后可直接替换占位符。" : "Finished under Placeholder Draft: fill [TBD] slots once new data arrives.");
    }

    const blockedSteps = completed.filter((s) => s.gateStatus === "BLOCKED");
    if (blockedSteps.length) {
      items.push(
        isZh
          ? `有 ${blockedSteps.length} 步仍存门禁提醒（${blockedSteps.map((s) => s.taskId).join("、")}），请优先核对。`
          : `${blockedSteps.length} step(s) still carry gate alerts (${blockedSteps.map((s) => s.taskId).join(", ")}); review first.`
      );
    }

    const title = isZh ? "交稿前 3 分钟必核清单" : "3-Minute Author Checklist";
    const meta = isZh
      ? `模式：${mode === "fast" ? "一键速成" : "HITL 协同"} · 策略：${gapPolicy} · 已完成 ${completed.length} 步`
      : `Mode: ${mode} · Policy: ${gapPolicy} · ${completed.length} step(s) done`;
    return {
      title,
      meta,
      items,
      markdown: `# ${title}\n\n${meta}\n\n` + items.map((x) => `- ${x}`).join("\n")
    };
  }

  async function runTakeoverPipeline(params) {
    const p = params || {};
    const mode = p.mode === "fast" ? "fast" : "hitl";
    const gapPolicy = p.gapPolicy || "narrow_to_existing";
    const lang = p.lang === "en" ? "en" : "zh";
    const triage = p.triage || {};
    const steps = (p.steps || triage.recommendedSteps || []).filter((s) => s.enabled !== false);
    const gatesLib = p.gatesLib || root.APW;
    const notebookLib = p.notebookLib || root.APW;
    const orchestratorLib = p.orchestratorLib || root.APW;
    const litVerifyLib = p.litVerifyLib || root.APW;

    if (gapPolicy === "expand_experiment") {
      const planMd = buildSupplementalPlan(triage, lang);
      return {
        status: "PAUSED_FOR_EXPERIMENT",
        mode,
        gapPolicy,
        supplementalPlan: planMd,
        results: [],
        notes: Array.isArray(p.existingNotes) ? p.existingNotes.slice() : [],
        checklist: build3MinChecklist({ triage, finalText: planMd, gapPolicy, mode, completedSteps: [], lang, gatesLib })
      };
    }

    if (!orchestratorLib || typeof orchestratorLib.runBrowserHarness !== "function") {
      throw new Error("Orchestrator engine not loaded.");
    }

    let notes = Array.isArray(p.existingNotes) ? p.existingNotes.slice() : [];
    const results = Array.isArray(p.priorResults) ? p.priorResults.slice() : [];
    const startIdx = Math.max(0, Number(p.startIndex || 0));
    const endIdx = mode === "hitl" ? Math.min(steps.length, startIdx + 1) : steps.length;

    for (let idx = startIdx; idx < endIdx; idx++) {
      const step = steps[idx];
      if (p.onStepStart) p.onStepStart({ index: idx, total: steps.length, step });

      const nbCtx = notebookLib && typeof notebookLib.buildNotebookContext === "function"
        ? notebookLib.buildNotebookContext(notes, gatesLib)
        : { summary: "", combinedRaw: "" };

      const prompt = buildStepPrompt({
        step,
        sourceText: p.sourceText || triage.combinedSourceText || "",
        notebookContext: nbCtx.summary,
        gapPolicy,
        mode,
        lang,
        presetPrefix: p.presetPrefix || "",
        extraInstruction: idx === startIdx ? (p.extraInstruction || "") : "",
        gaps: triage.gaps || []
      });

      const done = await orchestratorLib.runBrowserHarness({
        gates: gatesLib,
        litVerify: litVerifyLib,
        providerConfig: p.providerConfig,
        assembledPrompt: prompt,
        taskId: step.taskId,
        lang,
        timeState: triage.studyTimeState === "PRE_STUDY" ? "PRE_STUDY" : "POST_RESULTS",
        sourceText: p.sourceText || triage.combinedSourceText || "",
        notebookContext: nbCtx.summary,
        notebookRawText: nbCtx.combinedRaw,
        enableGates: p.enableGates !== false,
        enableAutoDoi: p.enableAutoDoi !== false,
        confirmedConflicts: mode === "fast" || Boolean(p.confirmedConflicts),
        maxAutoFixRounds: Number(p.maxAutoFixRounds ?? 2),
        signal: p.signal,
        fetchImpl: p.fetchImpl,
        doiFetchImpl: p.doiFetchImpl,
        onEvent: (evName, evData) => {
          if (p.onStepEvent) p.onStepEvent({ index: idx, step, event: evName, data: evData });
        }
      });

      const stepRes = {
        index: idx,
        stepId: step.id,
        taskId: step.taskId,
        title: lang === "en" ? step.labelEn : step.labelZh,
        output: done.final_text || "",
        gateStatus: done.gate_status || "PASS",
        usage: done.usage || {}
      };
      results.push(stepRes);

      if (stepRes.output && notebookLib && typeof notebookLib.upsertNote === "function") {
        notes = notebookLib.upsertNote(notes, {
          taskId: step.taskId,
          title: stepRes.title,
          content: stepRes.output
        });
      }

      if (p.onStepDone) p.onStepDone({ index: idx, total: steps.length, step, result: stepRes, notes });
    }

    const orderedNotes = notebookLib && typeof notebookLib.sortNotesByStage === "function"
      ? notebookLib.sortNotesByStage(notes)
      : notes;
    const merged = notebookLib && typeof notebookLib.buildMergedManuscript === "function"
      ? notebookLib.buildMergedManuscript(orderedNotes, { title: lang === "en" ? "Completed Academic Manuscript" : "半成品接手完稿" })
      : { title: "Manuscript", sectionCount: orderedNotes.length, markdown: results.map((r) => r.output).join("\n\n") };

    const checklist = build3MinChecklist({
      triage,
      finalText: merged.markdown,
      gapPolicy,
      mode,
      completedSteps: results,
      lang,
      gatesLib
    });

    const finished = endIdx >= steps.length;
    return {
      status: finished ? "COMPLETED" : "AWAITING_CONFIRMATION",
      mode,
      gapPolicy,
      nextIndex: endIdx,
      totalSteps: steps.length,
      results,
      notes: orderedNotes,
      mergedManuscript: merged,
      checklist
    };
  }

  function loadTakeoverSession(storage) {
    const store = storage || (typeof localStorage !== "undefined" ? localStorage : null);
    if (!store) return null;
    try {
      const raw = store.getItem(STORAGE_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (e) {
      return null;
    }
  }

  function saveTakeoverSession(session, storage) {
    const store = storage || (typeof localStorage !== "undefined" ? localStorage : null);
    if (!store) return;
    try {
      store.setItem(STORAGE_KEY, JSON.stringify(session));
    } catch (e) {}
  }

  function clearTakeoverSession(storage) {
    const store = storage || (typeof localStorage !== "undefined" ? localStorage : null);
    if (!store) return;
    try {
      store.removeItem(STORAGE_KEY);
    } catch (e) {}
  }

  return {
    SAMPLE_MIDFLIGHT,
    analyzeMidflightProject,
    buildPolicyDirective,
    buildSupplementalPlan,
    buildStepPrompt,
    buildZeroKeyPromptPack,
    build3MinChecklist,
    runTakeoverPipeline,
    loadTakeoverSession,
    saveTakeoverSession,
    clearTakeoverSession
  };
});
