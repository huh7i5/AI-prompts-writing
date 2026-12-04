/* Pure-browser zero-dependency local file ingestor (.txt, .md, .csv with stats summary, .docx XML text).
 * Runs 100% locally in browser memory — never uploads files to any server.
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

  function parseCsvRows(text) {
    const rows = [];
    let row = [];
    let field = "";
    let inQuotes = false;
    const s = String(text || "").replace(/^\uFEFF/, "");

    for (let i = 0; i < s.length; i++) {
      const ch = s[i];
      if (inQuotes) {
        if (ch === '"') {
          if (s[i + 1] === '"') { field += '"'; i++; }
          else inQuotes = false;
        } else {
          field += ch;
        }
      } else {
        if (ch === '"') inQuotes = true;
        else if (ch === ",") { row.push(field.trim()); field = ""; }
        else if (ch === "\n") { row.push(field.trim()); rows.push(row); row = []; field = ""; }
        else if (ch !== "\r") field += ch;
      }
    }
    if (field.length > 0 || row.length > 0) {
      row.push(field.trim());
      rows.push(row);
    }
    return rows.filter((r) => r.some((c) => c !== ""));
  }

  function summarizeCsv(csvText, filename) {
    const rows = parseCsvRows(csvText);
    if (rows.length < 2) return String(csvText || "").trim();
    const headers = rows[0];
    const dataRows = rows.slice(1);
    const lines = [
      `【本地 CSV 统计摘要：${filename || "data.csv"}（总样本行 N=${dataRows.length}，列数=${headers.length}）】`,
      "| 指标列 | 有效 n | 均值 Mean | 标准差 SD | 最小值 Min | 最大值 Max |",
      "| :--- | :---: | :---: | :---: | :---: | :---: |"
    ];

    let numericCols = 0;
    headers.forEach((col, cIdx) => {
      const vals = [];
      for (const r of dataRows) {
        const raw = (r[cIdx] || "").replace(/,/g, "");
        if (raw !== "" && !Number.isNaN(Number(raw))) vals.push(Number(raw));
      }
      if (vals.length >= Math.max(2, Math.floor(dataRows.length * 0.5))) {
        numericCols++;
        const n = vals.length;
        const mean = vals.reduce((a, b) => a + b, 0) / n;
        const variance = n > 1 ? vals.reduce((s, v) => s + (v - mean) ** 2, 0) / (n - 1) : 0;
        const sd = Math.sqrt(variance);
        const min = Math.min(...vals);
        const max = Math.max(...vals);
        lines.push(`| ${col} | ${n} | ${mean.toFixed(3)} | ${sd.toFixed(3)} | ${min} | ${max} |`);
      }
    });

    if (numericCols === 0) {
      lines.push("| （未检测到连续数值列） | — | — | — | — | — |");
    }
    return lines.join("\n");
  }

  async function inflateRawBytes(bytes) {
    if (typeof DecompressionStream !== "undefined") {
      const ds = new DecompressionStream("deflate-raw");
      const stream = new Blob([bytes]).stream().pipeThrough(ds);
      const buf = await new Response(stream).arrayBuffer();
      return new Uint8Array(buf);
    }
    if (typeof require === "function") {
      const zlib = require("zlib");
      return new Uint8Array(zlib.inflateRawSync(Buffer.from(bytes)));
    }
    throw new Error("当前运行环境不支持 deflate-raw 解压。");
  }

  function decodeXmlEntities(s) {
    return s
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">")
      .replace(/&quot;/g, '"')
      .replace(/&apos;/g, "'")
      .replace(/&amp;/g, "&");
  }

  async function extractDocxText(arrayBuffer) {
    const bytes = arrayBuffer instanceof Uint8Array ? arrayBuffer : new Uint8Array(arrayBuffer);
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);

    // Find End of Central Directory (PK\x05\x06)
    let eocdPos = -1;
    const minSearch = Math.max(0, bytes.length - 65557);
    for (let i = bytes.length - 22; i >= minSearch; i--) {
      if (dv.getUint32(i, true) === 0x06054b50) {
        eocdPos = i;
        break;
      }
    }
    if (eocdPos < 0) throw new Error("无法识别有效的 .docx (ZIP) 文件结构。");

    const cdSize = dv.getUint32(eocdPos + 12, true);
    const cdOffset = dv.getUint32(eocdPos + 16, true);
    const dec = new TextDecoder("utf-8");

    let ptr = cdOffset;
    const end = cdOffset + cdSize;
    while (ptr + 46 <= end && ptr + 46 <= bytes.length) {
      if (dv.getUint32(ptr, true) !== 0x02014b50) break;
      const method = dv.getUint16(ptr + 10, true);
      const compSize = dv.getUint32(ptr + 20, true);
      const nameLen = dv.getUint16(ptr + 28, true);
      const extraLen = dv.getUint16(ptr + 30, true);
      const commentLen = dv.getUint16(ptr + 32, true);
      const localOffset = dv.getUint32(ptr + 42, true);
      const name = dec.decode(bytes.subarray(ptr + 46, ptr + 46 + nameLen));

      if (name === "word/document.xml") {
        const lNameLen = dv.getUint16(localOffset + 26, true);
        const lExtraLen = dv.getUint16(localOffset + 28, true);
        const dataStart = localOffset + 30 + lNameLen + lExtraLen;
        const rawSlice = bytes.subarray(dataStart, dataStart + compSize);
        const xmlBytes = method === 0 ? rawSlice : method === 8 ? await inflateRawBytes(rawSlice) : null;
        if (!xmlBytes) throw new Error(`不支持的 ZIP 压缩方式: ${method}`);
        const xml = dec.decode(xmlBytes);
        const withBreaks = xml
          .replace(/<\/w:p>/g, "\n")
          .replace(/<\/w:tc>/g, "\t")
          .replace(/<w:br[^>]*\/>/g, "\n")
          .replace(/<[^>]+>/g, "");
        return decodeXmlEntities(withBreaks)
          .split("\n")
          .map((l) => l.replace(/\t+$/g, "").trimEnd())
          .filter((l, idx, arr) => l !== "" || (idx > 0 && arr[idx - 1] !== ""))
          .join("\n")
          .trim();
      }
      ptr += 46 + nameLen + extraLen + commentLen;
    }
    throw new Error("未在 .docx 压缩包中找到 word/document.xml。");
  }

  async function ingestLocalFile(file) {
    const name = String(file.name || "file");
    const low = name.toLowerCase();
    if (low.endsWith(".docx")) {
      const buf = await file.arrayBuffer();
      const text = await extractDocxText(buf);
      return { kind: "docx", name, text };
    }
    if (low.endsWith(".csv")) {
      const raw = await file.text();
      return { kind: "csv", name, text: summarizeCsv(raw, name) };
    }
    const text = await file.text();
    return { kind: "text", name, text: text.trim() };
  }

  return {
    parseCsvRows,
    summarizeCsv,
    extractDocxText,
    ingestLocalFile
  };
});
