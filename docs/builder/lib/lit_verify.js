/* Pure-browser live citation & DOI verifier using CORS-open CrossRef & OpenAlex APIs,
 * with deterministic GB/T 7714-2015 and BibTeX formatters.
 * Never fabricates citations or missing fields; marks every entry strictly as VERIFIED, UNVERIFIED, or ERROR.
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

  function extractDois(text) {
    const seen = new Set();
    const ids = [];
    const src = String(text || "");
    const doiRe = /\b(10\.\d{4,9}\/[-._;()/:A-Za-z0-9]+)/g;
    let m;
    while ((m = doiRe.exec(src)) !== null) {
      let doi = m[1].replace(/[.,;]+$/, "");
      let extraClosing = doi.split(")").length - doi.split("(").length;
      while (extraClosing > 0 && doi.endsWith(")")) {
        doi = doi.slice(0, -1).replace(/[.,;]+$/, "");
        extraClosing--;
      }
      if (!doi.endsWith("/") && !seen.has(doi.toLowerCase())) {
        seen.add(doi.toLowerCase());
        ids.push(doi);
      }
    }
    return ids;
  }

  function extractCitationCandidates(text) {
    const src = String(text || "");
    const out = extractDois(src).map((query) => ({ type: "doi", query }));
    const seen = new Set(out.map((item) => item.query.toLowerCase()));
    // Numbered reference lines without an explicit DOI.
    const lines = src.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    for (const ln of lines) {
      if (out.length >= 6) break;
      const refM = ln.match(/^(?:\[\d+\]|\d+[.)])\s+(.{18,220})$/);
      if (refM && !/\b10\.\d{4,9}\//.test(refM[1])) {
        const cleaned = refM[1].replace(/https?:\/\/\S+/g, "").trim();
        if (cleaned.length >= 16 && !seen.has(cleaned.toLowerCase())) {
          seen.add(cleaned.toLowerCase());
          out.push({ type: "title", query: cleaned });
        }
      }
    }

    // 3. Fallback: if user typed a single title or query directly in the verifier input
    if (!out.length && src.trim().length >= 6) {
      const single = src.trim().split(/\r?\n/)[0].slice(0, 200);
      out.push({ type: /^10\.\d{4,9}\//.test(single) ? "doi" : "title", query: single });
    }
    return out.slice(0, 6);
  }

  function tokenOverlapScore(query, candidateTitle) {
    const norm = (s) =>
      String(s || "")
        .toLowerCase()
        .replace(/[^a-z0-9\u4e00-\u9fff]+/g, " ")
        .trim()
        .split(/\s+/)
        .filter((w) => w.length >= 2);
    const qToks = new Set(norm(query));
    const cToks = new Set(norm(candidateTitle));
    if (!qToks.size || !cToks.size) return 0;
    let hit = 0;
    for (const w of cToks) if (qToks.has(w)) hit++;
    return hit / Math.min(qToks.size, cToks.size);
  }

  function bareDoi(value) {
    return String(value || "").trim().replace(/^(?:https?:\/\/(?:dx\.)?doi\.org\/|doi:\s*)/i, "");
  }

  function splitDisplayName(fullName) {
    const full = String(fullName || "").trim();
    if (!full) return { family: "", given: "", full: "" };
    if (/[\u4e00-\u9fff]/.test(full)) {
      return { family: full, given: "", full };
    }
    const parts = full.split(/\s+/);
    if (parts.length === 1) return { family: parts[0], given: "", full };
    return { family: parts[parts.length - 1], given: parts.slice(0, -1).join(" "), full };
  }

  function doiPath(doi) {
    return doi.split("/").map(encodeURIComponent).join("/");
  }

  async function fetchRecord(url, fetchImpl, singleton) {
    const r = await fetchImpl(url, { headers: { Accept: "application/json" } });
    if (singleton && r.status === 404) return null;
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const body = await r.json();
    if (!body || typeof body !== "object") throw new Error("索引返回了无效的数据");
    return body;
  }

  async function queryCrossRefByDoi(doi, fetchImpl) {
    const url = `https://api.crossref.org/works/${doiPath(doi)}`;
    const data = await fetchRecord(url, fetchImpl, true);
    if (data === null) return null;
    const item = data.message;
    if (!item || !item.DOI) throw new Error("索引记录缺少 DOI");
    if (bareDoi(item.DOI).toLowerCase() !== doi.toLowerCase()) return null;
    const title = Array.isArray(item.title) ? item.title[0] : (item.title || "");
    const authorsList = (item.author || [])
      .map((a) => {
        const family = String(a.family || "").trim();
        const given = String(a.given || "").trim();
        return { family, given, full: [given, family].filter(Boolean).join(" ") || family };
      })
      .filter((a) => a.full);
    const authors = authorsList
      .slice(0, 3)
      .map((a) => [a.family, a.given].filter(Boolean).join(" "))
      .join(", ");
    const year =
      (item.issued && item.issued["date-parts"] && item.issued["date-parts"][0] && item.issued["date-parts"][0][0]) ||
      "";
    const venue = Array.isArray(item["container-title"]) ? item["container-title"][0] : "";
    return {
      status: "VERIFIED",
      source: "CrossRef",
      title,
      authors,
      authorsList,
      year: String(year || ""),
      venue,
      volume: String(item.volume || "").trim(),
      issue: String(item.issue || "").trim(),
      pages: String(item.page || "").trim(),
      doi: bareDoi(item.DOI),
      match_kind: "exact_doi",
      url: `https://doi.org/${doiPath(bareDoi(item.DOI))}`
    };
  }

  function openAlexRecord(item, matchKind) {
    const authorsList = (item.authorships || [])
      .map((a) => splitDisplayName((a.author && a.author.display_name) || ""))
      .filter((a) => a.full);
    const authors = authorsList
      .slice(0, 3)
      .map((a) => a.full)
      .join(", ");
    const doi = bareDoi(item.doi);
    const venue = (item.primary_location && item.primary_location.source && item.primary_location.source.display_name) || "";
    const bib = item.biblio || {};
    const pages = bib.first_page && bib.last_page
      ? `${bib.first_page}-${bib.last_page}`
      : String(bib.first_page || "");
    return {
      status: matchKind === "possible_title" ? "UNVERIFIED" : "VERIFIED",
      match_kind: matchKind,
      source: "OpenAlex",
      title: item.display_name || item.title || "",
      authors,
      authorsList,
      year: String(item.publication_year || ""),
      venue,
      volume: String(bib.volume || "").trim(),
      issue: String(bib.issue || "").trim(),
      pages,
      doi,
      url: doi ? `https://doi.org/${doiPath(doi)}` : item.id || ""
    };
  }

  async function queryOpenAlexByDoi(doi, fetchImpl) {
    const url = `https://api.openalex.org/works/https://doi.org/${doiPath(doi)}`;
    const item = await fetchRecord(url, fetchImpl, true);
    if (item === null) return null;
    if (!item.doi) throw new Error("索引记录缺少 DOI");
    if (bareDoi(item.doi).toLowerCase() !== doi.toLowerCase()) return null;
    return openAlexRecord(item, "exact_doi");
  }

  function normalizeTitle(title) {
    return String(title || "").normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();
  }

  async function queryOpenAlexByText(query, fetchImpl) {
    const url = `https://api.openalex.org/works?search=${encodeURIComponent(query)}&per-page=3`;
    const data = await fetchRecord(url, fetchImpl, false);
    if (!Array.isArray(data.results)) throw new Error("索引响应缺少结果列表");
    const normalizedQuery = normalizeTitle(query);
    let best = null;
    let bestScore = 0;
    for (const item of data.results) {
      const title = item.display_name || item.title || "";
      if (normalizedQuery && normalizeTitle(title) === normalizedQuery) {
        return openAlexRecord(item, "exact_title");
      }
      const score = tokenOverlapScore(query, title);
      if (score > bestScore) {
        bestScore = score;
        best = item;
      }
    }
    if (!best || bestScore < 0.45) return null;
    const candidate = openAlexRecord(best, "possible_title");
    candidate.message = "找到了相近的题名。请核对题名、作者和 DOI。";
    return candidate;
  }

  async function verifyOneCitation(candidate, opts) {
    const fetchImpl = (opts && opts.fetchImpl) || root.fetch;
    const q = typeof candidate === "string" ? candidate.trim() : String(candidate.query || "").trim();
    const doi = bareDoi(q);
    const isDoi = (typeof candidate === "object" && candidate.type === "doi") || /^10\.\d{4,9}\//.test(doi);
    const lookups = isDoi
      ? [["CrossRef", queryCrossRefByDoi], ["OpenAlex", queryOpenAlexByDoi]]
      : [["OpenAlex", queryOpenAlexByText]];
    const failures = [];
    for (const [name, lookup] of lookups) {
      try {
        const match = await lookup(isDoi ? doi : q, fetchImpl);
        if (match) return Object.assign({ query: q }, match);
      } catch (err) {
        failures.push(`${name} (${err.message || err})`);
      }
    }
    const source = lookups.map(([name]) => name).join(" / ");
    if (failures.length) {
      return { query: q, status: "ERROR", source, message: `查询未完成，请稍后重试。 ${failures.join("、")}` };
    }
    return { query: q, status: "UNVERIFIED", source, message: "未在所查索引中找到匹配记录，请人工核对原文。" };
  }

  async function verifyCitationsInText(text, opts) {
    const candidates = extractCitationCandidates(text);
    if (!candidates.length) return [];
    const results = [];
    for (const c of candidates) {
      results.push(await verifyOneCitation(c, opts));
    }
    return results;
  }

  function formatAuthorGBT(a) {
    if (!a) return "";
    if (/[\u4e00-\u9fff]/.test(a.full || a.family)) return a.full || a.family;
    const fam = String(a.family || "").toUpperCase();
    const initials = String(a.given || "")
      .split(/[\s-]+/)
      .filter(Boolean)
      .map((p) => p[0].toUpperCase())
      .join(" ");
    return [fam, initials].filter(Boolean).join(" ") || a.full;
  }

  function formatGBT7714(rec) {
    if (!rec) return "";
    const list = Array.isArray(rec.authorsList) && rec.authorsList.length
      ? rec.authorsList
      : String(rec.authors || "").split(",").map((s) => splitDisplayName(s.trim())).filter((a) => a.full);
    const isZh = /[\u4e00-\u9fff]/.test(String(rec.title || ""));
    let authorStr = "";
    if (list.length) {
      const shown = list.slice(0, 3).map(formatAuthorGBT).join(", ");
      authorStr = list.length > 3 ? `${shown}, ${isZh ? "等" : "et al"}` : shown;
    }

    const title = String(rec.title || "").trim().replace(/\.$/, "");
    const venue = String(rec.venue || "").trim();
    const year = String(rec.year || "").trim();
    const vol = String(rec.volume || "").trim();
    const iss = String(rec.issue || "").trim();
    const pages = String(rec.pages || "").trim();
    const doi = String(rec.doi || "").trim();

    let pub = "";
    if (venue && year) pub = `${venue}, ${year}`;
    else if (venue) pub = venue;
    else if (year) pub = year;

    if (vol) pub += `, ${vol}${iss ? `(${iss})` : ""}`;
    else if (iss) pub += `(${iss})`;
    if (pages) pub += `: ${pages}`;

    const segments = [];
    if (authorStr) segments.push(`${authorStr}.`);
    if (title) segments.push(`${title}[J].`);
    if (pub) segments.push(`${pub}.`);
    if (doi) segments.push(`DOI:${doi}.`);
    return segments.join(" ").trim();
  }

  function bibEsc(s) {
    return String(s || "").replace(/([&%$#_])/g, "\\$1");
  }

  function formatBibTeX(rec) {
    if (!rec) return "";
    const list = Array.isArray(rec.authorsList) && rec.authorsList.length
      ? rec.authorsList
      : String(rec.authors || "").split(",").map((s) => splitDisplayName(s.trim())).filter((a) => a.full);

    const firstFam = ((list[0] && (list[0].family || list[0].full)) || "ref")
      .toLowerCase()
      .replace(/[^a-z0-9]/g, "") || "ref";
    const yearKey = String(rec.year || "nd").replace(/[^0-9]/g, "") || "nd";
    const firstWord = (String(rec.title || "").toLowerCase().match(/[a-z]{3,}/) || ["paper"])[0];
    const citeKey = `${firstFam}${yearKey}${firstWord}`;

    const authorField = list.length
      ? list
          .map((a) => (a.family && a.given ? `${a.family}, ${a.given}` : a.full))
          .join(" and ")
      : String(rec.authors || "");

    const fields = [];
    if (authorField) fields.push(`  author = {${bibEsc(authorField)}}`);
    if (rec.title) fields.push(`  title = {{${bibEsc(rec.title)}}}`);
    if (rec.venue) fields.push(`  journal = {${bibEsc(rec.venue)}}`);
    if (rec.year) fields.push(`  year = {${rec.year}}`);
    if (rec.volume) fields.push(`  volume = {${bibEsc(rec.volume)}}`);
    if (rec.issue) fields.push(`  number = {${bibEsc(rec.issue)}}`);
    if (rec.pages) fields.push(`  pages = {${bibEsc(rec.pages)}}`);
    if (rec.doi) fields.push(`  doi = {${rec.doi}}`);
    else if (rec.url) fields.push(`  url = {${rec.url}}`);

    return `@article{${citeKey},\n${fields.join(",\n")}\n}`;
  }

  return {
    extractDois,
    extractCitationCandidates,
    formatGBT7714,
    formatBibTeX,
    verifyOneCitation,
    verifyCitationsInText
  };
});
