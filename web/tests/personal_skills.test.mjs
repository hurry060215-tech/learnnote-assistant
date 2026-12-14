import assert from "node:assert/strict";
import { test } from "node:test";
import { parseSkillMarkdown, savedSkills, savePersonalSkill, skillMarkdown } from "../personal-skills.js";
import { createDraftStore } from "../desk-drafts.js";

function localStore() {
  const values = new Map();
  return {
    get length() { return values.size; },
    key: index => [...values.keys()][index],
    getItem: key => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: key => values.delete(key),
  };
}

const quiz = {
  slug: "check-my-notes", id: "study.quiz",
  name: '复习 "算法" 的步骤', example: "对照课堂例子。\n\n哪些步骤有前置条件？",
};

test("portable prompts keep unicode and newlines, and an old tab cannot overwrite a newer skill", () => {
  const markdown = skillMarkdown(quiz);
  assert.deepEqual(parseSkillMarkdown("\uFEFF" + markdown.replaceAll("\n", "\r\n")), quiz);
  const storage = localStore();
  savePersonalSkill(storage, quiz);
  const [first] = savedSkills(storage);
  savePersonalSkill(storage, { ...quiz, name: "新问题" }, first.saved);
  assert.throws(() => savePersonalSkill(storage, quiz, first.saved), /其他窗口/);
  assert.equal(savedSkills(storage)[0].name, "新问题");
});

test("personal skill files are data only and do not select tools or hidden scopes", () => {
  const file = skillMarkdown(quiz);
  for (const invalid of [
    file.replace("study.quiz", "shell.run"), file.replace("study.quiz", "product.status"),
    file.replace("metadata:", "allowed-tools: Write"), file.replace("check-my-notes", "../foreign"),
    file.replace("metadata:", "name: override"), file.replace(quiz.example, "a".repeat(1001)),
  ]) assert.throws(() => parseSkillMarkdown(invalid));
  assert.equal(parseSkillMarkdown("---\nname: example\ndescription: 复盘\n---\n\n解释重点").id, "note.qa");
});

test("assistant restores the requested skill only with its unsent, source-scoped text", () => {
  const storage = localStore();
  storage.setItem("learnnote.assistant.drafts", JSON.stringify({global: {text:"旧草稿"}}));
  const drafts = createDraftStore(storage);
  assert.equal(drafts.skill("global"), "auto");
  drafts.set("task:demo", quiz.example, quiz.id);
  assert.equal(createDraftStore(storage).skill("task:demo"), quiz.id);
  assert.equal(drafts.skill("material:demo"), "auto");
  drafts.set("task:demo", "", quiz.id);
  assert.equal(createDraftStore(storage).skill("task:demo"), "auto");
});
