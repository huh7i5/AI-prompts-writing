import test from "node:test";
import assert from "node:assert/strict";
import {
  validateSnapshot, nextStep, payload, runBatch, artifactURL, exportable
} from "../docs/builder/lib/chapters.js";

function status(...values) {
  return {
    version: "v1", mode: "paper", path: "04_drafts/paper.md", can_export: values.every(v => v === "ready"),
    chapters: values.map((value, i) => ({
      id: "c" + i, title: "正文 " + i, kind: "methods", status: value,
      changed: [], missing: [], notes: [], claims: [], dependencies: [], text: "稿件。", drafted: false
    }))
  };
}

function complete(data, step, state = "ready") {
  const next = structuredClone(data);
  next.version += ".1";
  next.chapters.find(c => c.id === step.chapter_id).status = state;
  next.can_export = next.chapters.every(c => c.status === "ready");
  return next;
}

test("local records require unique chapter IDs and revisions, previews can omit revisions", () => {
  const data = status("ready", "stale");
  assert.equal(validateSnapshot(data, "paper"), data);
  assert.throws(() => validateSnapshot(data, "outline"));
  assert.throws(() => validateSnapshot({ ...data, version: "" }, "paper"));
  validateSnapshot({ ...data, version: "" }, "paper", true);
  assert.throws(() => validateSnapshot({ ...data, chapters: [data.chapters[0], data.chapters[0]] }, "paper"));
  for (const key of ["notes", "missing", "claims", "changed", "dependencies"]) {
    const bad = structuredClone(data);
    bad.chapters[0][key] = ["valid", {}];
    assert.throws(() => validateSnapshot(bad, "paper"));
  }
});

test("only a model write includes provider settings, and only explicit review can be accepted", () => {
  const config = { api_key: "private" };
  for (const [action, state] of [["check", "todo"], ["accept", "review"], ["recheck", "stale"], ["export", "ready"]]) {
    const body = payload(status(state), { action, chapter_id: "c0" }, "zh", config);
    assert.equal("provider_config" in body, false);
    assert.equal(body.version, "v1");
    assert.equal("chapter_id" in body, !["recheck", "export"].includes(action));
  }
  const step = { action: "write", chapter_id: "c0" };
  const data = status("todo");
  assert.throws(() => payload(data, step, "zh"));
  assert.equal(payload(data, step, "zh", config).provider_config, config);
  for (const state of ["todo", "stale", "missing", "blocked", "ready"]) {
    assert.throws(() => payload(status(state), { ...step, action: "accept" }, "zh"));
  }
  assert.throws(() => payload(data, { action: "export" }, "zh"));
  const stale = status("stale");
  stale.chapters[0].missing.push("results.json");
  assert.equal(nextStep(stale, true).action, "review");
  assert.throws(() => payload(stale, step, "zh", config));
  assert.equal(exportable({ ...stale, can_export: true }), false);
});

test("an outline needs drafting first, checked appendices never go to a model", async () => {
  const data = { ...status("todo", "stale", "todo"), mode: "outline" };
  data.chapters[1].drafted = true;
  data.chapters[2].kind = "appendix";
  assert.equal(nextStep(data, false).action, "draft");
  assert.throws(() => payload(data, { action: "check", chapter_id: "c0" }, "en"));
  assert.throws(() => payload(data, { action: "write", chapter_id: "c2" }, "en", {}));
  assert.equal(nextStep(complete(data, { chapter_id: "c0" }), false).action, "check");
  const sent = [];
  const result = await runBatch(data, true, (snapshot, step) => {
    sent.push(payload(snapshot, step, "zh", {}));
    return complete(snapshot, step);
  }, () => false);
  assert.equal(result, null);
  assert.deepEqual(sent.map(body => body.action), ["write", "write", "check"]);
  assert.deepEqual(sent.map(body => body.version), ["v1", "v1.1", "v1.1.1"]);
  assert.equal("provider_config" in sent[2], false);
});

test("pausing completes the active chapter and resuming skips it", async () => {
  let data = status("ready", "todo", "stale");
  const order = [];
  const send = (snapshot, step) => {
    order.push(step.chapter_id);
    return data = complete(snapshot, step);
  };
  assert.deepEqual(await runBatch(data, false, send, () => order.length === 1), { action: "stopped" });
  assert.deepEqual(order, ["c1"]);
  assert.equal(await runBatch(data, false, send, () => false), null);
  assert.deepEqual(order, ["c1", "c2"]);
  assert.equal(exportable(data), true);
});

test("the batch halts at unresolved chapters or errors without retrying writes", async () => {
  for (const state of ["review", "blocked", "missing", "stale"]) {
    const seen = [];
    const halt = await runBatch(status("todo", "todo"), true, (data, step) => {
      seen.push(step.chapter_id);
      return complete(data, step, state);
    }, () => false);
    assert.deepEqual(seen, ["c0"]);
    assert.deepEqual(halt, { action: "review", chapter_id: "c0" });
  }
  let calls = 0;
  await assert.rejects(runBatch(status("todo"), true, async () => {
    calls++;
    throw new Error("conflict");
  }, () => false));
  assert.equal(calls, 1);
});

test("only local Markdown export paths are used for the download", () => {
  assert.equal(artifactURL("06_submission/chapter 1.md"), "/api/artifacts/06_submission/chapter%201.md");
  for (const value of [undefined, "../draft.md", "/tmp/paper.md", "06_submission/../draft.md",
    "06_submission/%2Foutside.md", "06_submission/secret.txt", "https://example.com/report.md",
    "06_submission/paper.md?token=secret.md", "06_submission/..\\outside.md"]) {
    assert.throws(() => artifactURL(value));
  }
});
