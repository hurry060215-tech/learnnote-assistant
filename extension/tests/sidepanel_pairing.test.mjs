import assert from "node:assert/strict";
import test from "node:test";
import {createSidepanelHarness, videoContext} from "./sidepanel_test_harness.mjs";

const origin = "http://127.0.0.1:8765";
const capability = {method:"workspace_code", digits:8, ttl_seconds:120};
const identity = {service:"learnnote", app_version:"0.2.26", backend_version:"0.2.26", protocol_version:1};
const synthetic = "s".repeat(43);
const reply = (payload,status=200) => ({status,ok:status===200,json:async()=>payload});

function fixture(extra={}) {
  return createSidepanelHarness({paired:false, contexts:[videoContext()], ...extra});
}

test("opening an unpaired panel cannot send user data or silently request a grant", async () => {
  const h=await fixture();
  assert.equal(h.elements.get("#pairingCard").hidden,false);
  assert.equal(h.api.getState().clientConnected,false);
  assert.equal(h.elements.get("#sendButton").disabled,true);
  assert(!h.sentMessages.some(msg=>msg.type==="preflight-current-page"));
  assert.equal(await h.api.sendToClient(),false);
  assert(!h.sentMessages.some(msg=>msg.type==="start-current-task"));
  assert(h.fetchCalls.every(item=>item.url===origin+"/health" && !item.options.body));
  assert.equal(await h.api.openClient(),true);
  assert.equal(h.openedTabs[0].url,origin+"/#settings?tab=extension");
  assert.equal(h.storageWrites.length,0);
});

test("a valid user code stores only the grant for this workbench and clears the input", async () => {
  const stored = {pairingTokens:{ [origin]:{token:"legacy",expiresAt:Date.now()+100000} }};
  let redeemed=0;
  const h=await fixture({stored,fetchOverride:async(url,options)=>{
    if(url===origin+"/health") return reply({...identity, extension_pairing:capability,
      extension_paired:options.headers["X-LearnNote-Pairing"]===synthetic,paired_browser:"abcdef"});
    if(url===origin+"/api/pairing/confirm") {
      redeemed++;
      const data=JSON.parse(options.body);
      assert.deepEqual(data,{code:"01234567",browser:"Edge"});
      assert.equal(options.redirect,"error");
      assert.equal(options.credentials,"omit");
      assert(!options.headers["X-LearnNote-Pairing"],"Legacy unapproved tokens cannot be reused");
      return reply({token:synthetic, id:"profile",expires_at:Date.now()/1000+600});
    }
  }});
  const input=h.elements.get("#pairingCode");
  input.value="0123 4567";
  await Promise.all([h.elements.get("#confirmPairing").dispatch("click"),h.elements.get("#confirmPairing").dispatch("click")]);
  assert.equal(redeemed,1);
  assert.equal(input.value,"");
  assert.equal(h.elements.get("#pairingCard").hidden,true);
  assert.match(h.elements.get("#connectionDetail").textContent,/abcdef/);
  assert.equal(h.api.getState().clientConnected,true);
  assert.equal(stored["workbenchGrant:"+origin].token,synthetic);
  assert.equal(stored.pairingTokens,undefined);
  assert(!JSON.stringify(h.storageWrites).includes("01234567"));
  assert(!JSON.stringify(h.api.getState()).includes(synthetic));
  assert(h.fetchCalls.every(row=>!row.url.includes("01234567")&&!row.url.includes(synthetic)));
  const heartbeat=h.fetchCalls.find(row=>row.url.endsWith("/api/extension/heartbeat"));
  assert.equal(heartbeat.options.headers["X-LearnNote-Pairing"],synthetic);
  assert.equal(heartbeat.options.redirect,"error");
});

test("invalid, cancelled or expired codes cannot change access, retry automatically or disclose the input",async()=>{
  for (const status of [403,409,429]) {
    let confirmations=0;
    const h=await fixture({locale:"en-US",fetchOverride:async(url)=>{
      if(url.endsWith("/api/pairing/confirm")) {
        confirmations++;
        return reply({detail:{message:"private-input-01234567"}},status);
      }
    }});
    const input=h.elements.get("#pairingCode");
    input.focus=()=>{};
    input.value="12";
    await h.elements.get("#confirmPairing").dispatch("click");
    assert.equal(confirmations,0);
    input.value="01234567";
    await h.elements.get("#confirmPairing").dispatch("click");
    assert.equal(confirmations,1);
    assert.equal(input.value,"");
    assert.equal(h.storageWrites.length,0);
    assert.equal(h.api.getState().clientConnected,false);
    assert.doesNotMatch(h.elements.get("#pairingStatus").textContent,/01234567|private-input/);
    assert(!h.sentMessages.some(msg=>msg.type==="preflight-current-page"));
  }
});

test("a pre-pairing workspace requires an update, independent of the stable protocol number",async()=>{
  const h=await fixture({health:{...identity, app_version:"0.2.25", extension_pairing:undefined, extension_paired:undefined}});
  assert.equal(h.api.getState().clientConnected,false);
  assert.equal(h.elements.get("#pairingCard").hidden,true);
  assert.equal(h.elements.get("#clientInstallHelp").hidden,false);
  assert.match(h.elements.get("#connectionTitle").textContent,/更新/);
  assert(!h.fetchCalls.some(row=>row.url.includes("/api/pairing/")));
});

test("a revoked grant disables further sends and hides old results, an offline client retains task affinity",async()=>{
  let granted=true;
  const h=await createSidepanelHarness({contexts:[videoContext()],fetchOverride:async url=>{
    if(url.endsWith("/health"))return reply({...identity,extension_pairing:capability,extension_paired:granted});
  }});
  assert.equal(await h.api.sendToClient(),true);
  assert(h.api.getState().currentTaskId);
  granted=false;
  assert.equal(await h.api.checkClient(),false);
  assert.equal(h.api.getState().currentTaskId,"");
  assert.equal(h.elements.get("#openTaskButton").hidden,true);
  assert.equal(h.elements.get("#pairingCard").hidden,false);
  assert.equal(h.elements.get("#sendButton").disabled,true);
});

test("the opened pairing-capable workspace takes priority over an older install on the default port", async () => {
  const target = "http://127.0.0.1:8766";
  const old = {...identity, app_version:"0.2.23", extension_pairing:undefined, extension_paired:undefined};
  const h=await fixture({tabs:[{id:13,url:target+"/#settings?tab=extension"},{id:14,url:target+"/"}],
    healthByUrl:{[origin+"/health"]:old,[target+"/health"]:identity}});
  assert.equal(h.api.getState().backendUrl,target);
  assert.equal(h.elements.get("#pairingCard").hidden,false);
  assert.equal(h.api.getState().clientConnected,false);
  assert.equal(h.fetchCalls.filter(c=>c.url===target+"/health").length,1);
  await h.api.openClient();
  assert.equal(h.openedTabs[0].url,target+"/#settings?tab=extension");
});

test("multiple candidate libraries require an explicit choice before sending any material", async () => {
  const another="http://localhost:17766", target="http://127.0.0.1:8876";
  const h=await fixture({tabs:[{url:another+"/"},{url:target+"/index.html#help"},
    {url:'https://127.0.0.1:9879/'},{url:'http://127.0.0.1:9999/page.html'},{url:'http://user@localhost:9655/'}],
    healthByUrl:{[origin+"/health"]:{...identity,extension_pairing:undefined},[another+"/health"]:identity,[target+"/health"]:identity}});
  const choices=h.elements.get("#workspaceChoices");
  assert.equal(choices.hidden,false);
  assert.equal(h.elements.get("#workspacePicker").open,true);
  assert.equal(choices.children.length,3);
  assert.equal(h.api.getState().clientConnected,false);
  assert.equal(h.elements.get("#sendButton").disabled,true);
  assert(h.fetchCalls.every(c=>[another,target,origin].includes(new URL(c.url).origin)));
  assert(h.sentMessages.every(m=>m.type==="get-current-context"));
  choices.value=target;
  await choices.dispatch("change");
  assert.equal(h.api.getState().backendUrl,target);
  assert.equal(h.elements.get("#pairingCard").hidden,false);
  await h.api.checkClient();
  assert.equal(h.api.getState().backendUrl,target,"A refresh must not reopen an ambiguous choice");
  assert.equal(choices.hidden,true);
});

test("manually entered addresses accept exact loopback origins and never relay an old task to a new port", async () => {
  const target="http://127.0.0.1:8876";
  const h=await fixture({healthByUrl:{[origin+"/health"]:{...identity,extension_pairing:undefined},[target+"/health"]:identity}});
  const manual=async text=>{
    h.elements.get("#workspaceAddress").value=text;
    await h.elements.get("#selectWorkspace").dispatch("click");
  };
  const before=h.fetchCalls.length;
  for (const url of ["https://example.com","http://localhost:88888","http://127.0.0.1:0",
    "http://127.0.0.1@bad.invalid","http://127.0.0.1:8811/path","http://localhost:8866?key=synthetic"]) await manual(url);
  assert.equal(h.fetchCalls.length,before);
  await manual(target+"/");
  assert.equal(h.api.getState().backendUrl,target);
  assert.equal(h.elements.get("#pairingCard").hidden,false);
  const healthByUrl = {[origin+"/health"]:identity};
  const bound=await createSidepanelHarness({contexts:[videoContext()],tabs:[{url:target+"/"}],healthByUrl});
  assert.equal(await bound.api.sendToClient(),true);
  delete healthByUrl[origin+"/health"];
  healthByUrl[target+"/health"]=identity;
  await bound.api.checkClient();
  bound.elements.get("#workspaceAddress").value=target;
  await bound.elements.get("#selectWorkspace").dispatch("click");
  assert.equal(bound.api.getState().backendUrl,origin);
  assert.equal(bound.api.getState().clientConnected,false);
});

test("a different paired address discovered on the send click cannot receive that request", async () => {
  const target="http://127.0.0.1:8876";
  const healthByUrl = {[origin+"/health"]:identity};
  const h=await createSidepanelHarness({contexts:[videoContext()],tabs:[{url:target+"/"}],healthByUrl});
  delete healthByUrl[origin+"/health"];
  healthByUrl[target+"/health"]=identity;
  assert.equal(await h.api.sendToClient(),false);
  assert.equal(h.api.getState().backendUrl,target);
  assert.equal(h.sentMessages.filter(m=>m.type==="start-current-task").length,0);
  assert.match(h.elements.get("#handoffStatus").textContent,/地址已变化/);
  assert.equal(await h.api.sendToClient(),true);
  assert.equal(h.sentMessages.find(m=>m.type==="start-current-task").backendUrl,target);
});
