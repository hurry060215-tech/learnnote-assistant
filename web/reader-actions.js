// Work only with a selection inside the current, saved reader. Never send on selection.
export function installReaderActions({ state, ask, notice }) {
  const article = document.getElementById("document");
  const bar = document.createElement("div");
  bar.className = "passage-actions";
  bar.setAttribute("role", "group");
  bar.setAttribute("aria-label", "选中文字");
  bar.hidden = true;
  bar.innerHTML = '<button type="button">问这一段</button><button type="button">写补充</button>';
  document.body.append(bar);
  const [question, annotate] = bar.children;
  let current;
  function close() {
    current = null;
    bar.hidden = true;
  }
  function selection() {
    const selected = window.getSelection();
    if (state.editing || !state.selected || article.hidden || !selected?.rangeCount || selected.isCollapsed) return;
    const range = selected.getRangeAt(0);
    if (!article.contains(range.commonAncestorContainer)) return;
    const text = selected.toString().trim();
    if (!text || !range.getClientRects().length) return;
    return { text, raw: range.toString(), range, revision: state.revision, epoch: state.epoch };
  }
  function update() {
    if (bar.contains(document.activeElement) || document.querySelector("dialog[open]")) return;
    current = selection();
    if (!current) return close();
    const rect = current.range.getBoundingClientRect();
    const top = document.getElementById("readerStrip").getBoundingClientRect().bottom;
    if (rect.bottom <= top || rect.top >= innerHeight) return close();
    question.textContent = state.selected.kind === "material" ? "查找原文" : "问这一段";
    bar.hidden = false;
    const { width, height } = bar.getBoundingClientRect();
    const left = Math.min(innerWidth - width - 8, (rect.left + rect.right - width) / 2);
    bar.style.left = Math.max(8, left) + "px";
    const preferred = rect.top >= top + height + 10 ? rect.top - height - 8 : rect.bottom + 8;
    bar.style.top = Math.min(innerHeight - height - 8, preferred) + "px";
  }
  function take() {
    const saved = current;
    close();
    if (!saved || state.editing || state.epoch !== saved.epoch || saved.revision !== state.revision ||
        !article.contains(saved.range.commonAncestorContainer) || saved.range.toString() !== saved.raw) return;
    if (saved.text.length > 1000) {
      notice("请缩短到 1,000 字以内再试。");
      return;
    }
    return saved;
  }
  bar.onmousedown = event => event.preventDefault();
  question.onclick = () => {
    const saved = take();
    if (saved) ask(saved.text);
  };
  annotate.onclick = () => {
    const saved = take();
    if (!saved) return;
    if (state.annotationEditingId || state.annotationSaving ||
        (state.annotationQuote && state.annotationQuote !== saved.text)) {
      notice("请先处理正在编辑的补充，再引用另一段。");
      return;
    }
    const selected = window.getSelection();
    selected.removeAllRanges();
    selected.addRange(saved.range);
    document.getElementById("captureAnnotationQuote").click();
    document.getElementById("annotationText").focus();
  };
  document.addEventListener("selectionchange", update);
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && current) close();
    if (event.key === "Tab" && current && !event.shiftKey && !bar.contains(event.target) &&
        (article.contains(event.target) || event.target === document.body)) {
      event.preventDefault();
      question.focus();
    }
  });
  bar.onfocusout = event => { if (!bar.contains(event.relatedTarget)) close(); };
  window.addEventListener("learnnote:selection", close);
  window.addEventListener("learnnote:document", close);
  window.addEventListener("resize", close);
  window.addEventListener("scroll", close, { passive: true });
}

export function renderAnswer(target, markdown, skillId, render) {
  const split = skillId === "study.quiz" && /^#{1,4}[ \t]+参考答案[ \t]*[：:]?[ \t]*\r?$/m.exec(markdown);
  if (!split || !split.index || !markdown.slice(split.index + split[0].length).trim()) {
    target.innerHTML = render(markdown);
    return;
  }
  target.innerHTML = render(markdown.slice(0, split.index));
  const reveal = document.createElement("details");
  const summary = document.createElement("summary");
  summary.textContent = "查看参考答案与出处";
  const answers = document.createElement("div");
  answers.innerHTML = render(markdown.slice(split.index + split[0].length));
  reveal.append(summary, answers);
  target.append(reveal);
}
