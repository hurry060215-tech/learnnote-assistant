// Keep unsuccessful replies in conversation history and never cut a saved
// answer to fit. The local annotation API counts Unicode code points.
const limit = 8000;
const size = (text) => Array.from(text).length;
const blocked = new Set(["failed", "needs_configuration", "needs_source", "cancelled", "stopped"]);
const warnings = new Map([
  ["missing_api_key", "本次使用本机原文摘录。配置文字模型后可以继续追问。"],
  ["llm_qa_failed", "文字模型没有完成回答，已改用本机原文摘录。"],
  ["trusted_transcript_missing", ""], // The answer already explains the missing transcript.
]);

export function answerWarning(result) {
  const value = String(result.warning || "").trim();
  return warnings.get(value) ?? value;
}

export function supplementAction(question, result) {
  const answer = String(result.answer || "").trim();
  if (!answer || blocked.has(result.execution?.state)) return null;
  // Older conversations stored the model's standard abstention as plain
  // text. Restrict the fallback to a leading refusal, never a quoted phrase.
  if (result.source === "insufficient-evidence" ||
      /^(?:现有证据不足(?:[。，,：:！!\s]|$)|现有笔记、字幕和画面索引中没有找到与这个问题相关的内容)/u.test(answer)) {
    return { kind: "revise", label: "修改问题再问" };
  }
  const text = "问题：" + question + "\n\n" + answer;
  if (size(text) > limit) return { kind: "edit", label: "摘录为我的补充", text };
  return { kind: "save", label: "保存为我的补充", text };
}

export function editLongReply(original, save) {
  const dialog = document.createElement("dialog");
  dialog.className = "answer-excerpt";
  dialog.setAttribute("aria-labelledby", "excerpt-title");
  dialog.innerHTML = '<form><header><h2 id="excerpt-title">摘录回答</h2></header>' +
    '<label for="excerpt-text">保留想写进笔记的部分，原回答不变。</label>' +
    '<textarea id="excerpt-text" aria-describedby="excerpt-size" rows="7"></textarea>' +
    '<output id="excerpt-size" for="excerpt-text"></output><p role="alert"></p>' +
    '<footer><button type="button">取消</button><button type="submit" class="primary">保存补充</button></footer></form>';
  const form = dialog.querySelector("form");
  const input = form.querySelector("textarea");
  const cancel = form.querySelector('button[type="button"]');
  const submit = form.querySelector('button[type="submit"]');
  const error = form.querySelector('[role="alert"]');
  input.value = original;
  let pending = false;
  function update() {
    const length = size(input.value);
    form.querySelector("output").textContent = "已写 " + length + " 字，最多 " + limit + " 字";
    submit.disabled = pending || length > limit || !input.value.trim();
    input.readOnly = cancel.disabled = pending;
  }
  input.oninput = () => { error.textContent = ""; update(); };
  cancel.onclick = () => dialog.close();
  dialog.oncancel = event => { if (pending) event.preventDefault(); };
  dialog.onclose = () => dialog.remove();
  form.onsubmit = async event => {
    event.preventDefault();
    update();
    if (submit.disabled) return;
    pending = true;
    update();
    try {
      await save(input.value);
      dialog.close();
    } catch (err) {
      error.textContent = err.message || "未能保存，请重试。";
      pending = false;
      update();
    }
  };
  input.onkeydown = event => {
    if (!event.isComposing && event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      form.requestSubmit();
    }
  };
  update();
  document.body.append(dialog);
  dialog.showModal();
  input.focus();
  input.setSelectionRange(0, 0);
  input.scrollTop = 0;
}
