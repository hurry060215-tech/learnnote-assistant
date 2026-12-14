// Run with the isolated loopback backend used for the other Edge contracts.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { chromium } = require("playwright");

async function run(origin, output) {
  const base = new URL(origin);
  assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
  fs.mkdirSync(output, { recursive: true });
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  const page = await browser.newPage({ viewport: { width: 1440, height: 940 }, reducedMotion: "reduce" });
  page.setDefaultTimeout(10000);
  const errors = [], routes = [];
  const shot = name => page.screenshot({ path: path.join(output, name + ".png"), animations: "disabled" });
  page.on("pageerror", e => errors.push(e.message));
  await page.route("**/*", route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== base.origin) {
      errors.push("external request");
      return route.abort();
    }
    if (url.pathname === "/api/assistant/route") routes.push(request.postDataJSON().skill);
    if (url.pathname === "/api/assistant/execute/stream" || url.pathname.endsWith("/qa/stream")) {
      errors.push("unexpected model route");
      return route.abort();
    }
    return route.continue();
  });
  const field = page.locator("#aiQuestion");
  const shelf = page.locator(".skill-catalog-dialog");
  const selected = page.locator("#chooseSkill");
  const lesson = page.locator(".sample-lesson");
  const use = () => shelf.locator(".skill-detail .primary").click();
  try {
    await page.goto(base.href);
    await page.locator('#welcome[data-ready="true"]').waitFor();
    await shot("home");
    await page.locator("#openLesson:visible, #revisitLesson:visible").click();
    await page.waitForFunction(() => document.querySelector(".sample-caption")?.textContent.includes("先看地面"));
    await shot("lesson");
    await lesson.locator('[data-lesson-time="65"]').click();
    await page.waitForFunction(() => document.querySelector(".sample-caption")?.textContent.includes("现在换一个问题"));
    await lesson.locator("video").evaluate(video => video.pause());
    await lesson.locator("footer button").click();
    await page.locator("#document .source-time").first().waitFor();
    await page.locator("#document .source-time").last().click();
    await page.waitForFunction(() => document.querySelector(".sample-caption")?.textContent.includes("我们每处"));
    await lesson.locator("footer button").click();
    await page.locator(".brand").click();

    // A template selected before the document must survive the source chooser.
    await page.keyboard.press("Control+k");
    await shelf.locator("input[type=search]").fill("目录");
    await shelf.locator('[data-pick-skill="note.outline"]').click();
    await use();
    await page.locator(".skill-request").waitFor();
    await page.locator('#notes [data-id]').filter({hasText:"树荫下"}).first().click();
    await field.waitFor();
    assert.equal(await selected.innerText(), "笔记目录");
    await field.fill("如何导出当前笔记？");
    await page.locator("#aiSend").click();
    await page.locator(".assistant-turn .assistant-answer").filter({hasText:"路面相差"}).waitFor();
    assert.equal(routes.at(-1), "note.outline");
    assert.equal(await selected.innerText(), "自动选择");

    await field.press("/");
    await shelf.locator("[data-new-skill]").click();
    const editor = page.locator(".personal-skill-editor");
    const example = "一道与温度有关的问题";
    await editor.locator('input[name="title"]').fill("课后练习");
    await editor.locator("select").selectOption("study.quiz");
    await editor.locator("textarea").fill(example);
    await editor.locator(".primary").click();
    await shot("skill-shelf");
    const download = page.waitForEvent("download");
    await shelf.locator("[data-export]").click();
    const file = await download;
    assert.equal(file.suggestedFilename(), "SKILL.md");
    const data = fs.readFileSync(await file.path(), "utf8");
    assert(data.includes("learnnote-route: study.quiz") && data.includes(example));
    await use();
    assert.equal(await field.inputValue(), example);
    assert.equal(routes.length, 1, "Opening a skill must not send anything");
    await page.reload();
    await page.locator("#document .source-time").first().waitFor();
    await page.locator("#aiAssistant").click();
    await page.waitForFunction(() => document.querySelector("#chooseSkill").textContent === "自测练习");
    assert.equal(await field.inputValue(), example);
    await page.locator("#aiSend").click();
    const answers = page.locator(".assistant-answer details").last();
    await answers.waitFor();
    assert.equal(routes.at(-1), "study.quiz");
    assert.equal(await answers.evaluate(node => node.open), false);
    await shot("recall");
    await answers.locator("summary").click();
    assert.match(await answers.innerText(), /42°C|31°C/);
    await answers.locator("[data-citation]").first().click();
    await page.locator("#sourcePanel").waitFor();
    await page.locator("#closeAssistant").click();
    await page.locator("#closeSource").click();

    const passage = page.locator("#document p[data-note-start]").filter({hasText: "两个相邻测点"}).first();
    async function selectText() {
      await passage.evaluate(node => node.scrollIntoView({ block: "center", behavior: "instant" }));
      const box = await passage.boundingBox();
      // A native triple click selects the paragraph and moves focus out of the editor.
      await page.mouse.click(box.x + 24, box.y + box.height / 2, { clickCount: 3 });
      await page.locator(".passage-actions").waitFor();
    }
    await selectText();
    await shot("selection");
    await page.locator(".passage-actions button").last().click();
    assert.match(await page.locator("#annotationQuote").innerText(), /两个相邻测点/);
    await page.locator("#annotationText").fill("个人草稿");
    await page.getByRole("button", { name: "移除引用", exact: true }).click();
    assert.equal(await page.locator("#annotationQuote").innerText(), "");
    assert.equal(await page.locator("#annotationText").inputValue(), "个人草稿");
    await page.locator("#annotationText").fill("");
    await selectText();
    await page.locator(".passage-actions button").first().click();
    assert.match(await field.inputValue(), /两个相邻测点/);
    assert.equal(await selected.innerText(), "内容问答");
    assert.equal(routes.length, 2);
    assert.deepEqual(errors, []);
    console.log("Studio lesson, evidenced cloze, selection, skill dispatch and scoped recovery passed");
  } finally {
    await browser.close();
  }
}

if (require.main === module) run(process.argv[2], process.argv[3]).catch(error => {
  console.error(error);
  process.exitCode = 1;
});
