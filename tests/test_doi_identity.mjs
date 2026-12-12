import assert from "node:assert/strict";
import test from "node:test";
import verifier from "../docs/builder/lib/lit_verify.js";

const bikeDoi = "10.24432/C5W894";
const bikeRecord = { doi: "https://doi.org/10.24432/c5w894", display_name: "Bike Sharing" };
const ok = (data) => ({ ok: true, status: 200, json: async () => data });
const missing = { ok: false, status: 404 };

async function lookup(query, responses) {
  const urls = [];
  const result = await verifier.verifyOneCitation(query, {
    fetchImpl: async (url) => {
      urls.push(url);
      const response = responses[urls.length - 1];
      if (response instanceof Error) throw response;
      return response;
    }
  });
  assert.equal(urls.length, responses.length);
  return { result, urls };
}

test("extracts DOI identities before the interactive six-candidate limit", () => {
  const text = "[1] Bike Sharing. (https://doi.org/10.24432/C5W894).\n" +
    "[2] Same dataset 10.24432/c5w894.\n" +
    "(10.1000/example(edition)); 10.1000/j.2; 10.1000/j.3, 10.1000/j.4. 10.1000/j.5 10.1000/j.6";
  const all = [bikeDoi, "10.1000/example(edition)", ...[2, 3, 4, 5, 6].map((n) => "10.1000/j." + n)];
  assert.deepEqual(verifier.extractDois(text), all);
  assert.deepEqual(verifier.extractCitationCandidates(text), all.slice(0, 6).map((query) => ({ type: "doi", query })));
});

test("Crossref returns an exact case-insensitive DOI match", async () => {
  const { result, urls } = await lookup("doi: " + bikeDoi, [ok({ message: { DOI: bikeDoi.toLowerCase(), title: ["Bike Sharing"] } })]);
  assert.ok(urls[0].endsWith("/works/" + bikeDoi));
  assert.equal(result.status, "VERIFIED");
  assert.equal(result.match_kind, "exact_doi");
  assert.equal(result.source, "CrossRef");
});

test("OpenAlex exact-ID lookup can recover from a Crossref miss or outage", async () => {
  for (const first of [missing, new TypeError("offline"), { ok: false, status: 429 }]) {
    const { result, urls } = await lookup(bikeDoi, [first, ok(bikeRecord)]);
    assert.equal(urls[1], "https://api.openalex.org/works/https://doi.org/" + bikeDoi);
    assert.equal(result.status, "VERIFIED");
    assert.equal(result.source, "OpenAlex");
    assert.equal(result.match_kind, "exact_doi");
  }
});

test("a different DOI or a pair of 404s cannot verify this identity", async () => {
  const otherDoi = "10.1007/s13748-013-0040-3";
  const other = { doi: otherDoi, display_name: "Bike Sharing" };
  for (const responses of [[ok({ message: { DOI: otherDoi } }), ok(other)], [missing, missing]]) {
    const { result } = await lookup(bikeDoi, responses);
    assert.equal(result.status, "UNVERIFIED");
    assert.equal(result.doi, undefined);
  }
});

test("an incomplete lookup keeps its error distinct from two confirmed misses", async () => {
  const failures = [
    [missing, { ok: false, status: 429 }],
    [new TypeError("offline"), missing],
    [ok({ message: {} }), ok({ results: [] })]
  ];
  for (const responses of failures) {
    const { result } = await lookup(bikeDoi, responses);
    assert.equal(result.status, "ERROR");
    assert.match(result.message, /查询未完成/);
  }
});

test("a title search distinguishes an exact title from a suggestion", async () => {
  const title = "Event labeling combining ensemble detectors and background knowledge";
  const { result, urls } = await lookup(title, [ok({ results: [{ display_name: title.toUpperCase() }] })]);
  assert.ok(urls[0].includes("/works?search="));
  assert.equal(result.status, "VERIFIED");
  assert.equal(result.match_kind, "exact_title");
  const near = await lookup(title, [ok({ results: [{ display_name: "Event labeling with ensemble detectors" }] })]);
  assert.equal(near.result.status, "UNVERIFIED");
  assert.equal(near.result.match_kind, "possible_title");
});
