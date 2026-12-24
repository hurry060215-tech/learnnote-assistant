// Run after the first successful save on the product fixture. Keep the real
// dashboard, question router and annotation API, with deterministic replies.
const assert = require("node:assert/strict");

module.exports = async function checkSupplements(p, out) {
  const input = p.locator("#aiQuestion");
  const action = p.locator(".assistant-turn:last-child .save-ai-note");
  const dialog = p.locator("dialog.answer-excerpt");
  const editor = dialog.locator("textarea");
  const submit = dialog.locator('button[type="submit"]');
  const longAnswer = "保留开头。\n\n" + "温差取决于测量对象。\n\n".repeat(680) + "保留结尾。";
  const excerpt = "自己的理解。先确定测量对象，再比较温度。";
  const first = "这段记录能证明什么？";
  const second = "请梳理这篇资料里的观察。";
  let replies = 0;
  const writes = [];
  const ask = "**/api/library/materials/*/ask";
  const save = "**/api/personal/material/*";
  const reply = route => {
    replies++;
    return route.fulfill({ json: replies === 1
      ? { source: "llm", answer: "现有证据不足，暂时无法回答这个问题。", citations: [] }
      : { source: "local-extractive", warning: "missing_api_key", answer: longAnswer, citations: [] } });
  };
  const record = route => {
    if (route.request().method() !== "POST") return route.continue();
    writes.push(route.request().postDataJSON().text);
    if (writes.length === 1)
      return route.fulfill({ status: 409, json: { detail: { message: "未能保存，请重试。" } } });
    return route.continue();
  };
  await p.route(ask, reply);
  await p.route(save, record);
  try {
    await p.locator("#askThisSource").click();
    await input.fill(first);
    await p.locator("#aiSend").click();
    await action.filter({ hasText: "修改问题再问" }).waitFor();
    await input.fill("保留未发送的输入");
    await action.click();
    assert.equal(await input.inputValue(), "保留未发送的输入");
    await input.fill("");
    await action.click();
    assert.equal(await input.inputValue(), first);
    assert(await input.evaluate(e => e === document.activeElement));
    assert.equal(replies, 1);
    assert.deepEqual(writes, []);
    await input.fill(second);
    await p.locator("#aiSend").click();
    await action.filter({ hasText: "摘录为我的补充" }).waitFor();
    assert.equal(replies, 2);
    assert.match(await p.locator(".assistant-turn").last().innerText(), /本机原文摘录/);
    await action.click();
    assert.equal(await editor.inputValue(), "问题：" + second + "\n\n" + longAnswer);
    assert(await submit.isDisabled());
    await editor.press("Escape");
    assert(await action.evaluate(e => e === document.activeElement));
    await action.click();
    await dialog.getByText("取消", { exact: true }).click();
    assert.deepEqual(writes, []);
    for (const theme of ["light", "dark"]) {
      await p.setViewportSize({ width: 1440, height: 960 });
      if (await p.locator("body").evaluate(el => el.classList.contains("dark")) !== (theme === "dark")) {
        await p.locator("#theme").click();
        await p.waitForFunction(() => document.body.classList.contains("dark"));
      }
      for (const [width, height] of [[1440, 960], [390, 844], [195, 422]]) {
        await p.setViewportSize({ width, height });
        await action.click();
        assert(await dialog.evaluate(e => e.scrollWidth <= e.clientWidth + 1 && e.getBoundingClientRect().right <= innerWidth + 1));
        assert.equal(await editor.evaluate(el => el.scrollTop), 0);
        await p.screenshot({ path: out + "/answer-excerpt-" + theme + "-" + width + ".png", animations: "disabled" });
        await editor.press("Escape");
      }
    }
    await action.click();
    await p.setViewportSize({ width: 390, height: 844 });
    await editor.fill("  ");
    assert(await submit.isDisabled());
    await editor.fill(excerpt);
    await submit.click();
    await dialog.locator('[role="alert"]:not(:empty)').waitFor();
    assert.equal(await editor.inputValue(), excerpt);
    assert(await submit.isEnabled());
    await editor.press("Control+Enter");
    await dialog.waitFor({ state: "hidden" });
    await action.filter({ hasText: "已保存为补充" }).waitFor();
    assert.deepEqual(writes, [excerpt, excerpt]);
    await p.waitForFunction(text => document.querySelector("#annotationList").textContent.includes(text), excerpt);
    assert(!(await p.locator("#annotationList").textContent()).includes("现有证据不足"));
    return { revisedQuestion: true, protectedDraft: true, noTruncation: true, retry: true };
  } finally {
    await p.unroute(ask, reply);
    await p.unroute(save, record);
  }
};
