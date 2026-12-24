// Exercise an exported note without a backend, a logged-in browser or web fonts.
const { chromium } = require("playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { execFileSync } = require("node:child_process");

const out = path.resolve(process.argv[2] || "build/offline-reader-ui");
const root = path.join(__dirname, "..");
const python = process.env.LEARNNOTE_ACCEPTANCE_PYTHON || "python";

function runPython(input) {
  return execFileSync(python, ["-", out], {
    cwd: root, input, encoding: "utf8", windowsHide: true,
    env: { ...process.env, PYTHONPATH: path.join(root, "backend"), PYTHONUTF8: "1",
      PYTHONIOENCODING: "utf-8", LEARNNOTE_DATA_DIR: path.join(out, "data") },
  });
}

function buildLesson() {
  runPython(String.raw`
import sys
from pathlib import Path
from unittest.mock import patch
from PIL import Image, ImageDraw
from app.document_exports import build_html_export
from app.models import FrameGrid, TaskRecord
from app.review_presentation import LOCATION_MARKER

out = Path(sys.argv[1])
folder = out / "data" / "tasks" / "offline-lesson"
folder.mkdir(parents=True, exist_ok=True)
frame = folder / "readings.png"
image = Image.new("RGB", (700, 180), "#f0ede4")
draw = ImageDraw.Draw(image)
for row, length, color in ((0, 605, "#a44127"), (1, 490, "#344335")):
    y = 32 + row * 70
    draw.rectangle((30, y, length, y + 36), fill=color)
image.save(frame)
task = TaskRecord(id=folder.name, title="树荫下，气温降低了几度？", source_type="local",
                  page_url="https://example.org/lesson?v=air&token=DROP_THIS",
                  created_at="2026-12-19", updated_at="2026-12-19",
                  frame_grids=[FrameGrid(path=str(frame), start=5, end=5, frame_count=1,
                               url="/api/tasks/offline-lesson/assets/readings.png")])
note = f"""# {task.title}

下午两点，在街道两侧各做一次测量。路面温差和空气温差能说明同一件事吗？

## 路面和空气

> 遮阴前后，路面温度分别为 42°C 和 34°C。回到 00:44，核对测量对象。

相同高度的空气温度为 31°C 和 30°C。**空气相差 1°C**。（01:05）

![红色表示 42°C，绿色表示 34°C](/api/tasks/offline-lesson/assets/readings.png)

## 测量记录

| 项目 | 路面 | 空气 | 高度 | 天气 | 地点 | 日期 | 观察人 | 设备 | 记录 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 遮阴 | 34°C | 30°C | 1.5m | 晴 | 树下 | 12 月 | A | 探头 | EndOfTable |
| 无遮阴 | 42°C | 31°C | 1.5m | 晴 | 路旁 | 12 月 | B | 探头 | {'TemperatureRecord' * 8} |

### 核对方法

~~~python
delta = compare(42, 34, unit='C', time='14:00', height='ground', station='west', sensor='surface', day='1')
~~~

文档编号 {'LongUnbrokenString' * 12}。光合反应与温差无关，先看测量对象。

## 路面和空气

{LOCATION_MARKER} 只有这一次测量记录。原文仍需自己核对。
"""
with patch("app.document_exports.TASK_DIR", folder.parent):
    for name, settings in [
        ("lesson", {"include_toc": True}),
        ("large", {"font_size": 18, "line_height": 2, "orientation": "landscape",
                   "margin_top": 22, "margin_left": 29, "margin_bottom": 19, "margin_right": 13}),
    ]:
        output = build_html_export(task, note, annotations="## 个人补充\n\n我会再比较早晚的温差。", export_options=settings)
        (out / f"{name}.html").write_bytes(output.content)
`);
}

async function screen(page, width, suffix) {
  await page.evaluate(() => document.fonts.ready);
  await page.locator("figure img").evaluate(img => img.decode());
  const result = await page.evaluate(() => {
    const size = selector => parseFloat(getComputedStyle(document.querySelector(selector)).fontSize);
    const title = document.querySelector("h1");
    return {
      title: title.innerText,
      width: innerWidth, scrollWidth: document.documentElement.scrollWidth,
      bodyWidth: document.querySelector("main > p:not(.meta)").clientWidth,
      fontSizes: ["main", "blockquote", "figcaption", ".meta", "footer"].map(size),
      background: getComputedStyle(document.querySelector("main")).backgroundColor,
      broken: [...document.querySelectorAll('a[href^="#"]')]
        .filter(a => !document.getElementById(decodeURIComponent(a.hash.slice(1)))).length,
      tableWidth: document.querySelector(".table-scroll").scrollWidth,
      imageWidth: document.querySelector("figure img").clientWidth,
    };
  });
  assert.equal(result.title, "树荫下，气温降低了几度？");
  assert.equal(result.broken, 0);
  assert.equal(result.scrollWidth, width);
  assert(result.bodyWidth >= Math.min(740, width * .85));
  assert(result.fontSizes.every(size => size >= 16));
  assert(result.imageWidth > 0 && result.imageWidth <= result.bodyWidth);
  assert(result.tableWidth > result.bodyWidth);
  const capture = name => page.screenshot({ path: path.join(out, suffix + "-" + name + ".png") });
  await capture("top");
  for (const selector of [".table-scroll", "pre"]) {
    const region = page.locator(selector);
    await region.evaluate(n => n.scrollIntoView({block:"start"}));
    await region.focus();
    await region.press("ArrowRight");
    await page.waitForFunction(sel => document.querySelector(sel).scrollLeft > 0, selector);
    assert.equal(await page.evaluate(() => scrollX), 0);
  }
  await page.locator("th").first().evaluate(n => n.scrollIntoView({ block:"start", inline:"start" }));
  await capture("table");
  return result;
}

async function navigation(page) {
  const contents = page.getByRole("navigation", { name:"目录" });
  const chapters = contents.getByRole("link", { name:"路面和空气" });
  assert.equal(await chapters.count(), 2);
  await chapters.last().press("Enter");
  await page.locator("h2:target").waitFor();
  assert.equal(await page.evaluate(() => document.activeElement.id), "section-路面和空气-2");
  const review = page.locator("details.source-review");
  assert.equal(await review.evaluate(n => n.open), false);
  await page.locator('main > p a[href="#section-来源核对-1"]').click();
  await review.locator("h3:target").waitFor();
  assert.equal(await review.evaluate(n => n.open), true);
  await page.reload();
  await review.locator("h3:target").waitFor();
  assert.equal(await review.evaluate(n => n.open), true);
  await page.screenshot({ path: path.join(out, "review-link.png") });
}

async function printCheck(page, large) {
  const name = large ? "large" : "lesson";
  await page.emulateMedia({ media:"print", colorScheme:"dark" });
  await page.goto(pathToFileURL(path.join(out, name + ".html")).href);
  const body = page.locator("body");
  assert.equal(await body.evaluate(el => getComputedStyle(el).fontSize), large ? "24px" : "14px");
  assert.equal(await body.evaluate(el => getComputedStyle(el).backgroundColor), "rgb(255, 255, 255)");
  await page.locator("details.source-review h3").waitFor();
  await page.screenshot({ path: path.join(out, name + "-print.png") });
  await page.pdf({ path: path.join(out, name + ".pdf"), preferCSSPageSize: true });
}

async function main() {
  fs.mkdirSync(out, { recursive:true });
  buildLesson();
  const report = { cases:[], errors:[], requests:[] };
  const browser = await chromium.launch({ channel:"msedge", headless:true });
  report.browser = browser.version();
  const context = await browser.newContext({ offline:true, reducedMotion:"reduce" });
  context.on("request", request => {
    const url = new URL(request.url());
    if (["http:", "https:"].includes(url.protocol)) report.requests.push(url.origin);
  });
  const page = await context.newPage();
  page.on("pageerror", err => report.errors.push(err.message));
  page.setDefaultTimeout(10000);
  try {
    for (const [width, height] of [[1440,960], [768,940], [844,390], [390,844], [320,640], [195,422]]) {
      await page.setViewportSize({width,height});
      for (const theme of ["light","dark"]) {
        await page.emulateMedia({ colorScheme:theme });
        await page.goto(pathToFileURL(path.join(out, "lesson.html")).href);
        const row = await screen(page, width, width + "-" + theme);
        assert.equal(row.background, theme === "dark" ? "rgb(41, 38, 32)" : "rgb(255, 254, 249)");
        report.cases.push({theme, ...row});
        if (width === 390 && theme === "dark") await navigation(page);
      }
    }
    await page.setViewportSize({width:390,height:844});
    await page.goto(pathToFileURL(path.join(out,"large.html")).href);
    assert.equal(await page.locator("main").evaluate(n => getComputedStyle(n).fontSize), "24px");
    await page.screenshot({path:path.join(out,"large-screen.png")});
    await page.setViewportSize({width:794,height:1123});
    await printCheck(page, false);
    await page.setViewportSize({width:1123,height:794});
    await printCheck(page, true);
    runPython(String.raw`
from pathlib import Path
from pypdf import PdfReader
import sys
for name in ["lesson", "large"]:
    pdf = PdfReader(Path(sys.argv[1]) / (name + ".pdf"))
    size = pdf.pages[0].mediabox
    assert (size.width > size.height) == (name == "large")
    text = "".join("".join(page.extract_text() or "" for page in pdf.pages).split())
    assert text.count("TemperatureRecord") == 8 and text.count("LongUnbrokenString") == 12
    assert "EndOfTable" in text and "DROP_THIS" not in text
`);
    assert.deepEqual(report.errors, []);
    assert.deepEqual(report.requests, []);
    report.passed = true;
    console.log("Offline HTML reader, keyboard, references and print passed in Edge", report.browser);
  } finally {
    await browser.close();
    fs.writeFileSync(path.join(out, "report.json"), JSON.stringify(report, null, 2));
  }
}
main().catch(error => { console.error(error); process.exitCode = 1; });
