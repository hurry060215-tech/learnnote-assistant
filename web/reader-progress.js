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

// Event-only progress must not rebuild an unchanged reader or reset its position.
export function renderEditionStable(element, scroller, key, revision, render) {
  const source = element.dataset.readerSource, previousRevision = element.dataset.readerRevision;
  const sameSource = source === key;
  if (sameSource && element.dataset.readerRevision === revision) return false;
  const top = scroller?.scrollTop || 0;
  const viewport = viewportTop(scroller);
  const headings = [...element.querySelectorAll("h1,h2,h3")];
  const anchor = sameSource && (headings.findLast(node => node.getBoundingClientRect().top <= viewport)
    || headings.find(node => node.getBoundingClientRect().bottom >= viewport));
  const keyFor = node => `${node.tagName}:${node.textContent}`;
  // Markdown duplicate IDs are occurrence-based. An earlier arriving batch can
  // take an old ID, so fall back to a unique enclosing source-range heading.
  const candidates = anchor ? headings.slice(0, headings.indexOf(anchor) + 1).reverse()
    .filter(node => headings.filter(other => keyFor(other) === keyFor(node)).length === 1)
    .map(node => ({ key: keyFor(node), offset: node.getBoundingClientRect().top - viewport })) : [];
  render();
  if (element.isConnected === false || element.hidden || element.dataset.readerSource !== source
      || element.dataset.readerRevision !== previousRevision) return true;
  element.dataset.readerSource = key;
  element.dataset.readerRevision = revision;
  if (sameSource && scroller) {
    const nextHeadings = [...element.querySelectorAll("h1,h2,h3")];
    const match = candidates.map(candidate => ({ candidate, nodes: nextHeadings.filter(node => keyFor(node) === candidate.key) }))
      .find(item => item.nodes.length === 1);
    if (match) {
      // Layout may already have applied native scroll anchoring. Correct only
      // the remaining offset, reading current scrollTop after that layout.
      const delta = match.nodes[0].getBoundingClientRect().top - viewport - match.candidate.offset;
      if (delta) scroller.scrollTop += delta;
    } else scroller.scrollTop = top;
  }
  return true;
}

// Remember the visible paragraph on this browser without storing note text.
export function bindReadingPlace(element, scroller, win) {
  const slot = "learnnote.reading-places.v1";
  const blocks = () => [...element.querySelectorAll("h1,h2,h3,p,li,pre,blockquote")];
  function read() {
    const items = JSON.parse(win.localStorage.getItem(slot) || "[]");
    return Array.isArray(items) ? items : [];
  }
  function save() {
    const { readerSource: id, readerRevision: revision } = element.dataset;
    if (!id || !revision || !element.getClientRects().length) return;
    const parts = blocks();
    const index = parts.findIndex(node => node.getBoundingClientRect().bottom > 0);
    if (index < 0) return;
    try {
      const items = read().filter(item => item && item.id !== id);
      if (scroller.scrollTop > 0 && element.getBoundingClientRect().top <= 0) {
        items.push({ id, revision, index });
      }
      win.localStorage.setItem(slot, JSON.stringify(items.slice(-100)));
    } catch { /* Reading remains available when storage is disabled. */ }
  }
  win.addEventListener("pagehide", save);
  return { save, restore() {
    try {
      const item = read().find(row => row && row.id === element.dataset.readerSource && row.revision === element.dataset.readerRevision);
      if (item && Number.isInteger(item.index)) blocks()[item.index]?.scrollIntoView({block:"start", behavior:"instant"});
    } catch { /* Older or unavailable local state has no saved position. */ }
  }};
}
