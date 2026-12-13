/* Read-only evidence snapshots. Only an authenticated loadRun may write an author decision. */
(function (root) {
  "use strict";

  const statuses = {
    supports: ["有依据", "Supported"], contradicts: ["与出处冲突", "Conflicts with source"],
    insufficient: ["证据不足", "Insufficient evidence"], pending: ["待核对", "Review needed"],
    stale: ["需重查", "Recheck required"], ambiguous: ["原句位置不明", "Ambiguous sentence"]
  };
  const actions = {
    confirmed: ["作者已确认", "Author confirmed"], pending: ["作者标记待查", "Flagged for review"],
    replace: ["更换出处", "Source changed"], locate: ["选定原句", "Occurrence selected"]
  };
  const isObject = item => item && typeof item === "object" && !Array.isArray(item);
  const nonempty = text => typeof text === "string" && text.trim() !== "";
  const validVersion = value => Number.isSafeInteger(value) && value >= 0;
  const currentSource = link => link.sources.find(source => source.id === link.source_id);

  function validatePacket(packet) {
    if (!isObject(packet) || packet.schema_version !== 1 || !Array.isArray(packet.links)
        || !validVersion(packet.revision) || !nonempty(packet.run_id) || !nonempty(packet.draft_sha256)) {
      throw new Error("Invalid evidence record");
    }
    const ids = new Set();
    for (const link of packet.links) {
      if (!isObject(link) || !nonempty(link.id) || ids.has(link.id) || !nonempty(link.sentence)
          || !nonempty(link.status) || !Object.hasOwn(statuses, link.status) || !Array.isArray(link.sources)
          || (link.decision != null && !["confirmed", "pending"].includes(link.decision))
          || (link.history != null && (!Array.isArray(link.history) || !link.history.every(isObject)))
          || (link.positions != null && (!Array.isArray(link.positions) || !link.positions.every(p =>
            isObject(p) && validVersion(p.start) && p.end === p.start + Array.from(link.sentence).length)))
          || (link.checks != null && (!Array.isArray(link.checks) || !link.checks.every(check =>
            isObject(check) && Array.isArray(check.required) && check.required.every(nonempty))))) {
        throw new Error("Invalid evidence link");
      }
      ids.add(link.id);
      const sources = new Set();
      for (const source of link.sources) {
        if (!isObject(source) || !nonempty(source.id) || sources.has(source.id)
            || !nonempty(source.status) || !Object.hasOwn(statuses, source.status)
            || (source.calculation != null && !isObject(source.calculation))
            || (source.calculation?.inputs != null && !Array.isArray(source.calculation.inputs))) {
          throw new Error("Invalid source");
        }
        sources.add(source.id);
      }
      if ((sources.size || link.source_id) && !sources.has(link.source_id)) throw new Error("Unknown source");
      if (link.decision === "confirmed" && !canConfirm(link)) throw new Error("Invalid confirmation");
    }
    return packet;
  }

  function safeUrl(url) {
    try {
      const link = new URL(url);
      if (link.protocol === "https:" && !link.username && !link.password) return link.href;
    } catch { /* not a public link */ }
    return null;
  }

  function trialResult(link, sentence) {
    if (link.sentence === sentence) return null;
    const missed = (link.checks || []).filter(check =>
      !check.required.some(fragment => sentence.includes(fragment)));
    return { status: "stale", reasons: missed.map(check => check.reason).filter(nonempty) };
  }

  function canConfirm(link) {
    const source = currentSource(link);
    const eligible = status => status === "supports" || status === "pending";
    return !!source && eligible(link.status) && eligible(source.status) && nonempty(source.quote);
  }

  function decide(packet, id, { revision, action, source_id, start }, at = new Date().toISOString()) {
    const link = packet.links.find(item => item.id === id);
    if (revision !== packet.revision || !link || !Object.hasOwn(actions, action)
        || (action === "confirmed" && !canConfirm(link))
        || (action === "replace" ? !link.sources.some(item => item.id === source_id) : source_id !== link.source_id)) {
      throw new Error("Review cannot be applied");
    }
    const source = link.sources.find(item => item.id === source_id);
    const updated = {
      ...link, source_id, decision: ["confirmed", "pending"].includes(action) ? action : null,
      history: [...(link.history || []), { at, action, source_id, actor: "author",
        start: action === "locate" ? start : link.start,
        run_id: packet.run_id, subject_sha256: packet.subject_sha256 || packet.draft_sha256,
        sha256: source?.sha256 || "" }]
    };
    if (action === "locate") {
      const choice = link.positions?.find(p => p.start === start);
      if (!choice || link.status !== "ambiguous" || !source) throw new Error("Invalid occurrence");
      const { end, section, prefix, suffix } = choice;
      Object.assign(updated, { start, end, section, prefix, suffix, status: source.status, reason: source.reason });
      delete updated.positions;
      delete updated.original_sentence;
    }
    // Switching the displayed source cannot fix an ambiguous or edited sentence.
    if (action === "replace" && !["stale", "ambiguous"].includes(link.status)) {
      updated.status = source.status;
      updated.reason = source.reason;
    }
    return { ...packet, revision: revision + 1, links: packet.links.map(item => item === link ? updated : item) };
  }

  // A share file has no free-text fields, identifiers, paths, hashes or output from a model.
  function shareSummary(packet) {
    return {
      format: "evidence-summary-v1",
      links: validatePacket(packet).links.map((link, index) => ({
        number: index + 1, status: link.status, decision: link.decision ?? null, sources: link.sources.length
      }))
    };
  }

  // Offsets in evidence.json count Unicode code points, not UTF-16 units.
  function anchors(packet, draft) {
    if (packet.subject === "source") return [];
    const points = Array.from(draft);
    const sorted = packet.links.filter(item => validVersion(item.start) && validVersion(item.end)
      && item.start < item.end && item.end <= points.length
      && !["stale", "ambiguous"].includes(item.status))
      .sort((a, b) => a.start - b.start || b.end - a.end);
    const chosen = [];
    let offset = 0;
    for (const item of sorted) {
      if (item.start >= offset && points.slice(item.start, item.end).join("") === item.sentence) {
        chosen.push(item);
        offset = item.end;
      }
    }
    return chosen;
  }

  function element(tag, text = "", cls = "") {
    const result = document.createElement(tag);
    if (cls) result.className = cls;
    result.textContent = String(text ?? "");
    return result;
  }
  function button(text, handler, cls = "") {
    const result = element("button", text, cls);
    result.type = "button";
    result.onclick = handler;
    return result;
  }
  function row(...nodes) {
    const result = element("div", "", "ev-row");
    result.append(...nodes);
    return result;
  }
  function focus(element) {
    element?.focus({ preventScroll: true });
    element?.scrollIntoView({ block: "nearest" });
  }
  function download(object, filename) {
    const url = URL.createObjectURL(new Blob([JSON.stringify(object, null, 2)], { type: "application/json" }));
    const anchor = element("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
  }

  async function versionMismatch(record, draft, source) {
    const audit = record.subject === "source";
    const text = audit ? source : draft;
    if (!text) return false;
    const bytes = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
    const hash = Array.from(new Uint8Array(bytes), b => b.toString(16).padStart(2, "0")).join("");
    return hash !== (audit ? record.subject_sha256 : record.draft_sha256);
  }

  function create(mount, { lang = "zh", output, token, sampleUrl, sampleView, getSourceText } = {}) {
    let packet, runId, draft, selected, selectedSource, origin, conflict, blocked, busy;
    let sampleOpen = false;
    let sequence = 0;
    const t = (zh, en) => lang === "en" ? en : zh;
    const label = (labels, key) => Object.hasOwn(labels, key) ? t(...labels[key]) : "—";
    const checkLabel = link => link.status === "supports" && currentSource(link)?.calculation
      ? t("数值相符", "Value matches") : label(statuses, link.status);
    const message = element("div", "", "ev-notice");
    message.setAttribute("role", "status");
    const list = element("div", "", "ev-list");
    const pane = element("div", "", "ev-pane");
    const importFile = element("input");
    importFile.type = "file";
    importFile.hidden = true;
    importFile.accept = ".json,application/json";
    mount.classList.add("apw-evidence");

    function clearMarks() {
      output?.querySelectorAll(".ev-anchor").forEach(node => node.replaceWith(node.textContent));
    }

    function markDraft() {
      clearMarks();
      if (!runId || !draft || blocked || !output || output.textContent !== draft) return;
      const links = anchors(packet, draft);
      if (!links.length) return;
      const chars = Array.from(draft);
      const fragment = document.createDocumentFragment();
      let offset = 0;
      for (const link of links) {
        const mark = button(link.sentence, () => view(link, mark), "ev-anchor");
        mark.title = t("查看依据", "View evidence");
        mark.setAttribute("aria-label", mark.title + " · " + link.sentence);
        fragment.append(chars.slice(offset, link.start).join(""), mark);
        offset = link.end;
      }
      fragment.append(chars.slice(offset).join(""));
      output.replaceChildren(fragment);
    }

    async function api(id, link, body) {
      const auth = token?.();
      if (!auth || !/^[a-f0-9]{32}$/.test(id) || (link && !/^[am]\d+$/.test(link.id))) throw new Error("Invalid request");
      const url = "/api/evidence/" + id + (link ? "/" + encodeURIComponent(link.id) : "");
      const response = await fetch(url, {
        method: body ? "POST" : "GET", cache: "no-store", redirect: "error",
        headers: { "X-Harness-Token": auth, "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : undefined
      });
      if (!response.ok) throw new Error(String(response.status));
      const next = validatePacket(await response.json());
      if (next.run_id !== id) throw new Error("Different run");
      return next;
    }

    async function load(read, id = null, sample = false) {
      if (busy) return false;
      const seq = ++sequence;
      message.textContent = t("正在读取依据…", "Opening evidence…");
      try {
        const record = validatePacket(await read());
        const mismatch = id && await versionMismatch(record, draft, getSourceText?.());
        if (seq !== sequence) return false;
        packet = record;
        sampleOpen = sample;
        runId = id;
        selected = conflict = busy = origin = null;
        blocked = mismatch;
        message.textContent = "";
        render();
        markDraft();
        if (!id) focus(list.querySelector("button"));
        return true;
      } catch {
        if (seq === sequence) {
          message.textContent = id
            ? t("无法读取这次运行的依据。请核对运行编号和本地连接。", "Could not open this run. Check the ID and local connection.")
            : t("请打开完整的证据记录。分享摘要不能恢复原文。", "Open a full evidence backup. A summary cannot restore the original text.");
        }
        return false;
      }
    }

    const loadRun = id => load(() => api(id), id);
    const showSample = () => load(async () => {
      const response = await fetch(sampleUrl, { cache: "no-cache" });
      if (!response.ok) throw new Error("Sample missing");
      return response.json();
    }, null, true);
    importFile.onchange = () => {
      const file = importFile.files[0];
      importFile.value = "";
      if (file) load(async () => {
        if (file.size > 16 * 1024 * 1024) throw new Error("Oversize input");
        return JSON.parse(await file.text());
      });
    };

    async function save(link, action, start) {
      if (busy || blocked || conflict || !selected) return;
      const seq = ++sequence;
      const entry = { action, revision: packet.revision, source_id: selectedSource?.id ?? link.source_id, start };
      busy = true;
      mount.querySelectorAll("button, select, textarea").forEach(control => { control.disabled = true; });
      message.textContent = t("正在保存…", "Saving…");
      try {
        if (runId && await versionMismatch(packet, draft, getSourceText?.())) {
          if (seq === sequence) {
            busy = false;
            blocked = true;
            message.textContent = "";
            render();
          }
          return;
        }
        if (seq !== sequence) return;
        const next = runId ? await api(runId, link, entry) : decide(packet, link.id, entry);
        if (seq !== sequence) return;
        packet = next;
        selected = packet.links.find(item => item.id === link.id);
        selectedSource = selected && currentSource(selected);
        message.textContent = runId
          ? t("决定已保存到工作区。", "Decision saved in this workspace.")
          : t("已在本页记录。请下载完整备份，以便下次打开。", "Saved in this tab. Download a full backup to reopen it later.");
      } catch (error) {
        if (seq !== sequence) return;
        conflict = Boolean(runId);
        message.textContent = error.message === "409"
          ? t("记录已在别处更新，本次更改未写入。", "The record changed elsewhere. Your update was not applied.")
          : t("未能确认保存结果，请重新读取记录。", "Could not verify the save. Reopen the record.");
      }
      if (seq === sequence) {
        busy = false;
        render();
        markDraft();
        focus(conflict ? mount.querySelector(".ev-reload") : pane.querySelector(".ev-decision"));
      }
    }

    function sourceView(source) {
      const card = element("section", "", "ev-card");
      const calc = source?.calculation;
      if (source) {
        const url = safeUrl(source.url);
        const title = element(url ? "a" : "strong", source.title || source.ref_id || source.id);
        if (url) {
          title.href = url;
          title.rel = "noopener noreferrer";
          title.target = "_blank";
        }
        card.append(title, element("div", source.location || source.read_locator, "ev-note"));
      }
      if (source?.quote && !calc?.formula) card.append(element("blockquote", source.quote));
      if (calc?.formula) card.append(element("div", calc.formula, "ev-formula"));
      if (!source?.quote && !calc?.formula) {
        card.append(element("div", t("缺少可核对的原文", "No passage available to check"), "ev-warn"));
      }
      if (!source) return card;
      function field(parent, name, value) {
        if (value == null || value === "") return;
        const line = element("div", "", "ev-field");
        line.append(element("span", name), element("span", value));
        parent.append(line);
      }
      field(card, t("分组", "Group"), calc?.group);
      field(card, t("分母", "Denominator"), calc?.denominator);
      field(card, t("单位", "Unit"), calc?.unit);
      field(card, t("范围", "Scope"), source.scope);
      if (source.status !== selected.status) field(card, t("此出处", "Source check"), label(statuses, source.status));
      if (source.reason && source.reason !== selected.reason) card.append(element("div", source.reason));
      const details = element("details");
      details.append(element("summary", calc ? t("复算与文件版本", "Recalculation and files") : t("来源与查阅记录", "Source and reading record")));
      field(details, t("来源编号", "Source ID"), source.ref_id || source.id);
      field(details, t("文件", "File"), source.path);
      field(details, t("来源核验", "Identity"), source.verification_status);
      field(details, t("查阅范围", "Reading depth"), source.reading_depth);
      field(details, t("查阅位置", "Locator"), source.read_locator);
      field(details, "SHA-256", source.sha256);
      field(details, t("结果字段", "Result field"), calc?.pointer);
      field(details, t("复算脚本", "Script"), calc?.script);
      field(details, t("复算时间", "Recomputed"), calc?.recomputed_at);
      for (const input of calc?.inputs || []) field(details, input?.path || t("输入文件", "Input"), input?.sha256);
      card.append(details);
      return card;
    }

    function trial(link, controls) {
      const box = element("details", "", "ev-trial");
      const area = element("textarea", link.sentence);
      area.rows = 3;
      area.setAttribute("aria-label", t("试改原句", "Try revising the sentence"));
      const result = element("div", "", "ev-warn");
      result.setAttribute("role", "status");
      area.oninput = () => {
        const report = trialResult(link, area.value);
        result.textContent = report ? [t("句子已改，需重查。", "Sentence changed. Recheck it."), ...report.reasons].join(" ") : "";
        controls.disabled = Boolean(report);
      };
      function put(text) {
        area.value = text;
        area.oninput();
        focus(area);
      }
      box.ontoggle = () => {
        if (!box.open) {
          area.value = link.sentence;
          area.oninput();
        }
      };
      const options = row(button(t("恢复原句", "Reset sentence"), () => put(link.sentence)));
      if (nonempty(link.example_sentence)) {
        options.prepend(button(t("试改成有问题的说法", "Try a misleading revision"), () => put(link.example_sentence)));
      }
      box.append(element("summary", t("试改这句话", "Try a revision")),
        element("div", t("只预览改动。原稿和复核记录保持不变。", "Preview only. The draft and decisions stay unchanged."), "ev-note"),
        area, options, result);
      return box;
    }

    function view(link, trigger) {
      if (busy) return;
      selected = link;
      selectedSource = currentSource(link) || link.sources[0];
      origin = trigger;
      displayDetail();
      focus(pane.querySelector(".ev-sentence"));
    }

    function goBack() {
      if (busy || !selected) return;
      const index = packet.links.indexOf(selected);
      selected = null;
      displayDetail();
      focus(origin?.isConnected ? origin : list.children[index]);
    }

    function displayDetail() {
      pane.replaceChildren();
      pane.hidden = !selected;
      list.hidden = !!selected;
      if (!selected) return;
      const link = selected;
      const index = packet.links.indexOf(link);
      const back = button(t("← 返回原句", "← Back to sentence"), goBack, "ev-back");
      const nav = row(back, element("span", (index + 1) + " / " + packet.links.length, "ev-note"));
      if (index > 0) nav.append(button(t("上一句", "Previous"), () => view(packet.links[index - 1])));
      if (index + 1 < packet.links.length) nav.append(button(t("下一句", "Next"), () => view(packet.links[index + 1])));
      const sentence = element("div", link.sentence, "ev-sentence");
      sentence.tabIndex = -1;
      pane.append(nav, element("div", [link.section, link.claim_id].filter(Boolean).join(" · "), "ev-note"), sentence);
      if (link.original_sentence && link.original_sentence !== link.sentence) {
        pane.append(element("div", t("上次原句 · ", "Previous sentence · ") + link.original_sentence, "ev-note"));
      }

      const status = element("div", "", link.status === "supports" ? "ev-ok" : "ev-warn");
      status.append(element("strong", t("程序核对 · ", "Program check · ") + checkLabel(link)),
        element("div", link.reason));
      pane.append(status);
      if (link.model_suggestion) pane.append(element("div", t("模型建议 · ", "Model suggestion · ") + link.model_suggestion));

      const controls = element("fieldset", "", "ev-actions");
      const source = selectedSource;
      const replace = source && source.id !== link.source_id;
      if (!replace && !blocked && !conflict && link.status === "ambiguous" && link.positions?.length) {
        const positions = element("select");
        positions.setAttribute("aria-label", t("选择原句位置", "Choose an occurrence"));
        for (const [i, place] of link.positions.entries()) {
          const context = [place.section, place.prefix?.slice(-16), "…", place.suffix?.slice(0, 16)];
          positions.append(new Option((i + 1) + " · " + context.filter(Boolean).join(" "), String(place.start)));
        }
        controls.append(positions, button(t("选定这处", "Use this occurrence"),
          () => save(link, "locate", Number(positions.value))));
      }
      if (!runId) pane.append(trial(link, controls));
      if (link.sources.length > 1) {
        const selector = element("select");
        selector.setAttribute("aria-label", t("查看其他出处", "Inspect another source"));
        link.sources.forEach((item, n) => {
          const choice = element("option", (n + 1) + " · " + (item.title || item.ref_id || item.id)
            + (link.source_id === item.id ? t("（当前出处）", " (current)") : ""));
          choice.selected = source === item;
          selector.append(choice);
        });
        selector.onchange = () => {
          selectedSource = link.sources[selector.selectedIndex];
          displayDetail();
          focus(pane.querySelector("select"));
        };
        pane.append(selector);
      }
      pane.append(sourceView(source));

      const decisionText = replace ? t("这是备选出处，尚未采用。", "Viewing an alternative. It has not been selected.")
        : link.decision ? label(actions, link.decision) : t("作者尚未复核", "Awaiting author review");
      const decision = element("div", decisionText, "ev-decision");
      decision.tabIndex = -1;
      pane.append(decision);
      if (!blocked && !conflict) {
        if (replace) {
          controls.append(button(t("改用此出处", "Use this source"), () => save(link, "replace")));
        } else {
          const confirm = button(t("确认依据", "Confirm evidence"), () => save(link, "confirmed"), "ev-primary");
          confirm.disabled = !canConfirm(link);
          controls.append(confirm, button(t("标记待查", "Flag for review"), () => save(link, "pending")));
        }
        pane.append(controls);
      }
      if (link.history?.length) {
        const history = element("details");
        history.append(element("summary", t("复核记录", "Decision history") + " (" + link.history.length + ")"));
        for (const item of [...link.history].reverse()) {
          history.append(element("div", [item.at, label(actions, item.action), item.source_id].filter(Boolean).join(" · "), "ev-note"));
        }
        pane.append(history);
      }
    }

    function render() {
      const head = row(element("strong", t("查看依据", "View evidence"), "ev-title"));
      if (sampleOpen && sampleView) {
        head.append(button(t("返回工作台", "Back to writing"), reset, "ev-sample"));
      } else if (sampleUrl) head.append(button(t("打开样稿", "Open sample"), showSample, "ev-sample"));
      head.append(button(t("导入记录", "Import record"), () => importFile.click()));
      mount.replaceChildren(head, importFile, message);
      sampleView?.(sampleOpen ? packet : null, (index, origin) => view(packet.links[index], origin));
      if (!packet) return;
      if (conflict) mount.append(button(t("读取最新记录", "Reload latest record"), () => loadRun(runId), "ev-reload"));
      if (blocked) mount.append(element("div", t("稿件版本不同。这里只显示已保存的旧记录。", "Draft mismatch. Viewing the saved version only."), "ev-warn"));
      if (packet.subject === "source") mount.append(element("div", t("以下为送审原稿中的句子。", "These sentences are from the submitted manuscript."), "ev-note"));
      if (packet.index_status === "ERROR") {
        mount.append(element("div", t("全文索引读取失败。请重新建立索引后核对引文。", "Could not read the full-text index. Rebuild it before checking quotations."), "ev-warn"));
      } else if (packet.index_status === "EMPTY") {
        mount.append(element("div", t("全文索引为空。请补充可读取的原文后重建索引。", "No passages were indexed. Add readable source text and rebuild the index."), "ev-warn"));
      }
      if (!runId && !packet.revision && packet.links.length) {
        mount.append(element("div", t("选择一句，查看原文或计算过程。", "Choose a sentence to see the passage or calculation."), "ev-note"));
      }
      list.replaceChildren();
      for (const link of packet.links) {
        const item = button("", () => view(link, item), "ev-open");
        const meta = [link.section, link.claim_id, checkLabel(link)];
        if (link.decision) meta.push(label(actions, link.decision));
        item.append(element("span", meta.filter(Boolean).join(" · "), "ev-note"), element("span", link.sentence));
        list.append(item);
      }
      if (!packet.links.length) list.append(element("div", t("本次没有关联到原句的依据。", "No linked evidence for this run.")));
      mount.append(list, pane);
      displayDetail();
      const files = element("details", "", "ev-files");
      files.append(element("summary", t("分享或备份", "Share or back up") + " · v" + packet.revision),
        element("div", t("摘要仅含核查状态、作者决定和出处数量。", "Summary includes check status, decisions and source counts only.")),
        button(t("下载分享摘要", "Download summary"), () => download(shareSummary(packet), "evidence-summary.json")),
        element("div", t("完整备份含原句、引文和文件信息，请妥善保管。", "Full backups contain sentences, quotations and file details. Keep them private.")),
        button(t("下载完整备份", "Download full backup"), () => download(packet, "evidence-private.json")));
      mount.append(files);
    }

    mount.addEventListener("keydown", event => {
      if (selected && event.key === "Escape" && event.target.tagName !== "SELECT") {
        event.stopPropagation();
        goBack();
      }
    });

    function reset() {
      sequence++;
      sampleOpen = false;
      clearMarks();
      packet = runId = draft = selected = selectedSource = origin = conflict = blocked = busy = null;
      message.textContent = "";
      render();
    }
    reset();
    return {
      reset, loadRun, showSample, open: record => load(() => record),
      setLanguage(value) {
        if (value === lang) return;
        lang = value;
        render();
        markDraft();
      },
      setDraft(value) {
        draft = value;
        if (runId) return loadRun(runId);
      }
    };
  }

  const api = { create };
  if (typeof module === "object" && module.exports) {
    module.exports = { ...api, validatePacket, trialResult, decide, shareSummary, canConfirm, anchors, safeUrl, versionMismatch };
  }
  root.EvidenceViewer = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
