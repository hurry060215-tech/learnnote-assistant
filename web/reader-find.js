// Keep matches out of the saved Markdown and DOM. Selection anchors, evidence
// links and timestamp handlers stay intact when the reader moves between hits.
const block = "p,li,h1,h2,h3,h4,h5,h6,td,th,pre,blockquote,figcaption";
const exclude = "[hidden],[aria-hidden=true],script,style,.encoding-provenance-note,[role=status]";
const hit = "learnnote-active-match", others = "learnnote-note-match";

export function findPassages(text, query) {
  const words = query.trim().split(/\s+/u);
  if (!words[0]) return [];
  const literal = words.map(word => word.replace(/[.*+?^{}$()|[\]\\]/g, "\\$&")).join("\\s+");
  const matches = [], pattern = new RegExp(literal, "giu");
  for (let match; (match = pattern.exec(text));) matches.push([match.index, pattern.lastIndex]);
  return matches;
}

export function indexPassages(parts) {
  let text = "", previous;
  const spans = [];
  for (const { node, group } of parts) {
    if (!node.data.length) continue;
    if (spans.length && previous !== group) text += "\n";
    spans.push({ node, start: text.length });
    text += node.data;
    previous = group;
  }
  // DOM Range endpoints and RegExp offsets both use UTF-16 code units.
  function point(index, end) {
    let lo = 0, hi = spans.length;
    const char = end ? index - 1 : index;
    while (hi - lo > 1) {
      const mid = (lo + hi) >>> 1;
      if (spans[mid].start <= char) lo = mid;
      else hi = mid;
    }
    return [spans[lo].node, index - spans[lo].start];
  }
  return { text, point };
}

function readerIndex(article) {
  const walker = document.createTreeWalker(article, NodeFilter.SHOW_TEXT);
  const parts = [];
  for (let node; (node = walker.nextNode());) {
    const owner = node.parentElement;
    if (owner.closest(exclude) || (owner === article && !node.data.trim())) continue;
    const folded = owner.closest("details:not([open])");
    if (folded && !folded.querySelector("summary")?.contains(node)) continue;
    parts.push({ node, group: owner.closest(block) || article });
  }
  return indexPassages(parts);
}

export function installReaderFind({ state, notice }) {
  const $ = id => document.getElementById(id);
  const article = $("document"), strip = $("readerStrip");
  const launch = $("findInNote"), panel = $("readerFind"), field = $("findText");
  const counter = $("findCount"), prev = $("findPrevious"), next = $("findNext");
  const marks = window.CSS?.highlights;
  const canHighlight = marks && typeof Highlight === "function";
  const available = () => Boolean(state.selected && state.edition && !state.editing && !article.hidden);
  let index, matches = [], current = 0, fallback, timer, returnButton, returnY = 0;
  strip.prepend(panel);
  function clear() {
    marks?.delete(hit);
    marks?.delete(others);
    fallback?.classList.remove("reader-match");
    fallback = null;
  }
  function close(restore = false) {
    clearTimeout(timer);
    clear();
    strip.classList.remove("finding");
    panel.hidden = true;
    launch.setAttribute("aria-expanded", "false");
    counter.textContent = field.value = "";
    index = null;
    matches = [];
    if (restore) {
      if (returnButton?.isConnected) returnButton.focus();
      else launch.focus({ preventScroll: true });
    }
    returnButton = null;
  }
  const rangeFor = ([from, to]) => {
    const range = document.createRange();
    range.setStart(...index.point(from, false));
    range.setEnd(...index.point(to, true));
    return range;
  };
  function reveal() {
    const range = rangeFor(matches[current]);
    if (canHighlight) {
      const active = new Highlight(range);
      active.priority = 1;
      marks.set(hit, active);
    } else {
      fallback?.classList.remove("reader-match");
      fallback = range.startContainer.parentElement.closest(block) || range.startContainer.parentElement;
      fallback.classList.add("reader-match");
    }
    counter.textContent = (current + 1) + " / " + matches.length;
    const rect = range.getBoundingClientRect(), top = strip.getBoundingClientRect().bottom + 12;
    const height = (window.visualViewport?.height || window.innerHeight) - top;
    if (height > 0) {
      const target = top + Math.max(0, (height - rect.height) / 2);
      window.scrollBy({ top: rect.top - target, behavior: "instant" });
    }
    const code = range.startContainer.parentElement.closest("pre");
    if (code) {
      const box = code.getBoundingClientRect();
      if (rect.left < box.left || rect.right > box.right) code.scrollLeft += rect.left - box.left - 12;
    }
  }
  function search() {
    clearTimeout(timer);
    timer = null;
    if (panel.hidden || !available()) return close();
    clear();
    current = 0;
    if (field.value.trim()) index ||= readerIndex(article);
    matches = findPassages(index?.text || "", field.value);
    prev.disabled = next.disabled = matches.length < 2;
    if (!matches.length) {
      counter.textContent = field.value.trim() ? "未找到" : "";
      return;
    }
    // Keep large searches navigable without allocating thousands of live ranges.
    if (canHighlight && matches.length <= 200) marks.set(others, new Highlight(...matches.map(rangeFor)));
    reveal();
  }
  function move(step) {
    if (timer) return search();
    if (!matches.length) return;
    current = (current + step + matches.length) % matches.length;
    reveal();
  }
  function open(query, from) {
    if (!available()) {
      notice(state.editing ? "先保存或退出编辑，再查找正文。" : "请先回到已打开的笔记正文。");
      return;
    }
    $("readerOptions").open = false;
    returnButton = from;
    if (panel.hidden || query) field.value = query || "";
    field.placeholder = from ? "在正文中查找引用" : "在笔记中查找";
    $("closeFind").setAttribute("aria-label", from ? "关闭查找并返回补充" : "关闭查找");
    panel.hidden = false;
    strip.classList.add("finding");
    launch.setAttribute("aria-expanded", "true");
    field.focus({ preventScroll: true });
    field.select();
    search();
  }
  function fromSelection() {
    const selection = window.getSelection();
    const query = selection?.rangeCount && article.contains(selection.getRangeAt(0).commonAncestorContainer)
      ? selection.toString().trim() : "";
    open(query.length <= field.maxLength ? query : "");
  }
  // Keep a visible result when a sidebar, font size or viewport changes.
  let frame;
  const realign = () => {
    cancelAnimationFrame(frame);
    if (!panel.hidden && matches.length) frame = requestAnimationFrame(() => {
      if (!panel.hidden && available() && matches.length && !timer) reveal();
    });
  };
  new ResizeObserver(realign).observe(article);
  window.visualViewport?.addEventListener("resize", realign);
  launch.onclick = fromSelection;
  prev.onclick = () => move(-1);
  next.onclick = () => move(1);
  $("closeFind").onclick = () => close(true);
  field.addEventListener("input", event => {
    clearTimeout(timer);
    if (event.isComposing) return;
    timer = setTimeout(search, 90);
  });
  field.addEventListener("compositionend", search);
  panel.addEventListener("keydown", event => {
    if (event.isComposing) return;
    if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); close(true); }
    else if (event.key === "Enter" && event.target === field) { event.preventDefault(); move(event.shiftKey ? -1 : 1); }
  });
  document.addEventListener("keydown", event => {
    if (event.defaultPrevented || event.isComposing || event.altKey || document.querySelector("dialog[open]")) return;
    const command = event.ctrlKey || event.metaKey;
    if (command && !event.shiftKey && event.key.toLowerCase() === "s" && state.editing && $("editor").contains(event.target)) {
      event.preventDefault();
      $("save").click();
    } else if (command && event.key === "Enter" && event.target === $("annotationText")) {
      event.preventDefault();
      $("saveAnnotation").click();
    } else if (available() && command && !event.shiftKey && event.key.toLowerCase() === "f" &&
        (panel.contains(event.target) || event.target.closest('#notes button[aria-current="true"]') || (!event.target.isContentEditable &&
          !event.target.closest("input,textarea,select,.assistant-panel,#sourcePanel,#annotations,#sidebar")))) {
      event.preventDefault();
      fromSelection();
    }
  });
  $("annotationList").addEventListener("click", event => {
    const button = event.target.closest("[data-find-quote]");
    if (!button) return;
    const quote = button.closest(".annotation").querySelector("blockquote").textContent;
    open(quote, button);
  });
  const remember = () => {
    returnY = window.scrollY;
    state.readingPlace?.mark();
  };
  $("toAnnotations").onclick = () => {
    remember();
    const target = $("annotationList").childElementCount ? $("annotations").querySelector("h2") : $("annotationText");
    target.focus({ preventScroll: true });
    target.scrollIntoView({ block: "center", behavior: "instant" });
  };
  $("captureAnnotationQuote").addEventListener("click", () => {
    if (state.annotationQuoteReanchored && article.getBoundingClientRect().bottom > 0) remember();
  });
  $("backToReading").onclick = () => {
    if (!$("inlineSourceView").hidden) $("backToSummary").click();
    else {
      const target = state.editing ? ($("noteText").hidden ? $("toggleNotePreview") : $("noteText")) : article;
      target.focus({ preventScroll: true });
      if (state.editing || !state.readingPlace?.back()) window.scrollTo({ top: returnY, behavior: "instant" });
    }
  };
  window.addEventListener("learnnote:selection", () => {
    close();
    returnY = 0;
    launch.disabled = !available();
  });
  window.addEventListener("learnnote:document", () => {
    index = null;
    launch.disabled = !available();
    if (!panel.hidden) search();
  });
  // Editing and inline-source views can change without a route change.
  new MutationObserver(() => {
    launch.disabled = !available();
    if (launch.disabled) close();
  }).observe(article, { attributes: true, attributeFilter: ["hidden"] });
  article.addEventListener("toggle", () => {
    index = null;
    if (!panel.hidden) search();
  }, true);
}
