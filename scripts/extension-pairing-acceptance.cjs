/* Real Edge profiles, actual MV3 worker, loopback backend and isolated workbench.
 * The UI generates and redeems each code. No code or bearer enters evidence. */
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path");
const { spawn } = require("node:child_process");
const { createInterface } = require("node:readline");
const { once } = require("node:events");
const { chromium } = require("playwright");
const ROOT = path.resolve(__dirname,'..');
const out = path.resolve(process.argv[2] || "build/extension-pairing");
const py = process.env.LEARNNOTE_ACCEPTANCE_PYTHON || "python";
const profileRoot = path.join(ROOT, 'build', 'extension-pairing-fixtures');
fs.mkdirSync(profileRoot, {recursive:true});
fs.mkdirSync(out, {recursive:true});
const workspace = fs.mkdtempSync(path.join(profileRoot, "isolated-"));
const extension = path.join(ROOT, "extension");
const launch = String.raw`import os,sys,time,socket,threading,uvicorn
sock=socket.socket()
sock.bind(("127.0.0.1",int(sys.argv[1])))
url="http://127.0.0.1:"+str(sock.getsockname()[1])
os.environ["LEARNNOTE_BACKEND_ORIGIN"]=url
server=uvicorn.Server(uvicorn.Config("app.main:app",host="127.0.0.1",proxy_headers=False,log_level="error"))
thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
thread.start()
while not server.started:
 if not thread.is_alive():raise RuntimeError("backend startup")
 time.sleep(.07)
print(url,flush=True)
sys.stdin.readline()
server.should_exit=True
thread.join(15)
if thread.is_alive():raise RuntimeError("backend shutdown")`;
const logFile = fs.openSync(path.join(out,"service.log"),"a");
let service, origin;
async function start() {
  const data=path.join(workspace,"data");
  const config=path.join(data,'config');
  fs.mkdirSync(config,{recursive:true});
  fs.writeFileSync(path.join(config,"update-preferences.json"), JSON.stringify({auto_check:false,auto_download:false}));
  const env=Object.fromEntries(Object.entries(process.env).filter(([key])=> !/^(?:LEARNNOTE|OPENAI|ANTHROPIC|LLM|STEP)_/.test(key)));
  Object.assign(env,{LEARNNOTE_DATA_DIR:data,PYTHONPATH:path.join(ROOT,'backend'),PYTHONUTF8:"1",HF_HUB_OFFLINE:"1",NO_PROXY:"127.0.0.1,localhost"});
  service=spawn(py,["-u","-c",launch,origin?new URL(origin).port:"0"],{env,windowsHide:true,stdio:["pipe","pipe",logFile]});
  const reader=createInterface({input:service.stdout});
  const line=await new Promise((resolve,reject)=>{
    const timeout=setTimeout(()=>reject(Error("Backend startup timeout")),40000);
    reader.on("line",v=>{if(/^http:\/\/127\.0\.0\.1:\d+$/.test(v)){clearTimeout(timeout);resolve(v);}});
    service.once("exit",()=>{clearTimeout(timeout);reject(Error("Backend stopped during startup"));});
  });
  reader.close();
  if(origin)assert.equal(line,origin);
  origin=line;
}
async function stop() {
  if(service&&service.exitCode===null){
    service.stdin.end("\n");
    const [rc]=await once(service,'exit');
    assert.equal(rc,0);
  }
  service=null;
}
const active=[],errors=[];
async function profile(index,language) {
  const ctx=await chromium.launchPersistentContext(path.join(workspace,"profile-"+index), {
    channel:"msedge",headless:true,locale:language,reducedMotion:"reduce",colorScheme:"light",
    args:["--load-extension="+extension,"--disable-extensions-except="+extension,"--lang="+language],
  });
  active.push(ctx);
  const worker=ctx.serviceWorkers().find(sw=>sw.url().startsWith("chrome-extension://"))||await ctx.waitForEvent("serviceworker",{timeout:10000});
  await worker.evaluate(addr=>chrome.storage.local.set({backendUrl:addr}),origin);
  const panel=await ctx.newPage();
  panel.on("pageerror",error=>errors.push(error.name));
  panel.setDefaultTimeout(10000);
  await panel.setViewportSize({width:390,height:844});
  const host=new URL(worker.url()).hostname;
  await panel.goto("chrome-extension://"+host+"/sidepanel.html");
  await panel.locator('#pairingCard').waitFor();
  return {ctx,panel,worker,host};
}
async function capture(page,base,width,scheme="light") {
  await page.setViewportSize({width,height:width<250?454:width<700?844:920});
  await page.emulateMedia({colorScheme:scheme});
  await page.evaluate(()=>document.fonts.ready);
  if (page.url().startsWith("chrome-extension://")) {
    const sizes=await page.evaluate(()=>["body", "#pairingInstructions","#pairingCodeLabel","#confirmPairing","#actionDestination"].map(sel=>parseFloat(getComputedStyle(document.querySelector(sel)).fontSize)));
    assert(sizes.every(size=>size>=16), "Use full size text in the real extension context");
  } else {
    if ((await page.locator("body").evaluate(n=>n.classList.contains("dark"))) !== (scheme==="dark")) {
      await page.evaluate(()=>document.querySelector("#theme").click());
      await page.waitForFunction(dark=>document.body.classList.contains("dark")===dark,scheme==="dark");
    }
    await page.locator(base==="two-clients" ? "#pairedBrowsers" : "#browserPairing").scrollIntoViewIfNeeded();
  }
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
  assert(overflow<=1, base+" viewport overflow "+overflow);
  const clipped=await page.evaluate(()=>{
    const problem=[];
    for(const n of document.querySelectorAll('#pairingCard :is(button,input),#browserPairing :is(button,h3,h4,p)')){
      if(!n.getClientRects().length)continue;
      const box=n.getBoundingClientRect();
      if(box.left < -1 || box.right > innerWidth+1 || n.scrollWidth>n.clientWidth+1)problem.push(n.id||n.tagName);
    }
    return problem;
  });
  assert.deepEqual(clipped,[]);
  await page.screenshot({path:path.join(out,base+'-'+width+'-'+scheme+'.png'),
    mask:[page.locator('#extensionPairCode:not(:empty)')],maskColor:"#605b51"});
}
async function openSetup({ctx,panel}) {
  const [desk]=await Promise.all([ctx.waitForEvent("page",{timeout:15000}),panel.locator('#openClientButton').click()]);
  desk.setDefaultTimeout(15000);
  desk.on("pageerror",error=>errors.push(error.name));
  await desk.locator('#generatePairingCode').waitFor();
  assert.equal(desk.url(),origin+"/#settings?tab=extension");
  return desk;
}
async function challenge(desk) {
  await desk.locator('#generatePairingCode').click();
  await desk.locator('#pendingPairing').waitFor();
  const val=await desk.locator('#extensionPairCode').innerText();
  if(!/^[0-9]{8}$/.test(val)) throw Error("Missing code");
  return val;
}
async function enter(panel,value) {
  await panel.locator('#pairingCode').fill(value);
  await panel.locator('#pairingCode').press("Enter");
}
async function approved(panel,desk) {
  await panel.locator('#connectionCard[data-state=connected]').waitFor();
  await panel.locator('#pairingCard').waitFor({state:'hidden'});
  await desk.locator('#pendingPairing').waitFor({state:'hidden'});
  await desk.locator('#pairedBrowsers button').last().waitFor();
  if(await panel.locator('#pairingCode').inputValue() || await desk.locator('#extensionPairCode').textContent()) throw Error('Pairing field retained a value');
}
async function run() {
  await start();
  const first=await profile(1,"zh-CN");
  const panel=first.panel;
  assert.equal(await first.worker.evaluate(()=>heartbeatInstalledClient()),false);
  assert.equal(await panel.locator("#sendButton").isDisabled(),true);
  for(const [w,theme] of [[390,"light"],[320,"dark"],[195,"dark"]])await capture(panel,"unpaired",w,theme);
  await panel.setViewportSize({width:390,height:844});
  const desk=await openSetup(first);
  await capture(desk,'setup',1440);
  await capture(desk,'setup',390,'dark');
  await capture(desk,'setup',195,'dark');
  const denied=await challenge(desk);
  await Promise.all([desk.waitForResponse(r=>r.url().endsWith('/api/pairing/cancel')),desk.locator('#cancelPairing').click()]);
  await enter(panel,denied);
  await panel.locator('#pairingStatus:not(:empty)').waitFor();
  await panel.waitForFunction(()=>!document.querySelector("#confirmPairing").disabled);
  assert.equal(await first.worker.evaluate(()=>heartbeatInstalledClient()),false);
  if (await panel.locator("#pairingCode").inputValue()) throw Error("Code left in field");
  await capture(panel,'cancelled',390,'dark');
  const value=await challenge(desk);
  await capture(desk,'challenge',1440);
  await enter(panel,value);
  await approved(panel,desk);
  await capture(panel,'paired',390);
  assert.equal(await first.worker.evaluate(()=>heartbeatInstalledClient()),true);
  console.log('PASS first profile approval and cancellation');
  const second=await profile(2,"en-US");
  assert.equal(second.host,first.host);
  assert.equal(await second.worker.evaluate(()=>heartbeatInstalledClient()),false);
  const desk2=await openSetup(second);
  await enter(second.panel,await challenge(desk2));
  await approved(second.panel,desk2);
  assert.equal(await desk2.locator('#pairedBrowsers button').count(),2);
  assert.equal(await first.worker.evaluate(()=>heartbeatInstalledClient()),true);
  assert.equal(await second.worker.evaluate(()=>heartbeatInstalledClient()),true);
  await capture(desk2,'two-clients',1440);
  await desk2.locator('#pairedBrowsers').scrollIntoViewIfNeeded();
  await capture(desk2,'two-clients',390,'dark');
  console.log('PASS two independent profiles of the same MV3 extension');
  await stop();
  await start();
  for (const {panel:p,worker} of [first,second]) {
    await p.reload();
    await p.locator('#connectionCard[data-state=connected]').waitFor();
    assert.equal(await worker.evaluate(()=>heartbeatInstalledClient()),true);
  }
  console.log('PASS both grants survive a real backend restart');
  const disconnect=desk2.locator('#pairedBrowsers button').first();
  desk2.once('dialog',d=>d.dismiss());
  await disconnect.click();
  assert.equal(await desk2.locator('#pairedBrowsers button').count(),2);
  desk2.once('dialog',d=>d.accept());
  await disconnect.click();
  await desk2.waitForFunction(()=>document.querySelectorAll('#pairedBrowsers button').length===1);
  await panel.reload();
  await panel.locator('#pairingCard').waitFor();
  assert.equal(await first.worker.evaluate(()=>heartbeatInstalledClient()),false);
  assert.equal(await second.worker.evaluate(()=>heartbeatInstalledClient()),true);
  await enter(panel,await challenge(desk2));
  await approved(panel,desk2);
  assert.equal(await first.worker.evaluate(()=>heartbeatInstalledClient()),true);
  assert.equal(await second.worker.evaluate(()=>heartbeatInstalledClient()),true);
  assert.equal(await desk2.locator('#pairedBrowsers button').count(),2);
  assert.deepEqual(errors,[]);
  console.log('PASS dismissal, targeted revocation and re-pairing without disrupting the other browser');
  const result={passed:true, browser:first.ctx.browser()?.version(), transport:"Real Edge MV3 + isolated local backend", cases:["unpaired","cancel","approve","two profiles","restart","cancel revocation","revoke only one","re-pair"], page_errors:errors};
  fs.writeFileSync(path.join(out,"report.json"),JSON.stringify(result,null,2));
}
run().catch(e=>{console.error(e.message.slice(0,360));process.exitCode=1})
  .finally(async()=>{
    try{try {for(const ctx of active) await ctx.close();} finally {await stop();}}
    finally{
      fs.closeSync(logFile);
      if(path.dirname(fs.realpathSync(workspace))===fs.realpathSync(profileRoot)&&/^isolated-[A-Za-z0-9]+$/.test(path.basename(workspace)))
        fs.rmSync(workspace,{recursive:true,force:true,maxRetries:3});
    }
  });