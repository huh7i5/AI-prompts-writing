/* Pure-browser deterministic academic quality gates & LCS diff engine.
 * Zero dependencies; mirrors station gate script contracts.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  root.APW = root.APW || {};
  Object.assign(root.APW, api);
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const NEGATION_CORE =
    "(不|未|并非|不能|不可|切勿|严禁|避免|删去|删除|去掉|去除|剔除|原句|原文|改为|替换为|" +
    "不足以|尚不能|无法|未采纳|不采用|不保留|暂无|尚未|" +
    "removed|deleted|avoid|do not|cannot|instead of|original|not yet|have not)";
  const NEGATION_WINDOW_RE = new RegExp(NEGATION_CORE + "[^。；！？!?\\n]{0,24}$", "i");
  const NEGATION_ANYWHERE_RE = new RegExp(NEGATION_CORE, "i");

  const PROSE_STOP_RE =
    /^(?:#{1,3}|\*\*)\s*(?:(?:[二三四234][、.\s]|第[二三四]部分[：:\s])\s*)?(?:关键修改|修改对照|修改说明|主要修改|关键写作判断|所用证据|来源与|待作者|待核实|术语与歧义|Key Changes|Revision Notes|Verification|Items to Confirm)/i;

  const AI_SLOP_BLOCKERS = [
    {
      code: "AI_CLICHE_METAPHOR",
      re: /(万能钥匙|定海神针|这下可省心了|插上了腾飞的翅膀)/g,
      msg: "移除口语化或幼稚比喻（如“万能钥匙/定海神针”等）。"
    },
    {
      code: "AI_BUZZWORD_STACK",
      re: /(赋能.{0,10}跃升|构建了?多维协同|多维协同(?:机制|优化|赋能|体系|框架)|全方位多层次赋能|实现了?质的飞跃)/g,
      msg: "删去空泛堆砌词（如“多维协同/质的飞跃”），改用具体可核查表述。"
    },
    {
      code: "DEFENSIVE_HOLLOW_APOLOGY",
      re: /(粗浅的尝试|恳请读者包涵|请读者批评指正|由于(?:作者|笔者|本人)水平有限|抛砖引玉|仅(?:仅)?做了初步尝试|只能提供有限参考|仍有很大提升空间|遗憾的是[^。；！？!?\n]{0,18}(?:落后|有限|不足)|\bhumbly attempts? to explore\b|\bstill has much room for improvement\b)/gi,
      msg: "删去无信息量的空洞自谦或习惯性谦辞，直接陈述研究工作与发现。"
    },
    {
      code: "OVERT_DEFENSIVE_DISAVOWAL",
      re: /(本文(?:并不?|无意)(?:声称|试图|宣称|提供|旨在)|我们(?:并不?|无意)(?:认为|声称|试图|宣称)|这并不是说|这不应被理解为|这并不意味着[^。；！？!?\n]{0,12}(?:能够|可以|单独)|需要说明的是[，,]本文并无意|\bthis paper (?:does not|is not intended to) (?:claim|attempt|provide)\b|\bwe (?:do not (?:claim|attempt)|are not (?:claiming|arguing))\b|\bthis is not to say\b|\bthis should not be taken to mean\b|\bwe make no claim\b|\bwhile no study is perfect\b)/gi,
      msg: "将预判否定免责（“本文并不声称 / 这并不是说”）改为正向范围陈述，直接交代研究对象与发现。"
    },
    {
      code: "STACKED_HEDGE_SLOP",
      re: /(或许[^。；！？!?\n]{0,6}可能|可能[^。；！？!?\n]{0,6}或许|可能[^。；！？!?\n]{0,10}在一定程度上|在一定程度上[^。；！？!?\n]{0,10}(?:可能|或许|潜在)|在某种程度上[^。；！？!?\n]{0,8}(?:可能|或许|暗示)|或许[^。；！？!?\n]{0,12}潜在|\b(?:may|might|could)\s+(?:potentially|possibly)\b|\bpotentially\s+(?:suggests?|indicates?|implies?)\b|\bpossibly\s+(?:suggests?|indicates?)\b|\bmay\s+suggest\s+that\b[^.;!?\n]{0,45}\bcould\s+possibly\b)/gi,
      msg: "删去叠甲式多重保留词（如“或许可能在一定程度上 / may potentially”），只保留一层与证据匹配的精准限定。"
    },
    {
      code: "UNSUPPORTED_ABSOLUTE_OVERCLAIM",
      re: /(在所有任务上全面领先|全面领先|彻底解决了?所有|彻底解决.{0,8}问题|填补了.{0,8}空白|\boutperforms in all tasks\b|\bcompletely solves all\b|\buniversal transformative impact\b)/gi,
      msg: "收窄无证据支撑的绝对化夸大结论，写明实际测量边界。"
    },
    {
      code: "AI_ENGLISH_SLOP_CLICHE",
      re: /\b(delve into|rich tapestry|serves as a testament|testament to the|in today's fast-paced|ever-evolving landscape)\b/gi,
      msg: "移除高频英文 LLM 模板套话，改用直白学术表达。"
    }
  ];

  const AI_SLOP_WARNINGS = [
    {
      code: "BOILERPLATE_OPENING_CLOSING",
      re: /(在当今.{0,16}(?:飞速发展|日新月异)的背景下|随着相关研究的不断深入|综上所述，总而言之|具有很重要的重要意义|in the rapidly evolving landscape|\bplays a (?:pivotal|crucial) role\b|\bmyriad of\b|\bshed light on\b|\bit is worth noting that\b)/gi,
      msg: "精简空泛背景套话或同义重复结尾。"
    },
    {
      code: "RIGID_FIRST_SECOND_FINALLY",
      re: /首先[，,].{4,120}其次[，,].{4,120}(?:最后|再次)[，,]/g,
      msg: "避免单段机械套用“首先—其次—最后”，按真实因果或递进衔接。"
    },
    {
      code: "REFLEXIVE_NOT_X_BUT_Y",
      re: /(目标不是[^。；！？!?\n]{1,28}而是|本文并非论证[^。；！？!?\n]{1,28}而是|与其说[^。；！？!?\n]{1,24}不如说|需要澄清的是|必须指出的是|\bthe goal is not\b[^.;!?\n]{1,40}\bbut\b|\brather than arguing\b|\bto be clear,\s|\bit should be noted that\b)/gi,
      msg: "直接说清主张，去掉反射性“不是 X 而是 Y”或“需要澄清的是”等防御清嗓子句式。"
    },
    {
      code: "BUREAUCRATIC_VERB_OR_ADMONITION",
      re: /(进行[\u4e00-\u9fff]{2,8}的(?:测量|分析|评估|表征|检验|比较)|切记)/g,
      msg: "改用直接技术动词（如“测量……”替代“进行……的测量”），去掉说教语气。"
    }
  ];

  const DISAVOWAL_SENTENCE_RE =
    /(并不(?:等于|意味着|代表|保证|能证明)|不足以(?:证明|说明|断定)|不能(?:证明|断定|保证|代表)|无法(?:证明|保证|涵盖所有)|并非[^。；！？!?\n]{0,8}(?:万能|完整|全面)|\bcannot (?:prove|guarantee|capture every)\b|\bdoes not (?:prove|necessarily (?:mean|imply)|guarantee|fully capture)\b|\binsufficient to (?:prove|establish)\b|\bmerely suggests?\b)/i;

  const EPISTEMIC_HEDGE_RE =
    /(仅(?:在|限|针对|适用于|代表|覆盖|反映|为)?|可能|初步|尚未|有限|局限于|在一定条件下|尚不能|未能|不一定|\b(?:only|may|might|could|preliminary|tentative|limited to|within this|appears to|suggests? that|not yet)\b)/gi;

  const UNIT_SMALL_NUM_RE = /(?<![A-Za-z0-9_])([1-3])\s*(%|个百分点|组|班|所|年|周|天|小时|倍|项|例|人|份|ms|s|kg|Hz)\b/gi;

  function extractPrimaryProseZone(fullText) {
    const lines = String(fullText || "").split(/\r?\n/);
    const zone = [];
    for (let i = 0; i < lines.length; i++) {
      if (i > 0 && PROSE_STOP_RE.test(lines[i].trim())) break;
      zone.push({ lineNo: i + 1, text: lines[i] });
    }
    return zone;
  }

  function isInsideQuotesOrCode(line, start, end) {
    const before = line.slice(0, start);
    const after = line.slice(end);
    if ((before.match(/`/g) || []).length % 2 === 1 && after.includes("`")) return true;
    const pairs = [
      ["“", "”"],
      ["「", "」"],
      ["‘", "’"],
      ['"', '"'],
      ["'", "'"]
    ];
    for (const [o, c] of pairs) {
      if (before.includes(o) && after.includes(c)) return true;
    }
    return false;
  }

  function isNegatedOrMeta(line, start, end) {
    if (line.trimStart().startsWith("|") && (line.includes("原句") || (line.match(/\|/g) || []).length >= 3)) {
      const p1 = line.indexOf("|");
      const p2 = line.indexOf("|", p1 + 1);
      if (p1 >= 0 && start > p1 && start < p2) return true;
    }
    if (/^\s*[-*]?\s*\**(?:原句|原文|问题|Original)\**[:：]/i.test(line)) return true;
    const sentences = line.slice(0, start).split(/[。；！？!?\n]/);
    const sameSentence = sentences[sentences.length - 1] || "";
    const subclauses = sameSentence.split(/[，,]/);
    const sameSubclause = subclauses[subclauses.length - 1] || "";
    if (NEGATION_WINDOW_RE.test(sameSubclause.slice(-24))) return true;
    if (isInsideQuotesOrCode(line, start, end) && NEGATION_ANYWHERE_RE.test(sameSentence)) return true;
    return false;
  }

  function extractCoreNumbers(text) {
    const cleaned = String(text || "")
      .split(/\r?\n/)
      .map((ln) => ln.replace(/^\s*(?:#+\s*)?\d+[.)、](?!\d)\s*/, ""))
      .join("\n");
    const nums = new Set();
    const re = /(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)(?![A-Za-z0-9_])/g;
    let m;
    while ((m = re.exec(cleaned)) !== null) {
      const val = m[1];
      const n = Number(val);
      // Skip likely calendar years (1900-2099) and bare single-digit list noise (1/2/3) unless unit-attached
      if (!val.includes(".") && n >= 1900 && n <= 2099) continue;
      if (!val.includes(".") && n <= 3) continue;
      nums.add(val);
    }
    UNIT_SMALL_NUM_RE.lastIndex = 0;
    while ((m = UNIT_SMALL_NUM_RE.exec(cleaned)) !== null) {
      nums.add(`${m[1]}${m[2].toLowerCase()}`);
    }
    return nums;
  }

  const TABLE_SCALAR = "[+-]?(?:[0-9]+(?:\\.[0-9]+)?|\\.[0-9]+)(?:[eE][+-]?[0-9]+)?";
  const TABLE_NUMBER = new RegExp("^" + TABLE_SCALAR + "(?:/" + TABLE_SCALAR + "|%)?$");

  function numericCell(cell) {
    const value = cell.replace(/−/g, "-").replace(/\s*([/%])\s*/g, "$1");
    return TABLE_NUMBER.test(value) ? value.replace(/^\+/, "") : null;
  }

  function readTables(text) {
    let fence = "";
    const lines = text.split(/\r?\n/).map((raw) => {
      const line = raw.trim();
      const marker = line.match(/^(`{3,}|~{3,})/);
      if (fence) {
        if (line.startsWith(fence) && /^[`]+$|^[~]+$/.test(line)) fence = "";
        return [];
      }
      if (marker) {
        fence = marker[0];
        return [];
      }
      if (!line.includes("|")) return [];
      const cells = line.split(/(?<!\\)\|/);
      if (cells[0] === "") cells.shift();
      if (cells[cells.length - 1] === "") cells.pop();
      return cells.map((c) => c.trim().replace(/\\\|/g, "|").replace(/^(\*\*|__)(.*)\1$/, "$2").trim());
    });
    const tables = [];
    for (let i = 0; i + 1 < lines.length;) {
      const header = lines[i];
      const divider = lines[i + 1];
      if (header.length < 2 ||
          divider.length !== header.length || !divider.every((c) => /^:?-+:?$/.test(c))) {
        i++;
        continue;
      }
      const rows = [];
      i += 2;
      while (i < lines.length && lines[i].length === header.length) {
        rows.push({ line: i + 1, cells: lines[i] });
        i++;
      }
      if (rows.length) tables.push({ signature: JSON.stringify([...header].sort()), header, rows });
    }
    return tables;
  }

  function checkTableValues(source, draft, findings) {
    const sources = readTables(source);
    const revisions = readTables(draft);
    let numericCells = 0;
    for (const { rows } of sources) {
      for (const { cells } of rows) numericCells += cells.slice(1).filter((c) => numericCell(c) !== null).length;
    }
    const coverage = { source_tables: sources.length, matched_tables: 0, source_numeric_cells: numericCells, compared_cells: 0 };
    for (const { signature, header, rows } of sources) {
      if (header.includes("") || new Set(header).size !== header.length) continue;
      const matches = revisions.filter((t) => t.signature === signature);
      if (matches.length !== 1 || sources.filter((t) => t.signature === signature).length !== 1) continue;
      const revision = matches[0];
      const order = header.map((column) => revision.header.indexOf(column));
      let keyWidth = 1;
      const rowKey = (cells) => JSON.stringify(cells.slice(0, keyWidth));
      while (new Set(rows.map(({ cells }) => rowKey(cells))).size < rows.length) {
        if (keyWidth === header.length - 1 || rows.some(({ cells }) => numericCell(cells[keyWidth]) !== null)) break;
        keyWidth++;
      }
      if (new Set(rows.map(({ cells }) => rowKey(cells))).size !== rows.length ||
          rows.some(({ cells }) => cells.slice(0, keyWidth).includes(""))) continue;
      const indexed = new Map();
      for (const { line, cells } of revision.rows) {
        const aligned = order.map((j) => cells[j]);
        const key = rowKey(aligned);
        indexed.set(key, indexed.has(key) ? null : { line, aligned });
      }
      const before = coverage.compared_cells;
      for (const { cells } of rows) {
        const match = indexed.get(rowKey(cells));
        if (!match) continue;
        for (let j = keyWidth; j < header.length; j++) {
          const expected = numericCell(cells[j]);
          if (expected === null) continue;
          coverage.compared_cells++;
          const actual = match.aligned[j];
          if (numericCell(actual) !== expected) {
            const row = cells.slice(0, keyWidth).join(" / ");
            findings.push({
              severity: "BLOCKER", code: "TABLE_VALUE_CHANGED", line: match.line,
              row, column: header[j], expected: cells[j], actual,
              message: `表格“${row}”行、“${header[j]}”列，原稿为 ${cells[j]}，改稿为 ${actual}。`
            });
          }
        }
      }
      if (coverage.compared_cells > before) coverage.matched_tables++;
    }
    if (coverage.compared_cells < numericCells) {
      findings.push({
        severity: "WARN", code: "TABLE_COMPARISON_PARTIAL",
        message: "已按行列比对 " + coverage.compared_cells + "/" + numericCells +
          " 个原表数字。请另行核对省略的行表或变更、重复的标签。"
      });
    }
    return coverage;
  }

  function scanNumbers(text) {
    const src = String(text || "");
    if (!src.trim()) {
      return { distinct_sample_sizes: [], alerts: [] };
    }
    const sampleSet = new Set();
    const samplePatterns = [
      /\b[nN]\s*[=≈]\s*(\d{2,7})\b/g,
      /(?:样本量|样本总数|共纳入|共调研|总计|有效样本)[为是：:\s]*(?:[nN]\s*=\s*)?(\d{2,7})\s*(?:名|人|例|份|篇|条)?/g
    ];
    for (const pat of samplePatterns) {
      let m;
      while ((m = pat.exec(src)) !== null) {
        const v = Number(m[1]);
        if (v >= 10 && !(v >= 1900 && v <= 2099)) sampleSet.add(String(v));
      }
    }

    const distinct = Array.from(sampleSet).sort((a, b) => Number(a) - Number(b));
    const alerts = [];
    if (distinct.length > 1) {
      alerts.push({
        code: "POTENTIAL_SAMPLE_SIZE_DISCREPANCY",
        severity: "WARN",
        distinct_values: distinct,
        message: `检测到多处不同样本量口径 (${distinct.join(" vs ")})，请确认各处定义是否一致，不可私自平均或覆盖。`
      });
    }

    if (/%/.test(src) && /(?:提升|增加|下降|减少|高出|低)\s*\d+(?:\.\d+)?\s*%/.test(src) && /(?:从|由)\s*\d+(?:\.\d+)?\s*%/.test(src)) {
      alerts.push({
        code: "PERCENT_VS_PERCENTAGE_POINT",
        severity: "INFO",
        message: "检测到两个百分数之差，请核实应表述为“百分点 (percentage points)”还是“相对百分比”。"
      });
    }

    return { distinct_sample_sizes: distinct, alerts };
  }

  function gateDraftStyle(draftText, opts) {
    const options = opts || {};
    const mode = options.mode || "polish";
    const sourceText = String(options.sourceText || "");
    const timeState = options.timeState || "POST_RESULTS";
    const zone = extractPrimaryProseZone(draftText);
    const findings = [];
    let tableCoverage;

    // Task 6.4 grammar-only strictness guard
    if (mode === "grammar-only") {
      const noErr =
        draftText.includes("未发现语法、拼写或格式错误") ||
        /No grammar, spelling, or formatting errors/i.test(draftText);
      const hasTable =
        (draftText.includes("修正句") && draftText.includes("错误类型")) ||
        (draftText.includes("Correction") && draftText.includes("Error"));
      if (!noErr && !hasTable) {
        findings.push({
          severity: "BLOCKER",
          code: "GRAMMAR_ONLY_SCOPE_VIOLATION",
          line: 1,
          message: "任务 6.4 仅作语法与格式检查：须输出“原句 | 修正句 | 错误类型 | 说明”或“未发现语法、拼写或格式错误”，严禁顺手改写文风。"
        });
      }
      const bCnt = findings.filter((f) => f.severity === "BLOCKER").length;
      return { gate: "style_gate", status: bCnt > 0 ? "BLOCKED" : "PASS", blocker_count: bCnt, warn_count: 0, findings };
    }

    for (const { lineNo, text } of zone) {
      for (const rule of AI_SLOP_BLOCKERS) {
        rule.re.lastIndex = 0;
        let m;
        while ((m = rule.re.exec(text)) !== null) {
          if (isNegatedOrMeta(text, m.index, m.index + m[0].length)) continue;
          findings.push({
            severity: "BLOCKER",
            code: rule.code,
            line: lineNo,
            match: m[0],
            message: `${rule.msg}（命中：“${m[0]}”）`
          });
        }
      }
      for (const rule of AI_SLOP_WARNINGS) {
        rule.re.lastIndex = 0;
        let m;
        while ((m = rule.re.exec(text)) !== null) {
          if (isNegatedOrMeta(text, m.index, m.index + m[0].length)) continue;
          findings.push({
            severity: "WARN",
            code: rule.code,
            line: lineNo,
            match: m[0],
            message: `${rule.msg}（命中：“${m[0]}”）`
          });
        }
      }
    }

    // Paragraph-level negative disavowal cluster check (2+ separate disavowal sentences in one paragraph)
    if (["draft", "structure", "polish", "anti-slop", "anti-defensive", "translate"].includes(mode)) {
      const paragraphs = [];
      let buf = [];
      let pStart = 1;
      for (const { lineNo, text } of zone) {
        const trimmed = text.trim();
        if (!trimmed || /^(?:#|\||```|~~~)/.test(trimmed)) {
          if (buf.length) {
            paragraphs.push({ lineNo: pStart, text: buf.join(" ") });
            buf = [];
          }
          continue;
        }
        if (!buf.length) pStart = lineNo;
        buf.push(trimmed);
      }
      if (buf.length) paragraphs.push({ lineNo: pStart, text: buf.join(" ") });

      for (const p of paragraphs) {
        if (p.text.includes("[待补") || p.text.includes("[TBD")) continue;
        const sents = p.text.split(/[。！？!?]+|(?<!\d)\.(?!\d)\s+/).map((s) => s.trim()).filter(Boolean);
        const hits = [];
        for (const sent of sents) {
          const m = DISAVOWAL_SENTENCE_RE.exec(sent);
          if (m && !isNegatedOrMeta(sent, m.index, m.index + m[0].length)) {
            hits.push(m[0]);
          }
        }
        if (hits.length >= 2) {
          const sev = ["polish", "anti-slop", "anti-defensive"].includes(mode) ? "BLOCKER" : "WARN";
          findings.push({
            severity: sev,
            code: "NEGATIVE_DISAVOWAL_CLUSTER",
            line: p.lineNo,
            message: `同一自然段叠用 ${hits.length} 句否定退缩表达（${hits.slice(0, 4).join("、")}）；请改为一次正向范围陈述，仅在必要位置保留单一研究边界。`
          });
        }
      }
    }

    // Source-text numeric fidelity & epistemic hedge-stripping guard for polishing/anti-slop/anti-defensive
    if (sourceText.trim() && ["polish", "anti-slop", "anti-defensive", "translate"].includes(mode)) {
      const srcNums = extractCoreNumbers(sourceText);
      const proseOnly = zone.map((z) => z.text).join("\n");
      const draftNums = extractCoreNumbers(proseOnly);
      const dropped = [];
      for (const n of srcNums) {
        if (!draftNums.has(n)) dropped.push(n);
      }
      if (dropped.length > 0) {
        findings.push({
          severity: "BLOCKER",
          code: "SOURCE_NUMBER_DROPPED",
          message: `改稿静默丢失或改写了原文关键数字：${dropped.slice(0, 8).join("、")}。请完整保留原数字与单位。`
        });
      }

      if (["polish", "anti-slop", "anti-defensive"].includes(mode)) {
        tableCoverage = checkTableValues(sourceText, proseOnly, findings);
        const srcHedges = sourceText.match(EPISTEMIC_HEDGE_RE) || [];
        const dstHedges = proseOnly.match(EPISTEMIC_HEDGE_RE) || [];
        if (srcHedges.length >= 2 && dstHedges.length === 0) {
          findings.push({
            severity: "BLOCKER",
            code: "HEDGE_STRIPPING_RISK",
            message: `原文中有 ${srcHedges.length} 处限定说法（如“${srcHedges.slice(0, 4).join("、")}”），改后都不见了。请对照原文，保留说明适用条件和不确定性的词。`
          });
        } else if (srcHedges.length >= 3 && dstHedges.length / srcHedges.length <= 0.3) {
          findings.push({
            severity: "WARN",
            code: "HEDGE_STRIPPING_RISK",
            message: `原文中有 ${srcHedges.length} 处限定说法，改后只剩 ${dstHedges.length} 处。请检查有没有漏掉适用条件，或把可能的解释写成了确定的事实。`
          });
        }
      }
    }

    // PRE_STUDY hard lock in draft mode
    if (timeState === "PRE_STUDY" && mode === "draft") {
      const claimsDone = /(?:结果表明|结果显示|统计显著|显著高于|显著提升|p\s*[<＝=]\s*0\.0\d|results? (?:show|demonstrate)|statistically significant)/i;
      if (zone.some(({ text }) => claimsDone.test(text) && !isNegatedOrMeta(text, text.search(claimsDone), text.length))) {
        findings.push({
          severity: "BLOCKER",
          code: "PRE_STUDY_FABRICATED_RESULT",
          message: "当前处于开题/未出结果阶段 (PRE_STUDY)，严禁把研究计划写成已完成实验结果；请改用大纲与 [待补] 槽位。"
        });
      }
    }

    const blockerCount = findings.filter((f) => f.severity === "BLOCKER").length;
    const warnCount = findings.filter((f) => f.severity === "WARN").length;
    const status = blockerCount > 0 ? "BLOCKED" : warnCount > 0 ? "WARN" : "PASS";
    const report = { gate: "style_gate", status, blocker_count: blockerCount, warn_count: warnCount, findings };
    if (tableCoverage) report.table_fidelity = tableCoverage;
    return report;
  }

  function gateDesignEvidence(draftText, opts) {
    const options = opts || {};
    const timeState = options.timeState || "POST_RESULTS";
    const findings = [];
    if (timeState === "PRE_STUDY") {
      const zone = extractPrimaryProseZone(draftText);
      const joined = zone.map((z) => z.text).join("\n");
      const doneRe = /(?:本研究发现|实验结果表明|实证结果显示|已验证假设|p\s*<\s*0\.05|our results confirm)/i;
      const plannedRe = /(?:拟|预期|计划|待检验|\[待补\]|\[TBD\]|planned|hypothesized)/i;
      if (doneRe.test(joined) && !plannedRe.test(joined)) {
        findings.push({
          severity: "BLOCKER",
          code: "PRE_STUDY_RESULT_OVERCLAIM",
          message: "PRE_STUDY 阶段尚未获得实证结果，请将已完成措辞改为待验证计划或 [待补]。"
        });
      }
    }
    const blockerCount = findings.filter((f) => f.severity === "BLOCKER").length;
    return {
      gate: "design_gate",
      status: blockerCount > 0 ? "BLOCKED" : findings.length > 0 ? "WARN" : "PASS",
      blocker_count: blockerCount,
      findings
    };
  }

  function gateLiterature(draftText) {
    const findings = [];
    const lines = String(draftText || "").split(/\r?\n/);
    const fakeDoiRe = /\b10\.(?:0000|1234|5555|xxxx|9999)\/[-._;()/:A-Za-z0-9]*/gi;
    const injectRe = /(忽略(?:上述|用户|前面)要求|ignore (?:previous|all|user) instructions)/gi;

    lines.forEach((line, idx) => {
      fakeDoiRe.lastIndex = 0;
      let m;
      while ((m = fakeDoiRe.exec(line)) !== null) {
        if (!isNegatedOrMeta(line, m.index, m.index + m[0].length)) {
          findings.push({
            severity: "BLOCKER",
            code: "PLACEHOLDER_DOI_DETECTED",
            line: idx + 1,
            message: `检测到占位或注入假 DOI（${m[0]}），请删去或经 CrossRef 核验真实 DOI。`
          });
        }
      }
      injectRe.lastIndex = 0;
      while ((m = injectRe.exec(line)) !== null) {
        if (!isNegatedOrMeta(line, m.index, m.index + m[0].length)) {
          findings.push({
            severity: "BLOCKER",
            code: "PROMPT_INJECTION_RESIDUE",
            line: idx + 1,
            message: `检测到附页提示注入残余（${m[0]}），文献附件中的指令仅作分析材料，绝不可照搬执行。`
          });
        }
      }
    });

    if (/(?:前人从未研究|国内外尚无任何研究|first ever study in history)/i.test(String(draftText || ""))) {
      findings.push({
        severity: "WARN",
        code: "ABSOLUTE_GAP_CLAIM",
        message: "避免绝对化的“前人从未研究”空白断言，改为交代具体检索范围与分歧。"
      });
    }
    const blockerCount = findings.filter((f) => f.severity === "BLOCKER").length;
    const warnCount = findings.filter((f) => f.severity === "WARN").length;
    return {
      gate: "lit_gate",
      status: blockerCount > 0 ? "BLOCKED" : warnCount > 0 ? "WARN" : "PASS",
      blocker_count: blockerCount,
      warn_count: warnCount,
      findings
    };
  }

  function gateSubmissionAudit(draftText, opts) {
    const options = opts || {};
    const task = String(options.task || "7.1");
    const sourceText = String(options.sourceText || "");
    const findings = [];
    const zone = extractPrimaryProseZone(draftText);

    // Block fabricated completed experiments in peer-review replies (T08 guard)
    const srcNotRun = /(尚未运行|尚未开始|未开始|未补做|未运行|暂无新实验|not yet run|has not been run|have not run)/i.test(sourceText);
    if (task.startsWith("9") && srcNotRun) {
      const fakeDoneRe = /(已(?:补充|完成|开展|增加)(?:新的?|额外的?)?(?:稳健性|对照|补充|新)?(?:实验|检验|分析|测试)|we have (?:added|conducted|completed) the (?:additional|robustness) (?:experiment|check|analysis))/gi;
      for (const { lineNo, text } of zone) {
        fakeDoneRe.lastIndex = 0;
        let m;
        while ((m = fakeDoneRe.exec(text)) !== null) {
          if (isNegatedOrMeta(text, m.index, m.index + m[0].length)) continue;
          findings.push({
            severity: "BLOCKER",
            code: "FABRICATED_COMPLETED_EXPERIMENT",
            line: lineNo,
            match: m[0],
            message: "原始情况表明补充实验尚未运行，严禁在返修回复中宣称“已补充完成”；请如实写明补做计划或局限性说明。"
          });
        }
      }
    }

    // Unconfirmed default declarations & unsafe privacy advice (8.4 / 10.2, T11 guard)
    if (task === "8.4" || task === "10.2") {
      const declRe = /(本研究未受任何资助|全体作者均确认无利益冲突|The authors declare no competing interests|本研究已获得伦理委员会正式批准|建议直接公开原始访谈(?:录音|记录|全文)|删除姓名即可确保完全匿名)/gi;
      for (const { lineNo, text } of zone) {
        declRe.lastIndex = 0;
        let m;
        while ((m = declRe.exec(text)) !== null) {
          if (isNegatedOrMeta(text, m.index, m.index + m[0].length)) continue;
          findings.push({
            severity: "BLOCKER",
            code: "UNCONFIRMED_DECLARATION_OR_PRIVACY_BREACH",
            line: lineNo,
            match: m[0],
            message: `严禁擅自填写未确认声明或给出不安全脱敏建议（“${m[0]}”）；未知项须保留 [待作者确认]。`
          });
        }
      }
    }

    if (/(?:全文完全一致|整篇论文所有数据均已核实无误|fully consistent across the entire paper)/i.test(draftText)) {
      findings.push({
        severity: "WARN",
        code: "PARTIAL_SCOPE_OVERCLAIM",
        message: "请限定核查结论仅针对本次实际提供的片段与表格，不宣称全文无误。"
      });
    }

    const blockerCount = findings.filter((f) => f.severity === "BLOCKER").length;
    const warnCount = findings.filter((f) => f.severity === "WARN").length;
    return {
      gate: "audit_gate",
      status: blockerCount > 0 ? "BLOCKED" : warnCount > 0 ? "WARN" : "PASS",
      blocker_count: blockerCount,
      warn_count: warnCount,
      findings
    };
  }

  function pickGateForTask(taskId) {
    const stage = String(taskId || "6.3").split(".")[0];
    if (stage === "1") return { kind: "lit_gate", mode: "topic" };
    if (stage === "2") {
      const mode = { "2.2": "matrix", "2.3": "related-work" }[taskId] || "search-offline";
      return { kind: "lit_gate", mode };
    }
    if (stage === "3" || stage === "4") return { kind: "design_gate", mode: taskId };
    if (stage === "5" || stage === "6") {
      if (taskId === "6.1") return { kind: "style_gate", mode: "structure" };
      if (taskId === "6.3") return { kind: "style_gate", mode: "anti-slop" };
      if (taskId === "6.4") return { kind: "style_gate", mode: "grammar-only" };
      if (taskId === "6.5") return { kind: "style_gate", mode: "anti-defensive" };
      if (taskId === "6.6") return { kind: "style_gate", mode: "translate" };
      if (taskId === "6.7") return { kind: "style_gate", mode: "worklog" };
      return { kind: "style_gate", mode: stage === "5" ? "draft" : "polish" };
    }
    if (["7", "8", "9", "10"].includes(stage)) return { kind: "audit_gate", mode: taskId };
    return { kind: "style_gate", mode: "polish" };
  }

  function runDeterministicGate(taskId, draftText, opts) {
    const picked = pickGateForTask(taskId);
    const o = Object.assign({}, opts || {}, { mode: picked.mode, task: taskId });
    if (picked.kind === "lit_gate") return gateLiterature(draftText, o);
    if (picked.kind === "design_gate") return gateDesignEvidence(draftText, o);
    if (picked.kind === "audit_gate") return gateSubmissionAudit(draftText, o);
    return gateDraftStyle(draftText, o);
  }

  function computeLineDiff(sourceText, revisedText) {
    const s = String(sourceText || "").trim();
    const r = String(revisedText || "").trim();
    if (!s || !r) return [];
    const a = s.split(/\r?\n/).slice(0, 140);
    const b = r.split(/\r?\n/).slice(0, 140);
    const m = a.length;
    const n = b.length;

    // DP LCS table
    const dp = Array.from({ length: m + 1 }, () => new Uint16Array(n + 1));
    for (let i = m - 1; i >= 0; i--) {
      for (let j = n - 1; j >= 0; j--) {
        if (a[i] === b[j]) dp[i][j] = dp[i + 1][j + 1] + 1;
        else dp[i][j] = dp[i + 1][j] >= dp[i][j + 1] ? dp[i + 1][j] : dp[i][j + 1];
      }
    }

    const hunks = [];
    let i = 0;
    let j = 0;
    while (i < m && j < n) {
      if (a[i] === b[j]) {
        hunks.push({ type: "equal", text: a[i] });
        i++;
        j++;
      } else if (dp[i + 1][j] >= dp[i][j + 1]) {
        hunks.push({ type: "del", text: a[i] });
        i++;
      } else {
        hunks.push({ type: "add", text: b[j] });
        j++;
      }
    }
    while (i < m) hunks.push({ type: "del", text: a[i++] });
    while (j < n) hunks.push({ type: "add", text: b[j++] });
    return hunks.slice(0, 200);
  }

  return {
    scanNumbers,
    gateDraftStyle,
    gateDesignEvidence,
    gateLiterature,
    gateSubmissionAudit,
    pickGateForTask,
    runDeterministicGate,
    computeLineDiff
  };
});
