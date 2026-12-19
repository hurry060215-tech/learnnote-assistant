// Only synthetic input and the isolated backend used by the other Edge gates.
const { chromium } = require("playwright");
const path = require("node:path"), fs = require("node:fs"), assert = require("node:assert/strict");

async function test(origin, dir) {
  const base = new URL(origin);
  assert(["localhost", "127.0.0.1", "[::1]"].includes(base.hostname));
  fs.mkdirSync(dir, {recursive:true});
  const browser = await chromium.launch({channel:"msedge",headless:true});
  const page = await browser.newPage({viewport:{width:1440,height:940},reducedMotion:"reduce"});
  const errors=[], checks=[];
  let networkFailure = "", writes = 0, imports = 0;
  const $=id=>page.locator("#"+id);
  const shot = name => page.screenshot({path:path.join(dir,name+".png"),animations:"disabled"});
  const waitContent = expected => page.waitForFunction(text =>
    !document.getElementById("reading").hidden && !document.getElementById("document").hidden &&
    document.getElementById("document").dataset.readerSource &&
    document.getElementById("document").textContent.includes(text), expected);
  page.setDefaultTimeout(12000);
  page.on("pageerror", e=>errors.push(e.message));
  await page.addInitScript(() => {
    localStorage.setItem("learnnote.desk.model","null");
    localStorage.setItem("learnnote.last-reading-source", JSON.stringify({kind:"material",id:"0".repeat(32)}));
  });
  await page.route("**/*", async route => {
    const req=route.request(), url=new URL(req.url());
    if (url.origin!==base.origin || url.pathname.endsWith("/qa/stream") || url.pathname.endsWith("/execute/stream")) {
      errors.push("Unexpected remote or model request"); return route.abort();
    }
    if (url.pathname==="/api/library/materials/import") {
      imports++;
      if (networkFailure==="import") return route.abort();
    }
    if (url.pathname.startsWith("/api/tasks/editions/")) {
      if (req.method()==="PUT") {
        writes++;
        if (networkFailure==="ack") {
          const result=await route.fetch();
          assert(result.ok());
          return route.abort();
        }
      } else if (networkFailure==="body") return route.fulfill({status:503,json:{detail:"Offline fixture"}});
    }
    if (networkFailure==="annotations" && url.pathname.startsWith("/api/personal/material/") && req.method()==="GET")
      return route.fulfill({status:503,json:{detail:"Offline fixture"}});
    return route.continue();
  });
  const paste = async (name, body) => {
    await $("homePaste").click();
    await $("pasteTitle").fill(name);
    await $("pasteBody").fill(body);
    await $("savePaste").click();
  };
  const id=Date.now().toString(36);
  const name="观测手记 "+id;
  const note="# 树荫与气温\n\n🧭 同一时间，记录**同样高度**的气温。\n\n"+
    Array.from({length:144},(_,i)=>"第 "+(i+1)+" 组观察，比较相同仪器的读数。").join("\n\n")+"\n\n样本 "+id;
  try {
    await page.goto(base.href);
    await page.locator('#welcome[data-ready="true"]').waitFor();
    assert(await $("homeResume").isHidden(), "a missing previous source must not appear above the library");
    networkFailure="import";
    await paste(name,note);
    await page.waitForFunction(()=>document.getElementById("pasteStatus").textContent.includes("文字已保留"));
    assert.equal(await $("pasteBody").inputValue(),note);
    await shot("paste-retry");
    await page.keyboard.press("Escape");
    await $("homePaste").click();
    assert.equal(await $("pasteBody").inputValue(),note);
    networkFailure="";
    await $("pasteBody").press("Control+Enter");
    await waitContent("第 126 组观察");
    assert.equal(imports,2);
    assert.equal(await $("pasteBody").inputValue(),"");
    const first=page.url();
    checks.push("offline paste retains the title and body; explicit retry imports once");
    await $("document").focus();
    await page.keyboard.press("Control+f");
    await $("findText").fill("记录同样高度");
    await page.waitForFunction(()=>document.getElementById("findCount").textContent==="1 / 1");
    assert.equal(await page.evaluate(()=>[...CSS.highlights.get("learnnote-active-match")][0].toString()),"记录同样高度");
    await $("findText").fill("相同仪器");
    await page.waitForFunction(()=>document.getElementById("findCount").textContent==="1 / 144");
    await $("findText").press("Shift+Enter");
    assert.equal(await $("findCount").textContent(),"144 / 144");
    await $("findText").press("Enter");
    assert.equal(await $("findCount").textContent(),"1 / 144");
    await $("findText").fill("第 126 组观察");
    await page.waitForFunction(()=>document.getElementById("findCount").textContent==="1 / 1");
    await page.setViewportSize({width:390,height:844});
    await page.waitForFunction(()=>{
      const rect=[...CSS.highlights.get("learnnote-active-match")][0].getBoundingClientRect();
      return rect.top>document.getElementById("readerStrip").getBoundingClientRect().bottom && rect.bottom<innerHeight;
    });
    await shot("find-mobile");
    const before = await page.evaluate(()=>scrollY);
    await $("edit").click();
    assert.equal(await $("noteText").evaluate(t=>t.selectionStart),note.indexOf("第 126 组观察"));
    await $("discard").click();
    assert(Math.abs(await page.evaluate(()=>scrollY)-before)<2);
    await page.setViewportSize({width:1440,height:940});
    await $("edit").click();
    const revision=note+"\n\n我自己的修订";
    await $("noteText").fill(revision);
    networkFailure="ack";
    await $("noteText").press("Control+s");
    await page.waitForFunction(()=>document.getElementById("saveStatus").textContent.includes("修改已保留"));
    assert.equal(await $("noteText").inputValue(),revision);
    networkFailure="";
    await $("save").click();
    await waitContent("我自己的修订");
    assert.equal(writes,2);
    assert.equal(await $("readerMetadata").innerText(),"我的修订");
    checks.push("inline Unicode find, wrap-around, reflow, Edit and Cancel; lost acknowledgement reconciles saved revision");
    const sentence="第 68 组观察，比较相同仪器的读数。";
    const para=page.locator("#document p").filter({hasText:sentence}).first();
    await para.evaluate(n=>n.scrollIntoView({block:"center",behavior:"instant"}));
    const from=await page.evaluate(()=>scrollY);
    await para.evaluate(n=>{
      const r=document.createRange(); r.selectNodeContents(n); const s=getSelection();
      s.removeAllRanges();s.addRange(r);
    });
    await page.locator(".passage-actions button").last().click();
    await $("annotationText").fill("下次用同一台仪器");
    await $("annotationText").press("Control+Enter");
    const quote=page.locator("[data-find-quote]").first();
    await quote.waitFor();
    await $("annotationText").fill("保留我的第二条草稿");
    page.once("dialog", dialog=>dialog.dismiss());
    await page.locator("[data-annotation-edit]").first().click();
    assert.equal(await $("annotationText").inputValue(),"保留我的第二条草稿");
    await quote.click();
    assert.equal(await $("findText").inputValue(),sentence);
    assert.equal(await $("findCount").textContent(),"1 / 1");
    await page.keyboard.press("Escape");
    assert(await quote.evaluate(n=>n===document.activeElement));
    await $("annotationText").fill("");
    await $("backToReading").click();
    assert(Math.abs(await page.evaluate(()=>scrollY)-from)<2);
    checks.push("selection to saved supplement, protected second draft, find quotation and return to the passage");
    await page.locator(".brand").click();
    assert.equal(await page.evaluate(()=>scrollY),0);
    assert.equal(await $("resumeTitle").innerText(),name);
    networkFailure="body";
    await $("homeResume").click();
    await $("retryEdition").waitFor();
    assert(await $("edit").isDisabled());
    assert(await $("export").isDisabled());
    assert.equal(await $("noteText").inputValue(),"");
    await shot("reader-retry");
    networkFailure="";
    await $("retryEdition").click();
    await waitContent("我自己的修订");
    assert(await $("edit").isEnabled());
    await page.locator(".brand").click();
    networkFailure="annotations";
    await $("homeResume").click();
    await $("retryAnnotations").waitFor();
    await waitContent("我自己的修订");
    await $("annotationText").fill("刷新补充时保留这句");
    networkFailure="";
    await $("retryAnnotations").click();
    await quote.waitFor();
    assert.equal(await $("annotationText").inputValue(),"刷新补充时保留这句");
    await $("annotationText").fill("");
    await page.locator(".brand").click();
    await paste("另一标题",note);
    await waitContent("我自己的修订");
    assert.equal(page.url(),first);
    await page.waitForFunction(()=>document.getElementById("notice").textContent.includes("修订稿"));
    checks.push("independent edition and annotation retries, duplicate imports retain earlier revisions and explain the result");
    await page.locator(".brand").click();
    await paste("生长条件 "+id,"# 植物观察 "+id+"\n\n🧭"+"先记录空气温度和阳光强度。".repeat(180)+"光合作用的强度会随光照条件而变化。");
    await waitContent("光合作用");
    assert(await $("notice").isHidden(), "a duplicate warning must not follow the next document");
    await page.setViewportSize({width:195,height:422});
    await page.locator("#readerOptions > summary").click();
    await page.waitForFunction(()=>{
      const menu = document.querySelector(".reader-options-menu").getBoundingClientRect();
      return menu.width>0 && menu.left>=0 && menu.right<=innerWidth+1 && menu.bottom<=innerHeight+1;
    });
    const bounds = await page.locator(".reader-options-menu").boundingBox();
    assert(bounds.x>=0 && bounds.x+bounds.width<=195 && bounds.y+bounds.height<=423);
    await shot("menu-compact");
    await page.keyboard.press("Escape");
    await page.setViewportSize({width:390,height:844});
    await $("aiAssistant").click();
    await $("askThisSource").click();
    await $("aiQuestion").fill("光合作用");
    await $("aiSend").click();
    const citation=page.locator("#assistantHistory [data-citation]").last();
    await citation.click();
    const found=page.locator("#sourceContent mark");
    await found.waitFor();
    assert.equal(await found.textContent(),"光合作用");
    assert(await $("assistantPanel").isHidden());
    assert(await found.evaluate(n=>{const r=n.getBoundingClientRect();return r.top>0 && r.bottom<innerHeight;}));
    await shot("source-mobile");
    await $("backToAnswer").click();
    assert(await citation.evaluate(n=>n===document.activeElement));
    checks.push("explicit local question, verified UTF-16 match, visible mobile citation and return to the answer");
    assert.deepEqual(await page.evaluate(()=>Object.keys(localStorage).filter(k=>localStorage.getItem(k)?.includes("第 126 组观察"))),[]);
    await $("closeAssistant").click();
    await $("closeSource").click();
    await page.setViewportSize({width:1440,height:940});
    await page.evaluate(()=>{
      const original=Storage.prototype.setItem;
      Storage.prototype.setItem=function(key,val) {
        if (key.startsWith("learnnote.")) throw new DOMException("Out of storage","QuotaExceededError");
        return original.call(this,key,val);
      };
    });
    await $("librarySort").selectOption("title");
    await page.locator("#notes [data-pin]").first().click();
    await $("search").fill(name);
    await $("search").press("Enter");
    await waitContent("我自己的修订");
    assert.equal(page.url(),first);
    checks.push("keyboard search waits for the matching page even when browser storage rejects writes");
    assert.deepEqual(errors,[]);
    console.log("PASS reading continuity",checks.length,"flows");
  } finally {
    fs.writeFileSync(path.join(dir,"report.json"),JSON.stringify({checks,errors,imports,writes},null,2));
    await browser.close();
  }
}
test(process.argv[2],process.argv[3]).catch(error=>{console.error(error);process.exitCode=1;});
