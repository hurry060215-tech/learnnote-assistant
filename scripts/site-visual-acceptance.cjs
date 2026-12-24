// Static public website only. No accounts, user content, remote downloads, or model calls.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { execFileSync } = require("node:child_process");

(async () => {
  const base = new URL(process.argv[2] || "http://127.0.0.1:18781");
  assert(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname),
    "Run against a loopback static fixture, not a remote or user-data service.");
  const out = path.resolve(process.argv[3] || "build/redesign-site");
  fs.mkdirSync(out, { recursive: true });
  const repo = "https://github.com/hurry060215-tech/learnnote-assistant";
  const published = "v0.2.26";
  const checksums = `${repo}/releases/download/${published}/SHA256SUMS.txt`;
  const installer = `${repo}/releases/download/${published}/LearnNote-Setup-x64.exe`;
  const extension = `${repo}/releases/download/${published}/LearnNote-Browser-Extension-${published}.zip`;
  const source = `${repo}/archive/refs/tags/${published}.zip`;
  const readme = fs.readFileSync(path.resolve(__dirname, "../README.md"), "utf8");
  assert(readme.includes("非系统盘安装"), "Tell Windows users the drive requirement before download");
  const connectionGuide = "docs/EXTENSION_CONNECTION.md";
  const connectionHelp = fs.readFileSync(path.resolve(__dirname, "..", connectionGuide), "utf8");
  assert(readme.includes(`](${connectionGuide})`), "README must link the maintained connection guide");
  for (const entry of ["LearnNote-Setup-x64.exe", "LearnNote.exe", "start-learnnote.command", "chrome://extensions", "edge://extensions", "manifest.json"])
    assert(connectionHelp.includes(entry), `Missing installation entry in connection guide: ${entry}`);
  const asset = filename => fs.readFileSync(path.resolve(__dirname, "../site/assets", filename));
  for (const name of ["microclimate.mp4", "microclimate.vtt"])
    assert(asset(name).equals(fs.readFileSync(path.resolve(__dirname, "../web/samples", name))), "Public lesson diverged from the bundled " + name);
  const fullCaptions = asset("microclimate.vtt").toString("utf8").replaceAll("\r\n", "\n");
  for (const [name, bounds] of [["surface", "00:00:44.000 --> 00:01:05.000"], ["air", "00:01:05.000 --> 00:01:26.000"]]) {
    const clip = asset("microclimate-" + name + ".vtt").toString("utf8").trim().split("\n").at(-1);
    assert(clip.length && fullCaptions.includes(bounds + "\n" + clip), "The excerpt must contain the original caption at " + bounds);
  }
  for (const target of [installer, extension, source, checksums])
    assert(readme.includes(`](${target})`), `README download link missing: ${target}`);
  const report = {
    source_sha: execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim(),
    scope: "Static website, synthetic educational examples, and existing outbound link destinations. External links are inspected, never opened.",
    visual_review: "Real browser PNGs for human review; geometry checks do not establish aesthetic approval.",
    reflow: "320 CSS pixels plus 195 CSS pixels at device scale 2 for the reflow of a 390px mobile screen at 200%.",
    cases: [],
  };
  const browser = await chromium.launch({
    ...(process.platform === "win32" ? { channel: "msedge" } : {}),
    headless: true,
  });
  report.browser = browser.version();
  const errors = [], externalRequests = [], writes = [];
  const primaryWidths = [1440, 390];
  const legalPages = ["privacy.html", "security.html"];
  try {
    for (const width of [...primaryWidths, 1280, 768, 320, 195]) {
      const context = await browser.newContext({
        viewport: { width, height: width === 195 ? 422 : width < 700 ? 844 : 960 },
        deviceScaleFactor: width === 195 ? 2 : 1,
        colorScheme: "light",
        reducedMotion: "reduce",
      });
      await context.route("**/*", route => {
        const request = new URL(route.request().url());
        if (!["GET","HEAD"].includes(route.request().method())) {
          writes.push(route.request().method() + " " + request.pathname);
          return route.abort();
        }
        if (request.origin !== base.origin) {
          externalRequests.push(request.origin);
          return route.abort();
        }
        return route.continue();
      });
      const page = await context.newPage();
      page.setDefaultTimeout(15000);
      page.on("pageerror", error => errors.push(error.message));
      const cdp = await context.newCDPSession(page);
      await cdp.send("DOM.enable");
      await cdp.send("CSS.enable");

      async function fonts(selectors) {
        const { root } = await cdp.send("DOM.getDocument");
        const results = [];
        for (const selector of selectors) {
          const { nodeId } = await cdp.send("DOM.querySelector", { nodeId: root.nodeId, selector });
          assert(nodeId, `Missing font sample ${selector}`);
          const actual = await cdp.send("CSS.getPlatformFontsForNode", { nodeId });
          assert(actual.fonts.some(font => font.glyphCount > 0), `No rendered glyph evidence for ${selector}`);
          results.push({ selector, computed: await page.locator(selector).first().evaluate(el => {
            const css = getComputedStyle(el);
            return { family: css.fontFamily, size: css.fontSize, weight: css.fontWeight, lineHeight: css.lineHeight };
          }), actual: actual.fonts });
        }
        return results;
      }
      async function capture(name, selector, fontSelectors = []) {
        const geometry = await page.locator(selector).evaluate(el => {
          const rect = el.getBoundingClientRect(), css = getComputedStyle(el);
          const controls = [...el.querySelectorAll("a, button")]
            .filter(node => node.getClientRects().length)
            .map(node => {
              const r = node.getBoundingClientRect();
              return { text: node.textContent.trim(), left: r.left, right: r.right, height: r.height };
            });
          return { viewport: innerWidth, scrollWidth: document.documentElement.scrollWidth,
            left: rect.left, right: rect.right, textAlign: css.textAlign, controls };
        });
        await page.screenshot({ path: path.join(out, `${name}.png`), animations: "disabled" });
        assert(geometry.scrollWidth <= geometry.viewport + 1, `${name}: page overflow`);
        assert(geometry.left >= -1 && geometry.right <= geometry.viewport + 1, `${name}: clipped surface`);
        assert(Math.abs(geometry.left - (geometry.viewport - geometry.right)) <= 1,
          `${name}: unequal page gutters`);
        for (const control of geometry.controls)
          assert(control.left >= -1 && control.right <= geometry.viewport + 1,
            `${name}: clipped control ${control.text}`);
        if ([".legal-document", ".hero"].includes(selector))
          assert(["start", "left"].includes(geometry.textAlign), `${name}: prose alignment`);
        report.cases.push({ name, geometry, fonts: await fonts(fontSelectors) });
      }
      async function ready() {
        await page.waitForLoadState("load", { timeout: 15000 });
        await page.locator("h1").waitFor({ state: "visible", timeout: 15000 });
        // Legal pages have no font preload. Wait for the destination stylesheet,
        // then force its first layout before observing FontFaceSet readiness.
        // An earlier document.fonts.ready may resolve before a font is requested.
        const headingFamily = await page.locator("h1").evaluate(heading => {
          heading.getBoundingClientRect();
          return getComputedStyle(heading).fontFamily;
        });
        assert(headingFamily.includes("Noto Serif SC") && headingFamily.endsWith("serif"),
          `Expected the editorial heading stack on ${page.url()}: ${headingFamily}`);
        assert((await page.locator("body").evaluate(el => getComputedStyle(el).fontFamily)).includes("LearnNote Site Sans"));
        try {
          await page.waitForFunction(() => [...document.fonts].some(
            font => font.family === "LearnNote Site Sans" && font.status === "loaded"),
          null, { timeout: 15000 });
        } catch (error) {
          const state = await page.evaluate(() => [...document.fonts].map(font => ({
            family: font.family, status: font.status,
          })));
          throw new Error(`Self-hosted subset failed to load on ${page.url()}: ${JSON.stringify(state)}`, { cause: error });
        }
        await page.evaluate(() => document.fonts.ready);
        assert(await page.evaluate(() => [...document.fonts].some(
          font => font.family === "LearnNote Site Sans" && font.status === "loaded")), "Self-hosted subset failed to load");
        assert.equal(await page.locator("h1").count(), 1);
        assert.equal(await page.locator("html").getAttribute("lang"), "zh-CN");
        assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement).scrollBehavior), "auto");
        assert.equal(await page.evaluate(() => getComputedStyle(document.body).backgroundColor), "rgb(250, 249, 245)");
        assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue("--accent").trim()), "#a44127");
      }
      async function assertTab(selector, panel) {
        assert.equal(await page.locator(selector).getAttribute("aria-selected"), "true");
        assert.equal(await page.locator(selector).getAttribute("tabindex"), "0");
        assert(await page.locator(panel).isVisible());
        const group = page.locator(selector).locator("..");
        assert.equal(await group.locator('[aria-selected="true"]').count(), 1);
        assert.equal(await group.locator('[role="tab"][tabindex="0"]').count(), 1);
      }
      await page.goto(base.href);
      assert((await page.title()).includes("LearnNote"));
      await ready();
      const surface = page.getByRole("button", { name: "比较路面", exact: true });
      const air = page.getByRole("button", { name: "比较空气", exact: true });
      assert.equal(await surface.getAttribute("aria-pressed"), "true");
      assert.equal(await page.locator("#measure-result").innerText(), "路面相差 8°C");
      await air.click();
      assert.equal(await air.getAttribute("aria-pressed"), "true");
      assert.equal(await page.locator("#measure-result").innerText(), "空气相差 1°C");
      assert.equal(await page.locator("#sun-reading").innerText(), "31°C");
      assert.equal(await page.locator("#observation-source time").innerText(), "01:05");
      assert.equal(await page.locator("#sample-video").getAttribute("src"), "./assets/microclimate-air.mp4");
      if (primaryWidths.includes(width))
        await page.locator(".lesson-plate").screenshot({ path: path.join(out, `site-${width}-air-readings.png`) });
      await page.locator("#observation-source").click();
      await assertTab("#demo-source-tab", "#demo-source");
      assert.equal(new URL(page.url()).hash, "#cue-air");
      assert(await page.locator("#cue-air").isVisible());
      assert.equal(await page.locator("#sample-video").getAttribute("src"), "./assets/microclimate-air.mp4");
      assert.equal(await page.locator("#sample-video").evaluate(video => video.paused), true);
      if (width === 1440 && await page.locator("#sample-video").evaluate(video => !!video.canPlayType('video/mp4; codecs="avc1.42E01E, mp4a.40.2"'))) {
        await page.locator("#sample-video").evaluate(async video => { video.muted = true; await video.play(); });
        await page.waitForFunction(() => document.querySelector("#sample-video").currentTime > 0);
        const seconds = await page.locator("#sample-video").evaluate(video => video.duration);
        assert(Math.abs(seconds - 21) < 0.2, "The clip must span the selected original caption");
        await page.locator("#demo-note-tab").click();
        assert.equal(await page.locator("#sample-video").evaluate(video => video.paused), true);
      }
      await surface.press("Enter");
      assert.equal(await page.locator("#measure-result").innerText(), "路面相差 8°C");
      await page.locator("#demo-source-tab").click();
      assert(await page.locator("#cue-surface").isVisible());
      await page.locator("#cue-choices [data-clip='air']").click();
      assert.equal(new URL(page.url()).hash, "#cue-air");
      assert.equal(await air.getAttribute("aria-pressed"), "true");
      assert.equal(await page.locator("#measure-result").innerText(), "空气相差 1°C");
      assert.equal(await page.locator("#sample-video track").getAttribute("src"), "./assets/microclimate-air.vtt");
      await page.goBack();
      await page.locator("#cue-surface").waitFor({state:"visible"});
      assert.equal(new URL(page.url()).hash, "#cue-surface");
      assert.equal(await page.locator("#measure-result").innerText(), "路面相差 8°C");
      assert.equal(await page.locator("#sample-video track").getAttribute("src"), "./assets/microclimate-surface.vtt");
      await page.goForward();
      await page.locator("#cue-air").waitFor({state:"visible"});
      assert.equal(new URL(page.url()).hash, "#cue-air");
      assert.equal(await page.locator("#measure-result").innerText(), "空气相差 1°C");
      await page.reload();
      await ready();
      await assertTab("#demo-source-tab", "#demo-source");
      assert(await page.locator("#cue-air").isVisible());
      assert.equal(await page.locator("#sun-reading").innerText(), "31°C");
      assert.equal(await page.locator("#observation-source time").innerText(), "01:05");
      assert.equal(await page.locator("#cue-choices [data-clip='air']").getAttribute("aria-pressed"), "true");
      await page.locator("#demo-personal-tab").press("Space");
      await assertTab("#demo-personal-tab", "#demo-personal");
      await page.locator("#demo-note-tab").click();
      await page.locator('#demo-note [data-cue="surface"]').click();
      assert.equal(new URL(page.url()).hash, "#cue-surface");
      await page.goBack();
      await page.locator("#demo-note").waitFor({state:"visible"});
      await assertTab("#demo-note-tab", "#demo-note");
      await page.goForward();
      await page.locator("#cue-surface").waitFor({state:"visible"});
      await assertTab("#demo-source-tab", "#demo-source");
      // Start the page-level keyboard and screenshot checks at a fresh document.
      await page.goto(base.href);
      await page.reload();
      await ready();
      await page.evaluate(() => scrollTo({top:0,behavior:"instant"}));
      await capture(`site-${width}-home`, ".hero", ["#hero-title", ".hero-copy", "#demo-note h3", "#demo-note p"]);
      assert.equal(await page.locator(".hero-copy").innerText(), "把视频和资料整理成笔记，点回原话，写下自己的理解。笔记保存在你的电脑上。");
      const screenshot = page.locator(".product img");
      await page.getByRole("button", {name:"回看原课", exact:true}).click();
      await screenshot.evaluate(img => img.decode());
      assert(await screenshot.evaluate(img => img.naturalWidth === 2040 && img.currentSrc.endsWith("microclimate-source-light.png")));
      assert((await page.locator(".product a").getAttribute("href")).endsWith("microclimate-source-light.png"));
      await page.getByRole("button", {name:"阅读笔记", exact:true}).click();
      await screenshot.evaluate(img => img.decode());
      assert(await screenshot.evaluate(img => img.currentSrc.endsWith("microclimate-reader-light.png")));
      await page.reload();
      await ready();
      for (const control of await page.locator(".hero-actions a, .site-header nav a, .note-tabs a, .download-grid a").all())
        assert((await control.boundingBox()).height >= 44, "Primary touch target smaller than 44px");
      const localTargets = await page.locator('a[href^="#"]').evaluateAll(links => links.map(link => link.hash));
      for (const target of localTargets) assert.equal(await page.locator(target).count(), 1, `Broken anchor ${target}`);
      assert((await page.locator(".hero .install-requirement").innerText()).includes("非系统盘安装"));
      const siteText = await page.locator("main p, main figcaption, main summary, main a, main code").evaluateAll(nodes =>
        nodes.filter(node => node.getClientRects().length).map(node => ({ text: node.textContent.trim(), size: parseFloat(getComputedStyle(node).fontSize) })));
      assert(siteText.every(item => item.size >= 16), `Visible copy below 16px: ${JSON.stringify(siteText.filter(item => item.size < 16))}`);
      for (const selector of [".hero a.primary", "#download a.primary"])
        assert.equal(await page.locator(selector).getAttribute("href"), installer);
      assert.equal(await page.locator("#windows .help-link").getAttribute("href"), checksums);
      assert.equal(await page.locator("#extension .button").getAttribute("href"), extension);
      assert.equal(await page.locator("#extension .help-link").getAttribute("href"), `${repo}/blob/main/${connectionGuide}`);
      assert.equal(await page.locator("#macos .button").getAttribute("href"), source);
      assert.equal(await page.locator(".release-link").getAttribute("href"), `${repo}/releases/tag/${published}`);
      assert((await page.locator(".release-link").innerText()).includes(published));
      await page.keyboard.press("Tab");
      assert(await page.locator(".skip-link").evaluate(el => el === document.activeElement));
      if (primaryWidths.includes(width))
        await page.screenshot({ path: path.join(out, `site-${width}-keyboard-focus.png`) });
      await page.keyboard.press("Enter");
      assert(await page.locator("#main").evaluate(el => el === document.activeElement));
      await page.locator('.hero a[href="#workspace"]').click();
      assert.equal(new URL(page.url()).hash, "#workspace");
      await page.locator('#demo-note [data-cue="surface"]').click();
      await assertTab("#demo-source-tab", "#demo-source");
      assert(await page.locator("#demo-source-tab").evaluate(el => el === document.activeElement));
      if (primaryWidths.includes(width)) await capture(`site-${width}-source`, "#workspace .wrap", ["#demo-source h3", ".quote p"]);
      await page.locator('#demo-source [data-view="demo-personal"]').click();
      await assertTab("#demo-personal-tab", "#demo-personal");
      if (primaryWidths.includes(width)) await capture(`site-${width}-personal`, "#workspace .wrap");
      const noteDownload = page.locator("#download-note");
      assert((await noteDownload.boundingBox()).height >= 44);
      assert(await noteDownload.evaluate(button => parseFloat(getComputedStyle(button).fontSize) >= 16));
      async function downloadNote() {
        const [download] = await Promise.all([page.waitForEvent("download"), noteDownload.click()]);
        assert.equal(download.suggestedFilename(), "LearnNote-街区微气候.md");
        const note = fs.readFileSync(await download.path(), "utf8");
        await download.delete();
        assert(note.includes("路面相差 8°C") && note.includes("空气只相差 1°C"));
        for (const key of ["surface", "air"]) {
          assert(note.includes("(https://hurry060215-tech.github.io/learnnote-assistant/#cue-" + key + ")"));
          assert(note.includes(await page.locator("#cue-" + key + " p").textContent()));
        }
        return note;
      }
      assert((await downloadNote()).includes("## 示例补充"));
      const reflection = "还要在不同时间测量。<example>\n![测试](demo)";
      await page.locator("#edit-reflection").click();
      assert(await page.locator("#reflection-input").evaluate(field => field === document.activeElement));
      if ([390, 195].includes(width)) {
        await page.locator("#reflection-form").scrollIntoViewIfNeeded();
        await capture(`site-${width}-editor`, "#workspace .wrap");
      }
      await page.locator("#reflection-input").fill(reflection);
      await page.locator("#reflection-form [type=submit]").click();
      assert.equal(await page.locator("#reflection-text").innerText(), reflection);
      assert.equal(await page.locator("#reflection-text example").count(), 0);
      await page.locator("#edit-reflection").click();
      assert(!(await noteDownload.isVisible()));
      await page.locator("#reflection-input").fill("未保存的草稿");
      await page.locator("#reflection-input").press("Escape");
      assert.equal(await page.locator("#reflection-text").innerText(), reflection);
      assert(await page.locator("#edit-reflection").evaluate(button => button === document.activeElement));
      if ([390, 195].includes(width)) {
        await noteDownload.scrollIntoViewIfNeeded();
        await capture(`site-${width}-saved-note`, "#workspace .wrap");
      }
      const personalNote = await downloadNote();
      assert(personalNote.includes("## 我的补充\n\n> 还要在不同时间测量。\\<example\\>\n> \\!\\[测试\\]\\(demo\\)"));
      assert(!personalNote.includes("未保存的草稿") && !personalNote.includes("## 示例补充"));
      await page.locator("#demo-personal-tab").press("ArrowRight");
      await assertTab("#demo-note-tab", "#demo-note");
      await page.locator("#demo-note-tab").press("End");
      await assertTab("#demo-personal-tab", "#demo-personal");
      await page.locator("#demo-personal-tab").press("ArrowLeft");
      await assertTab("#demo-source-tab", "#demo-source");
      await page.locator("#demo-source-tab").press("Home");
      await assertTab("#demo-note-tab", "#demo-note");
      const details = page.locator(".workflow-copy details").last();
      await details.locator("summary").focus();
      await page.keyboard.press("Enter");
      assert(await details.evaluate(el => el.open));
      await page.locator('.site-header a[href="#download"]').click();
      assert.equal(new URL(page.url()).hash, "#download");
      if (primaryWidths.includes(width)) await capture(`site-${width}-download`, "#download .wrap");
      await page.goBack();
      assert.equal(new URL(page.url()).hash, "#workspace");
      await page.goForward();
      assert.equal(new URL(page.url()).hash, "#download");
      await page.evaluate(() => { document.activeElement.blur(); window.scrollTo(0, 0); });
      if (primaryWidths.includes(width))
        await page.screenshot({ path: path.join(out, `site-${width}.png`), fullPage: true, animations: "disabled" });

      for (const filename of legalPages) {
        const legal = filename.replace(".html", "");
        const destination = new URL(filename, page.url()).href;
        await Promise.all([
          page.waitForURL(destination, { waitUntil: "load", timeout: 15000 }),
          page.locator(`a[href="${filename}"]`).first().click(),
        ]);
        await ready();
        assert((await page.title()).includes(legal === "privacy" ? "隐私" : "安全"));
        assert.equal(await page.locator(`.legal-header a[href="${legal}.html"]`).getAttribute("aria-current"), "page");
        await capture(`site-${width}-${legal}`, ".legal-document", ["h1", ".legal-lead", ".legal-document h2"]);
        if (primaryWidths.includes(width))
          await page.screenshot({ path: path.join(out, `site-${width}-${legal}-full.png`), fullPage: true });
      }
      const home = new URL("./", page.url()).href;
      await Promise.all([
        page.waitForURL(home, { waitUntil: "load", timeout: 15000 }),
        page.locator('.legal-header nav a[href="./"]').click(),
      ]);
      await ready();
      assert.equal(await page.locator("#hero-title").count(), 1);
      await page.locator("#demo-personal-tab").click();
      assert.notEqual(await page.locator("#reflection-text").innerText(), reflection, "The public trial is discarded on navigation");
      await context.close();
    }

    // Appearance fallbacks must retain readable content and functional downloads.
    for (const mode of ["forced-colors", "font-unavailable", "no-javascript", "normal-motion", "dark"]) {
      const context = await browser.newContext({ viewport: { width: 390, height: 844 },
        reducedMotion: mode === "normal-motion" ? "no-preference" : "reduce",
        forcedColors: mode === "forced-colors" ? "active" : "none",
        colorScheme: mode === "dark" ? "dark" : "light",
        javaScriptEnabled: mode !== "no-javascript" });
      if (mode === "font-unavailable") await context.route("**/*.woff2", route => route.abort());
      const page = await context.newPage();
      page.on("pageerror", error => errors.push(error.message));
      await page.goto(base.href);
      await page.evaluate(() => document.fonts.ready);
      assert(await page.locator("#hero-title").isVisible());
      assert.equal(await page.locator("#download a.primary").getAttribute("href"), installer);
      if (mode === "no-javascript") {
        assert(await page.locator("#sun-reading").isVisible());
        assert(await page.locator("#cue-air").isVisible());
        assert(!(await page.locator("#reflection-form").isVisible()));
        assert(!(await page.locator("#download-note").isVisible()));
        for (const id of ["demo-note", "demo-source", "demo-personal"]) assert(await page.locator("#" + id).isVisible());
      }
      if (mode === "dark") {
        await page.locator(".product img").scrollIntoViewIfNeeded();
        await page.locator(".product img").evaluate(img => img.decode());
        assert(await page.locator(".product img").evaluate(img => img.currentSrc.endsWith("microclimate-reader-dark.png")));
        assert.equal(await page.evaluate(() => getComputedStyle(document.body).backgroundColor), "rgb(33, 31, 27)");
        await page.getByRole("button", {name:"回看原课", exact:true}).click();
        await page.locator(".product img").evaluate(img => img.decode());
        assert(await page.locator(".product img").evaluate(img => img.currentSrc.endsWith("microclimate-source-dark.png")));
        await page.evaluate(() => scrollTo({top:0,behavior:"instant"}));
        await page.screenshot({ path: path.join(out, "site-390-dark-full.png"), fullPage: true });
        await page.locator("#demo-personal-tab").click();
        await page.locator("#edit-reflection").click();
        await page.locator("#reflection-input").fill("下次还要测量风速。");
        await page.locator("#reflection-form [type=submit]").click();
        await page.locator("#download-note").scrollIntoViewIfNeeded();
        await page.screenshot({ path: path.join(out, "site-390-dark-saved.png") });
        await page.evaluate(() => scrollTo({top:0,behavior:"instant"}));
      }
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), `${mode}: overflow`);
      if (mode === "normal-motion") {
        assert.equal(await page.evaluate(() => getComputedStyle(document.documentElement).scrollBehavior), "smooth");
        const transition = await page.locator(".hero .primary").evaluate(el => getComputedStyle(el).transitionDuration);
        assert(transition.split(",").every(value => parseFloat(value) <= 0.16), "Hover motion should remain subtle");
      }
      await page.screenshot({ path: path.join(out, `site-390-${mode}.png`), animations: "disabled" });
      report.cases.push({ name: `site-390-${mode}`, verified: "Primary heading and download destination, no horizontal overflow" });
      await context.close();
    }
    assert.deepEqual(errors, []);
    assert.deepEqual(externalRequests, []);
    assert.deepEqual(writes, [], "Trying the public notebook must not submit the learner's text");
    report.result = "passed";
    console.log("Website home, download, extension, privacy/security, keyboard navigation, responsive/reduced-motion/fallback checks and rendered font evidence passed");
  } catch (error) {
    report.result = "failed";
    report.failure = String(error);
    throw error;
  } finally {
    fs.writeFileSync(path.join(out, "report.json"), `${JSON.stringify(report, null, 2)}\n`);
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exit(1);
});
