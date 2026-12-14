// Optional integration check. Run from the repo root with Chrome and playwright-core.
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const fs = require("node:fs");
const { chromium } = require("playwright-core");

// All changes stay in a temporary workspace. The outline uses one fixed offline answer.
const fixture = `
import sys, tempfile, threading
from pathlib import Path
from harness.server import HarnessHTTPServer
from harness.providers import OpenAICompatClient
from scripts.build_evidence_example import prepare
from scripts.check_chapter_flow import _change_one_field

def replay(self, messages, **kwargs):
    yield {"type": "content", "delta": "## 引言\\n\\n本次调查共收回 399 份问卷。"}

OpenAICompatClient.stream_chat = replay
with tempfile.TemporaryDirectory() as tmp:
    ws = Path(tmp)
    prepare(ws, "browser-test")
    (ws / "03_backbone/04_outline.md").write_text("## 引言\\n\\n交代问卷调查的范围。", encoding="utf8")
    with HarnessHTTPServer(("127.0.0.1", 0), workspace=ws, max_auto_fix_rounds=0) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print(server.server_port, flush=True)
        for line in sys.stdin:
            if line.strip() == "change":
                _change_one_field(ws)
                print("changed", flush=True)
            else:
                break
        server.shutdown()
        thread.join()
`;

async function providerSettings(browser, url) {
  const context = await browser.newContext();
  const tested = [];
  try {
    await context.route("**/api/health", route => route.fulfill({json: {
      ok: true, mode: "local_harness", env_keys_detected: {deepseek: true}
    }}));
    await context.route("**/api/provider/test", route => {
      const config = route.request().postDataJSON().provider_config;
      tested.push(config);
      return route.fulfill({json: {ok: true, model: config.model, latency_ms: 1}});
    });
    const tab = await context.newPage();
    const open = async page => {
      await page.waitForFunction(() => byokState.harnessMode === "local_harness");
      await page.getByRole("button", {name: "API", exact: true}).click();
    };
    const modal = tab.getByRole("dialog", {name: "API 设置"});
    const key = modal.getByLabel("API Key");
    const address = modal.getByLabel("Base URL");
    const remember = modal.getByRole("checkbox");
    const click = name => modal.getByRole("button", {name}).click();

    await tab.goto(url);
    await tab.evaluate(() => {
      localStorage.setItem("apw-byok-meta", JSON.stringify({model: "saved-model", rememberKey: true}));
      sessionStorage.setItem("apw-byok-key", "unbound-session");
      localStorage.setItem("apw-byok-key", "unbound-remembered");
    });
    await tab.reload();
    await open(tab);
    await modal.getByText(/旧密钥未绑定服务地址/).waitFor();
    assert.equal(await key.inputValue(), "");
    assert.equal(await modal.getByLabel("Model").inputValue(), "saved-model");
    assert.equal(await remember.isChecked(), false);
    await key.fill("session-only");
    await click("保存");
    await tab.reload();
    await open(tab);
    assert.equal(await key.inputValue(), "session-only");
    await click("DeepSeek R1");
    assert.equal(await key.inputValue(), "session-only");
    await remember.check();
    await click("OpenRouter");
    assert.equal(await key.inputValue(), "");
    assert.equal(await remember.isChecked(), false);
    await key.fill("test-only");
    await click("测试");
    await modal.getByText(/连通/).waitFor();
    assert.equal(tested[0].provider, "openrouter");
    assert.equal(tested[0].api_key, "test-only");
    await tab.keyboard.press("Escape");
    const config = await tab.evaluate(() => chapterProvider());
    assert.equal(config.provider, "deepseek");
    assert.equal(config.model, "saved-model");
    assert.equal(config.api_key, "session-only");
    await open(tab);
    await click("清除");
    await click("关闭");
    await open(tab);
    assert.equal(await key.inputValue(), "session-only");
    await address.fill("https://api.deepseek.com/v2");
    assert.equal(await key.inputValue(), "");
    await click("测试");
    await modal.getByText(/请先填入 API Key/).waitFor();
    assert.equal(tested.length, 1); // The preset's environment key does not apply to an edited URL.
    await click("关闭");

    // A second tab shares the endpoint preference but has its own session key.
    const other = await context.newPage();
    await other.goto(url);
    await open(other);
    assert.equal(await other.getByLabel("API Key").inputValue(), "");
    await other.getByLabel("Base URL").fill("https://provider.invalid/v1");
    await other.getByLabel("API Key").fill("other-tab");
    await other.getByRole("dialog").getByRole("button", {name: "保存"}).click();
    await tab.locator("#sheetTabRun").click();
    await tab.locator("#timeStateToggleBtn").click();
    await tab.reload();
    await open(tab);
    assert.equal(await address.inputValue(), "https://provider.invalid/v1");
    assert.equal(await key.inputValue(), "");
    await key.fill("remembered");
    await remember.check();
    await click("保存");
    await other.reload();
    await open(other);
    assert.equal(await other.getByLabel("API Key").inputValue(), "remembered");
    await tab.evaluate(() => {
      const meta = JSON.parse(localStorage.getItem("apw-byok-meta"));
      localStorage.setItem("apw-byok-meta", JSON.stringify({...meta, base_url: "https://another.invalid/v1"}));
    });
    await tab.reload();
    await open(tab);
    assert.equal(await key.inputValue(), "");
    console.log("provider keys isolated across presets, edits, cancellation, reloads and tabs");
  } finally {
    await context.close();
  }
}

async function preview(page, url, width, lang) {
  await page.setViewportSize({width, height: 850});
  await page.goto(url + "&chapters=sample&lang=" + lang, { waitUntil: "domcontentloaded" });
  const count = page.locator(".ch-count");
  await count.waitFor();
  assert.match(await count.innerText(), /2 \/ 8/);
  await page.click('.ch-phase[data-step="finished"]');
  assert.match(await count.innerText(), /8 \/ 8/);
  await page.click('.ch-phase[data-step="changed"]');
  const changed = page.locator('.ch-row[data-status="stale"]');
  assert.equal(await changed.count(), 4);
  await changed.first().press("Enter");
  assert.match(await page.locator(".ch-text").innerText(), /1232\.3/);
  await page.locator(".ch-info summary").first().click();
  assert.match(await page.locator(".ch-info ul").first().innerText(), /hour-results\.json/);
  assert.ok(await page.locator(".apw-chapters").evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  await page.keyboard.press("Escape");
  assert.ok(await changed.first().evaluate(el => el === document.activeElement));
  assert.equal(await page.locator(".ch-export, .ch-model, .ch-write, .ch-check").count(), 0);
  console.log("read-only example", lang, width);
}

async function manuscript(page, url, server, requests) {
  await page.setViewportSize({width: 1280, height: 840});
  await page.goto(url, {waitUntil: "domcontentloaded"});
  await page.click(".apw-chapters > summary");
  // Hold the first request until the pause is registered, even on a fast machine.
  let release;
  const barrier = new Promise(resolve => { release = resolve; });
  await page.route("**/api/chapters", async route => {
    await barrier;
    await route.continue();
  }, { times: 1 });
  await page.click(".ch-batch");
  try { await page.click(".ch-stop"); } finally { release(); }
  await page.locator(".ch-batch:enabled").waitFor();
  assert.equal(requests.length, 1);
  await page.reload({waitUntil: "domcontentloaded"});
  await page.click(".apw-chapters > summary");
  await page.click(".ch-batch");
  await page.locator(".ch-export:enabled").waitFor();
  assert.equal(requests.length, 8);
  assert.equal(new Set(requests.map(r => r.chapter_id)).size, 8);

  const download = page.waitForEvent("download");
  await page.click(".ch-export");
  const artifact = await download;
  assert.match(artifact.suggestedFilename(), /^chapters-paper-.*\.md$/);
  const text = fs.readFileSync(await artifact.path(), "utf8");
  assert.match(text, /1232\.3/);
  assert.equal((text.match(/^## /gm) || []).length, 8);

  const ack = once(server.stdout, "data");
  server.stdin.write("change\n");
  assert.equal(String((await ack)[0]).trim(), "changed");
  await page.click(".ch-export");
  await page.locator(".ch-message.ch-warn").waitFor();
  assert.ok(await page.locator(".ch-export").isDisabled());
  await page.click(".ch-refresh");
  await page.click(".ch-recheck");
  await page.locator('.ch-row[data-status="blocked"]:enabled').first().waitFor();
  assert.equal(await page.locator('.ch-row[data-status="ready"]').count(), 4);
  assert.equal(await page.locator(".ch-export").count(), 0);
  await page.locator('.ch-row[data-status="blocked"]').first().click();
  assert.equal(await page.locator(".ch-accept").count(), 0);
  assert.ok(requests.every(r => !r.provider_config));
  console.log("pause, resume, export and local recheck passed");
}

async function outline(page, requests) {
  await page.selectOption(".ch-mode", "outline");
  await page.locator(".ch-model").waitFor();
  assert.equal(await page.locator(".ch-batch").count(), 0);
  await page.locator(".ch-settings").click();
  const modal = page.getByRole("dialog");
  await modal.getByRole("button", {name: "Ollama"}).click();
  await modal.getByLabel("Model").fill("replay");
  await modal.getByRole("button", {name: "保存"}).click();
  await page.check(".ch-model");
  await page.click(".ch-batch");
  await page.locator(".ch-accept:enabled").waitFor();
  assert.match(await page.locator(".ch-text").innerText(), /399/);
  assert.equal(await page.locator(".ch-export").count(), 0);
  await page.click(".ch-accept");
  await page.click(".ch-back:enabled");
  await page.locator(".ch-export:enabled").waitFor();
  assert.deepEqual(requests.filter(r => r.provider_config).map(r => r.action), ["write"]);
  const config = requests.find(r => r.action === "write").provider_config;
  assert.equal(config.provider, "ollama");
  assert.equal(config.api_key, "");
  assert.equal(config.model, "replay");
  assert.equal(requests.at(-1).action, "accept");
  console.log("explicit model opt-in, replayed draft and author review passed");
}

(async () => {
  const server = spawn(process.env.PYTHON || "python", ["-X", "utf8", "-c", fixture]);
  server.stderr.pipe(process.stderr);
  let browser;
  try {
    const [line] = await Promise.race([once(server.stdout, "data"), once(server, "exit")]);
    assert.match(String(line).trim(), /^\d+$/);
    const url = "http://127.0.0.1:" + String(line).trim() + "/builder/?task=5.1";
    const errors = [], requests = [];
    browser = await chromium.launch({channel: "chrome", headless: true});
    await providerSettings(browser, url);
    const page = await browser.newPage();
    page.setDefaultTimeout(18000);
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", req => {
      const dest = new URL(req.url());
      if (dest.pathname === "/api/chapters" && req.method() === "POST") requests.push(req.postDataJSON());
      if (dest.pathname.startsWith("/api/artifacts/") && dest.search) errors.push("Query string on download");
    });
    for (const [width, lang] of [[1280, "zh"], [375, "en"], [320, "zh"]]) {
      await preview(page, url, width, lang);
    }
    assert.equal(requests.length, 0);
    await manuscript(page, url, server, requests);
    await outline(page, requests);
    assert.deepEqual(errors, []);
  } finally {
    server.stdin.end("quit\n");
    await browser?.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
