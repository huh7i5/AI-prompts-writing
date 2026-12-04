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

  function extractCitationCandidates(text) {
    const src = String(text || "");
    const seen = new Set();
    const out = [];

    // 1. Explicit DOIs
    const doiRe = /\b(10\.\d{4,9}\/[-._;()/:A-Za-z0-9]+)\b/g;
    let m;
    while ((m = doiRe.exec(src)) !== null) {
      const doi = m[1].replace(/[.,;)\]]+$/, "");
      if (!seen.has(doi.toLowerCase())) {
        seen.add(doi.toLowerCase());
        out.push({ type: "doi", query: doi });
      }
    }

    // 2. Quoted or numbered reference lines (e.g. "[1] Author (2023). Title...")
    const lines = src.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
    for (const ln of lines) {
      if (out.length >= 6) break;
      const refM = ln.match(/^(?:\[\d+\]|\d+[.)])\s+(.{18,220})$/);
      if (refM) {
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

  async function queryCrossRefByDoi(doi, fetchImpl) {
    const url = `https://api.crossref.org/works/${encodeURIComponent(doi)}`;
    const r = await fetchImpl(url, { headers: { Accept: "application/json" } });
    if (!r.ok) return null;
    const data = await r.json();
    const item = data && data.message;
    if (!item) return null;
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
      doi: item.DOI || doi,
      url: item.URL || `https://doi.org/${item.DOI || doi}`
    };
  }

  async function queryOpenAlexByText(query, fetchImpl) {
    const url = `https://api.openalex.org/works?search=${encodeURIComponent(query)}&per-page=3`;
    const r = await fetchImpl(url, { headers: { Accept: "application/json" } });
    if (!r.ok) return null;
    const data = await r.json();
    const items = (data && data.results) || [];
    let best = null;
    let bestScore = 0;
    for (const it of items) {
      const score = tokenOverlapScore(query, it.display_name || it.title || "");
      if (score > bestScore) {
        bestScore = score;
        best = it;
      }
    }
    if (!best || bestScore < 0.45) return null;
    const authors = (best.authorships || [])
      .slice(0, 3)
      .map((a) => (a.author && a.author.display_name) || "")
      .filter(Boolean)
      .join(", ");
    const rawDoi = String(best.doi || "").replace(/^https?:\/\/doi\.org\//i, "");
    const venue = (best.primary_location && best.primary_location.source && best.primary_location.source.display_name) || "";
    return {
      status: "VERIFIED",
      source: "OpenAlex",
      title: best.display_name || best.title || "",
      authors,
      year: String(best.publication_year || ""),
      venue,
      doi: rawDoi,
      url: best.doi || best.id || ""
    };
  }

  async function verifyOneCitation(candidate, opts) {
    const fetchImpl = (opts && opts.fetchImpl) || root.fetch;
    const q = typeof candidate === "string" ? candidate.trim() : String(candidate.query || "").trim();
    const isDoi = (typeof candidate === "object" && candidate.type === "doi") || /^10\.\d{4,9}\//.test(q);
    try {
      if (isDoi) {
        const cr = await queryCrossRefByDoi(q, fetchImpl);
        if (cr) return Object.assign({ query: q }, cr);
      }
      const oa = await queryOpenAlexByText(q, fetchImpl);
      if (oa) return Object.assign({ query: q }, oa);
      return { query: q, status: "UNVERIFIED", source: "CrossRef / OpenAlex", message: "未在开放索引中找到高置信匹配，请人工核对原文。" };
    } catch (err) {
      return { query: q, status: "ERROR", source: "Network", message: `核验请求失败：${err.message || err}` };
    }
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
    extractCitationCandidates,
    verifyOneCitation,
    verifyCitationsInText
  };
});
