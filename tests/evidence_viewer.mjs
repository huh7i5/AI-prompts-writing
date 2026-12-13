import assert from "node:assert/strict";
import test from "node:test";
import evidence from "../docs/builder/lib/evidence.js";

test("history checks the selected draft in 6.2 and the audited text in 7.4", async () => {
  const record = { draft_sha256: "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad" };
  assert.equal(await evidence.versionMismatch(record, "abc", "other"), false);
  assert.equal(await evidence.versionMismatch(record, "different", "abc"), true);
  const audit = { ...record, subject: "source", subject_sha256: record.draft_sha256 };
  assert.equal(await evidence.versionMismatch(audit, "report", "abc"), false);
  assert.equal(await evidence.versionMismatch(audit, "abc", "changed"), true);
  assert.equal(await evidence.versionMismatch(audit, "", ""), false);
});

function sample() {
  return {
    schema_version: 1, revision: 0, run_id: "private-project", draft_sha256: "private-hash",
    links: [{
      id: "private-link", section: "摘要", claim_id: "C04",
      sentence: "按 725 天统计。", start: 2, end: 12,
      checks: [{ required: ["725 天", "725 days"], reason: "样本天数变化" }],
      status: "supports", reason: "private-reason", decision: null,
      source_id: "A", history: [],
      sources: [
        { id: "A", quote: "private-quote", sha256: "version A", status: "supports" },
        { id: "B", quote: "second passage", sha256: "version B", status: "pending", reason: "Check scope." },
        { id: "C", quote: "", status: "insufficient" }
      ]
    }]
  };
}

test("trial edits always request review and explain lost denominator markers", () => {
  const [link] = sample().links;
  assert.equal(evidence.trialResult(link, link.sentence), null);
  assert.deepEqual(evidence.trialResult(link, "按 655 天统计。"), { status: "stale", reasons: ["样本天数变化"] });
  assert.deepEqual(evidence.trialResult(link, "725 days."), { status: "stale", reasons: [] });
  link.checks = [{ required: ["受访者", "最近一次"], reason: "统计对象变化" }];
  assert.deepEqual(evidence.trialResult(link, "全系统 56% 的租借属于非工作出行。").reasons, ["统计对象变化"]);
});

test("inline anchors use Unicode positions and never overwrite ambiguous or report text", () => {
  const packet = sample(), link = packet.links[0];
  const text = "🚲 " + link.sentence;
  assert.deepEqual(evidence.anchors(packet, text), [link]);
  assert.deepEqual(evidence.anchors(packet, text.replace("725", "655")), []);
  assert.deepEqual(evidence.anchors({ ...packet, subject: "source" }, text), []);
  packet.links.push({ ...link });
  assert.equal(evidence.anchors(packet, text).length, 1);
  for (const item of packet.links) item.status = "ambiguous";
  assert.deepEqual(evidence.anchors(packet, text), []);
});

test("private author decisions survive reopening and cannot be reused on a new source", () => {
  const p = evidence.validatePacket(sample());
  const confirmed = { action: "confirmed", revision: 0, source_id: "A" };
  const first = evidence.decide(p, "private-link", confirmed);
  assert.equal(p.links[0].history.length, 0);
  const reopened = evidence.validatePacket(JSON.parse(JSON.stringify(first)));
  assert.equal(reopened.links[0].decision, "confirmed");
  assert.throws(() => evidence.decide(first, "private-link", confirmed));
  assert.throws(() => evidence.decide(first, "private-link", { ...confirmed, revision: 1, source_id: "B" }));
  const next = evidence.decide(first, "private-link", { action: "replace", revision: 1, source_id: "B" });
  assert.equal(next.links[0].decision, null);
  assert.equal(next.links[0].status, "pending");
  assert.equal(next.links[0].reason, "Check scope.");
  assert.deepEqual(next.links[0].history.map(entry => entry.sha256), ["version A", "version B"]);
  assert.equal(next.revision, 2);
});

test("selecting a different passage cannot clear a changed or ambiguous sentence", () => {
  for (const status of ["stale", "ambiguous"]) {
    const p = sample();
    Object.assign(p.links[0], { status, reason: "Locate this sentence again." });
    const next = evidence.decide(p, "private-link", { action: "replace", revision: 0, source_id: "B" });
    assert.equal(next.links[0].status, status);
    assert.equal(next.links[0].reason, "Locate this sentence again.");
    assert.equal(evidence.canConfirm(next.links[0]), false);
  }
});

test("choosing a recorded occurrence does not itself confirm the source", () => {
  const packet = sample();
  Object.assign(packet.links[0], { status: "ambiguous", start: -1, end: -1,
    positions: [{ start: 2, end: 12, section: "Results" }, { start: 23, end: 33, section: "Summary" }] });
  const choice = { revision: 0, action: "locate", source_id: "A", start: 23 };
  const link = evidence.decide(evidence.validatePacket(packet), "private-link", choice).links[0];
  assert.equal(link.start, 23);
  assert.equal(link.section, "Summary");
  assert.equal(link.decision, null);
  assert.equal(evidence.canConfirm(link), true);
  assert.throws(() => evidence.decide(packet, "private-link", { ...choice, start: 32 }));
});

test("no confirmation for a missing passage, a conflict or a stale record", () => {
  for (const status of ["stale", "ambiguous", "contradicts", "insufficient"]) {
    const p = sample();
    p.links[0].sources[0].status = status;
    assert.throws(() => evidence.decide(p, "private-link", { action: "confirmed", revision: 0, source_id: "A" }));
    const next = evidence.decide(p, "private-link", { action: "pending", revision: 0, source_id: "A" });
    assert.equal(next.links[0].decision, "pending");
  }
  const p = sample();
  p.links[0].sources[0].quote = "";
  assert.equal(evidence.canConfirm(p.links[0]), false);
  p.links[0].sources = [];
  p.links[0].source_id = "";
  assert.equal(evidence.canConfirm(p.links[0]), false);
});

test("sharing is allowlisted and cannot be mistaken for a private backup", () => {
  const p = sample();
  Object.assign(p.links[0].sources[0], {
    url: "https://example.org/?token=sensitive", path: "/private/paper.pdf", extra: { secret: "secret" }
  });
  const shared = evidence.shareSummary(p);
  assert.deepEqual(shared, {
    format: "evidence-summary-v1",
    links: [{ number: 1, status: "supports", decision: null, sources: 3 }]
  });
  assert.throws(() => evidence.validatePacket(shared));
});

test("bad packets and links cannot silently become proof", () => {
  for (const edit of [
    p => p.links.push({ ...p.links[0] }),
    p => p.links[0].sources.push({ ...p.links[0].sources[0] }),
    p => p.links[0].source_id = "missing",
    p => p.links[0].status = "constructor",
    p => p.links[0].status = ["supports"],
    p => p.links[0].decision = "passed",
    p => Object.assign(p.links[0], { status: "stale", decision: "confirmed" }),
    p => p.links[0].checks[0].required = null
  ]) {
    const p = sample();
    edit(p);
    assert.throws(() => evidence.validatePacket(p));
  }
  for (const url of ["file:///private", "javascript:alert(1)", "https://u:p@bad.example/", "/api/anything"]) {
    assert.equal(evidence.safeUrl(url), null);
  }
  assert.equal(evidence.safeUrl("https://example.org/doc#page=4"), "https://example.org/doc#page=4");
});
