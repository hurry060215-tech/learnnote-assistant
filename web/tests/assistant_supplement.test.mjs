import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const src = readFileSync(new URL("../assistant-supplement.js", import.meta.url));
const { answerWarning, supplementAction } = await import("data:text/javascript;base64," + src.toString("base64"));

test("the assistant distinguishes a known abstention from an answer quoting it", () => {
  for (const reply of [
    { source: "insufficient-evidence", answer: "还没有字幕。" },
    { source: "llm", answer: "  现有证据不足，暂时无法回答这个问题。" },
    { source: "local-extractive", answer: "现有笔记、字幕和画面索引中没有找到与这个问题相关的内容。" },
  ]) assert.deepEqual(supplementAction("问题", reply), { kind: "revise", label: "修改问题再问" });
  for (const state of ["failed", "needs_source", "needs_configuration", "cancelled", "stopped"])
    assert.equal(supplementAction("问题", { answer: "提示", execution: { state } }), null);
  assert.equal(supplementAction("问题", { message: "提示" }), null);
  const answer = "这里的「现有证据不足」指只定位到了相关段落。";
  assert.equal(supplementAction("解释一下", { answer }).text, "问题：解释一下\n\n" + answer);
});

test("an overlong supplement keeps the entire answer for editing, including astral characters", () => {
  const answer = "📗".repeat(7994);
  const exact = supplementAction("Q", { answer });
  assert.equal(exact.kind, "save");
  assert.equal(Array.from(exact.text).length, 8000);
  const long = supplementAction("Q", { answer: answer + "末" });
  assert.equal(long.kind, "edit");
  assert.equal(long.text, exact.text + "末");
});

test("give a readable cause once when a local excerpt replaces the model reply", () => {
  assert.equal(answerWarning({ warning: "trusted_transcript_missing" }), "");
  assert.match(answerWarning({ warning: "llm_qa_failed" }), /没有完成回答/);
  assert.match(answerWarning({ warning: "missing_api_key" }), /原文摘录/);
  assert.equal(answerWarning({ warning: "保留原说明" }), "保留原说明");
});
