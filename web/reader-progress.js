const viewportTop = scroller => scroller?.ownerDocument?.scrollingElement === scroller
  ? 0 : scroller?.getBoundingClientRect?.().top || 0;

// Status metadata and its later event-history response can resize the panel
// above an unchanged edition. Compensate synchronously, without touching the
// reader DOM/selection or retaining a position across user input/navigation.
export function preserveReaderPosition(element, scroller, key, render) {
  const reading = scroller?.scrollTop > 0 && !element.hidden && element.isConnected
    && element.dataset.readerSource === key;
  const before = reading ? element.getBoundingClientRect().top : null;
  const anchored = before !== null && before <= viewportTop(scroller);
  const result = render();
  if (anchored && !element.hidden && element.isConnected && element.dataset.readerSource === key) {
    const delta = element.getBoundingClientRect().top - before;
    // Read scrollTop after layout: native scroll anchoring may have already
    // compensated, in which case delta is zero and no scroll write is needed.
    if (delta) scroller.scrollTop += delta;
  }
  return result;
}

// A label is a stable anchor only when it occurs once. Index it once per
// edition so long outlines and repeated chapter labels stay linear in size.
function uniqueHeadings(headings) {
  const unique = new Map();
  for (const node of headings) {
    const key = headingKey(node);
    unique.set(key, unique.has(key) ? null : node);
  }
  return unique;
}
const headingKey = node => `${node.tagName}:${node.textContent}`;

// Event-only progress must not rebuild an unchanged reader or reset its position.
export function renderEditionStable(element, scroller, key, revision, render) {
  const source = element.dataset.readerSource, previousRevision = element.dataset.readerRevision;
  const sameSource = source === key;
  if (sameSource && element.dataset.readerRevision === revision) return false;
  const top = scroller?.scrollTop || 0;
  const viewport = viewportTop(scroller);
  const headings = sameSource ? [...element.querySelectorAll("h1,h2,h3")] : [];
  const anchor = sameSource && (headings.findLast(node => node.getBoundingClientRect().top <= viewport)
    || headings.find(node => node.getBoundingClientRect().bottom >= viewport));
  // An earlier batch can take an old occurrence-based Markdown ID. Work
  // backwards to the closest unique heading shared by both editions.
  const unique = uniqueHeadings(headings);
  const candidates = anchor ? headings.slice(0, headings.indexOf(anchor) + 1).reverse()
    .filter(node => unique.get(headingKey(node)) === node)
    .map(node => ({ key: headingKey(node), offset: node.getBoundingClientRect().top - viewport })) : [];
  render();
  if (element.isConnected === false || element.hidden || element.dataset.readerSource !== source
      || element.dataset.readerRevision !== previousRevision) return true;
  element.dataset.readerSource = key;
  element.dataset.readerRevision = revision;
  if (sameSource && scroller) {
    const next = uniqueHeadings(element.querySelectorAll("h1,h2,h3"));
    const match = candidates.find(candidate => next.get(candidate.key));
    if (match) {
      // Layout may already have applied native scroll anchoring. Correct only
      // the remaining offset, reading current scrollTop after that layout.
      const delta = next.get(match.key).getBoundingClientRect().top - viewport - match.offset;
      if (delta) scroller.scrollTop += delta;
    } else scroller.scrollTop = top;
  }
  return true;
}

// Remember the visible paragraph on this browser without storing note text.
export function bindReadingPlace(element, scroller, win) {
  const slot = "learnnote.reading-places.v1";
  const blocks = () => element.querySelectorAll("h1,h2,h3,p,li,pre,blockquote");
  // Read the live dimensions too: the layout observer may not have run yet
  // when reopening a note in a window of a different width.
  const edge = () => {
    const doc = element.ownerDocument;
    const height = selector => doc?.querySelector(selector)?.getBoundingClientRect().height || 0;
    return viewportTop(scroller) + height(".toolbar") + height(".reader-strip");
  };
  function read() {
    try {
      const items = JSON.parse(win.localStorage.getItem(slot) || "[]");
      return Array.isArray(items) ? items : [];
    } catch { return []; }
  }
  let origin;
  function capture() {
    const { readerSource: id, readerRevision: revision } = element.dataset;
    if (!id || !revision || !element.getClientRects().length) return null;
    const top = edge();
    if (scroller.scrollTop > 0 && element.getBoundingClientRect().top <= top) {
      const parts = blocks();
      for (let index = 0; index < parts.length; index++) {
        const rect = parts[index].getBoundingClientRect();
        if (rect.bottom <= top) continue;
        // Preserve progress within a long block when the layout changes.
        const fraction = rect.height > 0 ? Math.max(0, (top - rect.top) / rect.height) : 0;
        const gap = Math.max(0, rect.top - top) || 0;
        return { id, revision, index, fraction, gap };
      }
    }
    return { id, revision };
  }
  function same(item) {
    return item && item.id === element.dataset.readerSource && item.revision === element.dataset.readerRevision;
  }
  function save() {
    // Returning home from the annotation form should resume at the cited
    // passage, even when the form pushed the entire article off screen.
    const form = same(origin) && element.ownerDocument?.getElementById?.("annotations");
    const atNotes = form && form.getBoundingClientRect().top < win.innerHeight;
    const item = atNotes ? origin : capture();
    if (!item) return;
    const items = read().filter(row => row && row.id !== item.id);
    if (Number.isInteger(item.index)) items.push(item);
    try {
      win.localStorage.setItem(slot, JSON.stringify(items.slice(-100)));
    } catch { /* Reading remains available when storage is disabled. */ }
  }
  function place(item) {
    if (!same(item) || !Number.isInteger(item.index) || item.index < 0) return false;
    const node = blocks()[item.index];
    if (!node) return false;
    const rect = node.getBoundingClientRect();
    const fraction = Number.isFinite(item.fraction) ? Math.min(1, Math.max(0, item.fraction)) : 0;
    const gap = Number.isFinite(item.gap) ? Math.min(48, Math.max(0, item.gap)) : 12;
    const delta = rect.top - edge() + fraction * rect.height - gap;
    if (Number.isFinite(delta)) scroller.scrollTop += delta;
    else node.scrollIntoView({ block: "start", behavior: "instant" });
    return true;
  }
  win.addEventListener("pagehide", save);
  return {
    save,
    mark() { origin = capture(); },
    back() {
      const item = origin;
      origin = null;
      return place(item);
    },
    restore() {
      origin = null;
      return place(read().find(same));
    },
  };
}
