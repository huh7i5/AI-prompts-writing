/* The local service owns chapter state. The public example only reads frozen snapshots. */
(function (root) {
  "use strict";

  const labels = {
    todo: ["未核对", "Unchecked"], ready: ["已核对", "Checked"],
    stale: ["需重查", "Outdated"], review: ["待作者确认", "Review needed"],
    blocked: ["需修改", "Needs edits"], missing: ["缺材料", "Missing input"]
  };
  const phases = {
    paused: ["中途暂停", "Paused"], finished: ["接着核对", "Resumed"], changed: ["数据变动后", "Data changed"]
  };
  const isText = value => typeof value === "string" && value.trim().length > 0;

  function validateSnapshot(data, mode, sample = false) {
    if (!data || !["paper", "outline"].includes(mode) || data.mode !== mode ||
        (!sample && !isText(data.version)) || !Array.isArray(data.chapters) ||
        typeof data.can_export !== "boolean" || !isText(data.path)) {
      throw new Error("Invalid chapter record");
    }
    const ids = new Set();
    for (const chapter of data.chapters) {
      if (!chapter || !isText(chapter.id) || ids.has(chapter.id) || !isText(chapter.title) ||
          !isText(chapter.status) || !Object.hasOwn(labels, chapter.status) ||
          typeof chapter.drafted !== "boolean" || typeof chapter.text !== "string" ||
          !["changed", "missing", "notes", "claims", "dependencies"].every(key =>
            Array.isArray(chapter[key]) && chapter[key].every(value => typeof value === "string"))) {
        throw new Error("Invalid chapter");
      }
      ids.add(chapter.id);
    }
    return data;
  }

  function hasMissing(chapter) {
    return chapter.status === "missing" || chapter.missing.length > 0;
  }

  function needsDraft(data, chapter) {
    return data.mode === "outline" && chapter.kind !== "appendix" && !chapter.drafted;
  }

  function exportable(data) {
    return data.can_export && data.chapters.length > 0 &&
      data.chapters.every(ch => ch.status === "ready" && !hasMissing(ch));
  }

  // Bail out at the first unresolved chapter. A stopped session can use the same
  // selector again, without keeping a second copy of its progress in the browser.
  function nextStep(data, useModel) {
    const chapter = data.chapters.find(ch => ch.status !== "ready" || hasMissing(ch));
    if (!chapter) return null;
    const step = { chapter_id: chapter.id };
    if (!["todo", "stale"].includes(chapter.status) || hasMissing(chapter)) return { ...step, action: "review" };
    if (useModel && chapter.kind !== "appendix") return { ...step, action: "write" };
    return { ...step, action: needsDraft(data, chapter) ? "draft" : "check" };
  }

  function payload(data, step, lang, config) {
    const { action, chapter_id } = step;
    const body = { mode: data.mode, version: data.version, lang, action };
    if (action === "export" && exportable(data)) return body;
    if (action === "recheck" && data.chapters.some(ch => ch.status === "stale")) return body;
    const chapter = data.chapters.find(ch => ch.id === chapter_id);
    if (!chapter || hasMissing(chapter)) throw new Error("Invalid chapter");
    body.chapter_id = chapter.id;
    if (action === "check" && !needsDraft(data, chapter)) return body;
    if (action === "accept" && chapter.status === "review") return body;
    if (action === "write" && config && chapter.kind !== "appendix") {
      body.provider_config = config;
      return body;
    }
    throw new Error("Action unavailable");
  }

  async function runBatch(data, useModel, apply, stopped) {
    const seen = new Set();
    while (!stopped()) {
      const step = nextStep(data, useModel);
      if (!step || !["check", "write"].includes(step.action)) return step;
      if (seen.has(step.chapter_id)) throw new Error("No progress");
      seen.add(step.chapter_id);
      const next = await apply(data, step);
      const chapter = next.chapters.find(ch => ch.id === step.chapter_id);
      if (!chapter) throw new Error("Chapter removed");
      if (chapter.status !== "ready" || hasMissing(chapter)) return { ...step, action: "review" };
      data = next;
    }
    return { action: "stopped" };
  }

  function artifactURL(path) {
    if (!isText(path) || !/^06_submission\/[^\\/]+\.md$/i.test(path) || /[?#:%\x00-\x1f]/.test(path)) {
      throw new Error("Invalid export path");
    }
    return "/api/artifacts/06_submission/" + encodeURIComponent(path.split("/")[1]);
  }

  function element(tag, text = "", cls = "") {
    const item = document.createElement(tag);
    item.textContent = text;
    item.className = cls;
    return item;
  }

  function create(mount, { lang = "zh", token, provider, openSettings, sampleUrl } = {}) {
    const sample = Boolean(sampleUrl);
    const t = (zh, en) => lang === "en" ? en : zh;
    const label = pair => t(...pair);
    const panel = element("details", "", "apw-chapters");
    const summary = element("summary");
    const message = element("div", "", "ch-message");
    message.setAttribute("role", "status");
    const main = element("div", "", "ch-main");
    panel.append(summary, message, main);
    mount.replaceChildren(panel);
    let data, samples, selected, loading, active;
    let mode = "paper", phase = "paused", useModel = false, stop = false, locked = false;

    const find = id => data?.chapters.find(ch => ch.id === id);
    function button(text, cls, onclick, enabled = true) {
      const btn = element("button", text, cls);
      btn.type = "button";
      btn.disabled = !enabled;
      btn.onclick = onclick;
      return btn;
    }
    function notice(text = "", warning = false) {
      message.textContent = text;
      message.classList.toggle("ch-warn", warning);
    }
    function focus(target) {
      if (!panel.open || !target) return;
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "nearest" });
    }
    async function local(url, body) {
      const key = !sample && token?.();
      if (!key) throw new Error("No local session");
      const response = await fetch(url, {
        method: body ? "POST" : "GET",
        headers: { "X-Harness-Token": key, "Content-Type": "application/json" },
        body: body && JSON.stringify(body), cache: "no-store", redirect: "error"
      });
      if (!response.ok) {
        const info = await response.json().catch(() => ({}));
        const error = new Error("Chapter request failed");
        error.status = response.status;
        if (isText(info.error)) error.detail = info.error;
        throw error;
      }
      return response;
    }

    function failure(error) {
      if (sample) return t("无法加载样稿，请重试。", "Unable to open the example. Please retry.");
      if (error.status === 404 && loading) {
        return t("没找到稿件。请将正文保存为 04_drafts/paper.md，或将大纲保存为 03_backbone/04_outline.md，再刷新。",
          "Save a manuscript at 04_drafts/paper.md or an outline at 03_backbone/04_outline.md and refresh.");
      }
      if (error.status === 409) return t("进度或材料有变化。请刷新后再核对。", "Progress or inputs changed. Refresh before continuing.");
      if (error.status === 403) return t("本地连接已失效，请重新打开工作台。", "Reopen the workbench to restore the local connection.");
      return error.detail || t("操作未完成。请检查本地服务并刷新进度。", "Check the local service and refresh to see the last saved step.");
    }

    async function read(fallback) {
      notice(t("正在读取进度…", "Loading progress…"));
      try {
        if (sample) {
          const url = new URL(sampleUrl, location.href);
          if (url.origin !== location.origin) throw new Error("Invalid sample URL");
          const response = await fetch(url, { cache: "no-cache", redirect: "error" });
          if (!response.ok) throw new Error("Example unavailable");
          const value = await response.json();
          for (const key of Object.keys(phases)) validateSnapshot(value[key], "paper", true);
          samples = value;
          data = samples[phase];
        } else {
          let response;
          try {
            response = await local("/api/chapters?mode=" + mode);
          } catch (error) {
            if (!fallback || error.status !== 404 || mode !== "paper") throw error;
            response = await local("/api/chapters?mode=outline");
            mode = "outline";
          }
          data = validateSnapshot(await response.json(), mode);
        }
        selected = null;
        locked = false;
        notice();
      } catch (error) {
        data = null;
        notice(failure(error), true);
      }
    }

    function refresh(fallback = false) {
      if (active || loading) return loading;
      useModel = false;
      loading = read(fallback).finally(() => { loading = null; render(); });
      render();
      return loading;
    }

    async function download(path) {
      const response = await local(artifactURL(path));
      const url = URL.createObjectURL(await response.blob());
      const a = element("a");
      a.href = url;
      a.download = path.split("/")[1];
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    }

    function pause() {
      stop = true;
      notice(t("本章完成后暂停。", "Pausing after this chapter."));
      const stopBtn = main.querySelector(".ch-stop");
      if (stopBtn) stopBtn.disabled = true;
    }

    async function start(action, chapter_id) {
      if (!data || sample || active || loading || locked) return;
      const language = lang;
      const writing = action === "write" || (action === "batch" && useModel);
      if (writing && !useModel) return;
      const config = writing && provider?.();
      if (writing && !config) return;
      active = action;
      stop = false;
      render();
      if (active === "batch") focus(main.querySelector(".ch-stop"));
      async function apply(snapshot, step) {
        const chapter = find(step.chapter_id);
        if (chapter) {
          notice((step.action === "write" ? t("模型正在写 ", "Drafting ") : t("正在核对 ", "Checking ")) + chapter.title);
        } else {
          notice(step.action === "export" ? t("正在合并稿件…", "Merging chapters…") : t("正在复查受影响的章节…", "Rechecking affected chapters…"));
        }
        const response = await local("/api/chapters", payload(snapshot, step, language, config));
        data = validateSnapshot(await response.json(), mode);
        const keepStopFocus = document.activeElement?.classList.contains("ch-stop");
        render();
        if (keepStopFocus) focus(main.querySelector(".ch-stop"));
        return data;
      }
      try {
        if (action === "batch") {
          const halt = await runBatch(data, writing, apply, () => stop);
          selected = halt?.chapter_id;
          if (halt?.action === "stopped") notice(t("进度已保存。下次从未完成的章节继续。", "Progress saved. Resume from the first unfinished chapter."));
          else if (halt) notice(t("请先查看这一章，再继续。", "Review this chapter before continuing."), true);
          else if (data.export_errors?.length) notice(t("合并稿的表格需要核对。", "Check the tables before export."), true);
          else notice(t("所有章节已核对。", "All chapters checked."));
        } else {
          await apply(data, { action, chapter_id });
          if (action === "export") {
            await download(data.export_path);
            notice(t("合并稿已保存，已请求浏览器下载。", "Manuscript saved. Download requested."));
          } else if (action === "recheck" && !exportable(data)) {
            notice(t("复查完成，请查看仍需处理的章节。", "Recheck finished. Review any unresolved chapters."), true);
          } else if (chapter_id && find(chapter_id)?.status !== "ready") {
            notice(t("进度已保存。本章仍需处理。", "Progress saved. This chapter needs attention."), true);
          } else notice(t("进度已保存。", "Progress saved."));
        }
      } catch (error) {
        locked = true;
        notice(failure(error), true);
      } finally {
        active = null;
        if (writing || locked) useModel = false;
        render();
        focus(locked ? main.querySelector(".ch-refresh") : message);
      }
    }

    function sourcePicker() {
      const bar = element("div", "", "ch-bar");
      const picker = element("select", "", "ch-mode");
      picker.setAttribute("aria-label", t("稿件来源", "Manuscript source"));
      picker.add(new Option(t("已有正文", "Manuscript"), "paper"));
      picker.add(new Option(t("从大纲起草", "Outline"), "outline"));
      picker.value = mode;
      picker.onchange = () => {
        mode = picker.value;
        data = null;
        refresh();
      };
      bar.append(picker, button(t("刷新进度", "Refresh"), "ch-refresh", () => refresh(!data)));
      main.append(bar);
      if (data) main.append(element("div", data.path, "ch-note"));
    }

    function example() {
      const bar = element("div", "", "ch-bar");
      for (const key of Object.keys(phases)) {
        const btn = button(label(phases[key]), "ch-phase", () => {
          phase = key;
          data = samples[phase];
          selected = null;
          render();
          focus(main.querySelector('[data-step="' + key + '"]'));
        });
        btn.dataset.step = key;
        btn.setAttribute("aria-pressed", String(phase === key));
        bar.append(btn);
      }
      main.append(bar);
      const description = {
        paused: t("共享单车论文核对了两章后暂停。点「接着核对」看恢复后的进度。", "The check paused after two chapters of the bike-sharing study. Select Resumed to see what happened next."),
        finished: t("其余六章核对完毕。点「数据变动后」看哪些章节要复查。", "The remaining six chapters were checked. Select Data changed to see what needs another look."),
        changed: t("测试时把结果副本里的 +1232.3 改成了 −1232.3。点「需重查」看受影响的句子。", "A test copy of the data changed +1232.3 to −1232.3. Open an outdated chapter to see the affected sentence.")
      };
      main.append(element("p", description[phase], "ch-note"));
    }

    function inspect(chapter) {
      useModel = false;
      selected = chapter.id;
      render();
      focus(main.querySelector(".ch-back"));
    }

    function back() {
      useModel = false;
      const index = data.chapters.findIndex(ch => ch.id === selected);
      selected = null;
      render();
      focus(main.querySelectorAll(".ch-row")[index]);
    }

    function modelChoice() {
      const bar = element("div", "", "ch-bar ch-consent");
      const consent = element("label");
      const check = element("input", "", "ch-model");
      check.type = "checkbox";
      check.checked = useModel;
      check.disabled = locked;
      check.onchange = () => {
        useModel = check.checked;
        render();
        focus(main.querySelector(".ch-model"));
      };
      consent.append(check, t("用我的模型写作", "Write with my model"));
      bar.append(consent);
      if (openSettings) bar.append(button(t("模型设置", "Settings"), "ch-settings", openSettings));
      main.append(bar);
      if (useModel) {
        const scope = selected
          ? t("点击写作将发送本章和相关材料。", "Writing sends this chapter and related materials to your model.")
          : t("连续写作会逐章发送尚未核对或需要重查的章节和相关材料。", "Writing sends each unchecked or outdated chapter and related material to your model.");
        main.append(element("div", scope + t("模型服务可能收费。", " Provider fees may apply."), "ch-warn"));
      }
    }

    function index() {
      if (!sample) {
        const step = nextStep(data, useModel);
        if (data.chapters.some(ch => ch.status === "stale")) {
          main.append(button(t("只复查受影响的章节", "Recheck affected chapters offline"), "ch-recheck", () => start("recheck"), !locked));
        }
        if (step) {
          if (step.action === "review") {
            main.append(button(t("查看待处理章节", "Review next chapter"), "ch-primary", () => inspect(find(step.chapter_id))));
          } else {
            const canWrite = data.chapters.some(ch => ch.kind !== "appendix" && ["todo", "stale"].includes(ch.status));
            if (canWrite) modelChoice();
            if (step.action === "draft") {
              main.append(element("p", t("下一章只有大纲。勾选「用我的模型写作」即可起草。", "The next chapter needs a draft. Enable your model to write it."), "ch-note"));
            } else {
              const text = useModel && canWrite ? t("连续写作并核对", "Write and check remaining chapters") : t("离线逐章核对", "Continue checking offline");
              main.append(button(text, "ch-batch ch-primary", () => start("batch"), !locked));
            }
          }
        }
        if (exportable(data)) main.append(button(t("下载合并稿", "Download manuscript"), "ch-export ch-primary", () => start("export"), !locked));
        if (data.export_path) main.append(element("div", data.export_path, "ch-note"));
      }
      const list = element("div", "", "ch-index");
      for (const chapter of data.chapters) {
        const btn = button("", "ch-row", () => inspect(chapter));
        btn.dataset.status = chapter.status;
        btn.append(element("span", chapter.title), element("span", label(labels[chapter.status]), "ch-state"));
        list.append(btn);
      }
      main.append(list);
    }

    function detail(chapter) {
      main.append(button(t("← 返回章节", "← All chapters"), "ch-back", back));
      main.append(element("h3", chapter.title, "ch-title"), element("div", label(labels[chapter.status]), "ch-note"));
      if (sample && chapter.text) {
        main.append(element("strong", t("样稿节选", "Excerpt")), element("div", chapter.text, "ch-text"));
      }
      for (const [key, title] of [
        ["changed", t("有变动的材料", "Changed inputs")], ["missing", t("缺少的材料", "Missing inputs")],
        ["notes", t("核对提示", "Check notes")], ["claims", t("相关论断", "Related claims")],
        ["dependencies", t("使用的材料", "Source material")]
      ]) {
        if (!chapter[key].length) continue;
        const box = element("details", "", "ch-info");
        box.open = !["claims", "dependencies"].includes(key) && !(sample && key === "changed");
        const list = element("ul");
        for (const entry of chapter[key]) list.append(element("li", entry));
        box.append(element("summary", title), list);
        main.append(box);
      }
      if (sample) return;
      if (chapter.text) {
        const text = element("div", chapter.text, "ch-text");
        text.tabIndex = 0;
        main.append(element("strong", t("当前内容", "Current text")), text);
      }
      if (chapter.status === "review" || chapter.status === "stale") {
        main.append(element("div", t("请核实材料变动及相关原句，确认文字和结论都适用。", "Check changes against the manuscript and confirm the conclusion still holds."), "ch-warn"));
      }
      if (hasMissing(chapter)) return;
      if (chapter.kind !== "appendix") modelChoice();
      const bar = element("div", "", "ch-bar");
      if (chapter.status === "review") {
        bar.append(button(t("我已核对，确认本章", "I reviewed this chapter"), "ch-accept ch-primary", () => start("accept", chapter.id), !locked));
      }
      if (!needsDraft(data, chapter)) {
        bar.append(button(t("离线核对本章", "Check chapter offline"), "ch-check", () => start("check", chapter.id), !locked));
      }
      if (useModel && chapter.kind !== "appendix") {
        bar.append(button(t("用模型写本章", "Write this chapter"), "ch-write", () => start("write", chapter.id), !locked));
      }
      main.append(bar);
    }

    function render() {
      const count = data?.chapters.filter(ch => ch.status === "ready").length || 0;
      summary.replaceChildren(element("strong", sample ? t("分章写作 · 只读样稿", "Chapters · Read-only demo") : t("分章写作", "Chapter desk")));
      if (data) summary.append(element("span", t("已核对 ", "Checked ") + count + " / " + data.chapters.length, "ch-count"));
      main.replaceChildren();
      if (loading) return;
      if (sample) {
        if (!data) main.append(button(t("重新加载", "Retry"), "ch-refresh", () => refresh()));
        else example();
      } else sourcePicker();
      if (!data) return;
      if (!data.chapters.length) {
        main.append(element("p", t("请在稿件里加上章节标题，再刷新。", "Add section headings and refresh."), "ch-note"));
        return;
      }
      for (const problem of data.export_errors || []) {
        main.append(element("p", t("暂不能导出。", "Export paused. ") + problem, "ch-note"));
      }
      const chapter = find(selected);
      if (chapter) detail(chapter);
      else index();
      if (active) {
        main.querySelectorAll("input, button, select").forEach(el => { el.disabled = true; });
        if (active === "batch") main.prepend(button(t("本章完成后暂停", "Pause after chapter"), "ch-stop", pause, !stop));
      }
    }

    message.tabIndex = -1;
    main.onkeydown = event => {
      if (event.key !== "Escape" || active || !selected || event.target.tagName === "SELECT") return;
      event.stopPropagation();
      back();
    };
    panel.ontoggle = () => {
      if (panel.open) {
        if (!data && !loading) refresh(true);
      } else {
        if (active === "batch") pause();
        useModel = false;
        render();
      }
    };
    render();
    return {
      open() { panel.open = true; return data ? Promise.resolve() : refresh(true); },
      refresh,
      setLanguage(next) { if (lang !== next) { lang = next; render(); } }
    };
  }

  root.ChapterDesk = { create };
  if (typeof module === "object" && module.exports) {
    module.exports = { create, validateSnapshot, nextStep, payload, runBatch, artifactURL, exportable };
  }
})(typeof globalThis !== "undefined" ? globalThis : this);
