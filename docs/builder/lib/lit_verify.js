/* Pure-browser live citation & DOI verifier using CORS-open CrossRef & OpenAlex APIs.
 * Never fabricates citations; marks every entry strictly as VERIFIED, UNVERIFIED, or ERROR.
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
    const authors = (item.author || [])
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
      year: String(year || ""),
      venue,
      doi: bareDoi(item.DOI),
      match_kind: "exact_doi",
      url: `https://doi.org/${doiPath(bareDoi(item.DOI))}`
    };
  }

  function openAlexRecord(item, matchKind) {
    const authors = (item.authorships || [])
      .slice(0, 3)
      .map((a) => (a.author && a.author.display_name) || "")
      .filter(Boolean)
      .join(", ");
    const doi = bareDoi(item.doi);
    const venue = (item.primary_location && item.primary_location.source && item.primary_location.source.display_name) || "";
    return {
      status: matchKind === "possible_title" ? "UNVERIFIED" : "VERIFIED",
      match_kind: matchKind,
      source: "OpenAlex",
      title: item.display_name || item.title || "",
      authors,
      year: String(item.publication_year || ""),
      venue,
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

  return {
    extractDois,
    extractCitationCandidates,
    verifyOneCitation,
    verifyCitationsInText
  };
});
