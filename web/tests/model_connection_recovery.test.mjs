import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import vm from "node:vm";

const code = readFileSync(new URL("../desk-connections.js", import.meta.url), "utf8")
  .replace(/^import .*;\r?\n/m, "").replace(/export /g, "");
const model = { provider:"openrouter", base_url:"https://openrouter.ai/api/v1", model:"openrouter/auto", use_saved_connection:true };
const ready = {model,configured:true,message:"saved",storage:"system"};
function fixture(api) {
  const state = {model:{}, key:""}, notices=[],nodes=new Map(),events=[];
  const $ = id => {
    if(!nodes.has(id)) nodes.set(id,{value:"", options:[], add(option){ this.options.push(option); }, dataset:{}});
    return nodes.get(id);
  };
  $("settingsDialog").open=true;
  const context = vm.createContext({
    api, document:{getElementById:$,createElement:()=>({}),querySelector:()=>({append(){}})},
    location:{hash:""}, Option:class{constructor(text,value){this.value=value;}}, CustomEvent:class{},
    localStorage:{setItem(){throw Error("full");},removeItem(){throw Error("disabled");}},
    window:{dispatchEvent(){events.push("refresh");},addEventListener(){},LearnNoteSettings:{
      modelSaved(){events.push("saved");}, updateDirty(){events.push("dirty");}
    }}
  });
  vm.runInContext(code,context);
  return {state,$,events,notices,load:()=>context.loadModelConnection(state),
    install:()=>context.installConnections({state,notice:text=>notices.push(text)})};
}

test("read-only browser storage cannot break restoring or clearing server metadata",async()=>{
  let result=ready;
  const h=fixture(async()=>result);
  await h.load();
  assert.equal(h.state.modelConnectionReady,true);
  assert.equal(h.state.modelConnectionMessage,"saved");
  result={model:null,configured:false,storage:"none",message:"cleared"};
  await h.load();
  assert.equal(h.state.modelConnectionReady,false);
  assert.deepEqual(Object.keys(h.state.model),[]);
  assert.equal(h.state.modelConnectionMessage,"cleared");
  assert.deepEqual(h.events,["refresh","refresh"]);
});

test("an older focus refresh cannot replace the latest connection",async()=>{
  let done;
  const h=fixture(()=>new Promise(resolve=>{done=resolve;}));
  const older=h.load(), finishOlder=done, recent=h.load();
  done(ready);await recent;
  finishOlder({model:null,configured:false,message:"stale"});await older;
  assert.equal(h.state.modelConnectionReady,true);
  assert.equal(h.state.model.provider,"openrouter");
});

test("using the connected account is explicit and preserves new typing during a delayed save",async()=>{
  let finish, posted;
  const h=fixture((url,opts)=>{
    if(url==="/api/connections")return Promise.resolve({openrouter:{connected:true}});
    posted=JSON.parse(opts.body);return new Promise(resolve=>{finish=resolve;});
  });
  h.install();
  const action=h.$("useOpenRouter").onclick();
  assert.equal(posted.use_connected_account,true);
  assert.equal(posted.base_url,model.base_url);
  assert(!("api_key" in posted));
  h.$("model").value="another-unsaved-model";
  h.$("apiKey").value="another-synthetic-draft";
  finish(ready);await action;
  assert.equal(h.state.modelConnectionReady,true);
  assert.equal(h.$("model").value,"another-unsaved-model");
  assert.equal(h.$("apiKey").value,"another-synthetic-draft");
  assert(!h.events.includes("saved"));
  assert.equal(h.$("useOpenRouter").disabled,false);
  assert.match(h.$("settingsStatus").textContent,/尚未保存/);
  const complete=h.$("useOpenRouter").onclick();
  finish(ready);await complete;
  assert.equal(h.$("apiKey").value,"");
  assert.equal(h.state.modelConnectionStorage,"system");
  assert(h.events.includes("saved"));
});
