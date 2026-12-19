import assert from "node:assert/strict";
import test from "node:test";
import { createSidepanelHarness, videoContext } from "./sidepanel_test_harness.mjs";

function lesson(part = 1) {
  const item = videoContext();
  item.tab.url = item.page.page_url = item.tab.url.replace("?p=1", "?p=" + part);
  item.page.active_video.current_time = 45.5;
  item.page.browser_subtitles = Array.from({length: 12}, (_, i) => ({
    start: i * 52, end: i * 52 + 51, text: "Part " + part + ", line " + (i + 1),
  }));
  return item;
}

test("editing a sent clip re-enables the correct action and drops obsolete bounds", async () => {
  const h = await createSidepanelHarness({contexts: [lesson()]});
  const field = id => h.elements.get("#" + id);
  const mode = field("learningRangeMode");
  mode.value = "current5";
  await mode.dispatch("change");
  assert.match(field("learningRangeSummary").textContent, /45.5–345.5/);
  assert.equal(await h.api.sendToClient(), true);
  assert.equal(field("sendButton").disabled, true);
  field("learningRangeEnd").value = "80";
  await field("learningRangeEnd").dispatch("input");
  assert.equal(mode.value, "custom");
  assert.equal(field("sendButton").disabled, false);
  assert.equal(field("learningChapterHint").textContent, "");
  assert.match(field("learningRangeSummary").textContent, /45.5–80/);
  assert.equal(await h.api.sendToClient(), true);
  mode.value = "whole";
  await mode.dispatch("change");
  assert.equal(field("sendButton").disabled, false);
  assert.equal(field("learningRangeEnd").value, "");
  assert.doesNotMatch(field("learningRangeSummary").textContent, /80/);
  assert.equal(await h.api.sendToClient(), true);
  const sends = h.sentMessages.filter(row => row.type === "start-current-task");
  assert.deepEqual(structuredClone(sends.map(row => row.learning_range)), [{start:45.5,end:345.5},{start:45.5,end:80},{}]);
  assert.equal(new Set(sends.map(row => row.handoffId)).size, 3);
});

test("a missing or earlier player position cannot silently replace a selected clip", async () => {
  const h = await createSidepanelHarness({ contexts: [lesson()] });
  const field = id => h.elements.get("#" + id);
  const start = field("learningRangeStart"), end = field("learningRangeEnd");
  start.value = "50";
  end.value = "120";
  await end.dispatch("input");
  await field("useCurrentPositionAsRangeEnd").dispatch("click");
  assert.equal(end.value, "120");
  assert.notEqual(field("learningRangeStatus").textContent, "");
  start.value = "10";
  await start.dispatch("input");
  assert.equal(field("learningRangeStatus").textContent, "");
  await field("useCurrentPositionAsRangeEnd").dispatch("click");
  assert.equal(end.value, "45.5");
  start.value = "";
  start.validity = {badInput: true};
  assert.equal(await h.api.sendToClient(), false);
  assert(!h.sentMessages.some(row => row.type === "start-current-task"));
});

test("a pending use-current-position response cannot overwrite a newer manual range", async () => {
  let finish;
  const waiting = new Promise(resolve => {finish = resolve;});
  const h = await createSidepanelHarness({contexts: [lesson(), () => waiting]});
  const late = h.elements.get("#useCurrentPositionAsRangeEnd").dispatch("click");
  const end = h.elements.get("#learningRangeEnd");
  end.value = "75";
  await end.dispatch("input");
  finish(lesson());
  await late;
  assert.equal(end.value, "75");
  assert.match(h.elements.get("#learningRangeSummary").textContent, /0–75/);
});

test("retrying the same visual request retains the handoff id, changing the mode does not", async () => {
  const h = await createSidepanelHarness({
    contexts: [lesson()],
    starts: [new Error("interrupted"), new Error("interrupted"), {task_id:"abc123def456"}],
  });
  h.api.setProcessingMode("deep");
  assert.equal(await h.api.sendToClient(), false);
  assert.equal(await h.api.sendToClient(), false);
  h.api.setProcessingMode("quick");
  assert.equal(await h.api.sendToClient(), true);
  const sends = h.sentMessages.filter(row => row.type === "start-current-task");
  assert.equal(sends.length, 3);
  assert.equal(sends[0].handoffId, sends[1].handoffId);
  assert.notEqual(sends[1].handoffId, sends[2].handoffId);
});

test("new parts do not inherit search filters, seek acknowledgements or task results", async () => {
  const h = await createSidepanelHarness({ contexts: [lesson(), lesson(), lesson(2)] });
  const field = id => h.elements.get("#" + id);
  const search = field("subtitleSearch");
  search.value = "line 11";
  await search.dispatch("input");
  assert.match(field("sourcePreviewCount").textContent, /1 \/ 12/);
  assert.match(field("sourcePreviewContent").innerHTML, /data-seek-time="520"/);
  assert.doesNotMatch(field("sourcePreviewContent").innerHTML, /line 1<|00:00/);
  await h.api.collectContext(true);
  assert.equal(search.value, "line 11", "a same-source refresh must keep the filter");
  field("quickSummaryPanel").innerHTML = "<p>part 1</p>";
  field("quickTranscriptPanel").innerHTML = "<p>part 1</p>";
  const originalSend = h.context.chrome.runtime.sendMessage;
  let reply;
  h.context.chrome.runtime.sendMessage = message => message.type === "seek-current-video"
    ? new Promise(resolve => { reply = resolve; }) : originalSend(message);
  const seek = h.context.seekSourceVideo(520);
  await h.api.collectContext(true);
  reply({ok:true});
  await seek;
  assert.equal(search.value, "");
  assert.match(field("sourcePreviewContent").innerHTML, /Part 2/);
  assert.equal(field("sourceSeekStatus").textContent, "");
  assert.equal(field("quickSummaryPanel").innerHTML, "");
  assert.equal(field("quickTranscriptPanel").innerHTML, "");
});

test("tab switches during permission prompts stop the pending send and discard the previous preview", async () => {
  let answer, entered;
  const asked = new Promise(resolve => {entered=resolve;});
  const h = await createSidepanelHarness({
    contexts:[lesson(),{error:"Page unavailable"}],
    permissions:{granted:false,request:() => new Promise(resolve => {answer=resolve;entered();})},
  });
  const handoff = h.api.sendToClient();
  await asked;
  h.emit({type:"current-context-updated",reason:"tab-activated",tabId:8});
  answer(true);
  assert.equal(await handoff,false);
  assert.equal(h.api.getState().displayedIdentity,null);
  assert.equal(h.elements.get("#sourcePreviewCard").hidden,true);
  assert.equal(h.elements.get("#sendButton").disabled,true);
  assert(!h.sentMessages.some(row => row.type === "start-current-task"));
  await new Promise(resolve=>setTimeout(resolve,530));
  assert.match(h.elements.get("#preflightMessage").textContent,/Page unavailable/);
  assert.equal(h.api.getState().displayedIdentity,null);
});
