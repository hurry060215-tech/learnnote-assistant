const { chromium } = require("playwright");
const { openDataManagement } = require("./settings-management-fixture.cjs");
const assert = require("node:assert/strict");
const fs = require("node:fs");
(async () => {
  const base = process.argv[2] || "http://127.0.0.1:18782";
  const out = process.argv[3] || "build/unified-ui";
  fs.mkdirSync(out, { recursive: true });
  const b = await chromium.launch({ channel: "msedge", headless: true });
  const p = await b.newPage({ viewport: { width: 1440, height: 960 } });
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  p.on("dialog", (d) => d.accept());
  try {
    await p.goto(base);
    await p.waitForSelector("#courses");
    assert.equal(await p.locator('a[href*="classic.html"]').count(), 0);
    await p.locator("#newNote").click();
    await p.locator('[data-input="file"]').click();
    await p.locator("#file").setInputFiles({
      name: "完整工作台验收.md",
      mimeType: "text/markdown",
      buffer: Buffer.from(
        "# 完整工作台验收\n\n学习率控制参数更新步长。\n\n## 步长与收敛\n\n较小的学习率可能需要更多次更新。\n",
      ),
    });
    await p.locator("#createSubmit").click();
    await p.waitForSelector("#reading:not([hidden])");
    await p.waitForFunction(() =>
      /学习率|EXPORT_EDIT_MARKER/.test(
        document.querySelector("#document").textContent,
      ),
    );
    await p.locator("#edit").click();
    await p
      .locator("#noteText")
      .fill("# 完整工作台验收\n\n保存后的修订 EXPORT_EDIT_MARKER\n");
    await p.locator("#save").click();
    await p.waitForSelector("#editor", { state: "hidden" });
    await p.locator("#readerOptions > summary").click(); await p.locator("#moreTools").click();
    await p.locator('[data-action="exports"]').click();
    assert.equal(await p.locator("#exportEdition").inputValue(), "saved");
    assert.equal(await p.locator("#exportClaimDetails").count(), 0, "Document exports have no video claim appendix");
    await p.locator("#previewUnifiedExport").click();
    await p.waitForFunction(() => document.querySelector("#unifiedExportStatus").textContent.includes("预览已更新"));
    assert.match(await p.locator("#unifiedExportPreview").getAttribute("srcdoc"), /EXPORT_EDIT_MARKER/);
    await p.locator("#exportEdition").selectOption("original");
    await p.waitForFunction(() => document.querySelector("#unifiedExportPreview").srcdoc.includes("学习率控制参数更新步长"));
    assert.doesNotMatch(await p.locator("#unifiedExportPreview").getAttribute("srcdoc"), /EXPORT_EDIT_MARKER/);
    const workspaceURL = p.url();
    await p.locator("#exportToc").check();
    const preview = p.frameLocator("#unifiedExportPreview");
    const section = preview.getByRole("link", { name: "步长与收敛" });
    await section.press("Enter");
    await preview.locator("h2:target").waitFor();
    assert.equal(await preview.locator("h2:target").innerText(), "步长与收敛");
    assert.equal(await preview.locator("h2:target").evaluate(el => el === document.activeElement), true);
    assert.equal(await preview.locator("body").evaluate(() => location.href.split("#")[0]), "about:srcdoc");
    assert.match(await p.locator("#unifiedExportPreview").getAttribute("title"), /完整工作台验收/);
    assert.equal(await p.locator("#toolsDialog h2").innerText(), "统一导出");
    await p.screenshot({ path: out + "/preview-contents.png" });
    // This is child-frame history, not a navigation of the enclosing app.
    await preview.locator("body").evaluate(() => history.back());
    await preview.locator("h2:target").waitFor({ state: "detached" });
    await section.waitFor();
    assert.equal(await preview.locator("h2:target").count(), 0);
    assert.equal(p.url(), workspaceURL);

    // A bad preview must clear the older edition. Retrying uses current options.
    await p.route("**/exports/preview", route => route.fulfill({ json: { html: "" } }), { times: 1 });
    await p.locator("#previewUnifiedExport").click();
    await p.locator("#unifiedExportStatus").filter({ hasText: /重试/ }).waitFor();
    assert.equal(await p.locator("#unifiedExportPreview").isVisible(), false);
    assert.equal(await p.locator("#unifiedExportPreview").getAttribute("srcdoc"), "");
    await p.screenshot({ path: out + "/preview-unavailable.png" });
    await p.locator("#previewUnifiedExport").click();
    await section.waitFor();
    assert.equal(await p.locator("#unifiedExportPreview").isVisible(), true);
    await p.locator("#exportEdition").selectOption("saved");
    await p.waitForFunction(() => document.querySelector("#unifiedExportPreview").srcdoc.includes("EXPORT_EDIT_MARKER"));
    for (const format of ["html", "docx", "pdf", "markdown"]) {
      await p.locator("#unifiedExportFormat").selectOption(format);
      const [file] = await Promise.all([
        p.waitForEvent("download"), p.locator("#downloadUnifiedExport").click(),
      ]);
      await p.waitForFunction(() => document.querySelector("#unifiedExportStatus").textContent.includes("文件已生成"));
      const suffix = format === "markdown" ? "md" : format;
      assert(file.suggestedFilename().endsWith("." + suffix));
      const artifactPath = await file.path();
      if (format === "html" || format === "markdown") {
        const text = fs.readFileSync(artifactPath, "utf8");
        assert.match(text, /EXPORT_EDIT_MARKER/);
        assert.doesNotMatch(text, /about:srcdoc/);
      } else {
        const script = format === "docx"
          ? "import sys,zipfile,xml.etree.ElementTree as ET; body=''.join(ET.fromstring(zipfile.ZipFile(sys.argv[1]).read('word/document.xml')).itertext())"
          : "import sys; from pypdf import PdfReader; body=''.join(p.extract_text() for p in PdfReader(sys.argv[1]).pages)";
        require("node:child_process").execFileSync(process.env.LEARNNOTE_ACCEPTANCE_PYTHON || "python",
          ["-c", script + "; sys.exit(0 if 'EXPORT_EDIT_MARKER' in ''.join(body.split()) else 1)",artifactPath], {windowsHide:true});
      }
    }
    assert(await p.locator("#unifiedExportPreview").getAttribute("srcdoc"));
    await p.locator("[data-close-tool]").click();
    await p.locator("#courses").click();
    await p.locator(".learning-space-dialog").waitFor({ state: "visible" });
    await p.getByRole("button", { name: "＋ 新建学习空间", exact: true }).click();
    await p.locator('.learning-space-form input[name="title"]').fill("学习方法验收");
    await p.getByRole("button", { name: "保存学习空间", exact: true }).click();
    await p.getByRole("heading", { name: "学习方法验收", exact: true }).waitFor({ state: "visible" });
    await p.getByRole("button", { name: "加入当前资料", exact: true }).click();
    await p.waitForFunction(() => document.querySelector(".learning-space-sources")?.textContent.includes("完整工作台验收"));
    await p.getByRole("button", { name: "练习", exact: true }).click();
    await p.getByText("生成练习预览", { exact: true }).waitFor();
    await p.getByRole("button", { name: "复习计划", exact: true }).click();
    await p.getByText("每日复习量", { exact: true }).waitFor();
    await p.getByRole("button", { name: "暂停计划", exact: true }).click();
    await p.getByRole("button", { name: "继续计划", exact: true }).waitFor();
    await p.getByRole("button", { name: "继续计划", exact: true }).click();
    await p.getByRole("button", { name: "暂停计划", exact: true }).waitFor();
    await p.screenshot({ path: `${out}/learning-space.png` });
    await p.getByRole("button", { name: "关闭学习空间", exact: true }).click();
    await p.locator("#readerOptions > summary").click(); await p.locator("#moreTools").click();
    await p.locator('[data-action="propose"]').click();
    await p.waitForSelector("#cardsForm input[data-card-index]");
    await p.locator("#cardsForm button.primary").click();
    await p.waitForFunction(() =>
      document.querySelector("#toolStatus").textContent.includes("已加入"),
    );
    await p.locator("[data-close-tool]").click();
    await p.route("**/api/assistant/execute/stream", async (route) => {
      await route.fulfill({
        contentType: "text/event-stream",
        body:
          "event: result\ndata: " +
          JSON.stringify({
            answer: "学习率控制参数更新步长，并影响训练过程的稳定性。",
            source: "local",
            skill: { id: "note.qa", name: "内容问答", scope: "task", requires_source: true },
            execution: { state: "completed" },
          }) +
          "\n\n",
      });
    });
    await p.locator("#readerOptions > summary").click(); await p.locator("#moreTools").click();
    await p.locator('[data-action="ask"]').click();
    await p.locator("#aiQuestion").fill("学习率");
    await p.locator("#aiSend").click();
    await p.waitForFunction(() =>
      document
        .querySelector(".assistant-turn:last-child .assistant-answer")
        ?.textContent.includes("参数更新"),
    );
    await p.locator("#closeAssistant").click();
    await p.locator("#annotationText").fill("需要编辑的个人补充");
    await p.locator("#saveAnnotation").click();
    await p.waitForFunction(() =>
      document
        .querySelector("#annotationList")
        .textContent.includes("需要编辑"),
    );
    await p.locator("#readerOptions > summary").click(); await p.locator("#moreTools").click();
    await p.locator('[data-action="annotations"]').click();
    await p.waitForSelector(".annotation-edit");
    await p
      .locator(".annotation-edit textarea")
      .last()
      .fill("已编辑的个人补充");
    await p
      .locator(".annotation-edit")
      .last()
      .locator("button")
      .first()
      .click();
    await p.waitForFunction(() =>
      document.querySelector("#toolStatus").textContent.includes("已更新"),
    );
    await p.locator("[data-close-tool]").click();
    await p.locator("#settings").click();
    await p.locator('[data-settings-section="storage"]').click();
    await openDataManagement(p);
    await p.locator("#studyTools").click();
    await p.getByText("调整每日目标与时区", {exact:true}).click();
    await p.waitForSelector("#dailyTarget");
    await p.locator("#dailyTarget").fill("12");
    await p.locator("#planForm button").click();
    await p.waitForFunction(() =>
      document.querySelector("#toolStatus").textContent.includes("已保存"),
    );
    await p.locator("[data-close-tool]").click();
    await p.locator("#settings").click();
    await p.locator("#storageTools").click();
    await p.waitForSelector('[data-action="backup"]');
    await p.locator('[data-action="backup"]').click();
    await p.waitForSelector('a[href*="/api/library/backup/"]');
    await p.screenshot({ path: `${out}/storage.png` });
    await p.locator("[data-close-tool]").click();
    await p.setViewportSize({ width: 390, height: 844 });
    await p.locator("#readerOptions > summary").click(); await p.locator("#moreTools").click();
    await p.screenshot({ path: `${out}/tools-mobile.png` });
    assert(
      await p.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth + 1,
      ),
    );
    assert.deepEqual(errors, []);
    fs.writeFileSync(
      `${out}/result.json`,
      JSON.stringify(
        {
          ok: true,
          errors,
          courses: true,
          edition_exports: true,
          preview_anchor_and_recovery: true,
          proposals: true,
          source_scoped_question: true,
          annotations: true,
          study_plan: true,
          backup: true,
          mobile: true,
        },
        null,
        2,
      ),
    );
    console.log("Unified workspace workflows passed");
  } finally {
    await b.close();
  }
})().catch((e) => {
  console.error(e);
  process.exit(1);
});
