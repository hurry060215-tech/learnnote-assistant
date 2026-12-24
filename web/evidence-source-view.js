/* Source identity comes from persisted task/window/evidence IDs, never a title. */
export function sourceWindow(source, seconds = 0, windowId = "") {
  if (source?.kind !== "task") return null;
  const windows = (source.visual_windows?.length ? source.visual_windows : (source.frame_grids || []).map((grid, index) => ({ ...grid, id: `grid:${index}`, grid_url: grid.url })));
  const valid = windows.filter(window => window.start != null && window.end != null && Number.isFinite(Number(window.start)) && Number.isFinite(Number(window.end)) && Number(window.start) >= 0 && Number(window.end) >= Number(window.start));
  if (windowId) { const matches = valid.filter(window => window.id === windowId); return matches.length === 1 ? matches[0] : null; }
  const time = Number(seconds);
  if (!Number.isFinite(time) || time < 0) return null;
  return valid.filter(window => Number(window.start) <= time && time <= Number(window.end)).sort((a, b) => Number(b.start) - Number(a.start))[0] || null;
}

export function createSourceWindowView({ container, source, asset, timestamp, onSeek }) {
  let rendered = "";
  return (seconds = 0, windowId = "") => {
    const window = sourceWindow(source, seconds, windowId);
    const url = window ? asset(window.grid_url, source.id) : "";
    if (!window || !url) {
      rendered = "";
      container.replaceChildren();
      container.hidden = !windowId;
      if (windowId) container.textContent = "引用的画面窗口暂不可用，请核对原视频。";
      return;
    }
    const key = `${window.id}:${url}`;
    container.hidden = false;
    if (rendered === key) return;
    rendered = key;
    const figure = document.createElement("figure"), image = document.createElement("img"), caption = document.createElement("figcaption"), seek = document.createElement("button");
    figure.dataset.windowId = window.id;
    image.src = url; image.loading = "lazy";
    image.alt = `原视频画面 ${timestamp(window.start)} – ${timestamp(window.end)}`;
    image.style.width = "100%"; image.style.maxHeight = "240px"; image.style.objectFit = "contain";
    seek.type = "button"; seek.textContent = `${timestamp(window.start)} – ${timestamp(window.end)} · 回看该画面`;
    seek.onclick = () => onSeek(Number(window.start));
    caption.append(seek, document.createTextNode(" · 原始画面，请与字幕核对"));
    figure.append(image, caption); container.replaceChildren(figure);
  };
}

export function createSourcePageView({ container, source, navigation, timestamp, document: doc = document }) {
  const original = doc.createElement("a"), timed = doc.createElement("a"), hint = doc.createElement("small"), separator = doc.createElement("span");
  original.textContent = "打开原网页 ↗";
  separator.textContent = " · ";
  for (const link of [original, timed]) { link.target = "_blank"; link.rel = "noopener noreferrer"; }
  container.replaceChildren(original, separator, timed, hint);
  return seconds => {
    const target = navigation(source, seconds);
    container.hidden = !target;
    if (!target) return;
    original.href = target.originalHref;
    timed.hidden = !target.timedHref;
    separator.hidden = !target.timedHref && !target.reason;
    if (target.timedHref) {
      timed.href = target.timedHref;
      timed.textContent = `${target.provider === "Bilibili" ? "在 Bilibili 播放器打开" : "在原网页打开"} ${timestamp(target.seconds)} ↗`;
    }
    hint.textContent = target.reason === "invalid_time" ? "原视频时间信息无效，请打开原网页核对。"
      : target.reason === "manual" ? `此页面没有已确认的时间跳转格式，请打开原网页后手动定位到 ${timestamp(target.seconds)}。` : "";
  };
}

const materialViews = new WeakMap();
export function renderMaterialSource(container, text, anchors) {
  container.replaceChildren();
  const excerpt = document.createElement("section"), label = document.createElement("strong"), original = document.createElement("pre");
  excerpt.hidden = true; label.textContent = "完整原文"; original.textContent = text;
  original.style.whiteSpace = "pre-wrap"; original.style.overflowWrap = "anywhere";
  container.append(excerpt, label, original);
  materialViews.set(container, { excerpt, anchors });
}

export function highlightMaterialSource(container, evidenceId, citation) {
  const view = materialViews.get(container);
  if (!view) return false;
  const { excerpt, anchors } = view;
  const matches = anchors.filter(anchor => anchor.evidence_id === evidenceId);
  excerpt.replaceChildren(); excerpt.hidden = matches.length !== 1;
  if (matches.length !== 1) return false;
  const anchor = matches[0], label = document.createElement("strong"), body = document.createElement("pre");
  excerpt.dataset.evidenceId = anchor.evidence_id;
  excerpt.classList.add("source-evidence-target");
  const text = String(anchor.text || "");
  const { excerpt: quote, excerpt_start: start } = citation || {};
  const exact = citation?.evidence_id === evidenceId && typeof quote === "string" && quote.length > 0 &&
    Number.isSafeInteger(start) && start >= 0 && text.slice(start, start + quote.length) === quote;
  const location = String(anchor.locator || "原文").replace(/^section (\d+)\b/i, "第 $1 段").replace(/^page (\d+)\b/i, "第 $1 页");
  label.textContent = `定位出处 · ${location}`;
  let match;
  if (exact) {
    label.textContent += " · 引用片段";
    const { matched_text: word, match_start: offset } = citation;
    if (typeof word === "string" && word && Number.isSafeInteger(offset) && offset >= 0 &&
        quote.slice(offset, offset + word.length) === word) {
      match = document.createElement("mark");
      match.textContent = word;
      body.append(document.createTextNode(quote.slice(0, offset)), match, document.createTextNode(quote.slice(offset + word.length)));
    } else body.textContent = text.slice(start, start + quote.length);
  } else {
    if (quote) label.textContent += " · 片段已变化，请核对整段";
    body.textContent = text;
  }
  body.style.whiteSpace = "pre-wrap"; body.style.overflowWrap = "anywhere";
  excerpt.append(label, body);
  (match || excerpt).scrollIntoView({ block: "center", behavior: "instant" });
  return true;
}
