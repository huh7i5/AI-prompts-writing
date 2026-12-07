/* Pure-browser cross-chapter paper notebook & locked-number consistency auditor.
 * Persists lightweight section drafts in localStorage (with JSON export/import).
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

  const STORAGE_KEY = "apw-paper-notebook-v1";

  function loadNotebook(storage) {
    const store = storage || (typeof localStorage !== "undefined" ? localStorage : null);
    if (!store) return [];
    try {
      const raw = store.getItem(STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) {
      return [];
    }
  }

  function saveNotebook(notes, storage) {
    const store = storage || (typeof localStorage !== "undefined" ? localStorage : null);
    const clean = Array.isArray(notes) ? notes.slice(0, 24) : [];
    if (store) {
      try {
        store.setItem(STORAGE_KEY, JSON.stringify(clean));
      } catch (e) {}
    }
    return clean;
  }

  function upsertNote(notes, entry) {
    const list = Array.isArray(notes) ? notes.slice() : [];
    const taskId = String(entry.taskId || "note");
    const title = String(entry.title || taskId).trim();
    const content = String(entry.content || "").trim();
    if (!content) return list;

    const now = new Date().toISOString().slice(0, 16).replace("T", " ");
    const id = entry.id || `sec_${taskId.replace(/[^a-zA-Z0-9]/g, "_")}_${Date.now()}`;
    const existingIdx = list.findIndex((n) => n.id === entry.id || (n.taskId === taskId && n.title === title));
    const item = { id, taskId, title, content, savedAt: now };
    if (existingIdx >= 0) list[existingIdx] = item;
    else list.unshift(item);
    return list.slice(0, 24);
  }

  function removeNote(notes, id) {
    return (Array.isArray(notes) ? notes : []).filter((n) => n.id !== id);
  }

  function auditCrossChapterNumbers(notes, gatesLib) {
    const g = gatesLib || root.APW;
    const list = Array.isArray(notes) ? notes : [];
    if (!list.length || !g || typeof g.scanNumbers !== "function") {
      return { status: "EMPTY", distinct_sample_sizes: [], alerts: [], per_section: [] };
    }
    const perSection = list.map((n) => {
      const s = g.scanNumbers(n.content);
      return { id: n.id, title: n.title, taskId: n.taskId, sample_sizes: s.distinct_sample_sizes };
    });
    const combined = list.map((n) => `[${n.title}]\n${n.content}`).join("\n\n");
    const overall = g.scanNumbers(combined);
    const hasConflict = (overall.alerts || []).some((a) => a.code === "POTENTIAL_SAMPLE_SIZE_DISCREPANCY");
    return {
      status: hasConflict ? "CONFLICT" : "CONSISTENT",
      distinct_sample_sizes: overall.distinct_sample_sizes || [],
      alerts: overall.alerts || [],
      per_section: perSection
    };
  }

  function buildNotebookContext(notes, gatesLib) {
    const list = Array.isArray(notes) ? notes : [];
    if (!list.length) return { summary: "", combinedRaw: "" };
    const audit = auditCrossChapterNumbers(list, gatesLib);
    const lines = [];
    if (audit.distinct_sample_sizes.length) {
      lines.push(`已存章节涉及样本量口径：${audit.distinct_sample_sizes.join(" / ")}`);
    }
    for (const n of list.slice(0, 6)) {
      const snippet = n.content.replace(/\s+/g, " ").slice(0, 120);
      lines.push(`- [${n.taskId} ${n.title}] ${snippet}${n.content.length > 120 ? "…" : ""}`);
    }
    return {
      summary: lines.join("\n"),
      combinedRaw: list.map((n) => n.content).join("\n\n")
    };
  }

  function parseImportedNotebookJson(rawJson) {
    const parsed = JSON.parse(String(rawJson || "[]"));
    if (!Array.isArray(parsed)) throw new Error("备份文件格式须为章节数组 JSON。");
    return parsed
      .filter((x) => x && typeof x.content === "string" && x.content.trim())
      .map((x, idx) => ({
        id: String(x.id || `imp_${Date.now()}_${idx}`),
        taskId: String(x.taskId || "note"),
        title: String(x.title || `章节 ${idx + 1}`),
        content: x.content.trim(),
        savedAt: String(x.savedAt || "")
      }))
      .slice(0, 24);
  }

  return {
    loadNotebook,
    saveNotebook,
    upsertNote,
    removeNote,
    auditCrossChapterNumbers,
    buildNotebookContext,
    parseImportedNotebookJson
  };
});
