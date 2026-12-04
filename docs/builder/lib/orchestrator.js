/* Pure-browser verifiable writing orchestrator (Zero-Python BYOK Harness).
 * Runs Diagnose -> Pre-Check -> SSE Stream -> Deterministic Gate -> Bounded Auto-Fix (<=2 rounds) -> LCS Diff.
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

  const SYSTEM_ZH =
    "你是 AI-prompts-writing 学术写作引擎。严格遵守以下底线：\n" +
    "1. 只依据用户提供材料落笔，绝不编造数据、参考文献、DOI、显著性或未执行的实验。\n" +
    "2. 完整保留原始数字、单位、样本量与限定条件；遇样本量或数字冲突时并列列出各版本并标明 [待作者确认]，绝不私自平均或择一覆盖。\n" +
    "3. 开题/未出结果阶段 (PRE_STUDY) 绝不把计划写成已完成发现，缺失项保留 [待补]。\n" +
    "4. 语言直白准确，去掉空泛套话与空洞自谦，输出可直接用于论文正文。";

  const SYSTEM_EN =
    "You are the AI-prompts-writing academic engine. Follow these hard rules:\n" +
    "1. Base every claim strictly on supplied materials; never invent data, citations, DOIs, p-values, or unrun experiments.\n" +
    "2. Preserve exact numbers, units, sample sizes, and scope caveats; when numbers conflict, list each version side-by-side marked [AUTHOR CONFIRMATION REQUIRED].\n" +
    "3. In PRE_STUDY state, never write planned work as completed results; keep missing items as [TBD].\n" +
    "4. Write directly and accurately, removing AI clichés and hollow apologies while preserving precision.";

  const PRICING_USD_PER_1M = {
    "deepseek-chat": [0.27, 1.1],
    "deepseek-reasoner": [0.55, 2.19],
    "gpt-4o-mini": [0.15, 0.6],
    "gpt-4o": [2.5, 10.0],
    "qwen-plus": [0.4, 1.2],
    "moonshot-v1-32k": [1.65, 1.65]
  };
  const USD_TO_CNY = 7.25;

  function isReasonerModel(model) {
    return /reasoner|deepseek-r1|\/r1|\bo1\b|\bo3\b/i.test(String(model || ""));
  }

  function resolveRepairModel(provider, model) {
    if ((provider === "deepseek" || provider === "deepseek_r1") && isReasonerModel(model)) {
      return "deepseek-chat";
    }
    return model;
  }

  function estimateCost(model, promptTokens, completionTokens) {
    const low = String(model || "").toLowerCase();
    let rates = [0.3, 1.2];
    if (low.includes("ollama") || low.includes(":")) {
      rates = [0, 0];
    } else {
      for (const [k, r] of Object.entries(PRICING_USD_PER_1M)) {
        if (low.includes(k)) {
          rates = r;
          break;
        }
      }
    }
    const p = Number(promptTokens) || 0;
    const c = Number(completionTokens) || 0;
    const usd = (p / 1e6) * rates[0] + (c / 1e6) * rates[1];
    return {
      prompt_tokens: p,
      completion_tokens: c,
      total_tokens: p + c,
      est_cost_usd: Number(usd.toFixed(6)),
      est_cost_cny: Number((usd * USD_TO_CNY).toFixed(5))
    };
  }

  async function streamOpenAICompat(cfg, messages, opts) {
    const fetchImpl = (opts && opts.fetchImpl) || root.fetch;
    const model = (opts && opts.model) || cfg.model;
    const signal = opts && opts.signal;
    const onReasoning = opts && opts.onReasoning;
    const onToken = opts && opts.onToken;

    const baseUrl = String(cfg.base_url || "").replace(/\/+$/, "");
    const endpoint = `${baseUrl}/chat/completions`;
    const body = {
      model,
      messages,
      stream: true,
      stream_options: { include_usage: true }
    };
    if (!isReasonerModel(model) && typeof cfg.temperature === "number") {
      body.temperature = cfg.temperature;
    }

    const headers = { "Content-Type": "application/json" };
    if (cfg.api_key) headers["Authorization"] = `Bearer ${cfg.api_key}`;

    let resp = await fetchImpl(endpoint, { method: "POST", headers, body: JSON.stringify(body), signal });
    // Retry once without stream_options if an upstream rejects it with 400
    if (resp.status === 400 && body.stream_options) {
      delete body.stream_options;
      resp = await fetchImpl(endpoint, { method: "POST", headers, body: JSON.stringify(body), signal });
    }
    if (!resp.ok || !resp.body) {
      const errTxt = await resp.text().catch(() => "");
      if (resp.status === 401) throw new Error("API Key 无效或未授权 (HTTP 401)");
      if (resp.status === 402) throw new Error("账户余额不足 (HTTP 402)");
      if (resp.status === 429) throw new Error("请求过于频繁或触发限流 (HTTP 429)");
      throw new Error(`HTTP ${resp.status}: ${errTxt.slice(0, 200)}`);
    }

    const reader = resp.body.getReader();
    const decoder = new TextDecoder("utf-8");
    let buf = "";
    let fullContent = "";
    let promptTokens = 0;
    let completionTokens = 0;

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const lines = buf.split(/\r?\n/);
      buf = lines.pop() || "";
      for (const raw of lines) {
        if (!raw.startsWith("data:")) continue;
        const chunk = raw.slice(5).trim();
        if (!chunk || chunk === "[DONE]") continue;
        let obj;
        try {
          obj = JSON.parse(chunk);
        } catch (e) {
          continue;
        }
        if (obj.usage) {
          if (obj.usage.prompt_tokens) promptTokens = Number(obj.usage.prompt_tokens);
          if (obj.usage.completion_tokens) completionTokens = Number(obj.usage.completion_tokens);
        }
        const delta = (obj.choices && obj.choices[0] && obj.choices[0].delta) || {};
        if (delta.reasoning_content && onReasoning) onReasoning(delta.reasoning_content);
        if (delta.content) {
          fullContent += delta.content;
          if (onToken) onToken(delta.content);
        }
      }
    }

    return { content: fullContent.trim(), promptTokens, completionTokens };
  }

  async function runBrowserHarness(params) {
    const gates = params.gates || root.APW;
    if (!gates || typeof gates.runDeterministicGate !== "function") {
      throw new Error("Gates engine not loaded.");
    }

    const emit = params.onEvent || (() => {});
    const cfg = params.providerConfig;
    const taskId = String(params.taskId || "6.3");
    const stage = taskId.split(".")[0];
    const lang = params.lang === "en" ? "en" : "zh";
    const timeState = params.timeState === "PRE_STUDY" ? "PRE_STUDY" : "POST_RESULTS";
    const sourceText = String(params.sourceText || "");
    const enableGates = params.enableGates !== false;
    const confirmedConflicts = Boolean(params.confirmedConflicts);
    const maxAutoFix = Math.max(0, Math.min(2, Number(params.maxAutoFixRounds ?? 2)));
    const signal = params.signal;
    const fetchImpl = params.fetchImpl || root.fetch;

    const preStudyLocked = timeState === "PRE_STUDY" && (taskId === "5.4" || taskId === "5.6");
    emit("stage_diagnosed", {
      task_id: taskId,
      stage,
      time_state: timeState,
      pre_study_lock_triggered: preStudyLocked
    });

    // 1. Pre-gen deterministic numeric conflict scan
    let conflictAlerts = [];
    if (enableGates && sourceText.trim()) {
      const t0 = Date.now();
      const scan = gates.scanNumbers(sourceText);
      conflictAlerts = (scan.alerts || []).filter((a) => a.code === "POTENTIAL_SAMPLE_SIZE_DISCREPANCY");
      emit("tool_result", {
        tool: "数字口径扫描",
        status: conflictAlerts.length ? "WARN" : "PASS",
        duration_ms: Date.now() - t0,
        distinct_sample_sizes: scan.distinct_sample_sizes
      });
    }

    // 2. Build system guardrails
    let sysPrompt = lang === "zh" ? SYSTEM_ZH : SYSTEM_EN;
    if (preStudyLocked) {
      sysPrompt +=
        lang === "zh"
          ? "\n【PRE_STUDY 硬锁】当前尚未获得实证结果，严禁撰写已完成发现或统计数字；仅输出结构化大纲与 [待补] 槽位。"
          : "\n[PRE_STUDY HARD LOCK] No empirical results exist yet; output ONLY structured outline slots with [TBD].";
    }
    if (conflictAlerts.length && !confirmedConflicts) {
      const vals = conflictAlerts[0].distinct_values || [];
      sysPrompt +=
        lang === "zh"
          ? `\n【原始材料样本量冲突 ${JSON.stringify(vals)}】严禁自行平均或择一覆盖，必须在输出中并列说明各版本并标明 [待作者确认]。`
          : `\n[SOURCE SAMPLE-SIZE CONFLICT ${JSON.stringify(vals)}] Never average or pick silently; list every conflicting figure and mark [AUTHOR CONFIRMATION REQUIRED].`;
    }

    const messages = [
      { role: "system", content: sysPrompt },
      { role: "user", content: String(params.assembledPrompt || "").trim() }
    ];

    let totalPromptTokens = 0;
    let totalCompletionTokens = 0;
    let latestOutput = "";
    let latestGate = { status: "SKIPPED", findings: [] };
    const maxRounds = 1 + (enableGates ? maxAutoFix : 0);

    for (let round = 1; round <= maxRounds; round++) {
      const useModel = round === 1 ? cfg.model : resolveRepairModel(cfg.provider, cfg.model);
      const res = await streamOpenAICompat(cfg, messages, {
        model: useModel,
        signal,
        fetchImpl,
        onReasoning: (delta) => emit("reasoning_token", { delta, round }),
        onToken: (delta) => emit("token", { delta, round })
      });

      totalPromptTokens += res.promptTokens;
      totalCompletionTokens += res.completionTokens;
      latestOutput = res.content;

      if (!enableGates || !latestOutput) break;

      const tg = Date.now();
      const gateRes = gates.runDeterministicGate(taskId, latestOutput, {
        sourceText,
        timeState
      });
      latestGate = gateRes;

      emit("tool_result", {
        tool: gateRes.gate,
        status: gateRes.status,
        duration_ms: Date.now() - tg,
        findings_count: (gateRes.findings || []).length
      });

      const willAutoFix = gateRes.status === "BLOCKED" && round < maxRounds;
      emit("gate_report", {
        gate: gateRes.gate,
        status: gateRes.status,
        blocker_count: gateRes.blocker_count || 0,
        findings: (gateRes.findings || []).slice(0, 10),
        round,
        will_auto_fix: willAutoFix
      });

      if (!willAutoFix) break;

      messages.push({ role: "assistant", content: latestOutput });
      const fixMsg =
        lang === "zh"
          ? "确定性质检拦截了以下硬性问题，请仅针对这些阻断项进行最小修补并重新输出完整正文，不得改动任何未提及的正确数字与事实：\n" +
            JSON.stringify(gateRes.findings.slice(0, 8), null, 2)
          : "The deterministic quality gate blocked this draft. Fix ONLY these blockers and output the revised text without altering valid numbers or facts:\n" +
            JSON.stringify(gateRes.findings.slice(0, 8), null, 2);
      messages.push({ role: "user", content: fixMsg });
      emit("token", { delta: "", round: round + 1, reset: true });
    }

    if (conflictAlerts.length && !confirmedConflicts) {
      emit("needs_confirmation", {
        conflict_code: "POTENTIAL_SAMPLE_SIZE_DISCREPANCY",
        distinct_values: conflictAlerts[0].distinct_values || [],
        message: conflictAlerts[0].message
      });
    }

    const diffHunks = gates.computeLineDiff(sourceText, latestOutput);
    const usage = estimateCost(cfg.model, totalPromptTokens, totalCompletionTokens);
    const donePayload = {
      final_text: latestOutput,
      gate_status: latestGate.status,
      diff_hunks: diffHunks,
      usage
    };
    emit("done", donePayload);
    return donePayload;
  }

  return {
    isReasonerModel,
    resolveRepairModel,
    estimateCost,
    streamOpenAICompat,
    runBrowserHarness
  };
});
