// The library search owns only its open dialog and a possible return from one
// source. No query, excerpt or passage is sent to the assistant or persisted.
export function passageMatches(hit, text) {
  const { excerpt, matched_text: word, excerpt_start: start, match_start: index } = hit || {};
  return typeof text === "string" && typeof excerpt === "string" && excerpt.length > 0 &&
    typeof word === "string" && word.length > 0 &&
    Number.isSafeInteger(start) && start >= 0 && Number.isSafeInteger(index) && index >= 0 &&
    text.slice(start, start + excerpt.length) === excerpt && excerpt.slice(index, index + word.length) === word;
}

export function samePassage(hit, evidence) {
  if (!hit?.source_id || hit.evidence_id !== evidence?.evidence_id || !passageMatches(hit, evidence?.text)) return false;
  const meta = evidence.metadata || {};
  if (meta.source_revision && hit.revision !== meta.source_revision) return false;
  if (hit.source_kind === "material") {
    return !evidence.task_id && meta.kind === "material" && meta.material_id === hit.source_id;
  }
  return hit.source_kind === "task" && meta.kind === "transcript" && !meta.material_id &&
    hit.source_id === evidence.task_id && hit.start === meta.start && hit.end === meta.end;
}

export function cueMatches(hit, cue) {
  return cue && hit.start === cue.start && hit.end === cue.end && passageMatches(hit, cue.text);
}

function showMatch(parent, text, offset, word) {
  const mark = document.createElement("mark");
  mark.textContent = word;
  parent.append(document.createTextNode(text.slice(0, offset)), mark, document.createTextNode(text.slice(offset + word.length)));
}

// Keep the timestamp node, the original cue and its accessible name intact.
// Virtualized rows are re-created as the user scrolls.
export function markCue(button, hit) {
  const node = button?.lastChild;
  if (node?.nodeType !== 3 || !passageMatches(hit, node.data)) return;
  const text = node.data;
  node.remove();
  showMatch(button, text, hit.excerpt_start + hit.match_start, hit.matched_text);
}

function sourceLabel(hit, timestamp) {
  if (hit.source_kind === "task") return "字幕 · " + timestamp(hit.start);
  const where = String(hit.locator || "").replace(/^section (\d+)\b/i, "第 $1 段").replace(/^page (\d+)\b/i, "第 $1 页");
  return where ? "资料 · " + where : "资料原文";
}

export function installPassageSearch({ state, api, timestamp, openItem, closeSource, openSource }) {
  const $ = id => document.getElementById(id);
  const dialog = $("passageDialog"), input = $("passageQuery"), scope = $("passageScope");
  const results = $("passageResults"), status = $("passageStatus"), back = $("backToPassages");
  const submit = $("passageSubmit"), more = $("passageMore");
  const hint = "查找已导入的文档原文和视频字幕，不调用模型。";
  let request, before, origin, savedScroll = 0;
  const seen = new Set();
  function cancel() {
    request?.abort();
    request = null;
    submit.disabled = !input.value.trim();
    more.disabled = false;
    dialog.removeAttribute("aria-busy");
  }
  function reset() {
    cancel();
    results.replaceChildren();
    seen.clear();
    before = null;
    more.hidden = true;
    status.textContent = hint;
  }
  function begin() {
    cancel();
    request = new AbortController();
    dialog.setAttribute("aria-busy", "true");
    more.disabled = submit.disabled = true;
    return request.signal;
  }
  function launch(term = "", auto = false) {
    if (document.querySelector("dialog[open]")) return;
    const selected = term.trim();
    input.value = selected.length <= input.maxLength ? selected : "";
    scope.value = "all";
    back.hidden = true;
    reset();
    dialog.showModal();
    dialog.scrollTop = 0;
    input.focus(); input.select();
    if (auto && input.value) search();
  }
  function summary() {
    status.textContent = seen.size
      ? (before ? "已显示 " : "找到 ") + seen.size + " 段原文"
      : "没有找到这段原话。请缩短关键词，或切换搜索范围。";
  }
  async function follow(hit, trigger) {
    if (request) return;
    const epoch = state.epoch, signal = begin();
    status.textContent = "正在核对出处…";
    try {
      const kind = hit.source_kind, id = hit.source_id;
      const path = (kind === "material" ? "/api/library/materials/" : "/api/tasks/") + encodeURIComponent(id);
      const [current, detail] = await Promise.all([
        api("/api/knowledge/evidence/" + encodeURIComponent(hit.evidence_id), { signal }), api(path, { signal }),
      ]);
      if (signal.aborted || !dialog.open || epoch !== state.epoch) return;
      const record = detail[kind];
      if (!samePassage(hit, current.evidence) || (record?.material_id || record?.id) !== id ||
          (kind === "material" && !record.evidence_ids?.includes(hit.evidence_id))) {
        throw new Error("这段原文已变化，请重新搜索。");
      }
      if (state.selected?.kind !== kind || state.selected.id !== id || state.editing) {
        // openItem owns the user's unsaved edit confirmation.
        const opened = await openItem({ ...record, kind, id }, { openMedia: false });
        if (!opened) return summary();
      }
      if (signal.aborted || !dialog.open || state.selected?.id !== id || state.selected.kind !== kind) return;
      if (document.body.classList.contains("menu-open")) $("menu").click();
      if (!$("assistantPanel").hidden && (innerWidth <= 1100 || document.body.classList.contains("assistant-full"))) {
        $("closeAssistant").click();
      }
      closeSource();
      origin = trigger;
      savedScroll = results.scrollTop;
      summary();
      back.hidden = false;
      dialog.close();
      await openSource(hit.start, state.selected, { evidenceId: hit.evidence_id, citation: hit, passage: hit });
      if (!back.hidden && !$("sourcePanel").hidden) {
        $("sourcePanel").scrollIntoView({ block: "start", behavior: "instant" });
        back.focus({ preventScroll: true });
      }
    } catch (error) {
      if (signal.aborted || !dialog.open) return;
      status.textContent = error.status === 404 ? "原文已移除，请重新搜索。"
        : error instanceof TypeError ? "暂时无法打开原文，请检查本机连接后重试。" : error.message;
    } finally {
      if (!signal.aborted) cancel();
    }
  }
  function result(hit) {
    const button = document.createElement("button");
    const heading = document.createElement("strong"), label = document.createElement("span"), text = document.createElement("span");
    button.type = "button";
    heading.textContent = hit.title || "未命名笔记";
    label.textContent = sourceLabel(hit, timestamp);
    if (hit.prefix_omitted) text.append("…");
    showMatch(text, hit.excerpt, hit.match_start, hit.matched_text);
    if (hit.suffix_omitted) text.append("…");
    button.append(heading, label, text);
    button.onclick = () => follow(hit, button);
    return button;
  }
  async function search(append = false) {
    const query = input.value.trim();
    if (!query || (append && !before)) return;
    if (!append) reset();
    const signal = begin();
    status.textContent = "正在搜索本机资料…";
    try {
      const data = await api("/api/library/passages/search", {
        method: "POST", body: JSON.stringify({query, scope: scope.value, before}), signal,
      });
      if (signal.aborted || !dialog.open) return;
      let first;
      for (const hit of data.results) {
        if (seen.has(hit.evidence_id)) continue;
        seen.add(hit.evidence_id);
        const button = result(hit);
        results.append(button);
        first ||= button;
      }
      before = data.next_before;
      more.hidden = !before;
      summary();
      if (append && first) first.focus();
    } catch (error) {
      if (!signal.aborted) status.textContent = error instanceof TypeError
        ? "与本机的连接中断了。恢复后重新搜索。" : error.message;
    } finally {
      if (!signal.aborted) cancel();
    }
  }
  $("findPassages").onclick = () => launch($("search").value, true);
  $("passageForm").onsubmit = event => { event.preventDefault(); search(); };
  more.onclick = () => search(true);
  scope.onchange = () => input.value.trim() ? search() : reset();
  input.addEventListener("input", reset);
  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    cancel();
    if (back.hidden) { input.value = ""; reset(); }
  });
  back.onclick = () => {
    if (!origin?.isConnected || dialog.open) return;
    dialog.showModal();
    closeSource();
    results.scrollTop = savedScroll;
    origin.focus({ preventScroll: true });
  };
  dialog.addEventListener("keydown", e => {
    if (e.isComposing || e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === "Escape") e.stopPropagation();
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const next = e.target === input && e.key === "ArrowDown" ? results.firstElementChild
      : results.contains(e.target) ? (e.key === "ArrowDown" ? e.target.nextElementSibling : e.target.previousElementSibling || input) : null;
    if (next) { e.preventDefault(); next.focus(); }
  });
  document.addEventListener("keydown", e => {
    if (e.defaultPrevented || e.isComposing || e.altKey || !e.shiftKey || !(e.ctrlKey || e.metaKey) ||
        e.key.toLowerCase() !== "f" || document.querySelector("dialog[open]")) return;
    e.preventDefault();
    const selection = window.getSelection();
    const text = selection?.rangeCount && $("document").contains(selection.getRangeAt(0).commonAncestorContainer)
      ? selection.toString() : "";
    launch(text || $("search").value);
  });
}
