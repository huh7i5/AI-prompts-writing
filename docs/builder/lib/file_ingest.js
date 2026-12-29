/* Pure-browser local file ingestor (.txt, .md, .csv stats summary, .docx XML text, .pdf per-page anchor text).
 * File bytes stay 100% inside browser memory — never uploaded to any server.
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

  const PDFJS_CDN_URL = "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/build/pdf.min.mjs";
  const PDFJS_WORKER_URL = "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/build/pdf.worker.min.mjs";
  let cachedPdfJs = null;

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

  async function decompressBytes(bytes, format) {
    if (typeof DecompressionStream !== "undefined") {
      const ds = new DecompressionStream(format);
      const stream = new Blob([bytes]).stream().pipeThrough(ds);
      const buf = await new Response(stream).arrayBuffer();
      return new Uint8Array(buf);
    }
    if (typeof require === "function") {
      const zlib = require("zlib");
      const out = format === "deflate-raw"
        ? zlib.inflateRawSync(Buffer.from(bytes))
        : zlib.inflateSync(Buffer.from(bytes));
      return new Uint8Array(out);
    }
    throw new Error(`当前运行环境不支持 ${format} 解压。`);
  }

  function decodeXmlEntities(s) {
    return s
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">")
      .replace(/&quot;/g, '"')
      .replace(/&apos;/g, "'")
      .replace(/&amp;/g, "&");
  }

  function parseDocxStylesHeadingMap(stylesXml) {
    const map = {};
    if (!stylesXml) return map;
    const styleRe = /<w:style\b([^>]*)>([\s\S]*?)<\/w:style>/g;
    let m;
    while ((m = styleRe.exec(stylesXml)) !== null) {
      const attrs = m[1] || "";
      const body = m[2] || "";
      const idM = /w:styleId="([^"]+)"/.exec(attrs);
      if (!idM) continue;
      const sid = idM[1];
      let lvl = 0;
      const outM = /<w:outlineLvl\b[^>]*w:val="(\d+)"/.exec(body);
      if (outM) {
        const n = Number(outM[1]);
        if (n >= 0 && n <= 3) lvl = n + 1;
      }
      if (!lvl) {
        const nameM = /<w:name\b[^>]*w:val="([^"]+)"/.exec(body);
        if (nameM) {
          const nm = nameM[1].trim();
          const hm = /^(?:heading|标题|title)\s*([1-4])$/i.exec(nm);
          if (hm) lvl = Number(hm[1]);
          else if (/^(?:章标题|一级标题)$/i.test(nm)) lvl = 1;
          else if (/^(?:节标题|二级标题)$/i.test(nm)) lvl = 2;
          else if (/^(?:小节标题|三级标题)$/i.test(nm)) lvl = 3;
        }
      }
      if (lvl >= 1 && lvl <= 4) map[sid] = lvl;
    }
    return map;
  }

  function inferDocxHeadingLevel(pInnerXml, styleMap) {
    const outM = /<w:outlineLvl\b[^>]*w:val="(\d+)"/.exec(pInnerXml);
    if (outM) {
      const n = Number(outM[1]);
      if (n >= 0 && n <= 3) return n + 1;
    }
    const pStyleM = /<w:pStyle\b[^>]*w:val="([^"]+)"/.exec(pInnerXml);
    if (pStyleM) {
      const sid = pStyleM[1].trim();
      if (styleMap && styleMap[sid]) return styleMap[sid];
      const hm = /^(?:heading|标题|h)\s*([1-4])$/i.exec(sid);
      if (hm) return Number(hm[1]);
      if (/^[1-3]$/.test(sid)) return Number(sid);
    }
    // Fallback for manually formatted Word thesis headings (bold + enlarged font size)
    if (/<w:b(?:\s|\/|>)/.test(pInnerXml)) {
      const szM = /<w:sz\b[^>]*w:val="(\d+)"/.exec(pInnerXml);
      if (szM) {
        const sz = Number(szM[1]);
        if (sz >= 30) return 1;
        if (sz >= 26) return 2;
      }
    }
    return 0;
  }

  function extractDocxXmlToMarkdown(docXml, stylesXml) {
    const styleMap = parseDocxStylesHeadingMap(stylesXml);
    const outLines = [];
    // Walk top-level tables and paragraphs in document order
    const blockRe = /<w:tbl\b[^>]*>[\s\S]*?<\/w:tbl>|<w:p\b[^>]*>[\s\S]*?<\/w:p>/g;
    let bm;
    while ((bm = blockRe.exec(docXml)) !== null) {
      const blk = bm[0];
      if (blk.startsWith("<w:tbl")) {
        const rows = [];
        const trRe = /<w:tr\b[^>]*>([\s\S]*?)<\/w:tr>/g;
        let rm;
        while ((rm = trRe.exec(blk)) !== null) {
          const cells = [];
          const tcRe = /<w:tc\b[^>]*>([\s\S]*?)<\/w:tc>/g;
          let cm;
          while ((cm = tcRe.exec(rm[1])) !== null) {
            const cText = decodeXmlEntities(
              cm[1]
                .replace(/<w:br[^>]*\/>/g, " ")
                .replace(/<[^>]+>/g, "")
            ).replace(/\s+/g, " ").trim();
            cells.push(cText.replace(/\|/g, "\\|"));
          }
          if (cells.length) rows.push(cells);
        }
        if (rows.length >= 2) {
          const cols = Math.max(...rows.map((r) => r.length));
          const norm = rows.map((r) => {
            const padded = r.slice();
            while (padded.length < cols) padded.push("");
            return `| ${padded.join(" | ")} |`;
          });
          outLines.push("");
          outLines.push(norm[0]);
          outLines.push(`| ${Array(cols).fill("---").join(" | ")} |`);
          for (let i = 1; i < norm.length; i++) outLines.push(norm[i]);
          outLines.push("");
        } else if (rows.length === 1) {
          outLines.push(rows[0].join("\t"));
        }
        continue;
      }

      // Regular paragraph <w:p>
      const lvl = inferDocxHeadingLevel(blk, styleMap);
      const rawText = decodeXmlEntities(
        blk
          .replace(/<w:br[^>]*\/>/g, "\n")
          .replace(/<w:tab[^>]*\/>/g, " ")
          .replace(/<[^>]+>/g, "")
      ).replace(/[ \t]+/g, " ").trim();
      if (!rawText) continue;

      if (lvl >= 1 && lvl <= 4 && rawText.length <= 92 && !rawText.startsWith("#")) {
        outLines.push("");
        outLines.push(`${"#".repeat(lvl)} ${rawText}`);
      } else {
        outLines.push(rawText);
      }
    }
    return outLines
      .join("\n\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  async function extractDocxText(arrayBuffer) {
    const bytes = arrayBuffer instanceof Uint8Array ? arrayBuffer : new Uint8Array(arrayBuffer);
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);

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

    let docXml = "";
    let stylesXml = "";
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

      if (name === "word/document.xml" || name === "word/styles.xml") {
        const lNameLen = dv.getUint16(localOffset + 26, true);
        const lExtraLen = dv.getUint16(localOffset + 28, true);
        const dataStart = localOffset + 30 + lNameLen + lExtraLen;
        const rawSlice = bytes.subarray(dataStart, dataStart + compSize);
        const xmlBytes = method === 0 ? rawSlice : method === 8 ? await decompressBytes(rawSlice, "deflate-raw") : null;
        if (!xmlBytes) throw new Error(`不支持的 ZIP 压缩方式: ${method}`);
        if (name === "word/document.xml") docXml = dec.decode(xmlBytes);
        else stylesXml = dec.decode(xmlBytes);
      }
      ptr += 46 + nameLen + extraLen + commentLen;
    }
    if (!docXml) throw new Error("未在 .docx 压缩包中找到 word/document.xml。");
    return extractDocxXmlToMarkdown(docXml, stylesXml);
  }

  /* ================= Pure-Browser PDF Per-Page Extractor ================= */
  function unescapePdfLiteral(str) {
    let out = "";
    for (let i = 0; i < str.length; i++) {
      const ch = str[i];
      if (ch === "\\" && i + 1 < str.length) {
        const nx = str[++i];
        if (nx === "n") out += "\n";
        else if (nx === "r") out += "\r";
        else if (nx === "t") out += "\t";
        else if (nx === "b") out += "\b";
        else if (nx === "f") out += "\f";
        else if (nx === "(" || nx === ")" || nx === "\\") out += nx;
        else if (nx >= "0" && nx <= "7") {
          let oct = nx;
          if (i + 1 < str.length && str[i + 1] >= "0" && str[i + 1] <= "7") oct += str[++i];
          if (i + 1 < str.length && str[i + 1] >= "0" && str[i + 1] <= "7") oct += str[++i];
          out += String.fromCharCode(parseInt(oct, 8));
        } else {
          out += nx;
        }
      } else {
        out += ch;
      }
    }
    return out;
  }

  function decodePdfHex(hexStr) {
    const clean = hexStr.replace(/\s+/g, "");
    if (!clean) return "";
    const padded = clean.length % 2 === 1 ? clean + "0" : clean;
    const bytes = new Uint8Array(padded.length / 2);
    for (let i = 0; i < bytes.length; i++) {
      bytes[i] = parseInt(padded.slice(i * 2, i * 2 + 2), 16);
    }
    // UTF-16BE BOM or 2-byte Unicode
    if (bytes.length >= 2 && bytes[0] === 0xfe && bytes[1] === 0xff) {
      let s = "";
      for (let i = 2; i + 1 < bytes.length; i += 2) {
        s += String.fromCharCode((bytes[i] << 8) | bytes[i + 1]);
      }
      return s;
    }
    return new TextDecoder("latin1").decode(bytes);
  }

  function extractTextFromPdfContentStream(contentStr) {
    const blocks = contentStr.match(/BT[\s\S]*?ET/g);
    if (!blocks) return "";
    const lines = [];
    for (const blk of blocks) {
      const pieces = [];
      // Match TJ arrays: [(abc) -20 (def)] TJ  or single Tj/'/"
      const tokRe = /\[((?:[^\]\\]|\\.|\[[^\]]*\])*)\]\s*TJ|\(((?:\\.|[^()\\])*)\)\s*(?:Tj|'|\")|<([0-9A-Fa-f\s]+)>\s*Tj/g;
      let m;
      while ((m = tokRe.exec(blk)) !== null) {
        if (m[1] !== undefined) {
          const innerRe = /\(((?:\\.|[^()\\])*)\)|<([0-9A-Fa-f\s]+)>/g;
          let im;
          while ((im = innerRe.exec(m[1])) !== null) {
            if (im[1] !== undefined) pieces.push(unescapePdfLiteral(im[1]));
            else if (im[2] !== undefined) pieces.push(decodePdfHex(im[2]));
          }
        } else if (m[2] !== undefined) {
          pieces.push(unescapePdfLiteral(m[2]));
        } else if (m[3] !== undefined) {
          pieces.push(decodePdfHex(m[3]));
        }
      }
      const line = pieces.join("").replace(/[ \t]+/g, " ").trim();
      if (line) lines.push(line);
    }
    return lines.join("\n").trim();
  }

  function indexOfAscii(bytes, needle, fromIdx) {
    const nLen = needle.length;
    outer: for (let i = fromIdx; i <= bytes.length - nLen; i++) {
      for (let j = 0; j < nLen; j++) {
        if (bytes[i + j] !== needle.charCodeAt(j)) continue outer;
      }
      return i;
    }
    return -1;
  }

  async function extractPdfTextFallback(arrayBuffer, opts) {
    const bytes = arrayBuffer instanceof Uint8Array ? arrayBuffer : new Uint8Array(arrayBuffer);
    const filename = (opts && opts.filename) || "document.pdf";
    const maxPages = Number((opts && opts.maxPages) || 30);
    const latin = new TextDecoder("latin1");

    const pages = [];
    let cursor = 0;
    while (cursor < bytes.length && pages.length < maxPages) {
      const sPos = indexOfAscii(bytes, "stream", cursor);
      if (sPos < 0) break;
      let dataStart = sPos + 6;
      if (bytes[dataStart] === 0x0d && bytes[dataStart + 1] === 0x0a) dataStart += 2;
      else if (bytes[dataStart] === 0x0a) dataStart += 1;
      else {
        cursor = sPos + 6;
        continue;
      }
      const ePos = indexOfAscii(bytes, "endstream", dataStart);
      if (ePos < 0) break;

      let dataEnd = ePos;
      if (dataEnd > dataStart && bytes[dataEnd - 1] === 0x0a) dataEnd--;
      if (dataEnd > dataStart && bytes[dataEnd - 1] === 0x0d) dataEnd--;

      const dictWindow = latin.decode(bytes.subarray(Math.max(0, sPos - 260), sPos));
      const isFlate = /\/FlateDecode\b/.test(dictWindow);
      const slice = bytes.subarray(dataStart, dataEnd);

      let decodedStr = "";
      if (isFlate) {
        try {
          const inflated = await decompressBytes(slice, "deflate");
          decodedStr = latin.decode(inflated);
        } catch (e) {
          try {
            const inflatedRaw = await decompressBytes(slice, "deflate-raw");
            decodedStr = latin.decode(inflatedRaw);
          } catch (e2) {
            decodedStr = "";
          }
        }
      } else {
        decodedStr = latin.decode(slice);
      }

      if (decodedStr && decodedStr.includes("BT") && decodedStr.includes("ET")) {
        const text = extractTextFromPdfContentStream(decodedStr);
        if (text) pages.push(text);
      }
      cursor = ePos + 9;
    }

    if (!pages.length) {
      throw new Error("未能从该 PDF 提取到可选中文本（可能是扫描图片版或加密文档），请先 OCR 或直接粘贴正文。");
    }

    const formatted = pages.map((txt, idx) => `[${filename}, p.${idx + 1}]\n${txt}`).join("\n\n");
    return { text: formatted, pageCount: pages.length, truncated: false, engine: "builtin-fallback" };
  }

  async function loadPdfJsOnDemand() {
    if (cachedPdfJs) return cachedPdfJs;
    const mod = await import(PDFJS_CDN_URL);
    if (mod && mod.GlobalWorkerOptions) {
      mod.GlobalWorkerOptions.workerSrc = PDFJS_WORKER_URL;
    }
    cachedPdfJs = mod;
    return mod;
  }

  async function extractPdfText(arrayBuffer, opts) {
    const filename = (opts && opts.filename) || "document.pdf";
    const maxPages = Number((opts && opts.maxPages) || 30);
    const bytes = arrayBuffer instanceof Uint8Array ? arrayBuffer : new Uint8Array(arrayBuffer);

    if (typeof window !== "undefined" && !(opts && opts.forceFallback)) {
      try {
        const pdfjs = await loadPdfJsOnDemand();
        const doc = await pdfjs.getDocument({ data: bytes.slice() }).promise;
        const limit = Math.min(doc.numPages, maxPages);
        const chunks = [];
        for (let p = 1; p <= limit; p++) {
          const page = await doc.getPage(p);
          const content = await page.getTextContent();
          const line = (content.items || [])
            .map((it) => (it && typeof it.str === "string" ? it.str + (it.hasEOL ? "\n" : " ") : ""))
            .join("")
            .replace(/[ \t]+\n/g, "\n")
            .replace(/\n{3,}/g, "\n\n")
            .trim();
          if (line) chunks.push(`[${filename}, p.${p}]\n${line}`);
        }
        if (chunks.length) {
          const truncated = doc.numPages > maxPages;
          const tail = truncated ? `\n\n[已截取前 ${maxPages} 页，原文共 ${doc.numPages} 页；如需后续页码请分段导入]` : "";
          return { text: chunks.join("\n\n") + tail, pageCount: doc.numPages, truncated, engine: "pdfjs" };
        }
      } catch (e) {
        // Fall through to zero-dependency offline fallback
      }
    }

    return extractPdfTextFallback(bytes, { filename, maxPages });
  }

  function cleanBibValue(raw) {
    return String(raw || "")
      .replace(/\\["'`^~=.](?:\{([A-Za-z])\}|([A-Za-z]))/g, "$1$2")
      .replace(/[{}]/g, "")
      .replace(/\s+/g, " ")
      .trim();
  }

  function extractWhitelistTermsFromEntries(entries) {
    const terms = new Set();
    const stopEn = new Set([
      "with", "from", "that", "this", "into", "over", "under", "using", "based", "study",
      "analysis", "method", "methods", "results", "effect", "effects", "model", "models",
      "data", "paper", "research", "approach", "review", "system", "between", "through",
      "their", "these", "those", "have", "been", "were", "also", "more", "than", "when"
    ]);
    for (const ent of entries || []) {
      const kws = Array.isArray(ent.keywords) ? ent.keywords : [];
      for (const kw of kws) {
        const clean = String(kw || "").trim();
        if (clean.length >= 2) terms.add(clean.toLowerCase());
      }
      const corpus = [ent.title || "", ent.abstract || ""].join(" ");
      // Acronyms & hyphenated / Latin technical words
      const enMatches = corpus.match(/\b[A-Za-z][A-Za-z0-9-]{2,}\b/g) || [];
      for (const tok of enMatches) {
        const low = tok.toLowerCase();
        if (tok.length >= 2 && /^[A-Z][A-Z0-9-]{1,7}$/.test(tok)) terms.add(low);
        else if (low.length >= 4 && !stopEn.has(low)) terms.add(low);
      }
      // English 2-3 word title phrases (for compound term matching)
      const titleTokens = String(ent.title || "")
        .replace(/[^A-Za-z0-9\s-]/g, " ")
        .split(/\s+/)
        .filter((t) => t.length >= 2);
      for (let i = 0; i + 1 < titleTokens.length; i++) {
        terms.add((titleTokens[i] + " " + titleTokens[i + 1]).toLowerCase());
      }
      // Chinese keyword/title chunks (2-10 chars)
      const zhChunks = corpus.match(/[\u4e00-\u9fff]{2,12}/g) || [];
      for (const chunk of zhChunks) {
        terms.add(chunk);
        if (chunk.length > 4) {
          for (let i = 0; i <= chunk.length - 4; i++) {
            terms.add(chunk.slice(i, i + 4));
          }
        }
      }
    }
    return Array.from(terms);
  }

  function parseBibtex(text) {
    const src = String(text || "").replace(/^\uFEFF/, "");
    const entries = [];
    const headerRe = /@([A-Za-z]+)\s*\{\s*([^,\s]+)\s*,/g;
    let m;
    while ((m = headerRe.exec(src)) !== null) {
      const entryType = m[1].toLowerCase();
      if (entryType === "comment" || entryType === "preamble" || entryType === "string") continue;
      const key = m[2].trim();
      let depth = 1;
      let i = m.index + m[0].length;
      const bodyStart = i;
      while (i < src.length && depth > 0) {
        const ch = src[i];
        if (ch === "{") depth++;
        else if (ch === "}") depth--;
        i++;
      }
      const body = src.slice(bodyStart, Math.max(bodyStart, i - 1));
      const fields = {};
      let pos = 0;
      while (pos < body.length) {
        while (pos < body.length && /[\s,]/.test(body[pos])) pos++;
        const nameStart = pos;
        while (pos < body.length && /[A-Za-z0-9_-]/.test(body[pos])) pos++;
        const fieldName = body.slice(nameStart, pos).toLowerCase();
        while (pos < body.length && /\s/.test(body[pos])) pos++;
        if (!fieldName || body[pos] !== "=") {
          while (pos < body.length && body[pos] !== ",") pos++;
          continue;
        }
        pos++; // skip '='
        while (pos < body.length && /\s/.test(body[pos])) pos++;
        let val = "";
        if (body[pos] === "{") {
          pos++;
          let d = 1;
          const vs = pos;
          while (pos < body.length && d > 0) {
            if (body[pos] === "{") d++;
            else if (body[pos] === "}") d--;
            pos++;
          }
          val = body.slice(vs, Math.max(vs, pos - 1));
        } else if (body[pos] === '"') {
          pos++;
          const vs = pos;
          while (pos < body.length && !(body[pos] === '"' && body[pos - 1] !== "\\")) pos++;
          val = body.slice(vs, pos);
          if (body[pos] === '"') pos++;
        } else {
          const vs = pos;
          while (pos < body.length && body[pos] !== "," && body[pos] !== "\n") pos++;
          val = body.slice(vs, pos);
        }
        fields[fieldName] = cleanBibValue(val);
      }

      const rawAuthors = fields.author || fields.editor || "";
      const authors = rawAuthors
        ? rawAuthors.split(/\s+and\s+/i).map((a) => a.trim()).filter(Boolean)
        : [];
      const rawKw = fields.keywords || fields.keyword || "";
      const keywords = rawKw
        ? rawKw.split(/[;,，；]/).map((k) => k.trim()).filter(Boolean)
        : [];
      const yearMatch = String(fields.year || fields.date || "").match(/\b(19|20)\d{2}\b/);
      entries.push({
        key,
        type: entryType,
        title: fields.title || "",
        authors,
        year: yearMatch ? yearMatch[0] : "",
        journal: fields.journal || fields.booktitle || fields.publisher || "",
        doi: (fields.doi || "").replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, "").trim(),
        keywords,
        abstract: fields.abstract || ""
      });
      headerRe.lastIndex = i;
    }
    return entries;
  }

  function parseRis(text) {
    const lines = String(text || "").replace(/^\uFEFF/, "").split(/\r?\n/);
    const entries = [];
    let cur = null;
    let lastTag = "";

    function flush() {
      if (!cur) return;
      if (cur.title || cur.doi || cur.authors.length) {
        const firstAuthor = (cur.authors[0] || "ref").split(/[,\s]+/)[0].replace(/[^A-Za-z0-9\u4e00-\u9fff]/g, "") || "ref";
        cur.key = cur.key || `${firstAuthor.toLowerCase()}${cur.year || entries.length + 1}`;
        entries.push(cur);
      }
      cur = null;
      lastTag = "";
    }

    for (const raw of lines) {
      const m = /^([A-Z0-9]{2})\s{1,2}-\s?(.*)$/.exec(raw);
      if (m) {
        const tag = m[1];
        const val = m[2].trim();
        lastTag = tag;
        if (tag === "TY") {
          flush();
          cur = { key: "", type: val.toLowerCase() || "jour", title: "", authors: [], year: "", journal: "", doi: "", keywords: [], abstract: "" };
          continue;
        }
        if (tag === "ER") {
          flush();
          continue;
        }
        if (!cur) {
          cur = { key: "", type: "jour", title: "", authors: [], year: "", journal: "", doi: "", keywords: [], abstract: "" };
        }
        if ((tag === "TI" || tag === "T1") && !cur.title) cur.title = val;
        else if (tag === "AU" || tag === "A1") { if (val) cur.authors.push(val); }
        else if ((tag === "PY" || tag === "Y1" || tag === "DA") && !cur.year) {
          const ym = val.match(/\b(19|20)\d{2}\b/);
          if (ym) cur.year = ym[0];
        } else if ((tag === "JO" || tag === "JF" || tag === "T2") && !cur.journal) cur.journal = val;
        else if (tag === "DO" && !cur.doi) cur.doi = val.replace(/^https?:\/\/(?:dx\.)?doi\.org\//i, "").trim();
        else if (tag === "KW" && val) cur.keywords.push(val);
        else if (tag === "AB" || tag === "N2") cur.abstract = cur.abstract ? `${cur.abstract} ${val}` : val;
        else if (tag === "ID" && val) cur.key = val;
      } else if (cur && raw.trim() && (lastTag === "AB" || lastTag === "N2" || lastTag === "TI" || lastTag === "T1")) {
        if (lastTag === "AB" || lastTag === "N2") cur.abstract += " " + raw.trim();
        else cur.title += " " + raw.trim();
      }
    }
    flush();
    return entries;
  }

  function parseBibliography(text, filename) {
    const low = String(filename || "").toLowerCase();
    const src = String(text || "");
    const isRis = low.endsWith(".ris") || (/^TY\s{1,2}-/m.test(src) && !/@[A-Za-z]+\s*\{/.test(src));
    const entries = isRis ? parseRis(src) : parseBibtex(src);
    const whitelistTerms = extractWhitelistTermsFromEntries(entries);
    const format = isRis ? "ris" : "bib";
    const lines = [
      `【本地文献库导入：${filename || ("references." + format)}（共 ${entries.length} 条记录，术语白名单 ${whitelistTerms.length} 项）】`
    ];
    entries.slice(0, 60).forEach((ent, idx) => {
      const auth = ent.authors.length ? ent.authors.slice(0, 3).join(", ") + (ent.authors.length > 3 ? " et al." : "") : "Unknown";
      const yr = ent.year ? ` (${ent.year})` : "";
      const doiPart = ent.doi ? ` DOI: ${ent.doi}` : "";
      lines.push(`[${idx + 1}] {${ent.key}} ${auth}${yr}. ${ent.title || "(untitled)"}${ent.journal ? ". " + ent.journal : ""}.${doiPart}`);
    });
    return {
      format,
      count: entries.length,
      entries,
      whitelistTerms,
      summaryText: lines.join("\n")
    };
  }

  async function ingestLocalFile(file) {
    const name = String(file.name || "file");
    const low = name.toLowerCase();
    if (low.endsWith(".pdf")) {
      const buf = await file.arrayBuffer();
      const res = await extractPdfText(buf, { filename: name });
      return { kind: "pdf", name, text: res.text, pageCount: res.pageCount, truncated: res.truncated };
    }
    if (low.endsWith(".docx")) {
      const buf = await file.arrayBuffer();
      const text = await extractDocxText(buf);
      return { kind: "docx", name, text };
    }
    if (low.endsWith(".csv")) {
      const raw = await file.text();
      return { kind: "csv", name, text: summarizeCsv(raw, name) };
    }
    if (low.endsWith(".bib") || low.endsWith(".ris")) {
      const raw = await file.text();
      const parsed = parseBibliography(raw, name);
      return {
        kind: parsed.format,
        name,
        text: parsed.summaryText,
        entries: parsed.entries,
        whitelistTerms: parsed.whitelistTerms
      };
    }
    const text = await file.text();
    return { kind: "text", name, text: text.trim() };
  }

  return {
    parseCsvRows,
    summarizeCsv,
    extractDocxText,
    extractPdfText,
    extractPdfTextFallback,
    parseBibtex,
    parseRis,
    parseBibliography,
    ingestLocalFile
  };
});
