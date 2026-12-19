import assert from "node:assert/strict";
import fs from "node:fs";
import test from "node:test";

const moduleFrom = name => import("data:text/javascript;base64," + fs.readFileSync(new URL("../" + name, import.meta.url)).toString("base64"));
const { indexPassages, findPassages } = await moduleFrom("reader-find.js");
const { editorOffset } = await moduleFrom("desk-note-controls.js");
const { pastedFilename } = await moduleFrom("paste-material.js");

test("find literals with punctuation, source formatting, emoji and repeated hits", () => {
  const nodes = ["🧭两台温度计放在", "同样", "高度", "测量 C++ (1.0) [a]?", "测量 C++ (1.0) [a]?"].map(data => ({data}));
  const index = indexPassages(nodes.map((node, i) => ({node, group:i<3 ? 0 : i})));
  const [a,b] = findPassages(index.text,"计放在同样高度")[0];
  assert.deepEqual(index.point(a,false), [nodes[0], nodes[0].data.indexOf("计")]);
  assert.deepEqual(index.point(b,true), [nodes[2], 2]);
  const [second, end] = findPassages(index.text,"同样")[0];
  assert.deepEqual(index.point(second,false), [nodes[1],0]);
  assert.deepEqual(index.point(end,true), [nodes[1],2]);
  assert.equal(findPassages(index.text, "c++ (1.0) [a]?").length,2);
  assert.equal(findPassages(index.text, "高度测量").length,0);
  assert.equal(findPassages(index.text, "高度  测量").length,1);
  assert.deepEqual(findPassages(index.text, "  \n   "),[]);
  assert.deepEqual(findPassages("🧭 + a.*?$[()]\\", "a.*?$[()]\\"), [[5,15]]);
});

test("large notes can navigate beyond the highlight painting limit", () => {
  const text = "笔记\n".repeat(4000);
  const hits = findPassages(text, "笔记");
  assert.equal(hits.length, 4000);
  assert.equal(text.slice(...hits.at(-1)), "笔记");
});

test("editor offsets account for astral characters and CRLF in saved markdown", () => {
  const text = "🪴 温度\r\n\r\n第二节";
  const original = text.slice(0,text.indexOf("第"));
  const normalized = text.replaceAll("\r\n","\n");
  assert.equal(editorOffset(text, Array.from(original).length), normalized.indexOf("第"));
  assert.equal(editorOffset(text,0),0);
});

test("pasted text gets a bounded Markdown filename without rewriting the body", () => {
  assert.equal(pastedFilename("", "\n# 一节课\n\n正文"), "一节课.md");
  assert.equal(pastedFilename("记录.md","body"),"记录.md");
  assert.equal(pastedFilename("con.txt", "body"), "_con.md");
  assert(!/[\\/:*?"<>|]/.test(pastedFilename("读书/札记 | 速写", "")));
  assert.equal(pastedFilename("🧭".repeat(90), ""), "🧭".repeat(72) + ".md");
  assert.equal(pastedFilename("", "  "), "文字资料.md");
});
