import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";
import gates from "../docs/builder/lib/gates.js";
import citations from "../docs/builder/lib/lit_verify.js";
import orchestrator from "../docs/builder/lib/orchestrator.js";

const cfg = { model: "replay", base_url: "http://localhost" };
const frame = (text, finish_reason) => "data: " + JSON.stringify({ choices: [{ delta: { content: text }, finish_reason }] });
const stream = (body) => new Response(body, { headers: { "Content-Type": "text/event-stream" } });

test("an open slot cannot hide a completed result elsewhere in a pre-study draft", () => {
  const outline = "## 结果\n\n- 各组样本量 [待补]\n- 分组差值 [待补]";
  const opts = { timeState: "PRE_STUDY" };
  assert.equal(gates.runDeterministicGate("5.4", outline, opts).status, "PASS");
  assert.equal(gates.runDeterministicGate("5.4", outline + "\n结果显示实验组显著提高。", opts).status, "BLOCKED");
});

test("only a completed response with content can become a draft", async () => {
  for (const body of [frame("partial"), frame("cut", "length") + "\ndata: [DONE]", "data: [DONE]",
    "data: {\"error\":{\"message\":\"busy\"}}", frame("text") + "\ndata: broken\ndata: [DONE]"]) {
    const events = [];
    await assert.rejects(orchestrator.runBrowserHarness({
      gates, providerConfig: cfg, assembledPrompt: "revise", taskId: "6.2",
      fetchImpl: async () => stream(body), onEvent: (name) => events.push(name)
    }));
    assert.ok(!events.includes("done"));
  }
  for (const body of [frame("完整", "stop"), frame("完整") + "\r\ndata: [DONE]"]) {
    const result = await orchestrator.streamOpenAICompat(cfg, [], { fetchImpl: async () => stream(body) });
    assert.equal(result.content, "完整");
  }
});

test("full manuscript table swap triggers repair with the original task and notebook", async () => {
  const paper = fs.readFileSync(new URL("../docs/examples/capital-bikeshare/paper.md", import.meta.url), "utf8").trim();
  const wrong = paper.replace("| 两年合并 | 500/231 | −764.6 | +1019.2 |", "| 两年合并 | 500/231 | +1019.2 | −764.6 |");
  assert.notEqual(wrong, paper);
  const replies = [wrong, paper];
  const requests = [], reports = [];
  const result = await orchestrator.runBrowserHarness({
    gates, providerConfig: cfg, assembledPrompt: "请保留用户分类", sourceText: paper,
    notebookContext: "研究单位为租借次数", taskId: "6.2", enableAutoDoi: false,
    fetchImpl: async (_url, opts) => {
      requests.push(JSON.parse(opts.body).messages);
      return stream(frame(replies.shift(), "stop"));
    },
    onEvent: (name, payload) => { if (name === "gate_report") reports.push(payload); }
  });
  assert.deepEqual(reports.map((r) => r.status), ["BLOCKED", "PASS"]);
  assert.equal(reports[1].table_fidelity.compared_cells, 47);
  for (const messages of requests) {
    assert.equal(messages.length, 2);
    assert.ok(messages[1].content.includes("研究单位为租借次数"));
    assert.ok(messages[1].content.includes("请保留用户分类"));
    assert.ok(messages[1].content.includes(paper));
  }
  assert.equal(result.final_text, paper);
});

test("DOI report separates a failed lookup, a missing record and the request limit", async () => {
  const statuses = ["VERIFIED", "UNVERIFIED", "ERROR", "VERIFIED"];
  const litVerify = {
    extractDois: citations.extractDois,
    verifyOneCitation: async ({ query }) => ({ query, status: statuses.shift() })
  };
  const report = await orchestrator.runAutoDoiGrounding(
    "10.24432/C5W894 10.1038/a 10.1038/b 10.1038/c 10.1038/d", { litVerify });
  assert.equal(report.status, "WARN");
  assert.deepEqual([report.detected, report.total, report.verified, report.unverified, report.errors, report.skipped],
    [5, 4, 2, 1, 1, 1]);
  const events = [];
  const result = await orchestrator.runBrowserHarness({
    gates, providerConfig: cfg, assembledPrompt: "校对", taskId: "6.2",
    fetchImpl: async () => stream(frame("资料见 10.24432/C5W894。", "stop")),
    doiFetchImpl: async () => { throw new Error("offline"); }, litVerify: citations,
    onEvent: (name, data) => events.push({ name, data })
  });
  assert.equal(result.doi_grounding.status, "ERROR");
  assert.equal(result.gate_status, "PASS");
  assert.ok(events.some((e) => e.name === "tool_result" && e.data.tool.startsWith("DOI") && e.data.status === "ERROR"));
});
