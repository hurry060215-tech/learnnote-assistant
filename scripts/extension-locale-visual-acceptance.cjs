/* Real Edge rendering. Chrome APIs and local-service replies are explicit fixtures. */
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path"), http = require("node:http");
const {execFileSync} = require("node:child_process");
const ROOT = path.resolve(__dirname,"..");
const matrix = () => ["zh-CN","en-US"].flatMap(locale => [390,768,1440].flatMap(width => [90,100,200].map(zoom => ({locale,width,zoom,cssWidth:Math.round(width/(zoom/100)),cssHeight:Math.round(900/(zoom/100))}))));
function asset(url) {
  let name; try {name=decodeURIComponent(new URL(url,"http://localhost").pathname);} catch{return null;}
  if(!name.startsWith("/extension/"))return null;
  const root=path.join(ROOT,"extension"), file=path.resolve(root,name.slice(11));
  if(!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile())return null;
  return fs.realpathSync(file).startsWith(root+path.sep)?file:null;
}
const FIXTURE={title:"合成课程 Synthetic lesson：保持用户原文 🧭",note:"# 用户笔记保持原文\n\n原文结论 {model} 00:05",instruction:"保留用户原文与代码 {model}，不要自动翻译。",question:"这段视频说明了什么？ {model}",subtitle:"原文字幕：不要翻译这段用户内容。"};
function installFixtures({locale,catalog,fixture}) {
  const originalFetch=globalThis.fetch.bind(globalThis);let release;
  const healthGate=new Promise(resolve=>{release=resolve;});
  const site="https://www.bilibili.com/video/BV1SYNTHETIC?p=1";
  const cues=fixture.cues||Array.from({length:12},(_,i)=>({start:i*10,end:i*10+10,text:fixture.subtitle+" "+(i+1)}));
  const page={page_url:site,title:fixture.title,active_video:{src:"https://example.com/synthetic.mp4",duration:fixture.duration||120,current_time:45,paused:false,has_audio:true},browser_subtitles:cues,subtitle_probe:{status:"ready",elapsed_ms:400},chapters:fixture.chapters||[{title:"原文章节一",start:0,end:60},{title:"原文章节二",start:60,end:120}]};
  const control=globalThis.__localeFixture={health:"loading",startError:"",sent:[],unexpected:[],startup:{permissions_reads:0,storage_reads:0,health_requests:0},storage:{processingMode:"study", "workbenchGrant:http://127.0.0.1:8765":{token:"fixture-grant",expiresAt:Date.now()+600000}},context:{tab:{id:7,url:site,title:fixture.title},page,resources:[]},connect(){this.health="connected";release();}};
  const json=value=>new Response(JSON.stringify(value),{status:200,headers:{"Content-Type":"application/json"}});
  globalThis.fetch=async(input,options={})=>{
    const url=new URL(String(input),location.href);
    if(url.origin===location.origin)return originalFetch(input,options);
    if(url.origin!=="http://127.0.0.1:8765"){control.unexpected.push(url.origin+url.pathname);throw Error("Unexpected external request in synthetic fixture");}
    if(url.pathname==="/health"){
      control.startup.health_requests++;
      if(control.health==="loading")await healthGate;
      if(control.health==="offline")throw TypeError("Failed to fetch");
      return json({service:"learnnote",extension_pairing:{method:"workspace_code"},extension_paired:true,app_version:"0.2.14",backend_version:"0.2.14",protocol_version:control.health==="incompatible"?999:1,llm_model_configured:true,default_llm_model:fixture.modelName||"Synthetic-long-model-name-for-layout-acceptance",default_llm_supports_vision:true});
    }
    if(url.pathname==="/api/preferences")return json({task_options:{note_profile_prompt:fixture.instruction}});
    if(url.pathname.endsWith("/note"))return new Response(fixture.note);
    if(url.pathname.endsWith("/transcript"))return json({segments:cues});
    if(url.pathname.endsWith("/qa"))return json({answer:fixture.answer||"用户回答保持原文",source:"local",citations:[]});
    if(url.pathname.includes("/api/tasks/"))return json({task:{id:"locale-fixture",status:"success",note_path:"synthetic-note",options:{content_mode:"text"}}});
    return json({configured:true,model:{model:"synthetic"},report:{ready:true,ok:true}});
  };
  const noop=()=>{};
  globalThis.chrome={
    i18n:{getUILanguage:()=>locale,getMessage:key=>catalog[key]?.message||""},
    permissions:{contains:async()=>true,getAll:async()=>{control.startup.permissions_reads++;return {origins:["https://www.bilibili.com/*"]};},request:async()=>true,remove:async()=>true,onRemoved:{addListener:noop}},
    storage:{local:{get:async defaults=>{control.startup.storage_reads++;return {...((defaults && !Array.isArray(defaults))?defaults:{}),...control.storage};},set:async values=>Object.assign(control.storage,values)}},
    tabs:{query:async query=>query?.url?[]:[control.context.tab],get:async()=>control.context.tab,create:async()=>({id:8}),update:async()=>({id:8}),onActivated:{addListener:noop}},
    runtime:{id:"a".repeat(32),onMessage:{addListener:noop},sendMessage:async message=>{
      control.sent.push(message);
      if(message.type==="get-current-context")return control.context;
      if(message.type==="start-current-task")return control.startError?{error:control.startError}:{task_id:"locale-fixture",accepted:true};
      return {ok:true,report:{ready:true,ok:true}};
    }}
  };
}
async function checkClipInput(page, capture, item) {
  const start = page.locator("#learningRangeStart"), end = page.locator("#learningRangeEnd");
  const readRange = () => page.evaluate(() => __learnnoteSidepanel.learningRange());
  await start.pressSequentially("01:05");
  assert.equal(await start.inputValue(), "01:05", "A numeric field strips the colon and silently changes 65 to 105");
  await page.keyboard.press("Tab");
  assert(await end.evaluate(n => document.activeElement === n));
  await end.fill("00:01:21.25");
  assert.deepEqual(await readRange(), {start:65, end:81.25});
  assert.match(await page.locator("#learningRangeSummary").innerText(), /01:05–01:21\.25/);
  await capture("timecode");
  await page.emulateMedia({colorScheme:"dark"});
  await capture("timecode-dark");
  await page.emulateMedia({colorScheme:"light"});

  const sends = () => page.evaluate(() => __localeFixture.sent.filter(m => m.type === "start-current-task").length);
  const before = await sends();
  await end.fill("01:61");
  await page.locator("#learningRangeOptions > summary").click();
  await page.locator("#sendButton").click();
  assert.equal(await sends(), before);
  assert(await end.evaluate(n => document.activeElement === n && n.getAttribute("aria-invalid") === "true"));
  const status = page.locator("#learningRangeStatus");
  assert.match(await status.innerText(), item.locale === "en-US" ? /end time/i : /结束时间/);
  await capture("timecode-error");

  await end.fill("01:21");
  await page.keyboard.press("Tab");
  assert.equal(await page.evaluate(() => document.activeElement.id), "useCurrentPositionAsRangeStart");
  await page.keyboard.press("Enter");
  await page.waitForFunction(() => document.querySelector("#learningRangeStart").value === "45");
  assert.deepEqual(await readRange(), {start:45, end:81});
  assert.equal(await end.getAttribute("aria-invalid"), "false");
  await page.evaluate(() => { __localeFixture.context.page.active_video.current_time = 76.5; });
  await page.keyboard.press("Tab");
  assert.equal(await page.evaluate(() => document.activeElement.id), "useCurrentPositionAsRangeEnd");
  await page.keyboard.press("Space");
  await page.waitForFunction(() => document.querySelector("#learningRangeEnd").value === "01:16.5");
  assert.deepEqual(await readRange(), {start:45, end:76.5});
  assert.equal(await sends(), before, "Marking the current time must not create a task");
  await page.keyboard.press("Tab");
  assert.equal(await page.evaluate(() => document.activeElement.id), "sendButton");
  await page.evaluate(() => { __localeFixture.context.page.active_video.current_time = 45; });
}
async function geometry(page) {
  return page.evaluate(()=>{
    const width=document.documentElement.clientWidth;
    const checked=[...document.querySelectorAll("button,input,select,textarea,summary,.connection-card,.handoff-card,.quick-result-card")].filter(el=>el.getClientRects().length&&!el.hidden);
    const overflow=checked.filter(el=>{const b=el.getBoundingClientRect();return b.left < -1 || b.right > width+1;}).map(el=>({id:el.id,tag:el.tagName,rect:el.getBoundingClientRect().toJSON()}));
    return {width,scrollWidth:document.documentElement.scrollWidth,bodyScrollWidth:document.body.scrollWidth,overflow,lang:document.documentElement.lang};
  });
}
function readinessSnapshot() {
  const fixture=globalThis.__localeFixture, api=globalThis.__learnnoteSidepanel;
  const state=api?.getState(), card=document.querySelector("#sourcePreviewCard");
  return {
    ready_state:document.readyState, language:document.documentElement.lang,
    fixture_installed:Boolean(fixture), extension_api:Boolean(globalThis.chrome?.runtime?.sendMessage && globalThis.chrome?.storage?.local),
    i18n_installed:Boolean(globalThis.LearnNoteI18n), progressive_api_installed:Boolean(globalThis.LearnNoteProgressive),
    panel_api_installed:Boolean(api), health:fixture?.health ?? null,
    fixture_startup:fixture?.startup ?? null,
    context_requests:fixture?.sent?.filter(message=>message.type==="get-current-context").length ?? null,
    fixture_cues:fixture?.context?.page?.browser_subtitles?.length ?? null,
    collected_context:Boolean(state?.currentContext), collected_cues:state?.currentContext?.page?.browser_subtitles?.length ?? null,
    client_connected:state?.clientConnected ?? null,
    preview:card?{hidden:card.hidden,display:getComputedStyle(card).display,visibility:getComputedStyle(card).visibility,rect:card.getBoundingClientRect().toJSON()}:null,
    connection:document.querySelector("#connectionCard")?.dataset.state ?? null,
    preflight:document.querySelector("#preflightMessage")?.textContent ?? null,
    scripts:[...document.scripts].map(script=>script.src)
  };
}
async function writeFailureEvidence({page,out,sourceSha,item,phase,errors,failedRequests,badResponses,error}) {
  const evidence={schema_version:1,source_sha:sourceSha,case:item,phase,error:{name:error.name,message:error.message,stack:error.stack},page_errors:[...errors],failed_requests:[...failedRequests],bad_responses:[...badResponses]};
  const file=path.join(out,"failure.json");
  // Preserve the original failure even if the page/renderer can no longer answer.
  fs.writeFileSync(file,JSON.stringify(evidence,null,2));
  if(page){
    let timer;
    try {
      evidence.readiness=await Promise.race([page.evaluate(readinessSnapshot),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error("Readiness diagnostic timed out")),2000);})]);
    } catch(diagnosticError){evidence.readiness_error=diagnosticError.message;}
    finally {clearTimeout(timer);}
    try {await page.screenshot({path:path.join(out,"failure.png"),fullPage:true,timeout:2000});evidence.screenshot="failure.png";}
    catch(diagnosticError){evidence.screenshot_error=diagnosticError.message;}
  }
  fs.writeFileSync(file,JSON.stringify(evidence,null,2));
  console.error(JSON.stringify({failed_case:item,phase,evidence:file}));
}
async function run() {
  const {chromium}=require("playwright"),out=path.resolve(process.argv[2]||"build/extension-locales");fs.mkdirSync(out,{recursive:true});
  const server=http.createServer((req,res)=>{const file=asset(req.url);if(!file){res.writeHead(404);res.end();return;}res.setHeader("Content-Type",file.endsWith(".css")?"text/css":file.endsWith(".js")?"text/javascript":file.endsWith(".json")?"application/json":file.endsWith(".png")?"image/png":"text/html");fs.createReadStream(file).pipe(res);});
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  const browser=await chromium.launch({channel:"msedge",headless:true});
  const report={schema_version:1,source_sha:execFileSync("git",["rev-parse","HEAD"],{cwd:ROOT,encoding:"utf8"}).trim(),browser:browser.version(),zoom_method:"effective CSS viewport plus deviceScaleFactor; not native toolbar zoom",chrome_apis:"synthetic runtime/storage/permissions/tabs/i18n",backend:"synthetic local-service replies; no model or website access",native_installation_or_permission_prompts_tested:false,cases:[],store_candidates:[]};
  let activePage=null,activeCase=null,phase="matrix",errors=[],failedRequests=[],badResponses=[];
  try {
    for(const item of matrix()){
      activeCase=item;activePage=null;phase="page-setup";errors=[];failedRequests=[];badResponses=[];
      const context=await browser.newContext({viewport:{width:item.cssWidth,height:item.cssHeight},deviceScaleFactor:item.zoom/100,locale:item.locale,reducedMotion:"reduce"});
      const page=activePage=await context.newPage();page.setDefaultTimeout(12000);page.on("pageerror",e=>errors.push(e.message));
      page.on("requestfailed",request=>failedRequests.push({url:request.url(),error:request.failure()?.errorText}));
      page.on("response",response=>{if(response.status()>=400)badResponses.push({url:response.url(),status:response.status()});});
      const catalog=JSON.parse(fs.readFileSync(path.join(ROOT,"extension","_locales",item.locale.startsWith("en")?"en":"zh_CN","messages.json"),"utf8"));
      await page.addInitScript(installFixtures,{locale:item.locale,catalog,fixture:FIXTURE});
      const prefix=`${item.locale}-${item.width}-${item.zoom}`;
      const capture=async state=>{phase=`capture-${state}`;const g=await geometry(page);await page.screenshot({path:path.join(out,`${prefix}-${state}.png`),fullPage:true});assert.equal(g.scrollWidth<=g.width+1,true,`${prefix}/${state} page overflow`);assert.equal(g.bodyScrollWidth<=g.width+1,true,`${prefix}/${state} hidden body overflow`);assert.deepEqual(g.overflow,[],`${prefix}/${state} clipped controls`);return g;};
      phase="navigation";
      await page.goto(`http://127.0.0.1:${server.address().port}/extension/sidepanel.html`,{waitUntil:"domcontentloaded"});
      phase="source-preview";
      await page.locator("#sourcePreviewCard").waitFor({state:"visible"});await capture("loading");
      phase="connect";
      await page.evaluate(()=>__localeFixture.connect());await page.waitForFunction(()=>__learnnoteSidepanel.getState().clientConnected);
      assert.equal(await page.locator("#videoTitle").innerText(),FIXTURE.title);
      if (item.width === 390 && item.zoom === 100) {
        assert.match(await page.locator("#videoMeta").innerText(), /P1/);
        assert.deepEqual((await page.locator("#actionDestination").innerText()).match(/https?:\/\/[^\s。]+/gu)?.map(url => new URL(url.replace(/[.,;]+$/, "")).hostname).filter(host => host === "www.bilibili.com"), ["www.bilibili.com"]);
        assert(await page.locator("#sendButton").evaluate(button => button.getBoundingClientRect().bottom <= innerHeight),
          "The current-page action should be visible on the initial panel");
        await page.screenshot({path:path.join(out, `${prefix}-first-screen.png`)});
        await page.emulateMedia({colorScheme:"dark"});
        assert.equal(await page.locator("body").evaluate(el=>getComputedStyle(el).backgroundColor), "rgb(33, 31, 27)");
        assert(await page.locator("#actionDestination").isVisible());
        await page.screenshot({path:path.join(out, `${prefix}-first-screen-dark.png`)});
        await page.emulateMedia({colorScheme:"light"});
      }
      assert.equal(await page.locator("html").getAttribute("lang"),item.locale.startsWith("en")?"en":"zh-CN");
      phase="range-and-options";
      await page.locator("#learningRangeOptions > summary").click();await page.locator("#learningRangeMode").selectOption("chapter");
      await page.waitForFunction(()=>document.querySelector("#learningRangeStart").value==="0"&&document.querySelector("#learningRangeEnd").value==="60");
      assert.match(await page.locator("#learningRangeSummary").innerText(), /0–60/);
      await page.locator("#learningRangeMode").selectOption("whole");
      await page.locator("#learningRangeMode").selectOption("custom");
      const sentBefore = await page.evaluate(() => __localeFixture.sent.length);
      await page.locator("#learningRangeOptions > summary").click();
      await page.locator("#sendButton").click();
      assert(await page.locator("#learningRangeOptions").evaluate(detail => detail.open));
      assert(await page.locator("#learningRangeMode").evaluate(select => select === document.activeElement));
      assert.equal(await page.evaluate(() => __localeFixture.sent.length), sentBefore, "An empty custom range must not start a whole-video task");
      if (item.width === 390 && [100, 200].includes(item.zoom)) await checkClipInput(page, capture, item);
      await page.locator("#learningRangeMode").selectOption("whole");
      await page.locator("#sourcePreviewCard > summary").click();
      assert((await page.locator("#sourcePreviewContent").innerText()).includes(FIXTURE.subtitle));
      if(item.width===390&&item.zoom===100){
        await page.locator("#subtitleSearch").fill("11");
        assert.match(await page.locator("#sourcePreviewCount").innerText(),item.locale.startsWith("en")?/1 of 12/:/1 \/ 12/);
        const match=page.locator("#sourcePreviewContent [data-seek-time]");
        assert.equal(await match.count(),1);
        assert.equal(await match.locator("time").innerText(),"01:40");
        assert.equal(await match.locator("time").evaluate(node=>node.getClientRects().length===1&&node.offsetHeight<=parseFloat(getComputedStyle(node).lineHeight)+1),true);
        await capture("search-match");
        await page.locator("#subtitleSearch").fill("");
      }
      await page.locator("#extensionOptions").evaluate(el=>el.open=true);await page.locator("#extensionPrompt").fill(FIXTURE.instruction);assert.equal(await page.locator("#extensionPrompt").inputValue(),FIXTURE.instruction);
      const connected=await capture("connected");
      phase="keyboard-and-error";
      await page.locator("#sendButton").focus();assert.equal(await page.evaluate(()=>document.activeElement.id),"sendButton");await page.keyboard.press("Tab");assert(await page.evaluate(()=>document.activeElement.tagName!=="BODY"));
      await page.evaluate(()=>__localeFixture.startError="当前站点权限已撤销，本次任务未创建。");await page.locator("#sendButton").click();
      await page.waitForFunction(()=>document.querySelector("#handoffStatus").textContent.length>0&&!__learnnoteSidepanel.getState().sending);
      if(item.locale.startsWith("en"))assert(!/[\u4e00-\u9fff]/.test(await page.locator("#handoffStatus").innerText()),"Known error must be localized");
      await capture("error");phase="results";await page.evaluate(()=>__localeFixture.startError="");await page.locator("#sendButton").click();
      await page.locator("#quickSummaryPanel").getByText("用户笔记保持原文",{exact:false}).waitFor();
      assert((await page.locator("#quickSummaryPanel").innerText()).includes("{model}"));
      await page.locator('[data-quick-tab="ask"]').click();await page.locator("#quickAskQuestion").fill(FIXTURE.question);assert.equal(await page.locator("#quickAskQuestion").inputValue(),FIXTURE.question);await page.locator('[data-quick-tab="summary"]').click();
      await capture("results");
      if(item.width===390&&item.zoom===100){
        if(!await page.locator("#learningRangeOptions").evaluate(node=>node.open))
          await page.locator("#learningRangeOptions > summary").click();
        await page.locator("#learningRangeStart").fill("5");
        await page.locator("#useCurrentPositionAsRangeEnd").click();
        await page.waitForFunction(()=>document.querySelector("#learningRangeEnd").value==="45");
        assert.equal(await page.locator("#sendButton").isEnabled(),true);
        assert.equal(await page.locator("#quickResultCard").isVisible(),false);
        assert.equal(await page.locator("#quickAskQuestion").inputValue(),FIXTURE.question);
        assert.equal(await page.locator("#learningChapterHint").innerText(),"");
        assert.match(await page.locator("#learningRangeSummary").innerText(),/5–45/);
        await capture("range-after-completion");
      }
      if(item.width===390&&item.zoom===100){for(const state of ["offline","incompatible"]){phase=state;await page.evaluate(state=>{__localeFixture.health=state;},state);await page.evaluate(()=>__learnnoteSidepanel.checkClient());await capture(state);}}
      phase="final-assertions";
      const unexpected=await page.evaluate(()=>__localeFixture.unexpected);assert.deepEqual(unexpected,[]);assert.deepEqual(errors,[]);
      report.cases.push({...item,geometry:connected,page_errors:errors,external_requests:unexpected});
      await context.close();
    }
    activePage=null;activeCase=null;phase="store-candidates";errors=[];failedRequests=[];badResponses=[];
    report.store_candidates=await require("./extension-store-visual-fixtures.cjs").captureStoreCandidates({browser,origin:`http://127.0.0.1:${server.address().port}`,out,root:ROOT,installFixtures,geometry,sourceSha:report.source_sha});
    report.store_manifest="store-candidates.json";
    report.passed=true;fs.writeFileSync(path.join(out,"report.json"),JSON.stringify(report,null,2));console.log(JSON.stringify({passed:true,cases:report.cases.length,store_candidates:report.store_candidates.length,out}));
  } catch(error){
    try {await writeFailureEvidence({page:activePage,out,sourceSha:report.source_sha,item:activeCase,phase,errors,failedRequests,badResponses,error});}
    catch(diagnosticError){console.error("Could not save locale failure evidence:",diagnosticError.message);}
    throw error;
  } finally {await browser.close();await new Promise(resolve=>server.close(resolve));}
}
module.exports={FIXTURE,installFixtures,matrix,asset,readinessSnapshot,writeFailureEvidence};
if(require.main===module&&process.argv.includes("--self-test")){
  assert.equal(matrix().length,18);assert.equal(asset("/extension/../../backend/app/main.py"),null);assert.equal(asset("/extension/%2e%2e/backend/app/main.py"),null);assert(asset("/extension/sidepanel.html"));console.log("Locale visual matrix/path self-test passed; no browser launched");
}else if(require.main===module)run().catch(error=>{console.error(error);process.exitCode=1;});
