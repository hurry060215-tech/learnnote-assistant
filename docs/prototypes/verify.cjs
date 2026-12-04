// Run with the repository's Playwright dependency. The pages themselves require only a browser.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

async function checkVisibleType(page) {
  const undersized = await page.locator("body *").evaluateAll(elements => elements
    .filter(el => el.getClientRects().length && !el.matches(".sr, .skip") &&
      [...el.childNodes].some(node => node.nodeType === Node.TEXT_NODE && node.textContent.trim()) &&
      parseFloat(getComputedStyle(el).fontSize) < 16)
    .map(el => el.tagName + ": " + el.textContent.slice(0, 40)));
  assert.deepEqual(undersized, [], "All visible reading and action text must be at least 16 px");
}

async function verify() {
  const output = path.resolve(__dirname, "../../build/prototype-acceptance");
  const previews = path.join(__dirname, "previews");
  fs.mkdirSync(output, { recursive: true });
  fs.mkdirSync(previews, { recursive: true });
  const browser = await chromium.launch({ channel: process.argv[2] || "msedge", headless: true });
  const checks = [];
  try {
    for (const mode of ["handbook", "workbench"]) {
      const url = pathToFileURL(path.join(__dirname, mode + ".html")).href;
      const context = await browser.newContext({ viewport: { width: 1280, height: 850 }, colorScheme: "light", reducedMotion: "reduce" });
      const page = await context.newPage();
      const errors = [], outbound = [];
      page.on("pageerror", e => errors.push(e.message));
      page.on("request", req => { if (/^https?:/i.test(req.url())) outbound.push(req.url()); });
      await page.goto(url);
      for (const screen of ["site", "desk", "extension", "reader"]) {
        await page.locator('.main-nav nav [href="#' + screen + '"]').click();
        await page.locator("main h1").waitFor();
        await checkVisibleType(page);
        if (screen === "extension") {
          await page.waitForFunction(() => {
            const video = document.querySelector("video");
            return video && video.readyState >= 2 && video.duration >= 162 && video.currentTime >= 133.9;
          });
          const video = page.locator("video");
          await video.evaluate(async el => { el.muted = true; await el.play(); });
          await page.waitForFunction(() => document.querySelector("video").currentTime > 134.1);
          await video.evaluate(el => el.pause());
        }
        await page.screenshot({ path: path.join(output, mode + "-" + screen + ".png") });
      }
      await page.locator('#para-pdf .ref').click();
      assert.equal(await page.locator('.source-card table').count(), 1);
      await page.screenshot({ path: path.join(previews, mode + ".png") });
      const pdfLink = page.locator('[data-file="pdf"]');
      assert.equal(await pdfLink.getAttribute("href"), "samples/observations.pdf#page=2");
      const pdfOpened = context.waitForEvent("page");
      await pdfLink.click();
      const pdf = await pdfOpened;
      await pdf.waitForURL(url => url.href.endsWith("observations.pdf#page=2"));
      await pdf.close();
      await page.locator('#para-video .ref').click();
      const courseOpened = context.waitForEvent("page");
      await page.locator('[data-file="video"]').click();
      const course = await courseOpened;
      await course.waitForURL(url => url.href.endsWith("microclimate.mp4#t=134,162"));
      await course.waitForFunction(() => {
        const media = document.querySelector("video");
        return media && media.readyState >= 2 && media.currentTime >= 133.9 && media.currentTime <= 162;
      });
      await course.close();
      await page.locator('.main-nav nav [href="#site"]').click();
      await page.locator('[data-open-source="old"]').click();
      await page.getByRole("dialog").getByText("田野手记", {exact:false}).waitFor();
      const noteOpened = context.waitForEvent("page");
      await page.locator('[data-file="old"]').click();
      const note = await noteOpened;
      await note.waitForURL(url => url.href.endsWith("field-notes.html#entry-3"));
      const original = fs.readFileSync(path.join(__dirname, "samples/field-notes.md"), "utf8").trim().split(/\r?\n\r?\n/);
      assert.deepEqual(await note.locator(".sample-note p").allTextContents(), original.slice(1, 4));
      assert.equal(await note.locator("[download]").getAttribute("href"), "field-notes.md");
      await note.close();
      await page.keyboard.press("Escape");
      await page.locator('.main-nav nav [href="#extension"]').click();
      await page.locator('[data-act="send"]').click();
      await page.locator('[role="status"]').filter({hasText:"已交接"}).waitFor();
      await page.locator('[data-act="add"]').focus();
      await page.keyboard.press("Enter");
      await page.locator('input[value="pdf"]').check();
      await page.locator('input[value="old"]').check();
      await page.getByRole("button", {name:"确认添加"}).click();
      await page.getByText("3 / 3 已添加").waitFor();
      await page.getByRole("button", {name:"整理笔记"}).click();
      for (const box of await page.locator('dialog input').all()) await box.uncheck();
      await page.getByRole("button", {name:"整理并阅读"}).click();
      await page.getByRole("alert").filter({hasText:"至少选择"}).waitFor();
      await page.locator('input[value="pdf"]').check();
      await page.locator('input[value="old"]').check();
      await page.getByRole("button", {name:"整理并阅读"}).click();
      await page.locator('#para-pdf h2').waitFor();
      assert.equal(await page.locator('.paragraph').count(), 2);
      await page.locator('#para-old .ref').click();
      await page.locator('#my-note').fill("下次分别记录路面和空气的温度。");
      await page.getByRole("button", {name:"保存补充"}).click();
      await page.locator('#annotation-status').filter({hasText:"补充已保存"}).waitFor();
      await page.reload();
      assert.equal(await page.locator("#my-note").inputValue(), "下次分别记录路面和空气的温度。");
      await page.locator('.main-nav nav [href="#desk"]').click();
      await page.getByRole("link", {name:"继续阅读"}).click();
      await page.waitForFunction(() => document.activeElement.closest('.paragraph')?.id === "para-old");
      await page.locator('[data-act="font"]').click();
      assert.equal(await page.locator('#para-old p').evaluate(el => getComputedStyle(el).fontSize), "20px");
      await page.locator('[data-act="theme"]').click();
      assert.equal(await page.locator('html').getAttribute("data-theme"), "dark");
      await page.setViewportSize({ width: 360, height: 780 });
      for (const screen of ["site", "desk", "extension", "reader"]) {
        await page.locator('.main-nav nav [href="#' + screen + '"]').click();
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true, mode + " " + screen);
        await checkVisibleType(page);
        await page.screenshot({ path: path.join(output, mode + "-" + screen + "-narrow-dark.png") });
      }
      await page.setViewportSize({width:320,height:500}); // Layout viewport equivalent to 200% zoom at 640px.
      await page.locator('.main-nav nav [href="#desk"]').click();
      await page.locator('[data-act="add"]').click();
      const wide = await page.locator('dialog').evaluate(el => el.scrollWidth > el.clientWidth);
      assert.equal(wide, false);
      await page.keyboard.press("Escape");
      assert.equal(await page.locator("dialog[open]").count(), 0);
      assert.deepEqual(errors, []);
      assert.deepEqual(outbound, []);
      checks.push(mode);
      await context.close();
    }
    console.log("Verified " + checks.join(", ") + " at four entry points, including navigation, source review, local edits, persistence, keyboard, narrow/dark layouts and zero external requests.");
  } finally { await browser.close(); }
}
verify().catch(error => { console.error(error); process.exitCode = 1; });
