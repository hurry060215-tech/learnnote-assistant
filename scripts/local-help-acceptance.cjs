// Run only against an isolated acceptance backend. All questions and the
// imported lesson are synthetic. The browser never uses account data.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

function lesson() {
  const words = ["look up", "used to", "call off", "find out", "work out",
    "run into", "take after", "pick up", "check in", "look forward to"];
  const parts = ["# 英语短语练习", "## 日常交流表达"];
  words.forEach((term, index) => {
    const number = index + 1;
    parts.push("### " + number + ". " + term, "#### 解释",
      number === 2 ? "过去有这种习惯，现在没有了。现在不成立。" : "第 " + number + " 组短语的说明。",
      "#### 例句", "第 " + number + " 组课堂练习。");
  });
  return parts.join("\n\n");
}

async function main() {
  const base = new URL(process.argv[2]);
  assert(base.protocol === "http:" && base.hostname === "127.0.0.1" && base.port
    && !base.username && !base.password && base.href === base.origin + "/",
    "Use an isolated http://127.0.0.1:port test backend");
  const out = process.argv[3] || "build/local-help-ui";
  fs.mkdirSync(out, {recursive:true});
  const browser = await chromium.launch({channel:"msedge",headless:true});
  const context = await browser.newContext({
    viewport:{width:1440,height:960}, reducedMotion:"reduce", serviceWorkers:"block",
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const errors = [], blocked = [], report = { browser: browser.version(), errors, blocked };
  page.on("pageerror", error => errors.push(error.message));
  await context.route("**/*", route => {
    const request = route.request(), url = new URL(request.url());
    const writing = !["GET", "HEAD"].includes(request.method());
    const nonlocal = /^https?:$/.test(url.protocol) && url.origin !== base.origin;
    const model = url.pathname.startsWith("/api/assistant/execute")
      && (request.postDataJSON()?.skill !== "product.help" || request.postDataJSON()?.options);
    if (nonlocal || model || (writing && /^\/api\/(personal\/|model\/|pairing\/issue|tasks\/[^/]+\/qa)/.test(url.pathname))) {
      blocked.push(nonlocal ? "external request" : "unexpected operation");
      return route.abort();
    }
    return route.continue();
  });

  const newest = page.locator("#assistantHistory .assistant-turn").last();
  const history = page.locator("#assistantHistory");
  const shot = name => page.screenshot({ path:path.join(out, name + ".png") });
  const submit = async question => {
    await page.locator("#aiQuestion").fill(question);
    await page.locator("#aiSend").click();
  };
  async function ask(question) {
    await submit(question);
    await page.waitForFunction(() => !document.querySelector("#aiSend").disabled);
    assert.equal(await newest.locator(".assistant-question").innerText(), question);
    return newest.locator(".assistant-answer").innerText();
  }
  async function checkOpening() {
    const bounds = await newest.evaluate(turn => {
      const panel = turn.closest("#assistantHistory").getBoundingClientRect();
      return { top:turn.querySelector(".assistant-question").getBoundingClientRect().top - panel.top,
        visible: panel.bottom - turn.querySelector(".assistant-answer").getBoundingClientRect().top };
    });
    assert(bounds.top >= -1 && bounds.visible > 64, JSON.stringify(bounds));
  }

  try {
    await page.goto(base.href);
    await page.locator("#aiAssistant").click();
    const marker = await ask("为什么很多地方显示待核对、未找到支持来源？");
    assert.match(marker, /直接支持/);
    assert.doesNotMatch(marker, /VIP|没有安装扩展/);
    await shot("source-review");
    const extension = await ask("那你教我怎么弄扩展");
    for (const term of ["Chrome","Edge","manifest.json","8 位","2 分钟","生成配对码","开发者模式"])
      assert(extension.includes(term), term);
    assert.doesNotMatch(extension, /Firefox|VIP/i);
    await checkOpening();
    await shot("extension-help");
    await newest.getByRole("button", { name:"打开存储与连接" }).click();
    const pairing = page.locator("#browserPairing");
    await pairing.waitFor();
    await pairing.scrollIntoViewIfNeeded();
    await shot("pairing-entry");
    await page.keyboard.press("Escape");
    // Make the folded history taller than the viewport to catch stale geometry.
    for (const topic of ["怎样生成笔记？", "怎么导出当前笔记？", "如何设置模型？", "配对码在哪儿？",
      "请说明笔记生成过程", "如何重装扩展", "怎样使用插件", "这个核对标记是什么意思？",
      "支持哪些浏览器扩展", "怎么连接扩展", "Step Plan 接入", "总结笔记生成失败", "怎么下载扩展？"])
      await ask(topic);
    await page.locator("#closeAssistant").click();
    await page.locator("#newNote").click();
    await page.locator('[data-input="file"]').click();
    await page.locator("#file").setInputFiles({
      name:"英语短语练习.md",mimeType:"text/markdown",buffer:Buffer.from(lesson()),
    });
    await page.locator("#createSubmit").click();
    await page.waitForFunction(() => document.querySelector("#document").textContent.includes("used to"));
    await page.locator("#aiAssistant").click();
    const whole = await ask("请看看我现在的这份文档");
    for (const term of ["目录节选", "1. look up", "10. look forward to"]) assert(whole.includes(term), term);
    await checkOpening();
    await shot("document-overview");

    // Hold a real local response after dispatch. Scrolling back to an earlier
    // question during the wait must win over the arrival of the answer.
    let release;
    const pending = new Promise(resolve => { release = resolve; });
    const endpoint = base.origin + "/api/library/materials/*/ask";
    await page.route(endpoint, async route => {
      const response = await route.fetch();
      await pending;
      await route.fulfill({response});
    }, {times:1});
    let manual;
    try {
      const request = page.waitForRequest(endpoint);
      await submit("这份资料里的 used to 是什么意思？");
      await request;
      const initial = await history.evaluate(node => node.scrollTop);
      await history.hover();
      await page.mouse.wheel(0, -270);
      await page.waitForFunction(y => document.querySelector("#assistantHistory").scrollTop < y - 100, initial);
      manual = await history.evaluate(node => node.scrollTop);
    } finally { release(); }
    await page.waitForFunction(() => !document.querySelector("#aiSend").disabled);
    assert(Math.abs(await history.evaluate(node => node.scrollTop) - manual) < 3);
    const focused = await newest.locator(".assistant-answer").innerText();
    assert.match(focused, /2\. used to > 解释/);
    assert.doesNotMatch(focused, /run into/);
    const answerOffset = () => page.locator("#assistantHistory .assistant-turn")
      .filter({hasText:"请看看我现在的这份文档"}).last().locator(".assistant-answer").evaluate(node =>
        node.getBoundingClientRect().top - node.closest("#assistantHistory").getBoundingClientRect().top);
    const before = await answerOffset();
    assert(before < 0, "The reader should be partway through the older answer");
    await page.locator("#closeAssistant").click();
    await page.locator("#aiAssistant").click();
    await newest.locator(".assistant-message-time").waitFor();
    assert(Math.abs(await answerOffset() - before) < 3, "Reopening changed the visible answer");
    const older = page.locator("#assistantHistory .assistant-older");
    assert(!(await older.evaluate(node => node.open)), "Folded earlier turns reopened by themselves");
    await older.locator(":scope > summary").click();
    assert(await older.evaluate(node => node.open));
    await page.locator("#closeAssistant").click();
    await page.locator("#aiAssistant").click();
    await older.locator(":scope > summary").waitFor();
    assert(await older.evaluate(node => node.open));
    if (await page.locator("#menu").getAttribute("aria-expanded") !== "true") await page.locator("#menu").click();
    await page.locator("#theme").click();
    await page.locator("body.dark").waitFor();
    await page.setViewportSize({width:390,height:844});
    await ask("这篇文档中的 used to 如何理解？");
    await checkOpening();
    await shot("mobile-answer");
    const citation = newest.locator("[data-citation]").first();
    await citation.click();
    await page.locator("#backToAnswer").waitFor();
    assert(await page.locator("#assistantPanel").isHidden());
    assert.match(await page.locator("#sourceContent").innerText(), /过去有这种习惯/);
    await page.locator("#backToAnswer").click();
    assert(await citation.evaluate(node => node === document.activeElement));
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await shot("back-to-answer");
    assert.deepEqual(errors, []);
    assert.deepEqual(blocked, []);
    report.checks = ["local product answers", "pairing entry only", "ten topic overview", "opening position", "held local response", "manual scroll", "reopened history", "older turn disclosure", "mobile source return"];
    report.passed = true;
    console.log("Offline product help, pairing entry, document scope, manual scroll and citation return passed");
  } finally {
    await browser.close();
    fs.writeFileSync(path.join(out,"report.json"),JSON.stringify(report,null,2));
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
