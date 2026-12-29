/* Pure-browser zero-dependency Word (.docx with academic three-line tables) & LaTeX (.tex) exporter.
 * Uses pure JS CRC32 + Store ZIP + OOXML; requires zero Python and zero external libraries.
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

  const TEXT_ENC = new TextEncoder();

  // Precompute standard IEEE 802.3 CRC32 table
  const CRC_TABLE = new Uint32Array(256);
  for (let i = 0; i < 256; i++) {
    let c = i;
    for (let k = 0; k < 8; k++) {
      c = (c & 1) ? (0xedb88320 ^ (c >>> 1)) : (c >>> 1);
    }
    CRC_TABLE[i] = c >>> 0;
  }

  function crc32(bytes) {
    let crc = 0xffffffff;
    for (let i = 0; i < bytes.length; i++) {
      crc = CRC_TABLE[(crc ^ bytes[i]) & 0xff] ^ (crc >>> 8);
    }
    return (crc ^ 0xffffffff) >>> 0;
  }

  function u16(v) {
    return [v & 0xff, (v >>> 8) & 0xff];
  }

  function u32(v) {
    return [v & 0xff, (v >>> 8) & 0xff, (v >>> 16) & 0xff, (v >>> 24) & 0xff];
  }

  function buildStoreZip(entries) {
    const localParts = [];
    const centralParts = [];
    let offset = 0;

    for (const entry of entries) {
      const nameBytes = TEXT_ENC.encode(entry.name);
      const dataBytes = entry.data instanceof Uint8Array ? entry.data : TEXT_ENC.encode(String(entry.data || ""));
      const crc = crc32(dataBytes);
      const len = dataBytes.length;

      const localHeader = new Uint8Array([
        0x50, 0x4b, 0x03, 0x04, // Local file header signature
        ...u16(20),             // Version needed (2.0)
        ...u16(0x0800),         // UTF-8 filename flag
        ...u16(0),              // Compression method: 0 (store)
        ...u16(0), ...u16(0),   // Mod time & date
        ...u32(crc),
        ...u32(len),
        ...u32(len),
        ...u16(nameBytes.length),
        ...u16(0)               // Extra field length
      ]);

      localParts.push(localHeader, nameBytes, dataBytes);

      const centralHeader = new Uint8Array([
        0x50, 0x4b, 0x01, 0x02, // Central directory signature
        ...u16(20),             // Version made by
        ...u16(20),             // Version needed
        ...u16(0x0800),         // UTF-8 flag
        ...u16(0),              // Method: store
        ...u16(0), ...u16(0),   // Mod time & date
        ...u32(crc),
        ...u32(len),
        ...u32(len),
        ...u16(nameBytes.length),
        ...u16(0), ...u16(0),   // Extra & comment length
        ...u16(0), ...u16(0),   // Disk number & internal attrs
        ...u32(0),              // External attrs
        ...u32(offset)          // Relative offset of local header
      ]);
      centralParts.push(centralHeader, nameBytes);

      offset += localHeader.length + nameBytes.length + dataBytes.length;
    }

    const centralSize = centralParts.reduce((s, a) => s + a.length, 0);
    const eocd = new Uint8Array([
      0x50, 0x4b, 0x05, 0x06,
      ...u16(0), ...u16(0),
      ...u16(entries.length),
      ...u16(entries.length),
      ...u32(centralSize),
      ...u32(offset),
      ...u16(0)
    ]);

    const totalLen = offset + centralSize + eocd.length;
    const out = new Uint8Array(totalLen);
    let pos = 0;
    for (const part of localParts) { out.set(part, pos); pos += part.length; }
    for (const part of centralParts) { out.set(part, pos); pos += part.length; }
    out.set(eocd, pos);
    return out;
  }

  function xmlEsc(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&apos;");
  }

  function parseMarkdownBlocks(md) {
    const lines = String(md || "").replace(/\r\n/g, "\n").split("\n");
    const blocks = [];
    let i = 0;
    while (i < lines.length) {
      const ln = lines[i];
      if (!ln.trim()) { i++; continue; }

      // Pipe table detection
      if (ln.trim().startsWith("|") && i + 1 < lines.length && /^\s*\|?[\s:|-]+\|/.test(lines[i + 1])) {
        const parseRow = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
        const headers = parseRow(ln);
        i += 2; // Skip separator line
        const rows = [];
        while (i < lines.length && lines[i].trim().startsWith("|")) {
          rows.push(parseRow(lines[i]));
          i++;
        }
        blocks.push({ type: "table", headers, rows });
        continue;
      }

      const h = ln.match(/^(#{1,3})\s+(.+)$/);
      if (h) {
        blocks.push({ type: "heading", level: h[1].length, text: h[2].trim() });
        i++;
        continue;
      }

      const li = ln.match(/^\s*(?:[-*+]|\d+\.)\s+(.+)$/);
      if (li) {
        blocks.push({ type: "list", text: li[1].trim() });
        i++;
        continue;
      }

      const para = [ln.trim()];
      i++;
      while (i < lines.length && lines[i].trim() && !/^(#{1,3}\s|\s*[-*+]\s|\s*\d+\.\s|\|)/.test(lines[i])) {
        para.push(lines[i].trim());
        i++;
      }
      blocks.push({ type: "para", text: para.join(" ") });
    }
    return blocks;
  }

  function docxRunsXml(text, forceBold) {
    const parts = String(text || "").split(/(\*\*[^*]+\*\*)/g);
    return parts
      .filter(Boolean)
      .map((seg) => {
        const isBold = forceBold || (seg.startsWith("**") && seg.endsWith("**"));
        const clean = seg.startsWith("**") && seg.endsWith("**") ? seg.slice(2, -2) : seg;
        const rPr = isBold
          ? '<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体"/><w:b/></w:rPr>'
          : '<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体"/></w:rPr>';
        return `<w:r>${rPr}<w:t xml:space="preserve">${xmlEsc(clean)}</w:t></w:r>`;
      })
      .join("");
  }

  function docxThreeLineTableXml(headers, rows) {
    const allRows = [headers, ...rows];
    const colCount = Math.max(1, headers.length);
    const cellW = Math.floor(9000 / colCount);

    const trs = allRows
      .map((row, rIdx) => {
        const isFirst = rIdx === 0;
        const isLast = rIdx === allRows.length - 1;
        const topB = isFirst ? '<w:top w:val="single" w:sz="12" w:space="0" w:color="000000"/>' : '<w:top w:val="none"/>';
        const botB = isFirst
          ? '<w:bottom w:val="single" w:sz="6" w:space="0" w:color="000000"/>'
          : isLast
            ? '<w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>'
            : '<w:bottom w:val="none"/>';
        const tcs = Array.from({ length: colCount }, (_, cIdx) => {
          const val = row[cIdx] !== undefined ? row[cIdx] : "";
          return (
            `<w:tc><w:tcPr><w:tcW w:w="${cellW}" w:type="dxa"/>` +
            `<w:tcBorders>${topB}${botB}<w:left w:val="none"/><w:right w:val="none"/></w:tcBorders>` +
            `<w:tcMar><w:top w:w="60" w:type="dxa"/><w:bottom w:w="60" w:type="dxa"/><w:left w:w="90" w:type="dxa"/><w:right w:w="90" w:type="dxa"/></w:tcMar>` +
            `</w:tcPr><w:p><w:pPr><w:spacing w:before="20" w:after="20"/></w:pPr>${docxRunsXml(val, isFirst)}</w:p></w:tc>`
          );
        }).join("");
        return `<w:tr>${isFirst ? "<w:trPr><w:tblHeader/></w:trPr>" : ""}${trsRowWrap(tcs)}</w:tr>`;
      })
      .join("");

    return (
      `<w:tbl><w:tblPr><w:tblW w:w="9000" w:type="dxa"/><w:jc w:val="center"/>` +
      `<w:tblBorders>` +
      `<w:top w:val="single" w:sz="12" w:space="0" w:color="000000"/>` +
      `<w:bottom w:val="single" w:sz="12" w:space="0" w:color="000000"/>` +
      `<w:left w:val="none"/><w:right w:val="none"/><w:insideH w:val="none"/><w:insideV w:val="none"/>` +
      `</w:tblBorders></w:tblPr>${trs}</w:tbl>`
    );
  }

  function trsRowWrap(inner) {
    return inner;
  }

  function buildDocxBytes(opts) {
    const title = String((opts && opts.title) || "学术文稿").trim();
    const markdown = String((opts && opts.markdown) || "").trim();
    const blocks = parseMarkdownBlocks(markdown);

    const bodyParts = [];
    if (title) {
      bodyParts.push(
        `<w:p><w:pPr><w:jc w:val="center"/><w:spacing w:before="120" w:after="220"/></w:pPr>` +
        `<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="黑体"/><w:b/><w:sz w:val="32"/></w:rPr>` +
        `<w:t xml:space="preserve">${xmlEsc(title)}</w:t></w:r></w:p>`
      );
    }

    for (const blk of blocks) {
      if (blk.type === "heading") {
        const sz = blk.level === 1 ? 28 : blk.level === 2 ? 24 : 22;
        const ol = Math.min(3, Math.max(0, (blk.level || 1) - 1));
        bodyParts.push(
          `<w:p><w:pPr><w:outlineLvl w:val="${ol}"/><w:spacing w:before="200" w:after="100"/></w:pPr>` +
          `<w:r><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="黑体"/><w:b/><w:sz w:val="${sz}"/></w:rPr>` +
          `<w:t xml:space="preserve">${xmlEsc(blk.text)}</w:t></w:r></w:p>`
        );
      } else if (blk.type === "table") {
        bodyParts.push(docxThreeLineTableXml(blk.headers, blk.rows));
        bodyParts.push('<w:p><w:pPr><w:spacing w:after="80"/></w:pPr></w:p>');
      } else if (blk.type === "list") {
        bodyParts.push(
          `<w:p><w:pPr><w:ind w:left="420"/><w:spacing w:line="340" w:lineRule="auto" w:after="60"/></w:pPr>` +
          `${docxRunsXml("• " + blk.text, false)}</w:p>`
        );
      } else {
        bodyParts.push(
          `<w:p><w:pPr><w:ind w:firstLineChars="200"/><w:spacing w:line="360" w:lineRule="auto" w:after="100"/></w:pPr>` +
          `${docxRunsXml(blk.text, false)}</w:p>`
        );
      }
    }

    const docXml =
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
      `<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">` +
      `<w:body>${bodyParts.join("")}` +
      `<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>` +
      `<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/>` +
      `</w:sectPr></w:body></w:document>`;

    const contentTypesXml =
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
      `<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">` +
      `<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>` +
      `<Default Extension="xml" ContentType="application/xml"/>` +
      `<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>` +
      `<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>` +
      `</Types>`;

    const rootRelsXml =
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
      `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
      `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>` +
      `</Relationships>`;

    const docRelsXml =
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
      `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">` +
      `<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>` +
      `</Relationships>`;

    const stylesXml =
      `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>` +
      `<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">` +
      `<w:docDefaults><w:rPrDefault><w:rPr>` +
      `<w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:eastAsia="宋体"/>` +
      `<w:sz w:val="21"/><w:szCs w:val="21"/>` +
      `</w:rPr></w:rPrDefault></w:docDefaults></w:styles>`;

    return buildStoreZip([
      { name: "[Content_Types].xml", data: contentTypesXml },
      { name: "_rels/.rels", data: rootRelsXml },
      { name: "word/document.xml", data: docXml },
      { name: "word/_rels/document.xml.rels", data: docRelsXml },
      { name: "word/styles.xml", data: stylesXml }
    ]);
  }

  function texEsc(str) {
    return String(str || "")
      .replace(/\\/g, "\\textbackslash{}")
      .replace(/([#$%&_{}])/g, "\\$1")
      .replace(/~/g, "\\textasciitilde{}")
      .replace(/\^/g, "\\textasciicircum{}");
  }

  function texInline(str) {
    return String(str || "")
      .split(/(\*\*[^*]+\*\*)/g)
      .filter(Boolean)
      .map((seg) => (seg.startsWith("**") && seg.endsWith("**") ? `\\textbf{${texEsc(seg.slice(2, -2))}}` : texEsc(seg)))
      .join("");
  }

  function buildLatexString(opts) {
    const title = String((opts && opts.title) || "Academic Manuscript").trim();
    const markdown = String((opts && opts.markdown) || "").trim();
    const template = String((opts && opts.template) || "ctexart");
    const blocks = parseMarkdownBlocks(markdown);

    let preamble = "";
    if (template === "ctexbook") {
      preamble =
        "\\documentclass[UTF8,12pt,oneside]{ctexbook}\n" +
        "\\usepackage{booktabs,geometry,hyperref}\n" +
        "\\geometry{a4paper,margin=2.5cm}\n";
    } else if (template === "IEEEtran") {
      preamble =
        "\\documentclass[conference]{IEEEtran}\n" +
        "\\usepackage{booktabs,amsmath,hyperref}\n";
    } else if (template === "article") {
      preamble =
        "\\documentclass[11pt,a4paper]{article}\n" +
        "\\usepackage{booktabs,geometry,hyperref}\n" +
        "\\geometry{margin=2.5cm}\n";
    } else {
      preamble =
        "\\documentclass[UTF8,11pt]{ctexart}\n" +
        "\\usepackage{booktabs,geometry,hyperref}\n" +
        "\\geometry{a4paper,margin=2.5cm}\n";
    }

    const lines = [
      preamble,
      `\\title{${texEsc(title)}}`,
      "\\author{Author}",
      "\\date{\\today}",
      "",
      "\\begin{document}",
      "\\maketitle",
      ""
    ];

    let inList = false;
    const closeList = () => {
      if (inList) {
        lines.push("\\end{itemize}", "");
        inList = false;
      }
    };

    for (const blk of blocks) {
      if (blk.type === "list") {
        if (!inList) { lines.push("\\begin{itemize}"); inList = true; }
        lines.push(`  \\item ${texInline(blk.text)}`);
        continue;
      }
      closeList();
      if (blk.type === "heading") {
        const cmd = template === "ctexbook"
          ? (blk.level === 1 ? "\\chapter" : blk.level === 2 ? "\\section" : "\\subsection")
          : (blk.level === 1 ? "\\section" : blk.level === 2 ? "\\subsection" : "\\subsubsection");
        lines.push(`${cmd}{${texEsc(blk.text)}}`, "");
      } else if (blk.type === "table") {
        const cols = "l".repeat(Math.max(1, blk.headers.length));
        lines.push("\\begin{table}[htbp]", "\\centering", `\\begin{tabular}{${cols}}`, "\\toprule");
        lines.push(blk.headers.map(texInline).join(" & ") + " \\\\");
        lines.push("\\midrule");
        for (const r of blk.rows) {
          lines.push(blk.headers.map((_, idx) => texInline(r[idx] || "")).join(" & ") + " \\\\");
        }
        lines.push("\\bottomrule", "\\end{tabular}", "\\end{table}", "");
      } else {
        lines.push(texInline(blk.text), "");
      }
    }
    closeList();
    lines.push("\\end{document}", "");
    return lines.join("\n");
  }

  function downloadBlob(data, filename, mimeType) {
    if (typeof document === "undefined" || typeof Blob === "undefined") return false;
    const blob = new Blob([data], { type: mimeType || "application/octet-stream" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => {
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    }, 500);
    return true;
  }

  return {
    buildStoreZip,
    buildDocxBytes,
    buildLatexString,
    downloadBlob
  };
});
