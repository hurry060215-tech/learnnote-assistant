// Import only what the learner explicitly pastes. No clipboard reads and no
// storage outside the open form until they choose to save the document.
export function pastedFilename(title, text) {
  const fallback = text.trimStart().slice(0, 300).split(/\r?\n/, 1)[0].replace(/^#{1,6}\s+/, "");
  const base = (title.trim() || fallback).replace(/\.(?:md|markdown|txt)$/i, "")
    .replace(/[<>:"/\\|?*\u0000-\u001f]/g, " ").replace(/\s+/g, " ").trim();
  const name = Array.from(base).slice(0, 72).join("").replace(/[. ]+$/g, "") || "文字资料";
  return (/^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(name) ? "_" : "") + name + ".md";
}

export function installPasteMaterial({ state, importDocument, notice }) {
  const $ = id => document.getElementById(id);
  const dialog = $("pasteMaterialDialog"), form = $("pasteMaterialForm");
  const trigger = $("homePaste"), field = $("pasteBody"), title = $("pasteTitle");
  const save = $("savePaste"), clear = $("clearPaste"), status = $("pasteStatus");
  let busy = false;
  const hasInput = () => Boolean(title.value || field.value);
  function sync() {
    const pending = hasInput();
    save.disabled = busy || !field.value.trim();
    clear.disabled = busy || !pending;
    field.readOnly = title.readOnly = busy;
    trigger.disabled = busy;
    trigger.lastChild.textContent = pending ? "继续编辑文字" : "粘贴文字";
    trigger.title = pending ? "未保存的文字保留在当前窗口" : "粘贴纯文本或 Markdown";
    $("pasteLength").textContent = field.value ? field.value.length.toLocaleString() + " 字符" : "";
  }
  trigger.onclick = () => {
    dialog.showModal();
    field.focus();
  };
  form.oninput = () => { status.textContent = ""; sync(); };
  form.onkeydown = event => {
    if (!event.isComposing && (event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      if (!save.disabled) form.requestSubmit(save);
    }
  };
  clear.onclick = () => {
    if (!busy && confirm("清空这次输入的标题和正文？")) {
      form.reset();
      status.textContent = "";
      sync();
      field.focus();
    }
  };
  form.onsubmit = async event => {
    event.preventDefault();
    if (busy || !field.value.trim()) return;
    busy = true;
    sync();
    status.textContent = "正在保存到资料库…";
    try {
      const file = new File([field.value], pastedFilename(title.value, field.value), { type: "text/markdown" });
      await importDocument(file, dialog, state.epoch);
      form.reset();
      status.textContent = "";
    } catch (error) {
      status.textContent = error instanceof TypeError
        ? "暂时无法连接工作台。文字已保留，恢复连接后请重试。"
        : error.message || "未能保存，文字已保留。";
      if (!dialog.open) notice("文字尚未保存，回到首页可继续编辑。");
    } finally {
      busy = false;
      sync();
    }
  };
  window.addEventListener("beforeunload", event => {
    if (!hasInput()) return;
    event.preventDefault();
    event.returnValue = "";
  });
  sync();
}
