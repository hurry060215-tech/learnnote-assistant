// Real imports and search requests against a disposable checkout backend.
// The only successful file-reclamation response is an intercepted UI fixture.
const { chromium } = require("playwright");
const { execFileSync } = require("node:child_process");
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path");

async function main() {
  const base = new URL(process.argv[2]), out = process.argv[3] || "build/passage-search-ui";
  assert(base.protocol === "http:" && base.hostname === "127.0.0.1" && base.port
    && !base.username && !base.password && base.href === base.origin + "/",
    "Use an isolated http://127.0.0.1:port test backend");
  fs.mkdirSync(out, {recursive:true});
  const fixture = JSON.parse(execFileSync(process.env.LEARNNOTE_ACCEPTANCE_PYTHON || "python",
    ["scripts/seed-evidence-navigation.py", "--source-page-fallbacks"], { encoding:"utf8", windowsHide:true }));
  const video = fixture.fallback_tasks.find(task => task.provider === "bilibili");
  const browser = await chromium.launch({channel:"msedge",headless:true});
  const context = await browser.newContext({viewport:{width:1440,height:960},reducedMotion:"reduce",serviceWorkers:"block"});
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  const errors = [], blocked = [], checks = [];
  const report = { browser:browser.version(), checks, errors, blocked };
  const storage = { previews:0, applies:0, stale:false };
  const token = "f".repeat(64);
  page.on("pageerror", e => errors.push(e.message));
  await context.route("**/*", async route => {
    const req = route.request(), url = new URL(req.url());
    if (/^https?:$/.test(url.protocol) && url.origin !== base.origin) {
      blocked.push(url.origin);
      return route.abort();
    }
    if (/^\/api\/tasks\/[^/]+\/storage\//.test(url.pathname)) {
      assert.equal(req.method(), "POST");
      const endpoint = "/api/tasks/" + video.id + "/storage/";
      if (url.pathname === endpoint + "preview") {
        storage.previews++;
        return route.fulfill({json:{
          can_apply:true, preview_token:token, reclaimable_bytes:storage.stale ? 4096 : 3072,
          items:[{kind:"audio",bytes:2048},{kind:"transcript_cache",bytes:1024}],
          message:"本地测试清单，仅用于确认。",
        }});
      }
      assert.equal(url.pathname, endpoint + "reclaim");
      assert.deepEqual(req.postDataJSON(), {preview_token:token,confirm:true});
      storage.applies++;
      return route.fulfill({json:{reclaimed_bytes:3072,message:"测试确认完成。"}});
    }
    if (req.method() === "POST" && /^\/api\/(model\/|assistant\/execute|tasks\/[^/]+\/qa)/.test(url.pathname)) {
      blocked.push("unexpected model request");
      return route.abort();
    }
    return route.continue();
  });

  const $ = id => page.locator("#" + id);
  const dialog = $("passageDialog"), input = $("passageQuery"), scope = $("passageScope");
  const status = $("passageStatus"), results = $("passageResults"), rows = results.locator("button");
  const back = $("backToPassages"), searchURL = base.origin + "/api/library/passages/search";
  const focus = locator => locator.evaluate(node => node === document.activeElement);
  const shot = name => page.screenshot({ path:path.join(out,name + ".png"), animations:"disabled" });
  const idle = () => page.waitForFunction(() => !document.querySelector("#passageDialog").hasAttribute("aria-busy"));
  const search = async action => {
    const pending = page.waitForResponse(searchURL);
    await action();
    const response = await pending;
    assert(response.ok(), "Search HTTP " + response.status());
    const {results:hits} = await response.json();
    await idle();
    return hits;
  };
  const find = async query => {
    await input.fill(query);
    return search(() => input.press("Enter"));
  };
  const keyboardOpen = async () => {
    await page.keyboard.press("Control+Shift+f");
    await dialog.waitFor();
    assert(await focus(input));
  };
  async function importDocument(content) {
    if (await $("newNote").isHidden()) await $("menu").click();
    await $("newNote").click();
    await page.locator('[data-input="file"]').click();
    await $("file").setInputFiles({name:"温差观察.md",mimeType:"text/markdown",buffer:Buffer.from(content)});
    const response = page.waitForResponse(base.origin + "/api/library/materials/import");
    await $("createSubmit").click();
    const record = (await (await response).json()).material;
    await page.waitForFunction(id => document.querySelector("#document").dataset.readerSource?.includes(id), record.material_id);
    return record.material_id;
  }
  async function markAndReturn(row, word, capture) {
    const mark = page.locator("#sourceContent mark");
    await mark.waitFor();
    assert.equal(await mark.innerText(), word);
    assert(await focus(back));
    assert(await mark.evaluate(node => {
      const r = node.getBoundingClientRect();
      return r.width > 0 && r.top >= 0 && r.bottom <= innerHeight;
    }), "Source match must be visible");
    await shot(capture);
    await back.click();
    await dialog.waitFor();
    assert(await focus(row));
    assert(await $("sourcePanel").isHidden());
  }

  try {
    await page.goto(base.href);
    await page.waitForFunction(() => document.querySelector("#welcome").dataset.ready === "true");
    const title = "# 温差观察\n\n";
    const first = await importDocument(title + "甲记录　🌱 " + "背景内容。".repeat(320)
      + "🧪 SurfaceCheck 甲组 <span data-probe>原样保留</span>。\n\nSynthetic caption 176.");
    const second = await importDocument(title + Array.from({length:18}, (_,i) =>
      "乙记录 · 第 " + (i + 1) + " 条本地测温证据。" + (i === 1 ? "SurfaceCheck 乙组。" : "")).join("\n\n"));
    assert.notEqual(first,second);
    // Revisions and personal supplements are separate from original-source search.
    await $("edit").click();
    await $("noteText").fill(title + "合成修订专用标记。");
    await $("save").click();
    await $("editor").waitFor({state:"hidden"});
    await $("annotationText").fill("合成补充专用标记。");
    await $("saveAnnotation").click();
    await $("annotationList").filter({hasText:"合成补充专用标记"}).waitFor();
    await $("findPassages").click();
    assert(await focus(input));
    for (const omitted of ["合成修订专用标记", "合成补充专用标记"]) {
      assert.equal((await find(omitted)).length,0);
      assert.match(await status.innerText(),/没有找到/);
    }
    checks.push("saved edits and supplements stay out of original-source search");
    let hits = await find("surfacecheck");
    assert.equal(hits.length,2);
    assert.equal(hits[0].title,hits[1].title);
    assert.deepEqual(new Set(hits.map(hit => hit.source_id)),new Set([first,second]));
    const index = hits.findIndex(hit => hit.source_id === first), hit = hits[index], row = rows.nth(index);
    assert.equal(hit.matched_text,"SurfaceCheck");
    assert(hit.excerpt_start > 1000);
    assert.equal(hit.excerpt.slice(hit.match_start,hit.match_start+hit.matched_text.length),hit.matched_text);
    assert.equal(await row.locator("mark").innerText(),hit.matched_text);
    assert.equal(await results.locator("[data-probe]").count(),0);
    assert.match(await row.innerText(), /<span data-probe>/);
    await input.press("ArrowDown");
    assert(await focus(rows.first()));
    await page.keyboard.press("ArrowUp");
    assert(await focus(input));
    await shot("same-title");
    await row.click();
    await markAndReturn(row,hit.matched_text,"material-highlight");
    assert.equal(await input.inputValue(),"surfacecheck");
    checks.push("two real same-title imports, case and UTF-16 offsets, escaped excerpts, keyboard focus, source and return");

    hits = await find("本地测温证据");
    assert(hits.length > 0 && hits.length < 18);
    const following = await search(() => $("passageMore").click());
    assert.equal(hits.length+following.length,18);
    assert.equal(new Set([...hits,...following].map(item=>item.evidence_id)).size,18);
    assert(await focus(rows.nth(hits.length)));
    assert(await $("passageMore").isHidden());
    const last = rows.last();
    await last.scrollIntoViewIfNeeded();
    const scroll = await results.evaluate(node => node.scrollTop);
    assert(scroll > 0);
    await last.click();
    await markAndReturn(last,"本地测温证据","last-page");
    assert(Math.abs(await results.evaluate(node=>node.scrollTop)-scroll)<3);
    checks.push("paged results restore focus and scroll");

    await page.route(searchURL,route=>route.abort("failed"),{times:1});
    await input.fill("SurfaceCheck");
    await input.press("Enter");
    await status.filter({hasText:"连接中断"}).waitFor();
    assert.equal(await rows.count(),0);
    hits=await search(()=>$("passageSubmit").click());
    assert.equal(hits.length,2);
    const stale=hits.findIndex(item=>item.source_id===first);
    const evidenceURL=base.origin+"/api/knowledge/evidence/"+hits[stale].evidence_id;
    await page.route(evidenceURL,async route=>{
      const response=await route.fetch(), body=await response.json();
      body.evidence.text = "资料在搜索后改变了。";
      await route.fulfill({response,json:body});
    },{times:1});
    await rows.nth(stale).click();
    await status.filter({hasText:"已变化"}).waitFor();
    assert(await $("sourcePanel").isHidden());
    await shot("stale-result");
    await dialog.getByRole("button",{name:"关闭原文搜索"}).click();
    await dialog.waitFor({state:"hidden"});
    checks.push("disconnected query, retry and changed evidence rejection");

    await $("edit").click();
    const draft = "未保存的本地内容，不能被跳转覆盖。";
    await $("noteText").fill(draft);
    await keyboardOpen();
    hits = await find("surfacecheck");
    const target = rows.nth(hits.findIndex(item => item.source_id === first));
    const warnings = [];
    page.once("dialog", async prompt => { warnings.push(prompt.message()); await prompt.dismiss(); });
    await target.click();
    await idle();
    assert.equal(warnings.length,1);
    assert.match(warnings[0],/未保存/);
    assert.equal(await $("noteText").inputValue(),draft);
    assert(await $("editor").isVisible() && await dialog.isVisible());
    page.once("dialog", async prompt => { warnings.push(prompt.message()); await prompt.accept(); });
    await target.click();
    await markAndReturn(target,"SurfaceCheck","discard-open");
    assert.equal(warnings.length,2);
    checks.push("decline keeps the draft, explicit discard opens the selected source");

    await dialog.getByRole("button",{name:"关闭原文搜索"}).click();
    await dialog.waitFor({state:"hidden"});
    if (await $("menu").getAttribute("aria-expanded") !== "true") await $("menu").click();
    await $("theme").click();
    await page.locator("body.dark").waitFor();
    await keyboardOpen();
    const cue = "Synthetic caption 176.";
    hits=await find(cue);
    assert(hits.some(h=>h.source_kind==="material") && hits.some(h=>h.source_kind==="task"));
    hits=await search(()=>scope.selectOption("material"));
    assert(hits.length && hits.every(h=>h.source_kind==="material"));
    hits=await search(()=>scope.selectOption("task"));
    assert(hits.length && hits.every(h=>h.source_kind==="task"));
    const videoIndex=hits.findIndex(h=>h.source_id===video.id);
    assert(videoIndex >= 0);
    const chosen=hits[videoIndex];
    const videoRow=rows.nth(videoIndex);
    await videoRow.click();
    await page.locator("#sourceContent mark").waitFor();
    assert.equal(await $("sourcePanel").getAttribute("data-source-task-id"),video.id);
    assert.equal(await page.locator("#sourceContent mark").innerText(),chosen.matched_text);
    assert.equal(await $("onlinePlayer").getAttribute("src"),null);
    assert(await $("onlinePlayer").isHidden());
    assert(await focus(back));
    await shot("local-transcript");
    await back.click();
    assert(await focus(videoRow));
    assert.equal(await scope.inputValue(),"task");
    await page.route(base.origin + "/api/tasks/" + video.id + "/transcript", async route => {
      const response = await route.fetch(), body = await response.json();
      body.segments[chosen.cue_index].text = "原句已更新。";
      await route.fulfill({response, json:body});
    }, {times:1});
    await videoRow.click();
    await $("sourceContent").filter({hasText:"字幕已变化"}).waitFor();
    assert.equal(await page.locator("#sourceContent mark").count(), 0);
    assert.equal(await $("onlinePlayer").getAttribute("src"),null);
    await back.click();
    assert(await focus(videoRow));
    checks.push("a changed cue after lookup cannot be highlighted or start playback");
    await page.setViewportSize({width:390,height:844});
    assert(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await shot("mobile-results");
    await page.setViewportSize({width:195,height:422});
    assert(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await input.focus();
    await shot("compact-results");
    await input.press("ArrowDown");
    assert(await focus(rows.first()));
    await page.keyboard.press("Escape");
    await dialog.waitFor({state:"hidden"});
    checks.push("document and transcript scopes, virtual cue, Bilibili-shaped source with no player request, mobile results");

    await page.setViewportSize({width:1440,height:960});
    await $("readerOptions").locator(":scope > summary").click();
    await $("moreTools").click();
    await page.locator('[data-action="diagnostics"]').click();
    const space = page.locator(".task-space"), check=$("checkTemporary"), confirm=$("confirmReclaim");
    await check.click();
    await confirm.waitFor();
    assert.equal(await confirm.innerText(),"确认释放 3.0 KB");
    assert.equal(await space.locator("li").count(),2);
    assert(await focus($("cancelReclaim")));
    await shot("reclaim-preview");
    await $("cancelReclaim").click();
    assert(await focus(check));
    assert.equal(storage.applies,0);
    storage.stale=true;
    await check.click();
    await space.getByText(/未取得完整/).waitFor();
    assert(await confirm.isHidden());
    storage.stale=false;
    await check.click();
    await confirm.click();
    await space.getByText(/本次释放 3.0 KB/).waitFor();
    assert(await focus(check));
    assert.deepEqual([storage.previews,storage.applies],[3,1]);
    await shot("reclaim-done");
    checks.push("mocked storage preview, cancellation, invalid byte total and explicit token-bound confirmation");
    assert.deepEqual(errors,[]);
    assert.deepEqual(blocked,[]);
    report.passed=true;
    console.log("Real document and caption search, stale results, unsaved draft protection and storage controls passed");
  } finally {
    if (!report.passed) await page.screenshot({path:path.join(out,"failure.png")}).catch(()=>{});
    await browser.close();
    fs.writeFileSync(path.join(out,"report.json"),JSON.stringify(report,null,2));
  }
}

main().catch(error=>{console.error(error);process.exitCode=1});
