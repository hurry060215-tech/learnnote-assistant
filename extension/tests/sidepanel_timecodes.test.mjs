import assert from "node:assert/strict";
import test from "node:test";
import { createSidepanelHarness, videoContext } from "./sidepanel_test_harness.mjs";

function lesson(time = 65.25, duration = 7200, part = 1) {
  const ctx = videoContext();
  ctx.tab.url = ctx.page.page_url = ctx.tab.url.replace("?p=1", "?p=" + part);
  Object.assign(ctx.page.active_video, {current_time:time, duration});
  return ctx;
}

async function setup(options = {}) {
  const h = await createSidepanelHarness({contexts:[lesson()], ...options});
  const field = name => h.elements.get("#" + name);
  const mode = field("learningRangeMode"), start = field("learningRangeStart"), end = field("learningRangeEnd");
  const edit = async (input, value) => { input.value = value; await input.dispatch("input"); };
  const set = async (a, b) => { await edit(start, a); await edit(end, b); };
  const selected = () => structuredClone(h.api.learningRange());
  const sends = () => structuredClone(h.sentMessages.filter(m=>m.type === "start-current-task"));
  const mark = which => field("useCurrentPositionAsRange" + which).dispatch("click");
  return { ...h, field, start, end, mode, edit, set, selected, sends, mark,
    summary:field("learningRangeSummary"), status:field("learningRangeStatus") };
}

test("timecodes, full-width punctuation and decimal seconds map to the same numeric bounds", async () => {
  const h = await setup();
  for (const [a,b,start,end] of [
    ["01:05","01:21",65,81], [" 1:05.25 ", "１：０２：０３．５",65.25,3723.5],
    ["00:00:00","61:08",0,3668], ["", "2:18",0,138], ["01:10", "",70,7200],
    [".125","5.75",0.125,5.75], ["65", "01:26.5",65,86.5]
  ]) {
    await h.set(a,b);
    assert.deepEqual(h.selected(),{start,end});
    assert.equal(h.status.textContent,"");
  }
  assert.match(h.summary.textContent,/01:05.*01:26\.5/);
  assert.equal(await h.api.sendToClient(),true);
  assert.deepEqual(h.sends()[0].learning_range,{start:65,end:86.5});
});

test("invalid or ambiguous bounds never prompt for a permission or start a task", async () => {
  const h = await setup({ permissions:{ granted:false, requestResult:true } });
  const count = h.sentMessages.length;
  for (const [a,b] of [
    [" "," "], ["-3","4"], ["1e1","30"], ["01:60","90"], ["65:00","1:62:30"],
    ["1:2","3:00"], ["1:02:03:04",""], ["1.2.3","4"], ["05:40","05:40"],
    ["abc","12"], ["1:00","3:00:00"], ["0x15",""],["1:20", "1:00"],["0","."]]) {
    await h.set(a,b);
    assert.equal(await h.api.sendToClient(),false, a+" to "+b);
    assert.ok(h.status.textContent);
    assert.equal(h.field("learningRangeOptions").open,true);
  }
  assert.equal(h.sentMessages.length,count);
  assert.equal(h.permissionRequests.length,0);
  await h.set("01:00","01:10");
  assert.equal(h.start.getAttribute("aria-invalid"),"false");
  assert.equal(h.end.getAttribute("aria-invalid"),"false");
  assert.equal(h.status.textContent,"");
});

test("both marks read a fresh player position and preserve an existing valid selection on failure", async () => {
  const h = await setup({contexts:[lesson(),lesson(0),lesson(71.125),lesson(71.125),lesson(null),lesson(8000)]});
  await h.mark("Start");
  assert.equal(h.mode.value,"custom");
  assert.equal(h.start.value,"0");
  await h.mark("End");
  assert.deepEqual(h.selected(),{start:0,end:71.125});
  await h.edit(h.start,"01:05.5");
  for (const side of ["Start","Start","End"]) {
    await h.mark(side);
    assert.ok(h.status.textContent);
    assert.deepEqual(h.selected(),{start:65.5,end:71.125});
  }
  assert.equal(h.sends().length,0);
});

test("an in-flight mark cannot race a whole-video submission or replace a later edit", async () => {
  let resolve;
  const gate = new Promise(done => {resolve=done;});
  const h = await setup({contexts:[lesson(),()=>gate]});
  const marking = h.mark("Start");
  assert.equal(h.field("sendButton").disabled,true);
  const attempt = h.api.sendToClient();
  await h.set("00:09","00:47");
  assert.equal(h.field("sendButton").disabled,false);
  resolve(lesson(30));
  await marking;
  assert.equal(await attempt,false);
  assert.deepEqual(h.selected(),{start:9,end:47});
  assert.equal(h.sends().length,0);
});

test("a part switch while marking resets the clip without sending either source", async () => {
  const h=await setup({contexts:[lesson(),lesson(50,7200,2)]});
  await h.set("00:09","01:20");
  await h.mark("Start");
  assert.deepEqual(h.selected(),{});
  assert.equal(h.start.value,"");
  assert.equal(h.end.value,"");
  assert.equal(h.sends().length,0);
});

test("a retry after losing an acknowledgement resubmits the same clip and handoff id", async () => {
  const h=await setup({contexts:[lesson(),lesson(80),lesson(84.127),lesson(200)],
    starts:[new Error("interrupted"),{task_id:"abc123def456"}]});
  h.mode.value="current5";
  await h.mode.dispatch("change");
  assert.equal(await h.api.sendToClient(),false);
  assert.equal(h.mode.value,"custom");
  assert.equal(await h.api.sendToClient(),true);
  const [first,second]=h.sends();
  assert.deepEqual(first.learning_range,{start:84.127,end:384.127});
  assert.deepEqual(first.learning_range,second.learning_range);
  assert.equal(first.handoffId,second.handoffId);
});
