import { canOcrMaterial, mountMaterialOcr } from "/web/material-ocr.js";
import { mountQueueControls } from "/web/queue-controls.js";
import { collapseSourceReviews } from "/web/source-review.js";
import { bindReadingPlace, preserveReaderPosition, renderEditionStable } from "/web/reader-progress.js?v=reading-20261224";
import { createSectionReader } from "/web/reader-sections.js?v=source-preview-20261017";
import {
  installConnections,
  loadModelConnection,
} from "/web/desk-connections.js?v=reading-20261224";
import { timelineHtml, taskExplanation } from "/web/desk-progress.js?v=source-preview-20261017";
import { installInteractions } from "/web/desk-interactions.js?v=reading-20261224";
import { installLayout } from "/web/desk-layout.js";
import { installNoteEditor } from "/web/desk-note-controls.js?v=reading-20261224";
import { installProfile } from "/web/desk-profile.js?v=architecture-0217-20261026";
import { createTaskEventHub } from "/web/desk-events.js";
import { createMaterialListing } from "/web/material-listing.js?v=post-release-20261029";
import { sourceVideoEmbed, sourcePageNavigation } from "/web/source-video.js?v=timeline-navigation-20261016";
import { createLocalPlayer, localMediaSource } from "/web/local-player.js?v=media-revision-20261016";
import { createTranscriptWindow } from "/web/transcript-window.js?v=reading-20261224";
import { installPassageSearch, cueMatches, markCue } from "/web/passage-search.js?v=reading-20261224";
import { evidenceAnchor, claimEvidenceAnchor, citationAnchor } from "/web/evidence-anchor.js";
import { createClaimTimeline, claimTimelineModel, claimEvidenceStatus, claimSourceLabel, claimMapVersion } from "/web/claim-timeline.js?v=claim-follow-visible-20261224";
import { createSourceWindowView, createSourcePageView, renderMaterialSource, highlightMaterialSource } from "/web/evidence-source-view.js?v=reading-20261224";
import { installSettings } from "/web/desk-settings.js?v=reading-20261224";
import { installProductWorkspace } from "/web/desk-product.js?v=reading-20261224";
import { installTools } from "/web/desk-tools.js?v=export-20261224";
import { installMaterialBatch } from "/web/desk-material-batch.js?v=study-20261214";
import { batchVideoRoute } from "/web/material-batch.js";
import { reviewTaskModelData } from "/web/model-data-consent.js?v=initial-focus-20261016";
import { annotationAnchorLabel, annotationStatusMessage, installAnnotationAnchors } from "/web/personal-anchors.js";
import { installPersonalReview } from "/web/personal-review.js?v=reader-standard-20261018";
import {
  api,
  escapeHtml as esc,
  timestamp,
  timestampRanges,
  taskAsset,
} from "/web/desk-api.js";
const $ = (id) => document.getElementById(id);
let renderedCues = [],
  activeCueIndex = -1,
  sourceCueRender = null,
  sourceWindowRender = null,
  sourcePageRender = null,
  sourceCueCleanup = null;
const state = {
  items: [],
  selected: null,
  epoch: 0,
  text: "",
  revision: "",
  editing: false,
  annotationEditingId: "",
  annotationEditingAnchor: {},
  annotationQuote: "",
  annotationQuoteReanchored: false,
  annotationRevision: "",
  annotationRequestId: "",
  annotationSaving: false,
  input: "url",
  busy: false,
  refreshing: false,
  cards: [],
  key: "",
  model: {},
  health: {},
};
function updateReaderActions() {
  const waiting = !state.edition;
  $("edit").disabled = $("export").disabled = $("captureAnnotationQuote").disabled = waiting;
  if ($("openOutline")) $("openOutline").disabled = waiting;
  if (waiting && $("pageContents")) $("pageContents").hidden = true;
}
window.addEventListener("learnnote:selection", updateReaderActions);
window.addEventListener("learnnote:document", updateReaderActions);

state.materialBrowser = createMaterialListing({ api });
const moreMaterials = document.createElement("button");
moreMaterials.id = "moreMaterials";
moreMaterials.type = "button";
moreMaterials.textContent = "加载更多资料";
moreMaterials.hidden = true;
moreMaterials.style.minHeight = "44px";
$("notes").after(moreMaterials);
moreMaterials.onclick = async () => {
  moreMaterials.disabled = true;
  try {
    await state.materialBrowser.more();
    if (state.refreshPromise) await state.refreshPromise.catch(() => {});
    await refresh();
  }
  catch (error) { failure(error); }
  finally { moreMaterials.disabled = false; }
};
const claimContainer = document.createElement("section");
claimContainer.id = "sourceClaims";
claimContainer.className = "claim-timeline";
claimContainer.hidden = true;
$("sourceContent").before(claimContainer);
const claimTimeline = createClaimTimeline({
  note: $("document"), container: claimContainer, timestamp,
  readMap: taskId => api(`/api/tasks/${encodeURIComponent(taskId)}/claims`),
  current: snapshot => snapshot.epoch === state.epoch && snapshot.revision === state.revision &&
    snapshot.taskVersion === claimMapVersion(state.selected) &&
    state.selected?.kind === "task" && state.selected.id === snapshot.taskId && !state.editing,
  onOpen: (evidence, taskId) => openClaimEvidence(evidence, taskId).catch(failure),
});
function loadClaimTimeline() {
  const selected = state.selected;
  if (!selected) { claimTimeline.reset(); return; }
  return claimTimeline.load({ kind: selected.kind, taskId: selected.id, epoch: state.epoch,
    taskVersion: claimMapVersion(selected),
    revision: state.revision, text: state.edition?.text ?? state.text, reviewCuts: state.edition?.review_cuts,
    hasMap: Boolean(selected.claim_evidence?.path) });
}
const presets = {
  deepseek: ["https://api.deepseek.com", "deepseek-flash"],
  kimi: ["https://api.moonshot.cn/v1", "moonshot-v1-8k"],
  openai: ["https://api.openai.com/v1", ""],
  local: ["http://127.0.0.1:1234/v1", ""],
  custom: ["", ""],
};
try {
  const savedModel = localStorage.getItem("learnnote.desk.model");
  const model = JSON.parse(savedModel || "{}");
  if (model && typeof model === "object" && !Array.isArray(model) && !("api_key" in model)) {
    const { provider, base_url, model: id, use_saved_connection } = model;
    if ([provider, base_url, id].every(value => value == null || typeof value === "string"))
      state.model = { provider, base_url, model: id, use_saved_connection: use_saved_connection === true };
  }
  if (!savedModel) {
    const legacy = JSON.parse(
      localStorage.getItem("learnnote_model_settings") || "{}",
    );
    if (legacy.transcriber)
      state.legacyProcessing = {
        transcriber: legacy.transcriber,
        whisper_model: legacy.whisper_model || "small",
        local_ocr: Boolean(legacy.local_ocr),
      };
    if (legacy.llm_base_url) {
      state.model = {
        provider: legacy.llm_provider || "custom",
        base_url: legacy.llm_base_url,
        model: legacy.llm_model || "",
      };
      localStorage.setItem("learnnote.desk.model", JSON.stringify(state.model));
    }
  }
  document.body.classList.toggle(
    "dark",
    localStorage.getItem("learnnote.desk.theme") === "dark",
  );
} catch {}
let noticeTimer;
window.addEventListener("learnnote:selection", () => {
  // A confirmation may mention the previous document. Never carry it over.
  clearTimeout(noticeTimer);
  $("notice").hidden = true;
  $("notice").textContent = "";
});
function notice(message) {
  $("notice").textContent = message;
  $("notice").hidden = false;
  clearTimeout(noticeTimer);
  noticeTimer = setTimeout(() => ($("notice").hidden = true), 6000);
}
function failure(error) {
  notice(error.message || String(error));
}
const syncStatus = document.createElement("button");
syncStatus.id = "connectionStatus";
syncStatus.type = "button";
syncStatus.className = "muted";
syncStatus.hidden = true;
syncStatus.textContent = "同步中断 · 重试";
syncStatus.title = "已显示内容和正在编辑的文字会保留，点击重新连接本机服务";
document.querySelector(".toolbar").append(syncStatus);
syncStatus.onclick = async () => {
  globalThis.LearnNoteDiagnosticExport?.invalidate();
  syncStatus.disabled = true;
  state.lastHealthAt = 0;
  try {
    await refresh();
  } catch {
    notice(
      "暂时无法同步。已显示内容和输入仍保留，请确认 LearnNote App 正在运行。",
    );
  } finally {
    syncStatus.disabled = false;
  }
};
function guard() {
  const dirty =
    (state.editing && $("noteText").value !== state.text) ||
    $("annotationText").value.trim();
  return !dirty || confirm("还有未保存的修改或补充。放弃并离开？");
}
function options() {
  const mode = $("createDialog").open
    ? document.querySelector('[name="contentMode"]:checked')?.value || "text"
    : "auto";
  if (
    mode !== "subtitles" &&
    state.model.base_url &&
    !state.key &&
    !state.model.use_saved_connection &&
    state.model.base_url !== state.health.default_llm_base_url &&
    !/^http:\/\/(127\.0\.0\.1|localhost)(:|\/)/.test(state.model.base_url)
  )
    throw new Error("请在设置中填写当前模型服务的 Key，再开始整理。");
  return {
    ...state.processing,
    content_mode: mode,
    use_saved_connection: Boolean(state.model.use_saved_connection),
    summary_depth: $("depth").value,
    generate_questions: Boolean($("generateQuestions")?.checked),
    note_style:
      ($("createDialog").open ? $("taskStyle")?.value : "") ||
      state.processing?.note_style ||
      "study",
    note_template:
      $("taskTemplate")?.value || state.processing?.note_template || "standard",
    visual_understanding:
      mode === "visual" || (mode === "auto" && $("vision").checked),
    local_ocr:
      (mode === "visual" || mode === "auto") && Boolean($("localOcr")?.checked),
    ...(state.model.base_url
      ? { llm_base_url: state.model.base_url, llm_model: state.model.model }
      : {}),
    ...(state.key ? { llm_api_key: state.key } : {}),
  };
}
function updateContentMode() {
  const mode =
    document.querySelector('[name="contentMode"]:checked')?.value || "text";
  $("vision").checked = mode === "visual";
  $("vision").disabled = true;
  $("vision").closest("label").hidden = true;
  if ($("localOcr")) $("localOcr").disabled = mode !== "visual";
  const configure = $("configureCreateModel");
  if (configure) {
    configure.hidden = mode === "subtitles" || state.modelConnectionReady || $("contentModeChoices").hidden;
    configure.textContent = mode === "visual" ? "配置视觉模型" : "配置文字模型";
  }
  $("routeDetails").hidden = mode === "subtitles" || Boolean($("contentModeChoices").hidden);
  $("pageDataLimits").hidden = state.input === "file";
  $("contentModeExplanation").textContent = batchVideoRoute({
    ...state.processing, llm_base_url: state.model.base_url, llm_model: state.model.model,
    content_mode: mode, visual_understanding: mode === "visual",
  }, state.health, { localFile: state.input === "file" });
  $("createSubmit").textContent =
    mode === "subtitles" ? "提取字幕" : "生成笔记";
}
for (const choice of document.querySelectorAll('[name="contentMode"]'))
  choice.addEventListener("change", updateContentMode);
$("createDialog").addEventListener("toggle", () => {
  if ($("createDialog").open) {
    updateContentMode();
    updateCreateInputPresentation();
  }
});
function sourcePath(s = state.selected) {
  return `/api/tasks/editions/${s.kind}/${encodeURIComponent(s.id)}`;
}
function drawList() {
  const query = $("search").value.trim().slice(0, 200).toLowerCase();
  const rows = state.items
    .filter((item) => item.kind === "material" && state.materialBrowser
      ? Boolean(state.materialBrowser.value) : item.title.toLowerCase().includes(query))
    .sort((a, b) => {
      const pin = (item) =>
        state.pinned?.has(item.kind + ":" + item.id) ? 1 : 0;
      if (pin(a) !== pin(b)) return pin(b) - pin(a);
      if (state.listSort === "title")
        return a.title.localeCompare(b.title, "zh-CN", { numeric: true });
      if (state.listSort === "active") {
        const active = (item) =>
          ["queued", "running", "cancelling"].includes(item.status) ? 1 : 0;
        if (active(a) !== active(b)) return active(b) - active(a);
      }
      return (b.updated_at || b.created_at || "").localeCompare(
        a.updated_at || a.created_at || "",
      );
    });
  if ($("libraryVisibleCount"))
    $("libraryVisibleCount").textContent = rows.length + " 项";
  const year = String(new Date().getFullYear());
  const markup = rows.length
    ? rows
        .map(
          (item) =>
            `<div class="library-row"><button data-id="${esc(item.id)}" data-kind="${item.kind}" aria-current="${state.selected?.id === item.id && state.selected?.kind === item.kind}"><strong>${esc(item.title || "未命名笔记")}</strong><small>${item.kind === "material" ? "资料原文" : statusLabel(item)}${item.updated_at ? ` · <time title="${esc(item.updated_at.slice(0, 10))}">${esc(item.updated_at.slice(item.updated_at.startsWith(year + "-") ? 5 : 0, 10))}</time>` : ""}</small></button><button class="pin-note" data-pin="${item.kind}:${esc(item.id)}" aria-label="${state.pinned?.has(item.kind + ":" + item.id) ? "取消置顶" : "置顶笔记"}" aria-pressed="${Boolean(state.pinned?.has(item.kind + ":" + item.id))}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><path d="M9 3h6l-1 6 3 3v1H7v-1l3-3zM12 13v8"/></svg></button></div>`,
        )
        .join("")
    : `<p class="muted" style="padding:12px">${query ? (state.materialBrowser && !state.materialBrowser.value ? "正在查找…" : "没有匹配的笔记") : "添加内容后，笔记会出现在这里。"}</p>`;
  const list = $("notes");
  if (list.dataset.renderedList !== markup) {
    const focused = list.contains(document.activeElement) ? document.activeElement : null;
    const identity = focused?.dataset.id ? ["id", focused.dataset.id, focused.dataset.kind] : focused?.dataset.pin ? ["pin", focused.dataset.pin] : null;
    list.innerHTML = markup;
    list.dataset.renderedList = markup;
    if (identity) [...list.querySelectorAll("button")].find(button => button.dataset[identity[0]] === identity[1] && (!identity[2] || button.dataset.kind === identity[2]))?.focus({ preventScroll: true });
  }
  if ($("moreMaterials")) $("moreMaterials").hidden = !state.materialBrowser?.value?.has_more;
}
state.readingPlace = bindReadingPlace($("document"), document.scrollingElement, window);
function showHome({ remember = true, check = true } = {}) {
  if (check && !guard()) return;
  state.readingPlace?.save();
  invalidateSelectedReads();
  state.navigation ||= [];
  if (remember && state.selected)
    state.navigation.push({ kind: state.selected.kind, id: state.selected.id });
  state.selected = null;
  globalThis.LearnNoteDiagnosticExport?.invalidate();
  state.epoch++;
  state.editing = false;
  $("annotationText").value = "";
  closeSource();
  $("reading").hidden = true;
  $("welcome").hidden = false;
  $("noteActions").hidden = true;
  $("breadcrumb").textContent = "我的学习空间";
  window.scrollTo?.({ top: 0, behavior: "instant" });
  history.replaceState(null, "", location.pathname);
  drawList();
  window.dispatchEvent(
    new CustomEvent("learnnote:selection", { detail: null }),
  );
  window.dispatchEvent(new Event("learnnote:navigation"));
}
async function navigateBack() {
  if (!guard()) return;
  const approvedDraft = navigationDraftSnapshot();
  const previous = (state.navigation || []).pop();
  if (previous) {
    const navigationEpoch = state.epoch;
    const item = state.items.find(
      (i) => i.kind === previous.kind && i.id === previous.id,
    ) || await resolveSource(previous.kind, previous.id);
    if (navigationEpoch !== state.epoch) return;
    if (approvedDraft !== navigationDraftSnapshot() && !guard()) {
      state.navigation.push(previous);
      return;
    }
    if (item) {
      if (await openItem(item, { remember: false, check: false }) === false && navigationEpoch === state.epoch)
        state.navigation.push(previous);
    }
    else showHome({ remember: false, check: false });
  } else showHome({ remember: false, check: false });
  window.dispatchEvent(new Event("learnnote:navigation"));
}
function statusLabel(task) {
  if (task.summary_source === "subtitle-extract") return "字幕已提取";
  if (task.summary_source === "local-template") return "字幕已保留 · 待总结";
  return task.awaiting_confirmation
    ? "等待确认"
    : {
        success: "已完成",
        failed: "需要处理",
        cancelled: "已取消",
        queued: "排队中",
        running: "正在整理",
        cancelling: "正在取消",
      }[task.status] || "正在整理";
}
function refresh() {
  if (!state.refreshPromise)
    state.refreshPromise = refreshLibrary().finally(() => {
      state.refreshPromise = null;
    });
  return state.refreshPromise;
}
async function refreshMaterials() {
  state.materialBrowser?.invalidate();
  state.pinnedMaterialCache?.clear();
  if (state.refreshPromise) await state.refreshPromise.catch(() => {});
  return refresh();
}
async function loadPinnedMaterials(materials) {
  const missing = [...(state.pinned || [])].filter(key => key.startsWith("material:") && !materials.some(item => key === `material:${item.material_id}`));
  state.pinnedMaterialCache ||= new Map();
  const rows = await Promise.all(missing.map(async key => {
    const cached = state.pinnedMaterialCache.get(key);
    if (cached && Date.now() - cached.checked < 30000) return cached.row;
    try {
      const result = await api(`/api/library/materials/${encodeURIComponent(key.slice(9))}`);
      const row = result.material?.material_id === key.slice(9) ? result.material : null;
      state.pinnedMaterialCache.set(key, { row, checked: Date.now() }); return row;
    } catch (error) {
      if (error.status === 404) state.pinnedMaterialCache.set(key, { row: null, checked: Date.now() });
      return cached?.row || null;
    }
  }));
  const query = state.materialBrowser?.query?.toLowerCase() || "";
  return rows.filter(row => row && !row.linked_task_id && row.title.toLowerCase().includes(query));
}
async function refreshLibrary() {
  if (state.refreshing) return;
  state.refreshing = true;
  const snapshot = selectedSnapshot();
  const librarySnapshot = new Map(state.items.map(item => [`${item.kind}:${item.id}`, item]));
  try {
    const [tasks, materials, health] = await Promise.all([
      api("/api/tasks/catalog"),
      state.materialBrowser ? state.materialBrowser.refresh() : api("/api/library/materials?standalone=true&limit=100"),
      Date.now() - (state.lastHealthAt || 0) > 15000
        ? api("/health")
        : Promise.resolve(null),
    ]);
    if (!materials) return; // A newer search owns the material-list response.
    const materialQuery = state.materialBrowser?.query;
    const pinned = await loadPinnedMaterials(materials.materials);
    if (state.materialBrowser?.query !== materialQuery) return;
    state.materialTotal = materials.total ?? materials.materials.length;
    if (!state.materialBrowser?.query) state.recentMaterials = materials.materials.filter(item => !item.linked_task_id).map(item => ({ ...item, kind: "material", id: item.material_id }));
    if (health) {
      state.health = health;
      state.lastHealthAt = Date.now();
    }
    state.connectionError = false;
    syncStatus.hidden = true;
    const previousStatuses = new Map(
      state.items.map((item) => [item.id, item.status]),
    );
    const currentItems = state.items;
    state.items = [
      ...tasks.tasks.map((t) => ({ ...t, kind: "task" })),
      ...[...materials.materials, ...pinned]
        .filter((m) => !m.linked_task_id)
        .map((m) => ({ ...m, kind: "material", id: m.material_id })),
    ].sort((a, b) =>
      (b.updated_at || b.created_at || "").localeCompare(
        a.updated_at || a.created_at || "",
      ),
    );
    // Task events received after this catalog request retain their newer row,
    // including unselected tasks and their exactly-once completion transition.
    for (const current of currentItems) {
      if (current.kind !== "task" || librarySnapshot.get(`task:${current.id}`) === current) continue;
      const index = state.items.findIndex(item => item.kind === "task" && item.id === current.id);
      if (index < 0) state.items.push(current); else state.items[index] = current;
    }
    // A list requested before a selected read/navigation cannot roll it back.
    if (state.selected && !selectedSnapshotCurrent(snapshot)) {
      const current = state.selected;
      state.items = state.items.map(item => item.id === current.id && item.kind === current.kind ? current : item);
    }
    syncTaskEventStreams(state.items);
    drawList();
    window.dispatchEvent(new CustomEvent("learnnote:library"));
    const selected =
      state.selected &&
      state.items.find(
        (i) => i.kind === state.selected.kind && i.id === state.selected.id,
      );
    if (selected) {
      if (selected.catalog) {
        const changed = ["updated_at", "status", "control_generation"].some(key => selected[key] !== state.selected[key]);
        if (selectedSourceCurrent(snapshot) && (changed || ["queued", "running", "cancelling"].includes(selected.status)))
          refreshSelectedTask(selected.id).catch(failure);
      } else {
        const conflict = await adoptSelectedSnapshot(selected, snapshot);
        if (conflict === "projection_conflict" && selectedSourceCurrent(snapshot))
          refreshSelectedTask(selected.id, true).catch(failure);
      }
    } else if (state.selected && !state.editing) {
      if (state.selected.kind === "task" && selectedSnapshotCurrent(snapshot) && !$("annotationText").value.trim()) showHome({ remember: false, check: false });
      else state.personalReview?.load();
    }
    const completed = state.items.filter(
      (item) =>
        item.kind === "task" &&
        item.status === "success" &&
        previousStatuses.has(item.id) &&
        previousStatuses.get(item.id) !== "success",
    );
    await publishCompletions(completed, snapshot);
  } catch (error) {
    state.connectionError = true;
    syncStatus.hidden = false;
    window.dispatchEvent(new CustomEvent("learnnote:library"));
    throw error;
  } finally {
    state.refreshing = false;
  }
}
async function publishCompletions(completed, snapshot) {
    if (
      state.reading?.notify &&
      window.Notification &&
      Notification.permission === "granted"
    )
      for (const item of completed)
        new Notification("LearnNote · 笔记已完成", { body: item.title });
    if (
      completed.length &&
      state.reading?.autoOpen &&
      (!snapshot ? !state.selected : selectedSourceCurrent(snapshot)) &&
      !state.editing && !$("annotationText").value.trim() &&
      !document.querySelector("dialog[open]")
    )
      await openItem(completed[0]);
}
function selectedSnapshot() {
  const selected = state.selected;
  return selected && { id: selected.id, kind: selected.kind, epoch: state.epoch,
    revision: state.selectedRevision || 0, version: claimMapVersion(selected) };
}
function selectedSourceCurrent(snapshot) {
  return snapshot && snapshot.epoch === state.epoch && snapshot.id === state.selected?.id && snapshot.kind === state.selected?.kind;
}
function selectedSnapshotCurrent(snapshot) {
  return selectedSourceCurrent(snapshot) && snapshot.revision === (state.selectedRevision || 0)
    && !(state.selectedControlPending?.id === snapshot.id && state.selectedControlPending?.kind === snapshot.kind)
    && snapshot.version === claimMapVersion(state.selected);
}
function invalidateSelectedReads() {
  state.selectedRevision = (state.selectedRevision || 0) + 1;
  editionRequest++;
  if (state.selectedRefresh) { state.selectedRefresh.dirty = false; state.selectedRefresh.controller?.abort(); }
  state.selectedRefresh = null;
}
async function adoptSelectedSnapshot(selected, snapshot, forceEdition = false) {
  if (!selectedSnapshotCurrent(snapshot) || selected.id !== snapshot.id || selected.kind !== snapshot.kind) return;
  const changed = claimMapVersion(selected) !== claimMapVersion(state.selected);
  const media = JSON.stringify(localMediaSource(selected));
  const mediaChanged = media !== JSON.stringify(localMediaSource(state.selected));
  state.selected = selected;
  state.selectedRevision = (state.selectedRevision || 0) + 1;
  renderStatus();
  window.dispatchEvent(new CustomEvent("learnnote:metadata", { detail: { id: selected.id, kind: selected.kind, epoch: snapshot.epoch, control_generation: selected.control_generation } }));
  let conflict;
  if ((changed || forceEdition) && !state.editing) {
    claimTimeline.reset();
    conflict = await loadEdition(snapshot.epoch);
  } else if (!state.editing) state.personalReview?.load();
  if (mediaChanged && selectedSourceCurrent(snapshot) && media === JSON.stringify(localMediaSource(state.selected)) &&
      !$("sourcePanel").hidden && $("sourcePanel").dataset.sourceTaskId === selected.id)
    await openSource();
  return conflict;
}
function refreshSelectedTask(taskId = state.selected?.id, reconciliation = false) {
  if (state.selected?.kind !== "task" || state.selected.id !== taskId || state.editing || state.selectedControlPending?.id === taskId) return Promise.resolve();
  let lane = state.selectedRefresh;
  if (!lane || !selectedSourceCurrent(lane)) {
    lane = state.selectedRefresh = { ...selectedSnapshot(), dirty: false, promise: null };
  }
  if (reconciliation && lane.promise) {
    if (!lane.replayedConflict) { lane.dirty = true; lane.replayedConflict = true; }
    return lane.promise;
  }
  lane.dirty = true;
  if (lane.promise) return lane.promise;
  lane.replayedConflict = reconciliation;
  lane.promise = (async () => {
    while (lane.dirty && state.selectedRefresh === lane && selectedSourceCurrent(lane) && !state.editing && state.selectedControlPending?.id !== taskId) {
      lane.dirty = false;
      const snapshot = selectedSnapshot();
      // CAS, missing-task and ready-projection conflicts share one replay.
      const replayConflict = () => {
        if (!lane.replayedConflict && selectedSourceCurrent(snapshot)) { lane.dirty = true; lane.replayedConflict = true; }
      };
      lane.controller = new AbortController();
      try {
        const value = await api(`/api/tasks/${encodeURIComponent(taskId)}`, { signal: lane.controller.signal });
        if (!selectedSnapshotCurrent(snapshot)) {
          replayConflict();
          continue;
        }
        if (value.task?.id === taskId &&
            await adoptSelectedSnapshot({ ...value.task, kind: "task" }, snapshot, true) === "projection_conflict") replayConflict();
      } catch (error) {
        if (error.status === 404) {
          if (selectedSnapshotCurrent(snapshot) && !state.editing && !$("annotationText").value.trim()) showHome({ remember: false, check: false });
          else replayConflict();
        }
        // Keep the readable edition on transient failures; events/polling retry.
      }
    }
  })().finally(() => {
    lane.promise = null;
    // A list conflict can arrive after the loop ends but before this handoff.
    if (lane.dirty && state.selectedRefresh === lane && selectedSourceCurrent(lane))
      return refreshSelectedTask(taskId, lane.replayedConflict);
  });
  return lane.promise;
}
async function openItem(item, { remember = true, check = true, openMedia = true } = {}) {
  if (check && !guard()) return;
  const approvedDraft = navigationDraftSnapshot();
  const intent = state.openIntent = (state.openIntent || 0) + 1, previousEpoch = state.epoch, previousRoute = state.routeEpoch;
  if (item.catalog) {
    const result = await api(`/api/tasks/${encodeURIComponent(item.id)}`);
    if (intent !== state.openIntent || previousEpoch !== state.epoch || previousRoute !== state.routeEpoch) return false;
    if (!result.task || result.task.id !== item.id) throw new Error("来源读取失败，请刷新后重试。");
    // A user can keep editing the current reader while this detail request waits.
    // Earlier discard consent covers only the input that existed at that time.
    if (approvedDraft !== navigationDraftSnapshot() && !guard()) return false;
    item = { ...result.task, kind: "task" };
  }
  state.readingPlace?.save();
  invalidateSelectedReads();
  state.navigation ||= [];
  if (
    remember &&
    (!state.selected ||
      state.selected.id !== item.id ||
      state.selected.kind !== item.kind)
  ) {
    state.navigation.push(
      state.selected
        ? { kind: state.selected.kind, id: state.selected.id }
        : null,
    );
    state.navigation = state.navigation.slice(-30);
  }
  window.dispatchEvent(new Event("learnnote:navigation"));
  claimTimeline.reset();
  state.editing = false;
  $("editor").hidden = true;
  $("document").hidden = false;
  $("inlineSourceView").hidden = true;
  state.selected = item;
  // Never let an edit, export or quotation use the preceding source while
  // this edition is loading, including after an interrupted navigation.
  state.text = state.revision = "";
  state.edition = null;
  $("noteText").value = "";
  $("notePreview").replaceChildren();
  delete $("document").dataset.sourceRevision;
  delete $("annotations").dataset.sourceRevision;
  api("/api/study/activity", {
    method: "POST",
    body: JSON.stringify({ kind: "reading", source_id: item.kind + ":" + item.id }),
  }).catch(() => {});
  window.dispatchEvent(
    new CustomEvent("learnnote:selection", { detail: item }),
  );
  globalThis.LearnNoteDiagnosticExport?.invalidate();
  const epoch = ++state.epoch;
  $("welcome").hidden = true;
  $("reading").hidden = false;
  $("noteActions").hidden = false;
  $("breadcrumb").textContent = item.title;
  $("regenerate").hidden = item.kind !== "task" || item.status !== "success";
  $("document").innerHTML = '<p class="muted">正在打开…</p>';
  window.scrollTo?.({ top: 0, behavior: "instant" });
  delete $("document").dataset.readerSource;
  $("annotationList").replaceChildren();
  $("annotationText").value = "";
  state.annotationEditingId = "";
  state.annotationEditingAnchor = {};
  state.annotationQuote = "";
  state.annotationQuoteReanchored = false;
  state.annotationRevision = "";
  state.annotationRequestId = "";
  personalAnchorPicker.reset();
  $("annotationQuote").textContent = "";
  $("cancelAnnotationEdit").hidden = true;
  $("saveAnnotation").textContent = "保存补充";
  closeSource({ cancelEvidence: false });
  history.replaceState(
    null,
    "",
    `#${item.kind}/${encodeURIComponent(item.id)}`,
  );
  drawList();
  renderStatus();
  await Promise.all([loadEdition(epoch), loadAnnotations(epoch)]);
  if (
    openMedia && epoch === state.epoch &&
    item.kind === "task" &&
    (item.media_path || item.source_media_path)
  )
    await openSource();
  if (epoch === state.epoch) state.readingPlace?.restore();
  return epoch === state.epoch;
}
function navigationDraftSnapshot() {
  return JSON.stringify([state.editing ? $("noteText").value : null, $("annotationText").value]);
}
let editionRequest = 0;
const sectionReader = createSectionReader({
  element: $("document"), scroller: document.scrollingElement, timestamp,
  renderMarkdown: (node, text) => { node.innerHTML = LearnNoteMarkdown.markdownToHtml(text); },
  decorate: (node, sectionId) => {
    // Each independently rendered batch starts its own Markdown heading IDs.
    // Prefix them so later arrivals cannot steal an existing source anchor.
    for (const heading of node.querySelectorAll("[id]")) heading.id = `${sectionId}-${heading.id}`;
    for (const link of node.querySelectorAll('a[href^="#"]')) link.setAttribute("href", `#${sectionId}-${link.getAttribute("href").slice(1)}`);
    decorateSourceTimes(node);
  },
  openSource: start => openSource(start).catch(failure), asset: taskAsset,
});
async function loadEdition(epoch) {
  const selected = state.selected;
  const version = claimMapVersion(selected);
  const request = ++editionRequest;
  const progressive = selected.kind === "task" && selected.options?.visual_understanding
    && ["running", "cancelling", "failed", "cancelled"].includes(selected.status)
    && (selected.artifact_status?.draft_available || selected.artifact_status?.partial_draft_available);
  let edition, projection;
  const current = () => epoch === state.epoch && request === editionRequest && !state.editing
    && state.selected?.id === selected.id && state.selected?.kind === selected.kind
    && claimMapVersion(state.selected) === version;
  try {
    [edition, projection] = await Promise.all([
      api(sourcePath(selected), { headers: { "X-LearnNote-View": "reading" } }),
      progressive ? api(`/api/tasks/${encodeURIComponent(selected.id)}/partial-note`).catch(() => null) : null,
    ]);
  } catch (error) {
    if (!current()) return;
    if (state.edition || state.revision) throw error;
    const message = error.status === 404 ? "找不到这份笔记，请检查资料库。"
      : error.status === 409 ? "暂时无法读取个人修订，原文件已保留。" : "未能读取笔记，请检查本机服务。";
    $("document").innerHTML = `<div class="reader-recovery" role="alert"><p>${message}</p><button type="button" id="retryEdition">重新读取正文</button></div>`;
    $("retryEdition").onclick = async event => {
      if (!current()) return;
      event.currentTarget.disabled = true;
      try {
        await loadEdition(epoch);
        if (epoch !== state.epoch) return;
        if (state.edition) {
          $("document").focus({ preventScroll: true });
          state.readingPlace?.restore();
        } else $("retryEdition")?.focus();
      } catch (cause) { if (epoch === state.epoch) failure(cause); }
    };
    return;
  }
  if (!current()) return;
  if (sectionReader.retainableSnapshot(projection, selected, edition)) return "projection_conflict";
  state.text = edition.reading_text ?? edition.text;
  state.revision = edition.revision;
  state.edition = edition;
  $("document").dataset.sourceRevision = state.revision || "";
  $("annotations").dataset.sourceRevision = state.revision || "";
  LearnNoteMarkdown.configure({ safeNoteMediaUrl: value => selected.kind === "task" ? taskAsset(value, selected.id) : "" });
  if (sectionReader.render(projection, selected, edition)) {
    state.personalReview?.reset();
    claimTimeline.reset();
    $("document").dataset.readerSource = `${selected.kind}:${selected.id}`;
    $("document").dataset.readerRevision = `${edition.revision}:${selected.summary_source || ""}:`;
    return;
  }
  if ($("document").querySelector("[data-progressive-reader]")) delete $("document").dataset.readerRevision;
  const rendered = renderEditionStable($("document"), document.scrollingElement, `${selected.kind}:${selected.id}`,
    editionStamp(selected, edition.revision), renderNote);
  if (!rendered) { loadClaimTimeline(); state.personalReview?.load(); }
}
function editionStamp(selected, revision) {
  // These task metadata states render identical Markdown; keep the current body and selection.
  const bodySource = selected.kind === "task" && selected.summary_source === "transcript-draft" ? "" : selected.summary_source || "";
  return `${revision}:${bodySource}:${selected.metadata?.ocr_performed ? selected.metadata.source_revision : ""}`;
}
function renderNote() {
  sectionReader.clear();
  // Keep the edition hash alongside the rendered document so annotations and
  // source repair can distinguish a stable anchor from an outdated selection.
  $("document").dataset.sourceRevision = state.revision || "";
  $("annotations").dataset.sourceRevision = state.revision || "";
  LearnNoteMarkdown.configure({
    safeNoteMediaUrl: (value) =>
      state.selected?.kind === "task"
        ? taskAsset(value, state.selected.id)
        : "",
  });
  const excerptOnly =
    state.selected.summary_source === "local-template" &&
    !state.selected.artifact_status?.partial_draft_available &&
    !state.edition?.edited;
  const heading =
    state.text.trim().startsWith("# ") && !excerptOnly
      ? ""
      : `<h1>${esc(state.selected.title)}</h1>`;
  const decode = state.selected.kind === "material" ? state.selected.metadata || {} : {};
  const decodeSource = ({
    "bom": "BOM",
    "declared-charset": "文件声明字符集",
    "strict-utf8": "严格 UTF-8",
    "charset-normalizer": "自动识别",
    "fallback": "编码候选",
    "user-selected": "手动选择",
    "pypdf": "PDF 文本提取",
  })[decode.encoding_source] || "未知来源";
  const decodeConfidence = ({ high: "高", medium: "中", low: "低", user_selected: "手动指定", not_applicable: "不适用" })[decode.encoding_confidence] || "未知";
  const rawStatus = state.selected.stored_locally ? "原始文件已保留。" : "原始文件当前不可用。";
  const decodeNotice = decode.encoding
    ? `<p class="encoding-provenance-note" role="status">原文解码：${esc(decode.encoding)} · ${esc(decodeSource)} · 选择依据${esc(decodeConfidence)}。${decode.encoding_confidence === "low" ? "自动识别把握较低，请核对原文。" : rawStatus}</p>`
    : "";
  const warnBeforeReading = decode.encoding_confidence === "low" || !state.selected.stored_locally;
  $("document").innerHTML =
    (warnBeforeReading ? decodeNotice : "") +
    (state.selected.kind === "task" && /llm/i.test(state.selected.summary_source || "")
      ? '<p class="reading-evidence"><span role="status">AI 笔记生成完成不代表逐条事实已验证。</span><button id="reviewNoteSources" type="button">查看字幕与原视频</button><button type="button" hidden id="toggleClaimLinks" aria-pressed="false">显示段落出处</button></p>'
      : "") +
    heading +
    (state.text.trim()
      ? excerptOnly
        ? `<p class="muted">这里暂时保留的是字幕摘录。上方可以重新生成总结，原始字幕也可随时核对。</p><details class="transcript-draft"><summary>查看已保留的字幕摘录</summary>${LearnNoteMarkdown.markdownToHtml(state.text.replace(/^# .+\n/, ""))}</details>`
        : LearnNoteMarkdown.markdownToHtml(state.text, { sourceOffsets: true })
      : canOcrMaterial(state.selected)
        ? '<p class="muted">扫描 PDF 尚无可读的文字。可在上方查看 OCR 状态，并打开原始 PDF 核对。</p>'
        : '<p class="muted">笔记准备好后会显示在这里，你可以先查看处理进度。</p>') +
    (!warnBeforeReading && decodeNotice ? `<details class="document-origin"><summary>原始文件与编码</summary>${decodeNotice}</details>` : "");
  const ocrSelection = state.selected, ocrEpoch = state.epoch;
  mountMaterialOcr($("document"), {
    material: ocrSelection, api,
    isCurrent: () => ocrEpoch === state.epoch && !state.editing && state.selected?.id === ocrSelection.id && state.selected?.kind === ocrSelection.kind,
    onUpdated: async () => { await refreshMaterials(); },
  });
  $("reviewNoteSources")?.addEventListener("click", () => openSource().catch(failure));
  collapseSourceReviews($("document"));
  decorateSourceTimes($("document"));
  loadClaimTimeline();
  window.dispatchEvent(new Event("learnnote:document"));
}
function decorateSourceTimes(root) {
  if (state.selected.kind === "task")
    for (const code of root.querySelectorAll("code")) {
      if (code.closest("pre")) continue;
      const match = code.textContent.match(/^(\d{1,3}):(\d{2})(?::(\d{2}))?$/);
      if (!match) continue;
      const seconds = match[3]
        ? Number(match[1]) * 3600 + Number(match[2]) * 60 + Number(match[3])
        : Number(match[1]) * 60 + Number(match[2]);
      const button = document.createElement("button");
      button.type = "button";
      button.className = "time-link";
      button.textContent = code.textContent;
      button.setAttribute("aria-label", `查看这一处字幕上下文 ${code.textContent}`);
      button.onclick = () => openSource(seconds).catch(failure);
      code.replaceWith(button);
    }
  if (state.selected.kind === "task") {
    const walker = document.createTreeWalker(
      root,
      NodeFilter.SHOW_TEXT,
    );
    const textNodes = [];
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (
        !node.parentElement.closest("pre,code,a,button,script,style") &&
        timestampRanges(node.textContent).length
      )
        textNodes.push(node);
    }
    for (const node of textNodes) {
      const fragment = document.createDocumentFragment();
      let offset = 0;
      for (const range of timestampRanges(node.textContent)) {
        fragment.append(
          document.createTextNode(node.textContent.slice(offset, range.index)),
        );
        const button = document.createElement("button");
        button.type = "button";
        button.className = "time-link";
        button.textContent = range.label;
        button.setAttribute("aria-label", `查看这一处字幕上下文 ${range.label}`);
        button.onclick = () => openSource(range.start).catch(failure);
        fragment.append(button);
        offset = range.index + range.label.length;
      }
      fragment.append(document.createTextNode(node.textContent.slice(offset)));
      node.replaceWith(fragment);
    }
  }
}
const taskEvents = new Map();
const changedTasks = new Set();
async function refreshChangedTasks() {
  const ids = [...changedTasks];
  changedTasks.clear();
  await Promise.all(ids.map(async id => {
    const prior = state.items.find(item => item.kind === "task" && item.id === id);
    const snapshot = selectedSnapshot();
    const lane = state.selected?.id === id && state.selected?.kind === "task" ? state.selectedRefresh : null;
    let next;
    try {
      if (lane?.promise) {
        await lane.promise;
        if (!selectedSourceCurrent(snapshot)) return;
        next = state.selected;
      } else {
        const result = await api(`/api/tasks/${encodeURIComponent(id)}`);
        if (result.task?.id !== id) return;
        next = { ...result.task, kind: "task" };
      }
    } catch (error) {
      if (error.status !== 404) return; // Polling retains the recovery path.
    }
    if (state.items.find(item => item.kind === "task" && item.id === id) !== prior) return;
    if (next?.id !== id) {
      state.items = state.items.filter(item => item.kind !== "task" || item.id !== id);
    } else if (prior) {
      state.items = state.items.map(item => item === prior ? next : item);
    } else state.items.push(next);
    state.items.sort((a, b) => (b.updated_at || b.created_at || "").localeCompare(a.updated_at || a.created_at || ""));
    syncTaskEventStreams(); drawList();
    window.dispatchEvent(new CustomEvent("learnnote:library"));
    if (prior && prior.status !== "success" && next?.status === "success") await publishCompletions([next], snapshot);
  }));
}
const taskEventHub = createTaskEventHub({
  connect: url => new EventSource(url),
  onUpdate: refreshChangedTasks,
  onInvalidate: taskId => { taskEvents.delete(taskId); changedTasks.add(taskId); refreshSelectedTask(taskId); },
});
function syncTaskEventStreams(items = state.items) {
  if (typeof EventSource !== "function") return;
  const selected = state.selected;
  const current = selected?.kind === "task" && (items.find(item => item.kind === "task" && item.id === selected.id) || selected);
  const subscriptions = current ? [current, ...items.filter(item => item !== current)] : items;
  taskEventHub.sync(subscriptions, document.hidden, current?.id);
}
window.addEventListener("learnnote:selection", () => syncTaskEventStreams());
window.addEventListener("visibilitychange", () => {
  if (document.hidden) taskEventHub.disconnect();
  else syncTaskEventStreams();
});
window.addEventListener("pagehide", () => {
  taskEventHub.disconnect();
});
async function loadTaskEvents(task) {
  const cached = taskEvents.get(task.id);
  if (
    cached?.loading ||
    (cached?.stamp === task.updated_at && Date.now() - cached.checked < 5000)
  )
    return;
  const record = {
    ...cached,
    loading: true,
    stamp: task.updated_at,
    checked: Date.now(),
  };
  taskEvents.set(task.id, record);
  try {
    const value = await api(`/api/tasks/${task.id}/events?limit=500`);
    record.events = value.events || [];
  } catch {
    record.events ||= [];
  } finally {
    record.loading = false;
  }
  if (state.selected?.id === task.id) renderStatus(false);
}
function renderStatus(reload = true) {
  return preserveReaderPosition($("document"), document.scrollingElement,
    `${state.selected.kind}:${state.selected.id}`, () => renderTaskStatus(reload));
}
function renderTaskStatus(reload) {
  const t = state.selected;
  $("regenerate").hidden = t.kind !== "task" || t.status !== "success";
  const panel = $("taskStatus");
  panel.hidden = t.kind !== "task";
  if (panel.hidden) return;
  if (reload) loadTaskEvents(t);
  const statusKey = JSON.stringify([t, taskEvents.get(t.id)?.events, state.taskAction?.id === t.id, state.revision, state.model.model, state.health.default_llm_model]);
  if (panel.dataset.renderedStatus === statusKey) return;
  panel.dataset.renderedStatus = statusKey;
  const stopped = ["failed", "cancelled"].includes(t.status);
  const needsSummary = Boolean(
    t.transcript_path &&
      (["summary_unavailable", "note_quality_failed"].includes(t.error_code) ||
        t.summary_source === "local-template"),
  );
  const queueDetail =
    t.status === "queued" && t.queue?.position
      ? " · 队列第 " + t.queue.position + " 位 · " + (t.queue.queued_count || 0) + " 个等待"
      : "";
  const budgetDetail = t.queue?.lane_concurrency
    ? " · " + (t.options?.low_resource_mode ? "低资源模式 · " : "") + "当前通道并发上限 " + t.queue.lane_concurrency
    : "";
  const canResume =
    t.resume_available ?? Boolean(t.media_path || t.source_media_path);
  const busy = state.taskAction?.id === t.id;
  const action = t.awaiting_confirmation
    ? '<button class="primary" data-task-action="start">开始读取并整理</button>'
    : needsSummary
      ? '<button class="primary" data-task-action="retry-summary">重新生成总结</button>'
      : stopped
        ? canResume
          ? '<button data-task-action="resume">继续处理已有文件</button>'
          : '<button data-task-action="new">重新添加来源</button>'
        : ["success", "cancelling"].includes(t.status)
          ? ""
          : '<button data-task-action="cancel">停止处理</button>';
  const sourceAction = t.transcript_path && (needsSummary || t.summary_source === "transcript-draft" || t.summary_source === "partial-draft")
    ? '<button type="button" data-task-action="source">查看字幕原文</button>' : "";
  const title = (needsSummary ? "字幕已保留 · 总结尚未完成" : statusLabel(t)) + queueDetail + budgetDetail;
  const raw =
    t.message && !["success"].includes(t.status)
      ? `<details class="task-detail"><summary>当前步骤详情</summary><p>${esc(t.message)}</p></details>`
      : "";
  const priorProgress = panel.querySelector("[data-task-progress]");
  const progressExpanded =
    priorProgress?.dataset.taskProgress === t.id
      ? priorProgress.open
      : t.status !== "success";
  panel.innerHTML = `<div class="task-status-heading"><strong>${esc(title)}</strong><button data-task-action="diagnostics">查看处理记录</button></div><p>${esc(taskExplanation(t))}</p>${timelineHtml(t, taskEvents.get(t.id)?.events || [], progressExpanded)}${t.awaiting_confirmation ? `<p class="task-plan">${t.options?.content_mode === "subtitles" ? "仅提取字幕 · 不调用模型" : `${t.options?.visual_understanding ? "图文笔记 · 视觉理解已启用" : "文字笔记 · 视觉理解关闭"} · ${esc(state.model.model || state.health.default_llm_model || "尚未配置模型")}`}</p>` : ""}<div class="task-status-actions">${action}${sourceAction}</div>${raw}`;
  mountQueueControls(panel, t, api, refresh);
  if (t.claim_evidence?.path) {
    const details = document.createElement("details");
    details.className = "claim-evidence-details";
    const summary = document.createElement("summary");
    const quality = t.claim_evidence.quality || {};
    const locatedOnlyCount = Number(quality.located_only_count || 0);
    const inferenceCount = Number(quality.inference_count || 0);
    const pendingReviewCount = Number(quality.pending_review_count || 0);
    const directCount = Number(quality.direct_count || 0);
    const total = Number(quality.claim_count || 0);
    summary.textContent = `来源核对 · ${total} 条表述${t.mode === "screen_subtitles" ? "（OCR 未人工核验）" : ""}`;
    details.append(summary);
    const explanation = document.createElement("p");
    explanation.textContent = `原文直接支持 ${directCount} 条，仅定位到相关位置 ${locatedOnlyCount} 条，推断 ${inferenceCount} 条，待核对 ${pendingReviewCount} 条。翻译、改写和语音识别差异都可能影响匹配。时间点只用于回看。`;
    details.append(explanation);
    const body = document.createElement("div");
    body.className = "claim-evidence-body";
    body.textContent = "正在读取来源…";
    details.append(body);
    details.addEventListener("toggle", async () => {
      if (!details.open || details.dataset.loaded) return;
      details.dataset.loaded = "true";
      try {
        const epoch = state.epoch, revision = state.revision;
        const mapped = await api("/api/tasks/" + t.id + "/claims");
        if (!details.isConnected || epoch !== state.epoch || revision !== state.revision || state.editing) return;
        const model = claimTimelineModel(mapped, { taskId: t.id, revision, text: state.edition?.text ?? state.text });
        if (!model) { body.textContent = "来源映射与当前笔记版本不一致，已停用旧定位。"; return; }
        const list = document.createElement("ol");
        for (const { claim, targets } of model.entries) {
          const item = document.createElement("li");
          const text = document.createElement("span");
          const context = ({section_phrase:"同一主题", section_time:"章节时间", paragraph_time:"段落时间"})[claim.location_basis];
          text.textContent = `${claimEvidenceStatus(claim, targets)}${context ? " · " + context : ""} · ${claim.text}`;
          item.append(text);
          for (const candidate of targets) {
            const locate = document.createElement("button");
            locate.type = "button";
            locate.textContent = `${claimSourceLabel(candidate)}`;
            locate.onclick = () => {
              if (epoch !== state.epoch || revision !== state.revision || state.editing) return;
              openClaimEvidence(candidate, t.id).catch(failure);
            };
            item.append(locate);
          }
          list.append(item);
        }
        body.replaceChildren(list);
      } catch (error) {
        delete details.dataset.loaded;
        body.textContent = "暂时无法读取来源。折叠后重新展开即可重试。";
      }
    });
    panel.append(details);
  }
  panel.dataset.status = needsSummary ? "needs-summary" : t.status;
  for (const button of panel.querySelectorAll("button"))
    button.disabled = Boolean(busy);
}
async function loadAnnotations(epoch) {
  const s = state.selected;
  if (!s || epoch !== state.epoch) return;
  const request = state.annotationLoad = (state.annotationLoad || 0) + 1;
  const current = () => epoch === state.epoch && request === state.annotationLoad;
  let value;
  try {
    value = await api(`/api/personal/${s.kind}/${s.id}`);
  } catch {
    if (!current()) return;
    $("annotationList").innerHTML = '<div class="reader-recovery" role="alert"><p>补充列表暂时无法读取，正文可以继续阅读。</p><button type="button" id="retryAnnotations">重新读取补充</button></div>';
    $("retryAnnotations").onclick = async event => {
      event.currentTarget.disabled = true;
      await loadAnnotations(epoch);
      if (epoch === state.epoch) ($("retryAnnotations") || $("annotationText")).focus();
    };
    return;
  }
  if (!current()) return;
  $("annotationList").innerHTML = value.annotations
    .map((a) => `<div class="annotation${a.anchor_status?.stale ? " annotation-stale" : ""}">${a.quote ? `<blockquote data-user-content>${esc(a.quote)}</blockquote>` : ""}<span data-user-content style="white-space:pre-wrap">${esc(a.text)}</span>${annotationAnchorLabel(a.anchor) ? `<small>${esc(annotationAnchorLabel(a.anchor))}</small>` : ""}${annotationStatusMessage(a) ? `<small>${esc(annotationStatusMessage(a))}</small>` : ""}${a.quote ? '<button type="button" data-find-quote>查找引用</button>' : ""}<button type="button" data-annotation-edit="${esc(a.id)}">${a.anchor_status?.stale ? "修复出处" : "编辑"}</button><button type="button" class="danger" data-annotation-delete="${esc(a.id)}">删除</button></div>`)
    .join("");
  for (const button of $("annotationList").querySelectorAll("[data-annotation-edit]")) button.onclick = () => {
    if (state.annotationSaving) { notice("正在保存这条批注，请稍候。"); return; }
    const item = value.annotations.find((annotation) => annotation.id === button.dataset.annotationEdit);
    if (!item || !current()) return;
    if (state.annotationEditingId === item.id) { $("annotationText").focus(); return; }
    if (($("annotationText").value.trim() || state.annotationQuote || state.annotationEditingId || state.annotationEditingAnchor?.kind)
        && !confirm("正在写的补充还没保存。放弃这次输入，编辑另一条？")) return;
    state.annotationEditingId = item.id;
    state.annotationRevision = item.revision || "";
    state.annotationRequestId = "";
    personalAnchorPicker.reset();
    state.annotationEditingAnchor = item.anchor && typeof item.anchor === "object" ? item.anchor : {};
    state.annotationQuote = String(item.quote || "");
    state.annotationQuoteReanchored = false;
    $("annotationText").value = item.text;
    $("annotationQuote").textContent = annotationAnchorLabel(item.anchor) || (state.annotationQuote ? `引用：${state.annotationQuote}` : "尚未关联原文。");
    $("saveAnnotation").textContent = item.anchor_status?.stale ? "修复出处并保存" : "保存修改";
    $("cancelAnnotationEdit").textContent = "取消编辑";
    $("cancelAnnotationEdit").hidden = false;
    $("annotationText").focus();
  };
  for (const button of $("annotationList").querySelectorAll("[data-annotation-delete]")) button.onclick = async () => {
    if (!current() || state.annotationSaving || button.disabled) return;
    if (button.dataset.annotationDelete === state.annotationEditingId) {
      notice("正在编辑这条补充，请先保存或取消编辑。");
      $("annotationText").focus();
      return;
    }
    if (!confirm("删除这条个人补充？")) return;
    button.disabled = true;
    try {
      await api(`/api/personal/${state.selected.kind}/${state.selected.id}/${encodeURIComponent(button.dataset.annotationDelete)}`, { method: "DELETE" });
      await loadAnnotations(epoch);
    } catch (error) {
      if (current()) { button.disabled = false; failure(error); }
    }
  };
}
const localPlayer = createLocalPlayer($("player"));
let sourceRequest = 0;
function closeSource({ cancelEvidence = true } = {}) {
  if (cancelEvidence) evidenceRequest++;
  sourceRequest++;
  localPlayer.cancelSeek();
  claimTimeline.clearActive();
  $("sourcePanel").hidden = true;
  const back = $("backToAnswer");
  if (back) { back.hidden = true; back.onclick = null; }
  if ($("backToPassages")) $("backToPassages").hidden = true;
  document.body.classList.remove("source-open");
  $("player").pause();
  $("onlinePlayer")?.removeAttribute("src");
  sourceCueCleanup?.();
  sourceCueCleanup = null;
  sourceCueRender = null;
  sourceWindowRender = null;
  sourcePageRender = null;
  if ($("sourceWindow")) { $("sourceWindow").replaceChildren(); $("sourceWindow").hidden = true; }
  delete $("sourcePanel").dataset.sourceKey;
  delete $("sourcePanel").dataset.sourceTaskId;
}

let inlineSourceRequest = 0;
async function openInlineSource(seconds, sourceOverride = null, endSeconds = undefined) {
  const request = ++inlineSourceRequest;
  let source = sourceOverride || state.selected;
  if (!source) return;
  if (!state.selected || source.id !== state.selected.id || source.kind !== state.selected.kind) {
    const item = state.items.find((candidate) => candidate.id === source.id && candidate.kind === source.kind)
      || await resolveSource(source.kind, source.id);
    if (request !== inlineSourceRequest) return;
    if (!item) {
      notice("引用来源已不在当前资料库，无法可靠定位。");
      return;
    }
    await openItem(item, { remember: true });
    if (request !== inlineSourceRequest || state.selected?.id !== item.id || state.selected?.kind !== item.kind) return;
    source = state.selected;
  }
  const epoch = state.epoch;
  const current = () => request === inlineSourceRequest && epoch === state.epoch;
  const view = $("inlineSourceView"), content = $("inlineSourceContent"), meta = $("inlineSourceMeta");
  state.summaryScrollY = window.scrollY;
  view.hidden = false;
  $("document").hidden = true;
  content.replaceChildren();
  meta.textContent = "正在读取原文…";
  try {
    if (source.kind === "material") {
      const data = await api(`/api/library/materials/${encodeURIComponent(source.id)}/content`);
      if (!current()) return;
      meta.textContent = `${source.title} · 文档原文`;
      for (const paragraph of String(data.text || "").split(/\n{2,}/).filter(Boolean)) {
        const node = document.createElement("p");
        node.textContent = paragraph;
        content.append(node);
      }
    } else {
      const data = await api(`/api/tasks/${encodeURIComponent(source.id)}/transcript`);
      if (!current()) return;
      const cues = (data.segments || []).filter((cue) => String(cue.text || "").trim());
      let matched = false;
      for (const cue of cues) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "inline-cue";
        button.dataset.time = String(Number(cue.start) || 0);
        const time = document.createElement("time");
        time.textContent = timestamp(cue.start);
        button.append(time, document.createTextNode(String(cue.text || "")));
        const rangeEnd = typeof endSeconds === "number" ? endSeconds : seconds;
        if (typeof seconds === "number" && Number(cue.start) <= rangeEnd && Number(cue.end ?? cue.start) >= seconds) {
          button.classList.add("active");
          matched = true;
        }
        button.onclick = () => {
          // Location is independent from playback. The video controls remain
          // available in the source panel when the learner explicitly opens it.
          button.scrollIntoView({ block: "center", behavior: "instant" });
        };
        content.append(button);
      }
      meta.textContent = matched
        ? `${source.title} · 已定位到 ${timestamp(seconds)}${typeof endSeconds === "number" && endSeconds > seconds ? `–${timestamp(endSeconds)}` : ""}`
        : `${source.title} · 没有与引用时间范围精确匹配的字幕段，未猜测高亮位置`;
      if (!cues.length) content.textContent = "暂无可用字幕。";
      content.querySelector(".inline-cue.active")?.scrollIntoView({ block: "center", behavior: "instant" });
    }
    view.scrollIntoView({ block: "start", behavior: "instant" });
  } catch (error) {
    if (current()) meta.textContent = error.message || "原文暂时无法读取。";
  }
}

$("backToSummary").onclick = () => {
  inlineSourceRequest++;
  $("inlineSourceView").hidden = true;
  $("document").hidden = false;
  window.scrollTo({ top: Number(state.summaryScrollY || 0), behavior: "instant" });
};

async function openSource(seconds, sourceOverride = null, target = {}) {
  const s = sourceOverride || state.selected;
  if (!s) return;
  const panel = $("sourcePanel"),
    player = $("player"),
    transcript = $("sourceTranscript"),
    media = localMediaSource(s),
    sourceKey = `${s.kind}:${s.id}:${s.updated_at || ""}:${JSON.stringify(media)}` + (target.passage ? ":local" : "");
  if (!target.passage && $("backToPassages")) $("backToPassages").hidden = true;
  localPlayer.cancelSeek();
  panel.hidden = false;
  panel.dataset.sourceTaskId = s.kind === "task" ? s.id : "";
  document.body.classList.add("source-open");
  const seek = () => {
    sourcePageRender?.(seconds ?? Number(player.currentTime || 0));
    if (s.kind === "task" && s.id === state.selected?.id) claimTimeline.sync(seconds ?? Number(player.currentTime || 0), { scroll: false });
    sourceWindowRender?.(seconds ?? Number(player.currentTime || 0), target.windowId || "");
    if (s.kind === "material" && target.evidenceId && !highlightMaterialSource($("sourceContent"), target.evidenceId, target.citation)) {
      notice("保存的出处索引缺失，无法精确定位；可从笔记工具重建资料索引。");
    }
    const remote = $("onlinePlayer");
    if (remote && !remote.hidden && (seconds !== undefined || !remote.getAttribute("src"))) {
      remote.src = sourceVideoEmbed(s.page_url, Number(seconds || 0), Number(s.learning_range?.start || 0));
    }
    if (seconds === undefined) return;
    if (transcript) transcript.open = true;
    if (sourceCueRender) {
      sourceCueRender(seconds, undefined, { targetIndex: target.passage?.cue_index });
      return;
    }
    if (renderedCues.length) {
      const cue = renderedCues[target.passage?.cue_index] ||
        renderedCues.findLast((item) => Number(item.dataset.time) <= seconds) ||
        renderedCues[0];
      renderedCues.forEach((item) => {
        item.classList.toggle("active", item === cue);
        if (item === cue) item.setAttribute("aria-current", "time");
        else item.removeAttribute("aria-current");
      });
      const content = $("sourceContent"),
        box = content.getBoundingClientRect();
      content.scrollTop += cue.getBoundingClientRect().top - box.top - 8;
    }
  };
  if (
    panel.dataset.sourceKey === sourceKey &&
    panel.dataset.contentMode === "transcript"
  ) {
    if (!player.hidden && seconds !== undefined) localPlayer.seek(seconds);
    seek();
    panel.scrollIntoView({ block: "nearest", behavior: "instant" });
    return;
  }
  const request = ++sourceRequest;
  sourceCueCleanup?.();
  sourceCueCleanup = null;
  sourceCueRender = null;
  sourceWindowRender = null;
  let pageContainer = $("sourcePageLinks");
  if (!pageContainer) {
    pageContainer = document.createElement("p"); pageContainer.id = "sourcePageLinks";
    (transcript || $("sourceContent")).before(pageContainer);
  }
  sourcePageRender = createSourcePageView({ container: pageContainer, source: s, navigation: sourcePageNavigation, timestamp });
  sourcePageRender(seconds);
  let windowContainer = $("sourceWindow");
  if (!windowContainer) {
    windowContainer = document.createElement("section"); windowContainer.id = "sourceWindow";
    (transcript || $("sourceContent")).before(windowContainer);
  }
  windowContainer.replaceChildren(); windowContainer.hidden = true;
  delete panel.dataset.sourceKey;
  panel.dataset.contentMode = "loading";
  renderedCues = [];
  activeCueIndex = -1;
  const epoch = state.epoch;
  $("sourceContent").textContent = "正在打开原始来源…";
  if (transcript) transcript.open = true;
  const hasMedia = Boolean(media);
  let online = $("onlinePlayer");
  if (!online) {
    online = document.createElement("iframe"); online.id = "onlinePlayer";
    online.title = "原视频 · Bilibili 在线播放";
    online.allow = "fullscreen; picture-in-picture";
    online.referrerPolicy = "strict-origin-when-cross-origin";
    player.after(online);
  }
  // A library lookup reads local captions. External playback remains a separate action.
  const embedUrl = !target.passage && !hasMedia && s.kind === "task" && !Object.keys(s.learning_range || {}).length ? sourceVideoEmbed(s.page_url, Number(seconds || 0), 0) : "";
  online.hidden = !embedUrl;
  if (embedUrl) online.src = embedUrl;
  else online.removeAttribute("src");
  player.hidden = !hasMedia;
  localPlayer.setSource(media?.id || null, media?.revision || "");
  if (hasMedia && seconds !== undefined && !target.passage) localPlayer.seek(seconds);
  try {
    if (s.kind === "material") {
      const [data, anchored] = await Promise.all([api(`/api/library/materials/${s.id}/content`), api(`/api/library/materials/${s.id}/anchors?limit=1000`)]);
      if (epoch !== state.epoch || request !== sourceRequest) return;
      renderMaterialSource($("sourceContent"), data.text, anchored.anchors || []);
      panel.dataset.sourceKey = sourceKey;
      panel.dataset.contentMode = "transcript";
      transcript.querySelector("summary").textContent = "查看资料原文";
      seek();
      return;
    }
    const data = await api(`/api/tasks/${s.id}/transcript`);
    if (epoch !== state.epoch || request !== sourceRequest) return;
    const cues = data.segments || [];
    if (target.passage) {
      if (!cueMatches(target.passage, cues[target.passage.cue_index])) {
        $("sourceContent").textContent = "字幕已变化，请返回搜索，重新查找这段原话。";
        sourcePageRender?.();
        return;
      }
      if (hasMedia) localPlayer.seek(seconds);
    }
    sourceWindowRender = createSourceWindowView({ container: windowContainer, source: s, asset: taskAsset, timestamp,
      onSeek: time => openSource(time, s).catch(failure) });
    sourceCueRender = null;
    if (cues.length > 160) {
      const content = $("sourceContent");
      content.replaceChildren();
      const viewport = document.createElement("div");
      viewport.className = "virtual-cues";
      content.append(viewport);
      const cueWindow = createTranscriptWindow({
        content, viewport, cues, timestamp,
        followEnabled: () => Boolean($("followTranscript")?.checked),
        onRender: (buttons) => {
          renderedCues = buttons;
          activeCueIndex = -1;
          if (target.passage) markCue(buttons.find(b => Number(b.dataset.cueIndex) === target.passage.cue_index), target.passage);
        },
      });
      sourceCueRender = cueWindow.render;
      sourceCueCleanup = cueWindow.destroy;
      panel.dataset.sourceKey = sourceKey;
      panel.dataset.contentMode = "transcript";
      if (transcript) {
        transcript.querySelector("summary").textContent = "查看原始字幕 · " + cues.length + " 段";
        transcript.open = !hasMedia || seconds !== undefined;
      }
      seek();
      panel.scrollIntoView({ block: "nearest", behavior: "instant" });
      return;
    }
    $("sourceContent").innerHTML =
      cues
        .map(
          (c) =>
            `<button class="cue" data-time="${Number(c.start) || 0}"><small>${timestamp(c.start)}</small>${esc(c.text)}</button>`,
        )
        .join("");
    renderedCues = [...$("sourceContent").querySelectorAll(".cue")];
    if (target.passage) markCue(renderedCues[target.passage.cue_index], target.passage);
    activeCueIndex = -1;
    if (!cues.length)
      $("sourceContent").append(document.createTextNode(data.full_text?.trim()
        ? "文字已保存，但没有带时间点的字幕段；当前来源面板无法展示这份未分段文字或按时间定位。"
        : "暂无可用字幕。"));
    panel.dataset.sourceKey = sourceKey;
    panel.dataset.contentMode = "transcript";
    if (transcript) {
      transcript.querySelector("summary").textContent =
        `查看原始字幕${cues.length ? " · " + cues.length + " 段" : ""}`;
      transcript.open = !hasMedia || seconds !== undefined;
    }
    seek();
    panel.scrollIntoView({ block: "nearest", behavior: "instant" });
  } catch (error) {
    if (epoch === state.epoch && request === sourceRequest)
      $("sourceContent").textContent = error.message;
  }
}
$("player").addEventListener("timeupdate", () => {
  const time = $("player").currentTime;
  if ($("sourcePanel").hidden || $("player").hidden || $("sourcePanel").dataset.contentMode !== "transcript") return;
  sourceWindowRender?.(time);
  sourcePageRender?.(time);
  claimTimeline.sync(time);
  if (sourceCueRender) {
    sourceCueRender(time, undefined, { automatic: true });
    return;
  }
  const index = renderedCues.findLastIndex(
    (c) => Number(c.dataset.time) <= time,
  );
  if (index === activeCueIndex) return;
  renderedCues[activeCueIndex]?.classList.remove("active");
  renderedCues[activeCueIndex]?.removeAttribute("aria-current");
  renderedCues[index]?.classList.add("active");
  renderedCues[index]?.setAttribute("aria-current", "time");
  activeCueIndex = index;
  const cue = renderedCues[index];
  if (cue && $("followTranscript")?.checked && cue.getClientRects().length) {
    const bounds = cue.getBoundingClientRect(),
      content = $("sourceContent"),
      panel = content.getBoundingClientRect();
    if (bounds.bottom > panel.bottom - 8 || bounds.top < panel.top + 8)
      content.scrollTop += bounds.top - panel.top - 8;
  }
});
$("player").addEventListener("error", () => {
  if (!$("sourcePanel").hidden)
    notice("本地视频暂不可播放；仍可阅读字幕或打开原网页。");
});
$("sourceContent").onclick = (e) => {
  const cue = e.target.closest("[data-time]");
  if (cue && !$("player").hidden) {
    localPlayer.seek(Number(cue.dataset.time));
  } else if (cue) {
    openSource(Number(cue.dataset.time));
  }
};
$("notes").onclick = (e) => {
  const row = e.target.closest("[data-id]");
  if (row)
    openItem(
      state.items.find(
        (i) => i.id === row.dataset.id && i.kind === row.dataset.kind,
      ),
    ).catch(failure);
};
let searchTimer;
$("search").oninput = () => {
  const changed = state.materialBrowser.setQuery($("search").value);
  drawList();
  if (!changed) return;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(async () => {
    try {
      if (state.refreshPromise) await state.refreshPromise.catch(() => {});
      await refresh();
    } catch (error) { failure(error); }
  }, 180);
};
$("search").onkeydown = async event => {
  if (event.isComposing || !["Enter", "ArrowDown"].includes(event.key)) return;
  const field = event.currentTarget, query = field.value, epoch = state.epoch;
  if (!query.trim() && event.key === "Enter") return;
  event.preventDefault();
  // Flush the debounce before choosing the first result. A title in an
  // unloaded material page may sort ahead of the tasks already on screen.
  if (!state.materialBrowser.value) {
    clearTimeout(searchTimer);
    try {
      if (state.refreshPromise) await state.refreshPromise.catch(() => {});
      if (field.value !== query || epoch !== state.epoch) return;
      await refresh();
    } catch (error) { failure(error); return; }
  }
  if (field.value !== query || epoch !== state.epoch || document.activeElement !== field) return;
  const first = $("notes").querySelector("button[data-id]");
  if (!first) return;
  first.focus();
  if (event.key === "Enter") first.click();
};
$("refresh").onclick = () => {
  globalThis.LearnNoteDiagnosticExport?.invalidate();
  state.lastHealthAt = 0;
  refreshMaterials().catch(failure);
};
$("source").onclick = () =>
  $("sourcePanel").hidden ? openSource().catch(failure) : closeSource();
$("closeSource").onclick = () => closeSource();
installNoteEditor({
  state, $, guard, notice,
  renderNote: () => {
    invalidateSelectedReads();
    renderNote();
    // Saving locally does not run loadEdition. Keep the reading-place record
    // tied to the new revision without changing the source or its provenance.
    const body = $("document").dataset;
    if (body.readerRevision) body.readerRevision = editionStamp(state.selected, state.revision);
    refreshSelectedTask();
  },
  onEnterEdit: () => { state.readingPlace?.save(); invalidateSelectedReads(); evidenceRequest++; claimTimeline.reset(); state.personalReview?.reset(); },
  saveNote: async (selected, body) => {
    const path = sourcePath(selected);
    try {
      return await api(path, { method: "PUT", body: JSON.stringify(body) });
    } catch (error) {
      // A previous PUT may have reached the server before its response was
      // lost. Reconcile an identical saved edition, never overwrite a conflict.
      if (error.status !== 409) throw error;
      const saved = await api(path).catch(() => null);
      if (saved?.edited && saved.text === body.text && saved.revision) return saved;
      throw error;
    }
  },
  renderMarkdown: (text) => {
    LearnNoteMarkdown.configure({ safeNoteMediaUrl: (value) => state.selected?.kind === "task" ? taskAsset(value, state.selected.id) : "" });
    return LearnNoteMarkdown.markdownToHtml(text);
  },
});
$("export").onclick = () => {
  const blob = new Blob([state.editing ? $("noteText").value : state.text], {
    type: "text/markdown;charset=utf-8",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download =
    (state.selected.title || "笔记").replace(/[<>:"/\\|?*]/g, "_") + ".md";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};
$("annotationForm").onsubmit = async (e) => {
  e.preventDefault();
  if (state.annotationAnchorLoading) { notice("正在核对字幕区间，请稍候再保存。"); return; }
  if (state.annotationSaving) return;
  const epoch = state.epoch,
    s = state.selected,
    text = $("annotationText").value;
  state.annotationSaving = true;
  const controls = [...$("annotationForm").querySelectorAll("input,textarea,select,button")].map((control) => [control, control.disabled]);
  for (const [control] of controls) control.disabled = true;
  try {
    const quote = state.annotationQuote;
    const anchor = state.annotationQuoteReanchored && quote
      ? { source_revision: state.revision, selected_text: quote }
      : state.annotationEditingAnchor;
    if (!state.annotationEditingId && !state.annotationRequestId) state.annotationRequestId = crypto.randomUUID();
    await api(`/api/personal/${s.kind}/${s.id}`, {
      method: "POST",
      body: JSON.stringify({
        text,
        quote: quote.slice(0, 1000),
        id: state.annotationEditingId,
        anchor,
        revision: state.annotationRevision,
        request_id: state.annotationRequestId,
      }),
    });
    if (epoch !== state.epoch) return;
    $("annotationText").value = "";
    $("annotationQuote").textContent = "";
    $("saveAnnotation").textContent = "保存补充";
    $("cancelAnnotationEdit").hidden = true;
    state.annotationEditingId = "";
    state.annotationEditingAnchor = {};
    state.annotationQuote = "";
    state.annotationQuoteReanchored = false;
    state.annotationRevision = "";
    state.annotationRequestId = "";
    personalAnchorPicker.reset();
    notice("补充已保存。");
    await loadAnnotations(epoch);
  } catch (error) {
    if (epoch !== state.epoch || state.selected?.kind !== s.kind || state.selected?.id !== s.id) return;
    const message = ({ annotation_revision_conflict: "这条批注已在其他页面修改。请复制当前文字，重新打开后再保存。", annotation_request_conflict: "上次保存已完成，但当前文字已变化。请复制当前文字，再编辑已保存的批注。", annotation_anchor_stale: "所选出处已变化。文字仍保留，请重新打开出处选择器并选择。" })[error.message];
    if (message) notice(message);
    else if (error instanceof TypeError) notice("未收到保存结果。文字已保留，恢复连接后请重试。");
    else failure(error);
  } finally {
    state.annotationSaving = false;
    for (const [control, disabled] of controls) control.disabled = disabled;
    if (epoch !== state.epoch && $("captureAnnotationQuote")) $("captureAnnotationQuote").disabled = !state.edition;
  }
};
$("captureAnnotationQuote").onclick = () => {
  const selection = window.getSelection?.();
  if (!selection?.anchorNode || !selection.rangeCount || !state.edition || $("document").hidden ||
      !$("document").contains(selection.getRangeAt(0).commonAncestorContainer)) {
    notice("先在笔记正文中选中一段文字，再关联出处。");
    return;
  }
  const quote = String(selection).trim();
  if (quote.length > 1000) { notice("请将引用缩短到 1,000 字以内。"); return; }
  if (!quote) { notice("所选文字为空，请重新选择。"); return; }
  state.annotationQuote = quote;
  state.annotationQuoteReanchored = true;
  personalAnchorPicker.reset();
  $("annotationQuote").textContent = `引用：${quote}`;
  if (!state.annotationEditingId) {
    $("cancelAnnotationEdit").textContent = "移除引用";
    $("cancelAnnotationEdit").hidden = false;
  }
};
$("captureAnnotationQuote").onmousedown = (event) => event.preventDefault();
$("cancelAnnotationEdit").onclick = () => {
  const editing = Boolean(state.annotationEditingId);
  state.annotationEditingId = "";
  state.annotationEditingAnchor = {};
  state.annotationQuote = "";
  state.annotationQuoteReanchored = false;
  state.annotationRevision = "";
  state.annotationRequestId = "";
  personalAnchorPicker.reset();
  if (editing) $("annotationText").value = "";
  $("annotationQuote").textContent = "";
  $("saveAnnotation").textContent = "保存补充";
  $("cancelAnnotationEdit").hidden = true;
  $("annotationText").focus();
};
function create() {
  updateContentMode();
  if (!$("createDialog").open) $("createDialog").showModal();
  window.dispatchEvent(new CustomEvent("learnnote:create"));
  materialBatch.open();
}
$("newNote").onclick = create;
$("welcomeNew").onclick = create;
for (const button of document.querySelectorAll("[data-close]"))
  button.onclick = () => button.closest("dialog").close();
let returnToCreation = false;
$("configureCreateModel").onclick = () => {
  $("settings").click();
  returnToCreation = $("settingsDialog").open && $("createDialog").open;
  document.querySelector('[data-settings-section="model"]')?.click();
};
$("createDialog").addEventListener("close", () => { returnToCreation = false; });
$("settingsDialog").addEventListener("close", () => {
  if ($("settingsDialog").open || !$("createDialog").open) return;
  updateCreateInputPresentation();
  if (!returnToCreation) return;
  returnToCreation = false;
  const next = $("configureCreateModel").hidden ? $("createSubmit") : $("configureCreateModel");
  next.scrollIntoView({ block: "nearest", behavior: "instant" });
  if (!next.disabled) next.focus({ preventScroll: true });
});
function updateCreateInputPresentation() {
  const files = materialBatch.items;
  const hasVideo = files.some(item => item.kind === "task");
  const hideVideoOptions = state.input === "browser" || (state.input === "file" && !hasVideo);
  $("contentModeChoices").hidden = hideVideoOptions;
  $("contentModeExplanation").hidden = state.input !== "url";
  $("routeDetails").hidden = hideVideoOptions || document.querySelector('[name="contentMode"]:checked')?.value === "subtitles";
  $("pageDataLimits").hidden = state.input === "file";
  $("generationOptions").hidden = hideVideoOptions;
  if ($("configureCreateModel")) $("configureCreateModel").hidden = hideVideoOptions || state.modelConnectionReady || document.querySelector('[name="contentMode"]:checked')?.value === "subtitles";
  $("materialEncodingChoice").hidden = !files.some(item => /\.(md|markdown|txt|html?)$/i.test(item.file.name));
  if (state.input !== "file") {
    updateContentMode();
    $("createSubmit").disabled = state.busy;
  }
  materialBatch.render();
}
const materialBatch = installMaterialBatch({ state, options, updatePresentation: updateCreateInputPresentation, refresh: refreshMaterials,
  openResult: async ({ kind, result }) => {
    const id = result.task_id || result.material?.material_id;
    const item = state.items.find(item => item.id === id && item.kind === kind)
      || { ...(kind === "material" ? result.material : result.task), id, kind };
    if (id) await openItem(item);
  },
});
for (const button of document.querySelectorAll("[data-input]"))
  button.onclick = () => {
    if (state.busy) return;
    if (state.input === "file" && button.dataset.input !== "file") materialBatch.pause();
    state.input = button.dataset.input;
    for (const el of document.querySelectorAll("[data-input]"))
      el.setAttribute("aria-pressed", String(el === button));
    for (const kind of ["url", "file", "browser"])
      $(kind + "Input").hidden = kind !== state.input;
    $("createSubmit").hidden = state.input === "browser";
    updateCreateInputPresentation();
    $("createStatus").textContent = "";
  };
$("createForm").onsubmit = async (e) => {
  e.preventDefault();
  if (state.busy) return;
  if (state.input === "file") { await materialBatch.submit(); return; }
  state.busy = true;
  $("createSubmit").disabled = true;
  $("createStatus").textContent = "正在提交，请稍候…";
  try {
    let result,
      kind = "task";
    if (state.input === "url") {
      if (!$("url").value.trim()) throw new Error("请先粘贴视频地址。");
      result = await api("/api/tasks/from-current-page", {
        method: "POST",
        body: JSON.stringify({
          page_url: $("url").value.trim(),
          options: options(),
        }),
      });
    }
    await refreshMaterials();
    const id = result.task_id || result.material?.material_id;
    const item =
      state.items.find((i) => i.id === id && i.kind === kind) ||
      (kind === "material"
        ? { ...result.material, id, kind }
        : { ...result.task, id, kind });
    $("createDialog").close();
    if (item) await openItem(item);
    $("url").value = "";
    $("createStatus").textContent = "";
  } catch (error) {
    $("createStatus").textContent = error.message;
  } finally {
    state.busy = false;
    $("createSubmit").disabled = false;
  }
};
$("taskStatus").onclick = async (e) => {
  const button = e.target.closest("[data-task-action]");
  if (!button || state.taskAction) return;
  const selected = state.selected,
    actionEpoch = state.epoch,
    action = button.dataset.taskAction;
  if (action === "diagnostics") {
    await workspaceTools.diagnostics().catch(failure);
    return;
  }
  if (action === "source") {
    await openSource(undefined, selected).catch(failure);
    return;
  }
  if (action === "new") {
    $("newNote").click();
    if (selected.page_url) {
      document.querySelector('[data-input="url"]').click();
      $("url").value = selected.page_url;
    }
    return;
  }
  state.taskAction = { id: selected.id, action };
  renderStatus();
  try {
    let startOptions, startQuery = "";
    if (action === "start") {
      const selectedOptions = options(), snapshot = JSON.stringify(selectedOptions);
      startOptions = { ...selectedOptions, llm_base_url: selectedOptions.llm_base_url || state.health.default_llm_base_url, llm_model: selectedOptions.llm_model || state.health.default_llm_model };
      const scopes = await reviewTaskModelData({ task: selected, options: startOptions, health: state.health,
        isCurrent: () => state.selected?.id === selected.id && JSON.stringify(options()) === snapshot });
      if (!scopes) return;
      startQuery = "?" + new URLSearchParams(scopes);
    }
    if (!selectedSourceCurrent({ ...selected, epoch: actionEpoch })) return;
    state.selectedControlPending = { id: selected.id, kind: selected.kind, epoch: actionEpoch };
    invalidateSelectedReads();
    await api(`/api/tasks/${selected.id}/${action}${startQuery}`, {
      method: "POST",
      body: JSON.stringify(
        action === "cancel"
          ? {}
          : ["resume", "retry-summary"].includes(action)
            ? {
                ...selected.options,
                use_saved_connection: Boolean(state.model.use_saved_connection),
                ...(state.model.base_url
                  ? {
                      llm_base_url: state.model.base_url,
                      llm_model: state.model.model,
                    }
                  : {}),
                ...(state.key ? { llm_api_key: state.key } : {}),
              }
            : startOptions || options(),
      ),
    });
    state.selectedControlPending = null;
    if (selectedSourceCurrent({ ...selected, epoch: actionEpoch })) { invalidateSelectedReads(); refreshSelectedTask(selected.id); }
    await refresh();
  } catch (error) {
    failure(error);
  } finally {
    state.taskAction = null;
    const pending = state.selectedControlPending;
    state.selectedControlPending = null;
    if (selectedSourceCurrent(pending)) { invalidateSelectedReads(); refreshSelectedTask(pending.id); }
    if (state.selected) renderStatus();
  }
};

$("settings").onclick = () => {
  const provider = presets[state.model.provider]
    ? state.model.provider
    : "deepseek";
  $("provider").value = provider;
  $("baseUrl").value = state.model.base_url || presets[provider][0];
  $("model").value = state.model.model || presets[provider][1];
  $("apiKey").value = state.key;
  $("settingsDialog").showModal();
};
$("provider").onchange = () => {
  [$("baseUrl").value, $("model").value] = presets[$("provider").value];
  $("apiKey").value = "";
};
$("settingsForm").onsubmit = async (e) => {
  e.preventDefault();
  const collect = () => ({
    provider: $("provider").value,
    base_url: $("baseUrl").value.trim().replace(/\/+$/, ""),
    model: $("model").value.trim(),
    api_key: $("apiKey").value.trim(),
  });
  const draft = collect();
  const snapshot = JSON.stringify(draft);
  const epoch = (state.modelSaveEpoch = (state.modelSaveEpoch || 0) + 1);
  $("savePreferences").disabled = true;
  $("settingsStatus").textContent = "正在保存模型连接…";
  try {
    const result = await api("/api/model/connection", {
      method: "PUT",
      body: JSON.stringify({
        ...draft,
        use_saved_connection:
          Boolean(state.model.use_saved_connection) &&
          draft.base_url === state.model.base_url &&
          !draft.api_key,
      }),
    });
    if (epoch !== state.modelSaveEpoch) return;
    state.model = result.model;
    state.key = "";
    state.modelConnectionReady = Boolean(result.configured);
    state.modelConnectionMessage = result.message;
    state.modelConnectionStorage = result.storage;
    try { localStorage.setItem("learnnote.desk.model", JSON.stringify(state.model)); }
    catch { /* The backend owns the saved connection, the browser cache is optional. */ }
    window.dispatchEvent(new CustomEvent("learnnote:settings"));
    if (JSON.stringify(collect()) === snapshot) {
      $("apiKey").value = "";
      $("apiKey").placeholder = result.configured
        ? "已保存；留空继续使用，填写可替换"
        : "填写 API Key";
      if (!window.LearnNoteSettings?.modelSaved()) $("settingsDialog").close();
      notice(result.message);
    } else {
      $("settingsStatus").textContent =
        result.message + " 保存期间的新修改仍在此处，尚未保存。";
      window.LearnNoteSettings?.updateDirty();
    }
  } catch (error) {
    $("settingsStatus").textContent = "未能保存：" + error.message;
  } finally {
    $("savePreferences").disabled = false;
  }
};
$("theme").onclick = null; // installSettings wires the shared reading settings adapter.
let reviewSession = 0, reviewRender = 0, reviewQuiz = null;
$("reviewDialog").addEventListener("close", () => {
  if ($("reviewDialog").open) return; // A queued close event may follow a newer open.
  reviewSession++; reviewRender++; reviewQuiz?.dispose(); reviewQuiz = null;
});
let evidenceRequest = 0;
async function resolveSource(kind, id) {
  if (!["task", "material"].includes(kind) || typeof id !== "string" || !id) return null;
  const matches = state.items.filter(item => item.kind === kind && item.id === id);
  if (matches.length) return matches.length === 1 ? matches[0] : null;
  if (state.selected?.kind === kind && state.selected.id === id) return state.selected;
  try {
    const result = await api(kind === "task" ? `/api/tasks/${encodeURIComponent(id)}` : `/api/library/materials/${encodeURIComponent(id)}`);
    const record = kind === "task" ? result.task : result.material;
    return record && (record.material_id || record.id) === id ? { ...record, kind, id } : null;
  } catch (error) { if (error.status === 404) return null; throw error; }
}
async function openEvidenceSource(source, seconds, target = {}, request = ++evidenceRequest) {
  const same = state.selected?.kind === source.kind && state.selected?.id === source.id;
  let epoch = state.epoch;
  if (!same || state.editing) {
    if (!guard()) return;
    const loading = openItem(source, { check: false, openMedia: false });
    epoch = state.epoch;
    if (await loading === false) return;
    if (source.catalog) epoch = state.epoch;
  }
  if (epoch !== state.epoch || request !== evidenceRequest || state.selected?.kind !== source.kind || state.selected?.id !== source.id) return;
  await openSource(seconds, state.selected, target);
}
async function openEvidence(evidenceId, citation) {
  const request = ++evidenceRequest;
  const epoch = state.epoch;
  let result;
  try { result = await api(`/api/knowledge/evidence/${encodeURIComponent(evidenceId)}`); }
  catch (error) { if (epoch !== state.epoch || request !== evidenceRequest) return; throw error; }
  if (epoch !== state.epoch || request !== evidenceRequest) return;
  if (result.evidence?.evidence_id !== evidenceId) throw new Error("出处索引不一致，无法可靠定位。");
  let anchor = evidenceAnchor(result.evidence, state.items);
  if (!anchor && !(result.evidence.task_id && result.evidence.metadata?.material_id)) {
    const source = await resolveSource(result.evidence.task_id ? "task" : "material", result.evidence.task_id || result.evidence.metadata?.material_id);
    if (epoch !== state.epoch || request !== evidenceRequest) return;
    if (source) anchor = evidenceAnchor(result.evidence, [source]);
  }
  if (!anchor) throw new Error("引用来源已不在当前资料库，无法可靠定位。");
  await openEvidenceSource(anchor.source, anchor.start, { evidenceId, windowId: result.evidence.metadata?.window_id || "", ...(citation ? { citation } : {}) }, request);
}
async function openClaimEvidence(evidence, taskId) {
  const request = ++evidenceRequest, epoch = state.epoch;
  let anchor = claimEvidenceAnchor(evidence, taskId, state.items);
  if (!anchor) {
    const source = await resolveSource(evidence.kind === "document" ? "material" : "task", evidence.kind === "document" ? evidence.material_id : taskId);
    if (epoch !== state.epoch || request !== evidenceRequest) return;
    if (source) anchor = claimEvidenceAnchor(evidence, taskId, [source]);
  }
  if (!anchor) throw new Error("引用来源已不在当前资料库，无法可靠定位。");
  await openEvidenceSource(anchor.source, anchor.start, { evidenceId: evidence.evidence_id, windowId: evidence.window_id || "" }, request);
}
async function openCitation(citation, messageSource) {
  if (citation.evidence_id) return openEvidence(citation.evidence_id, citation);
  const request = ++evidenceRequest, epoch = state.epoch;
  let anchor = citationAnchor(citation, messageSource, state.items);
  if (!anchor) {
    const identified = citation?.source_kind != null || citation?.source_id != null;
    const source = await resolveSource(identified ? citation.source_kind : messageSource?.kind, identified ? citation.source_id : messageSource?.id);
    if (epoch !== state.epoch || request !== evidenceRequest) return;
    if (source) anchor = citationAnchor(citation, messageSource, [source]);
  }
  if (!anchor) throw new Error("这条回答没有可靠的来源定位，未猜测高亮位置。");
  await openEvidenceSource(anchor.source, anchor.start, { windowId: citation.window_id || "" }, request);
}

async function drawReview() {
  const card = state.cards[0], session = reviewSession, render = ++reviewRender;
  reviewQuiz?.dispose(); reviewQuiz = null;
  const current = () => session === reviewSession && render === reviewRender && $("reviewDialog").open && state.cards[0]?.card_id === card?.card_id;
  $("reviewContent").innerHTML = card
    ? `<p class="muted">待复习 ${state.cards.length} 张</p><h3 hidden>${esc(card.front)}</h3><div id="reviewQuiz"></div><label for="reviewReflection">先用自己的话解释要点；回答不会发送给模型</label><textarea id="reviewReflection" rows="3" maxlength="2000"></textarea><button id="recordReflection" class="primary">记录解释并显示答案</button><button id="skipReflection">跳过解释</button><p id="reviewReflectionStatus" role="status"></p><button id="reveal" class="primary" hidden>显示答案</button><div id="answer" hidden><p class="review-answer">${esc(card.back)}</p><div id="reviewSources"></div><p class="muted">记忆自评只调整 FSRS 复习时间，不计客观答对。</p><div class="rating">${["忘记了", "有些困难", "记住了", "很轻松"].map((label, i) => `<button data-rating="${i + 1}">${label}</button>`).join("")}</div><div class="tool-actions"><button id="editReviewCard">修改问题与答案</button><button id="deleteReviewCard" class="danger">永久删除卡片</button></div><div id="reviewCardEditor"></div></div>`
    : '<p>今天的复习已完成。</p><p class="muted">你可以回到笔记，继续阅读和整理。</p>';
  if (!card) return;
  const quiz = globalThis.LearnNoteQuiz.mount({
    container: $("reviewQuiz"), cardId: card.card_id, request: api, isCurrent: current,
    onQuestionState: active => { if (current()) $("reviewContent").querySelector("h3").hidden = active; },
    onSource: id => { $("reviewDialog").close(); openEvidence(id).catch(failure); },
  });
  reviewQuiz = quiz;
  const revealAnswer = () => {
    if (!current()) return;
    quiz.reveal();
    $("answer").hidden = false;
    $("reveal").hidden = true;
    $("recordReflection").hidden = true;
    $("skipReflection").hidden = true;
    $("reviewReflection").hidden = true;
  };
  $("editReviewCard").onclick = () => {
    $("reviewCardEditor").innerHTML = `<form id="reviewCardForm"><label for="reviewCardFront">问题</label><textarea id="reviewCardFront" required maxlength="1000">${esc(card.front)}</textarea><label for="reviewCardBack">答案</label><textarea id="reviewCardBack" required maxlength="4000">${esc(card.back)}</textarea><p class="muted">个人修改会保留原始出处和复习记录；旧填空保留作答时的题目。修改后会重新检查证据。</p><button class="primary">保存修改</button></form>`;
    $("reviewCardForm").onsubmit = async event => {
      event.preventDefault();
      const submit = event.submitter; if (submit?.disabled) return; if (submit) submit.disabled = true;
      try {
        const result = await api(`/api/study/cards/${encodeURIComponent(card.card_id)}/content`, { method: "PUT", body: JSON.stringify({front: $("reviewCardFront").value, back: $("reviewCardBack").value})});
        if (!current()) return;
        state.cards[0] = result.card; await drawReview();
      } catch (error) { if (current()) { failure(error); if (submit) submit.disabled = false; } }
    };
    $("reviewCardFront").focus();
  };
  $("deleteReviewCard").onclick = async () => {
    if (!confirm("永久删除这张卡片及其填空作答、评分和自评记录？原始资料不会删除。")) return;
    $("deleteReviewCard").disabled = true;
    try {
      await api(`/api/study/cards/${encodeURIComponent(card.card_id)}?confirm=delete_card`, {method: "DELETE"});
      if (!current()) return;
      state.cards = state.cards.filter(item => item.card_id !== card.card_id); await drawReview();
    } catch (error) { if (current()) { failure(error); $("deleteReviewCard").disabled = false; } }
  };
  $("reveal").onclick = revealAnswer;
  const reflectionKey = crypto.randomUUID();
  $("recordReflection").onclick = async () => {
    if ($("recordReflection").disabled) return;
    if (!$("reviewReflection").value.trim()) { $("reviewReflectionStatus").textContent = "写一句解释，或选择跳过本次解释。"; return; }
    $("recordReflection").disabled = true; $("skipReflection").disabled = true; quiz.reveal();
    try {
      await api("/api/study/activity", {method: "POST", body: JSON.stringify({kind: "self_assessment", source_id: `card:${card.card_id}`, idempotency_key: reflectionKey})});
      if (!current()) return;
      $("reviewReflectionStatus").textContent = "自我解释动作已保存在本机；解释文本未保存。"; revealAnswer();
    } catch (error) {
      if (!current()) return;
      $("reviewReflectionStatus").textContent = error.message || "无法保存自我解释记录。";
      $("recordReflection").disabled = false; $("skipReflection").disabled = false;
    }
  };
  $("skipReflection").onclick = revealAnswer;
  $("reviewSources").innerHTML = (card.source_evidence_ids || []).map(id => `<button data-evidence="${esc(id)}">查看出处</button>`).join("");
  try {
    const schedule = await api(`/api/study/cards/${encodeURIComponent(card.card_id)}/schedule-preview`);
    if (!current()) return;
    for (const choice of schedule.choices) {
      const button = $("reviewContent").querySelector(`[data-rating="${choice.rating}"]`); if (!button) continue;
      const seconds = choice.interval_seconds;
      const label = seconds < 3600 ? `${Math.max(1,Math.round(seconds/60))} 分钟后` : seconds < 86400 ? `${Math.round(seconds/3600)} 小时后` : `${Math.round(seconds/86400)} 天后`;
      const small = document.createElement("small"); small.textContent = label; button.append(small);
    }
  } catch { /* Review remains usable if only the preview request fails. */ }
}
async function startReview(courseId = "", taskId = "") {
  const session = ++reviewSession;
  reviewQuiz?.dispose(); reviewQuiz = null;
  $("reviewDialog").showModal(); $("reviewContent").textContent = "正在读取…";
  const current = () => session === reviewSession && $("reviewDialog").open;
  try {
    const initialized = await api("/api/study/plan/initialize", {method: "POST", body: JSON.stringify({timezone: Intl.DateTimeFormat().resolvedOptions().timeZone})});
    if (!current()) return;
    if (initialized.plan?.paused) {
      state.cards = []; $("reviewContent").textContent = "学习计划已暂停；在学习工作室恢复计划后可继续复习。"; return;
    }
    const result = await api(`/api/study/due?course_id=${encodeURIComponent(courseId)}&task_id=${encodeURIComponent(taskId)}`);
    if (!current()) return;
    state.cards = result.cards; drawReview();
  } catch (error) { if (current()) $("reviewContent").textContent = error.message; }
}
$("review").onclick = () => startReview();

$("reviewContent").onclick = async e => {
  const button = e.target.closest("[data-rating],[data-evidence]");
  if (!button || button.disabled) return;
  const session = reviewSession, render = reviewRender;
  const current = () => session === reviewSession && render === reviewRender && $("reviewDialog").open;
  let ratingControls = [];
  button.disabled = true;
  try {
    if (button.dataset.evidence) { $("reviewDialog").close(); await openEvidence(button.dataset.evidence); return; }
    ratingControls = [...$("reviewContent").querySelectorAll("[data-rating], #editReviewCard, #deleteReviewCard, #reviewCardForm button, #reviewCardForm textarea")];
    for (const control of ratingControls) control.disabled = true;
    const card = state.cards[0], cardId = card.card_id;
    const snapshot = JSON.stringify([Number(card.reps || 0), card.last_reviewed_at || ""]);
    if (state.reviewSubmission?.cardId !== cardId || state.reviewSubmission.snapshot !== snapshot) {
      state.reviewSubmission = {cardId, snapshot, key: crypto.randomUUID(), rating: Number(button.dataset.rating)};
    }
    const submission = state.reviewSubmission;
    const result = await api(`/api/study/cards/${cardId}/review`, {method: "POST", body: JSON.stringify({rating: submission.rating, idempotency_key: submission.key})});
    if (!current()) return;
    if (state.reviewSubmission === submission) state.reviewSubmission = null;
    if (result.card?.due_at) notice(`已记录，下次复习：${new Date(result.card.due_at).toLocaleString()}`);
    state.cards.shift(); drawReview();
  } catch (error) {
    if (!current()) return;
    failure(error);
    for (const control of ratingControls) control.disabled = false;
  }
};
window.addEventListener("beforeunload", (e) => {
  if (
    (state.editing && $("noteText").value !== state.text) ||
    $("annotationText").value.trim()
  ) {
    e.preventDefault();
    e.returnValue = "";
  }
});
async function loadKey() {
  try {
    return await loadModelConnection(state);
  } catch {
    // Older/public backends retain explicit per-page configuration.
    state.modelConnectionReady = false;
  }
}
async function initialize() {
  try {
    state.health = await api("/health");
    for (const provider of state.health.model_provider_presets || []) {
      if (!provider.key || !provider.base_url) continue;
      presets[provider.key] = [provider.base_url, provider.model];
      if (
        ![...$("provider").options].some(
          (option) => option.value === provider.key,
        )
      )
        $("provider").append(
          Object.assign(document.createElement("option"), {
            value: provider.key,
            textContent: provider.label || provider.key,
          }),
        );
    }
    if (!state.model.base_url && state.health.default_llm_base_url)
      state.model = {
        base_url: state.health.default_llm_base_url,
        model: state.health.default_llm_model,
        provider: state.health.default_llm_provider,
        use_saved_connection: Boolean(
          state.health.default_use_saved_connection,
        ),
      };
    await loadKey();
    await refresh();
    await applyRoute({ initial: true });
    window.LearnNoteUpdates?.startupCheck?.().catch(() => {});
  } catch (error) {
    failure(error);
  }
  setInterval(() => {
    if (!document.hidden || state.reading?.notify) refresh().catch(() => {});
  }, 5000);
}
initialize();

$("regenerate").onclick = async () => {
  const source = state.selected, epoch = state.epoch, routeEpoch = state.routeEpoch;
  const reuseTranscript =
    state.selected?.transcript_path &&
    !state.selected?.media_path &&
    !state.selected?.source_media_path;
  if (
    !guard() ||
    !confirm(
      reuseTranscript
        ? "使用已有字幕和当前模型重新生成总结？不下载视频或重复转写，手动修改仍保留。"
        : "使用当前模型设置重新整理？会创建新笔记，保留原笔记及修改。",
    )
  )
    return;
  $("regenerate").disabled = true;
  try {
    const result = await api(
      `/api/tasks/${source.id}/${reuseTranscript ? "retry-summary" : "rerun-from-media"}`,
      { method: "POST", body: JSON.stringify(options()) },
    );
    if (epoch === state.epoch && routeEpoch === state.routeEpoch && source.id === state.selected?.id && source.kind === state.selected?.kind)
      await openItem({ ...result.task, id: result.task_id, kind: "task" });
    else notice("重新整理的任务已创建，可从笔记列表打开。");
    await refresh();
  } catch (error) {
    failure(error);
  } finally {
    $("regenerate").disabled = false;
  }
};

function readRoute() {
  const [path, params = ""] = location.hash.slice(1).split("?");
  const query = new URLSearchParams(params || location.search);
  const match = path.match(/^(task|material)\/(.+)$/);
  try {
    return {
      kind: match?.[1] || "task",
      id: match ? decodeURIComponent(match[2]) : query.get("task"),
      tab: query.get("tab"),
      view: ["settings", "diagnostics"].includes(path)
        ? path
        : query.get("view"),
    };
  } catch {
    return { invalid: true };
  }
}
async function applyRoute({ initial = false } = {}) {
  globalThis.LearnNoteDiagnosticExport?.invalidate();
  const epoch = (state.routeEpoch = (state.routeEpoch || 0) + 1);
  const route = readRoute();
  if (!initial && !guard()) {
    history.replaceState(
      null,
      "",
      state.selected
        ? `#${state.selected.kind}/${encodeURIComponent(state.selected.id)}`
        : location.pathname,
    );
    return;
  }
  const approvedDraft = navigationDraftSnapshot();
  const restoreSelectedRoute = () => history.replaceState(null, "", state.selected
    ? `#${state.selected.kind}/${encodeURIComponent(state.selected.id)}` : location.pathname);
  if (route.invalid) {
    notice("链接格式无效，请从左侧重新选择笔记。");
    return;
  }
  let selectionEpoch = state.epoch, routeHash = location.hash;
  const routeSearch = location.search;
  const current = () => epoch === state.routeEpoch && selectionEpoch === state.epoch
    && routeHash === location.hash && routeSearch === location.search;
  const findItem = () => route.id && (state.items.find((i) => i.kind === route.kind && i.id === route.id)
    || (state.selected?.kind === route.kind && state.selected?.id === route.id ? state.selected : null));
  let item = findItem();
  if (route.id && !item) {
    try {
      const result = await api(route.kind === "material"
        ? `/api/library/materials/${encodeURIComponent(route.id)}` : `/api/tasks/${encodeURIComponent(route.id)}`);
      if (!current()) return;
      const record = route.kind === "material" ? result.material : result.task;
      if (!record || (record.material_id || record.id) !== route.id) throw new Error("来源读取失败，请刷新后重试。");
      item = { ...record, kind: route.kind, id: route.id };
    } catch (error) {
      if (!current()) return;
      if (error.status !== 404) throw error;
    }
  }
  if (!current()) return;
  if (approvedDraft !== navigationDraftSnapshot() && !guard()) {
    restoreSelectedRoute();
    return;
  }
  if (
    item &&
    (state.selected?.id !== item.id || state.selected?.kind !== item.kind)
  ) {
    const opening = openItem(item, { remember: !initial, check: false });
    selectionEpoch = state.epoch;
    routeHash = location.hash;
    if (await opening === false) {
      if (current()) restoreSelectedRoute();
      return;
    }
    if (item.catalog) { selectionEpoch = state.epoch; routeHash = location.hash; }
  } else if (route.id && !item) {
    notice("这份内容不存在或已被删除，请从左侧重新选择。");
    return;
  } else if (!route.id && !route.view && !initial) {
    showHome({ remember: false, check: false });
    return;
  }
  if (!current()) return;
  if (route.view === "settings") {
    if (!$("settingsDialog").open) $("settings").click();
    else
      $("settingsDialog")
        .querySelector("[data-settings-section][aria-pressed=true]")
        ?.focus();
    if (route.tab === "extension" && $("settingsDialog").open) window.LearnNotePairing?.open();
  } else if (route.view === "diagnostics" || route.tab === "diagnostics") {
    if (state.selected?.kind === "task") await workspaceTools.diagnostics();
    else await workspaceTools.storage();
  } else if (item && route.tab === "qa") window.LearnNoteAssistant?.open();
  else if (item && ["transcript", "media", "source"].includes(route.tab))
    await openSource();
  else if (item && ["frames", "slices"].includes(route.tab))
    $("sourceFrames")?.click();
}
window.addEventListener("hashchange", () => applyRoute().catch(failure));

const workspaceTools = installTools({
  resolveSource,
  state,
  options,
  openItem,
  refresh: refreshMaterials,
  notice,
  guard,
  showHome,
  startReview,
  openEvidence,
  reloadAnnotations: () => loadAnnotations(state.epoch).catch(failure),
});

installProductWorkspace({
  resolveSource,
  tools: workspaceTools,
  showHome,
  state,
  options,
  openItem,
  openSource,
  openInlineSource,
  openCitation,
  refresh: refreshMaterials,
  notice,
  guard,
  loadKey,
});

installSettings({ state, notice, loadKey, guard });
installConnections({ state, notice, loadKey });

window.addEventListener("learnnote:annotations", () =>
  loadAnnotations(state.epoch).catch(failure),
);

installInteractions({ state, drawList, showHome, navigateBack });
installPassageSearch({ state, api, timestamp, openItem, closeSource, openSource });
installLayout();
installProfile({state, notice, startReview});
const personalAnchorPicker = installAnnotationAnchors({ state, api, notice });
state.personalReview = installPersonalReview({ state, api, refreshNote: () => loadEdition(state.epoch) });
$("review").onclick = () => workspaceTools.studySettings();
