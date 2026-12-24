import assert from 'node:assert/strict';
import {createSidepanelHarness,videoContext} from './sidepanel_test_harness.mjs';
const live={service:'learnnote',app_version:'0.2.14',backend_version:'0.2.14',protocol_version:1};
const native=await createSidepanelHarness({contexts:[videoContext()],focus:{ok:true,focused:true}});
await Promise.all([native.api.openClient('task','abc123def456','transcript'),native.api.openClient()]);
assert.equal(native.openedTabs.length,0);
const calls=native.fetchCalls.filter(c=>c.url.endsWith('/api/desktop/focus'));
assert.equal(calls.length,1);
assert.equal(calls[0].options.headers['X-LearnNote-Pairing'],'test-pair');
assert.deepEqual(JSON.parse(calls[0].options.body),{view:'task',task_id:'abc123def456',tab:'transcript'});

const healthByUrl={};
const cold=await createSidepanelHarness({contexts:[videoContext()],healthByUrl,focus:{ok:true,focused:true}});
let launches=0;
cold.context.chrome.tabs.create=async options=>{
 assert.equal(options.url,'learnnote://open?port=8765'); launches++;
 healthByUrl['http://127.0.0.1:8765/health']=live;
};
await Promise.all([cold.api.openClient(),cold.api.openClient()]);
assert.equal(launches,1);
assert.equal(cold.api.getState().clientConnected,true);
assert.equal(cold.elements.get('#clientInstallHelp').hidden,true);
assert.equal(cold.elements.get('#openClientButton').disabled,false);
assert.equal(cold.elements.get('#openClientButton').textContent,'打开工作台');

const blocked=await createSidepanelHarness({contexts:[videoContext()],health:new Error('offline')});
blocked.context.chrome.tabs.create=async()=>{throw Error('protocol refused');};
assert.equal(await blocked.api.openClient(),false);
assert.equal(blocked.elements.get('#clientInstallHelp').hidden,false);
assert.match(blocked.elements.get('#connectionTitle').textContent,/未能发起启动/);
assert.equal(blocked.elements.get('#openClientButton').getAttribute('aria-busy'),'false');

// Advance only the test clock during the explicit user-triggered launch wait.
const timeout=await createSidepanelHarness({contexts:[videoContext()],health:new Error('offline')});
const realSetTimeout=timeout.context.setTimeout;
let clock=Date.now();
timeout.context.Date=class extends Date {static now(){return clock;}};
timeout.context.setTimeout=(callback,ms,...args)=>{
 if(ms===1000){clock+=15000;return realSetTimeout(callback,0,...args);}
 return realSetTimeout(callback,ms,...args);
};
assert.equal(await timeout.api.openClient(),false);
assert.equal(timeout.openedTabs.length,1,'timeout must not relaunch automatically');
assert.equal(timeout.elements.get('#clientInstallHelp').hidden,false);
assert.match(timeout.elements.get('#connectionTitle').textContent,/暂未收到/);
assert.equal(timeout.elements.get('#openClientButton').disabled,false);

let focusAttempts=0;
const restarted=await createSidepanelHarness({contexts:[videoContext()],stored:{'workbenchGrant:http://127.0.0.1:8765':{token:'stale',expiresAt:Date.now()+600000}},fetchOverride:async(url,options)=>{
 if(!url.endsWith('/api/desktop/focus'))return;
 focusAttempts++;
 assert.equal(options.headers['X-LearnNote-Pairing'],'stale');
 return {ok:false,status:401,json:async()=>({})};
}});
assert.equal(await restarted.api.openClient(),false);
assert.equal(focusAttempts,1);
assert.equal(restarted.openedTabs.length,0);
assert.equal(restarted.elements.get('#pairingCard').hidden,false);
assert.equal(restarted.fetchCalls.some(c=>c.url.endsWith('/api/pairing/issue')),false);
console.log('Cold start, bounded wait, native focus, duplicate clicks and launch failure passed');

const lesson = videoContext();
lesson.page.browser_subtitles = Array.from({ length: 12 }, (_, i) => ({ start: i * 55, end: i * 55 + 50, text: `Synthetic cue ${i}` }));
const questionHeaders = [];
const qa = await createSidepanelHarness({ contexts: [lesson], stored: {
  'workbenchGrant:http://127.0.0.1:8765': { token: 'stale', expiresAt: Date.now() + 600000 }
}, fetchOverride: async (url, options) => {
  if (!url.endsWith('/qa')) return;
  const token = options.headers['X-LearnNote-Pairing'];
  questionHeaders.push(token);
  return token === 'test-pair' ? { ok: true, json: async () => ({ answer: 'Fixture response' }) }
    : { ok: false, status: 401, json: async () => ({}) };
} });
await qa.api.sendToClient();
qa.elements.get('#quickAskQuestion').value = 'Fixture question';
await qa.elements.get('#quickAskForm').dispatch('submit');
assert.deepEqual(questionHeaders, ['stale'], "A rejected client cannot silently renew or resend a question");
assert.equal(qa.fetchCalls.filter(call => call.url.endsWith('/api/pairing/issue')).length, 0);
assert.equal(qa.elements.get('#pairingCard').hidden,false);
assert.equal(qa.elements.get('#quickAskQuestion').value,'Fixture question');
