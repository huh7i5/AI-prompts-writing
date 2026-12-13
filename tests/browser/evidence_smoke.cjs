// Optional integration check. Requires a local Chrome installation and playwright-core.
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const fs = require("node:fs");
const { chromium } = require("playwright-core");

// Run the real HTTP, streaming, archive and review paths with fixed model responses.
const fixture = `
import sys, tempfile, threading
from pathlib import Path
from harness.server import HarnessHTTPServer
from harness.providers import OpenAICompatClient
from scripts.build_evidence_example import prepare

with tempfile.TemporaryDirectory() as tmp:
    ws = Path(tmp)
    prepare(ws, "test-fixture")
    paper = (ws / "04_drafts/paper.md").read_text(encoding="utf8").strip()
    def replay(self, messages, **kw):
        yield {"type": "content", "delta": paper if "POLISH" in messages[-1]["content"] else "引用核查报告。"}
    OpenAICompatClient.stream_chat = replay
    with HarnessHTTPServer(("127.0.0.1", 0), workspace=ws, max_auto_fix_rounds=0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print(server.server_port, flush=True)
        sys.stdin.readline()
        server.shutdown()
        thread.join()
`;

async function checkLocal(page, base, task) {
  await page.goto(base + task, {waitUntil: "domcontentloaded"});
  await page.waitForFunction(() => byokState.harnessMode === "local_harness");
  await page.click("#sheetTabRun");
  const text = fs.readFileSync("docs/examples/capital-bikeshare/paper.md", "utf8").trim();
  await page.evaluate(({text, task}) => {
    Object.assign(byokState, {provider: "ollama", model: "replay", base_url: "http://127.0.0.1:11434/v1"});
    Object.assign(state, {rawPasteMode: true, rawPasteText: text});
    renderWorkspace();
    state.lastFinalPrompt = (task === "6.2" ? "POLISH " : "AUDIT ") + text;
  }, {text, task});
  await page.check("#saveWorkspaceChk");
  if (task === "7.4") await page.uncheck("#enableGatesChk");
  await page.click("#runByokBtn");
  await page.locator(".ev-open").first().waitFor().catch(async error => {
    console.error(await page.locator("#gateBanner").textContent(), await page.locator("#evidenceViewer").innerText(),
                  await page.locator("#traceStrip").innerText(), await page.evaluate(() => [byokState.running, byokState.outputText.length, byokState.harnessMode, document.getElementById("apiModal").hidden]));
    throw error;
  });
  await page.locator(task === "6.2" ? "#byokOutputBox .ev-anchor" : ".ev-open")
    .filter({hasText: "早晚六个小时均有记录"}).first().click();
  assert.match(await page.locator(".ev-formula").innerText(), /1232\.3/);
  await page.getByRole("button", {name: "确认依据"}).click();
  await page.getByText("决定已保存到工作区。").waitFor();
  await page.waitForFunction(() => document.getElementById("evidenceRuns").value.length === 32);
  const id = await page.locator("#evidenceRuns").inputValue();
  await page.evaluate(task => {
    if (task === "6.2") byokState.outputText += "changed";
    else state.rawPasteText += "changed";
  }, task);
  await page.selectOption("#evidenceRuns", "");
  await page.selectOption("#evidenceRuns", id);
  await page.getByText(/稿件版本不同/).waitFor();
  await page.locator(".ev-open").first().click();
  assert.equal(await page.getByRole("button", {name: "确认依据"}).count(), 0);

  await page.reload({waitUntil: "domcontentloaded"});
  await page.click("#sheetTabRun");
  await page.selectOption("#evidenceRuns", id);
  await page.locator(".ev-open").filter({hasText: "作者已确认"}).first().waitFor();
  console.log(task, "saved, rejected mismatch and reopened");
}

async function checkSample(page, base, width, lang) {
  await page.setViewportSize({width, height: 820});
  await page.goto(base + "6.2&lang=" + lang + "&evidence=sample", {waitUntil: "domcontentloaded"});
  for (const [i, expected] of [[0, "2113.52"], [1, "respondents’ recent"]]) {
    const link = page.locator(width > 1080 ? ".ev-excerpt .ev-anchor" : ".ev-open").nth(i);
    await link.press("Enter");
    await page.locator(".ev-card").getByText(expected).first().waitFor();
    await page.click(".ev-trial summary");
    await page.locator(".ev-trial button").first().click();
    assert.match(await page.locator(".ev-trial .ev-warn").innerText(), /分母变化/);
    assert.equal(await page.locator(".ev-primary").isDisabled(), true);
    await page.keyboard.press("Escape");
  }
  const overflow = await page.locator("#evidenceViewer").evaluate(node => node.scrollWidth - node.clientWidth);
  assert.ok(overflow <= 1);
  console.log(lang, width, "both sample sentences and counterexamples passed");
}

(async () => {
  const server = spawn(process.env.PYTHON || "python", ["-X", "utf8", "-c", fixture]);
  server.stderr.pipe(process.stderr);
  let browser;
  try {
    const [line] = await Promise.race([once(server.stdout, "data"), once(server, "exit")]);
    assert.match(String(line).trim(), /^\d+$/);
    const base = "http://127.0.0.1:" + String(line).trim() + "/builder/?task=";
    const errors = [];
    browser = await chromium.launch({channel: "chrome", headless: true});
    const page = await browser.newPage({viewport: {width: 1320, height: 850}});
    page.setDefaultTimeout(15000);
    page.on("pageerror", error => { errors.push(error.message); console.error(error.message); });
    for (const task of ["6.2", "7.4"]) await checkLocal(page, base, task);
    for (const [width, lang] of [[1280, "zh"], [375, "en"], [320, "zh"]]) {
      await checkSample(page, base, width, lang);
    }
    assert.deepEqual(errors, []);
  } finally {
    server.stdin.end("\n");
    await browser?.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
