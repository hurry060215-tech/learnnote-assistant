import { installPasteMaterial } from "/web/paste-material.js";
import { api, escapeHtml as esc } from "/web/desk-api.js";
import { bindSampleSources, openSampleLesson } from "/web/sample-lesson.js";

function makeIcon(path) {
  return () => {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    const line = document.createElementNS(svg.namespaceURI, "path");
    line.setAttribute("d", path);
    svg.append(line);
    return svg;
  };
}
const icon = {
  link: makeIcon("M10 13a5 5 0 0 0 7 .2l3-3a5 5 0 0 0-7-7L11 5M14 11a5 5 0 0 0-7-.2l-3 3a5 5 0 0 0 7 7l2-2"),
  paste: makeIcon("M8 4H5a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-3M8 3h8v4H8zM8 12h8m-8 4h6"),
  bookmark: makeIcon("M6 3h12v18l-6-4-6 4z"),
  file: makeIcon("M6 18H5a3 3 0 0 1-3-3V6a2 2 0 0 1 2-2h6l2 3h8a2 2 0 0 1 2 2v6a3 3 0 0 1-3 3h-1M12 22V11m-4 4 4-4 4 4"),
  screen: makeIcon("M4 3h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2M10 7l5 3.5-5 3.5zM8 21h8"),
  arrow: makeIcon("M3 12h18m-7-7 7 7-7 7"),
  options: makeIcon("M3 7h5m4 0h9M3 17h10m4 0h4M8 5h4v4H8zM13 15h4v4h-4z"),
  play: makeIcon("M8 5l11 7-11 7z"),
};

function noteRow(item, index) {
  const isVideo = item.kind === "task";
  const labels = { success: "笔记已完成", failed: "需要处理", cancelled: "已停止",
    running: "正在整理", cancelling: "正在停止", queued: item.awaiting_confirmation ? "等待开始" : "排队中" };
  const label = !isVideo ? "本地资料"
    : item.status !== "success" ? labels[item.status] || "正在整理"
    : item.summary_source === "subtitle-extract" ? "字幕已提取"
    : item.summary_source === "local-template" ? "字幕已保留 · 待生成总结" : labels.success;
  const date = (item.updated_at || item.created_at || "").slice(0, 10);
  return `<button class="recent-note" data-recent="${index}">
    <span class="recent-icon" data-kind="${isVideo ? "video" : "document"}" aria-hidden="true">${isVideo ? icon.play().outerHTML : icon.file().outerHTML}</span>
    <strong>${esc(item.title || "未命名笔记")}</strong>
    <span>${label}</span><time>${esc(date)}</time></button>`;
}

export function installHome(ctx, onContextChange) {
  const { state, openItem, notice } = ctx;
  const $ = id => document.getElementById(id);
  const home = $("welcome");
  window.addEventListener("learnnote:document", () => {
    if (state.selected?.kind === "material") bindSampleSources($("document"), state.text);
  });
  $("homeLocal").title = "选择文件，也可以直接拖到首页";
  async function importDocument(file, modal, epoch) {
    const data = new FormData();
    data.append("file", file);
    const result = await api("/api/library/materials/import", { method: "POST", body: data });
    const id = result.material?.material_id;
    if (!id) throw new Error("没有收到保存结果，请重试。");
    const item = { ...result.material, kind: "material", id };
    // An index refresh failure must not turn a successful import into a
    // second upload, or keep a readable document behind the dialog.
    await ctx.refresh().catch(() => notice("资料已保存，列表暂时无法刷新。"));
    if (!modal.open || epoch !== state.epoch) return;
    modal.close();
    try {
      if (await openItem(item) === false || state.selected?.id !== id || !state.edition) return;
      if (item.deduplicated) {
        const name = item.title?.slice(0, 55) || "已有资料";
        notice(state.edition.edited
          ? `原文已保存在《${name}》。已打开你的修订稿，点“来源”可查看原文。`
          : `已打开相同的《${name}》，没有重复导入。`);
      }
    } catch (error) { notice(error.message); }
  }
  $("openLesson").onclick = $("revisitLesson").onclick = () => {
    const epoch = state.epoch;
    openSampleLesson((file, modal) => importDocument(file, modal, epoch));
  };
  installPasteMaterial({ state, importDocument, notice });
  const input = $("homeUrl");
  input.before(icon.link());
  $("homeLocal").prepend(icon.file());
  $("homeBrowser").prepend(icon.screen());
  $("homePreferences").prepend(icon.options());
  $("homePaste").prepend(icon.paste());
  $("homeResume").querySelector(".resume-icon").append(icon.bookmark());
  $("homeResume").querySelector(".resume-action").append(icon.arrow());
  $("openLesson").querySelector(".sample-action").append(icon.play());
  $("welcomeNew").onclick = () => $("newNote").click();
  $("homeUrlForm").onsubmit = async (e) => {
    e.preventDefault();
    const button = e.submitter || e.currentTarget.querySelector("button");
    if (button.disabled) return;
    const typed = input.value, epoch = state.epoch;
    button.disabled = true;
    try {
      const result = await api("/api/source/normalize", {
        method: "POST",
        body: JSON.stringify({ value: $("homeUrl").value }),
      });
      if (epoch !== state.epoch || input.value !== typed || document.querySelector("dialog[open]")) return;
      $("url").value = result.source.normalized_url || result.source.url || "";
      $("newNote").click();
      document.querySelector('[data-input="url"]').click();
      $("createStatus").textContent =
        "链接已识别，确认处理方式后即可开始。";
    } catch (error) {
      notice(error.message);
    } finally {
      button.disabled = false;
    }
  };
  const inspect = document.createElement("button");
  inspect.type = "button";
  inspect.id = "inspectSource";
  inspect.textContent = "检查媒体可用性";
  $("urlInput").append(inspect);
  inspect.onclick = async () => {
    inspect.disabled = true;
    const input = $("url").value.trim();
    $("createStatus").textContent = "正在检查媒体候选，尚未创建任务…";
    try {
      const result = await api("/api/media/preflight-current-page", {
        method: "POST",
        body: JSON.stringify({
          page_url: input,
          resources: [],
          cookies: [],
          probe_limit: 3,
        }),
      });
      if (input !== $("url").value.trim()) return;
      $("createStatus").textContent =
        `${result.report.message} 候选 ${result.report.candidate_count} 个，可用 ${result.report.downloadable_count} 个。`;
    } catch (error) {
      $("createStatus").textContent = error.message;
    } finally {
      inspect.disabled = false;
    }
  };
  const resumeButton = $("homeResume"), resumeKey = "learnnote.last-reading-source";
  let lastReading = null, lastTitle = "", lookup;
  function showResume() {
    const item = lastReading && [...state.items, ...(state.recentMaterials || [])].find(row =>
      row.id === lastReading?.id && row.kind === lastReading.kind);
    if (item?.title) lastTitle = item.title;
    // The sidebar is paginated. A missing first-page row is not proof that
    // the last document was deleted. Only a complete listing can decide.
    if (lastReading && !item && !state.selected && !state.connectionError && state.materialBrowser?.value) {
      const catalog = state.materialBrowser;
      if (!catalog.query && (lastReading.kind === "task" || !catalog.value.has_more)) {
        lastReading = null;
        lastTitle = "";
      } else if (!lastTitle && lookup !== lastReading) {
        const previous = lookup = lastReading;
        ctx.resolveSource(previous.kind, previous.id).then(found => {
          if (lastReading !== previous) return;
          if (found) lastTitle = found.title || "未命名笔记";
          else lastReading = null;
          renderHome();
        }).catch(() => {
          if (lookup === previous) lookup = null;
        });
      }
    }
    $("resumeTitle").textContent = lastTitle;
    resumeButton.hidden = !lastReading || !lastTitle;
    resumeButton.classList.toggle("recent-note", !resumeButton.hidden);
  }
  function readLastSource() {
    try {
      const saved = JSON.parse(localStorage.getItem(resumeKey));
      lastReading = saved && ["task", "material"].includes(saved.kind) && typeof saved.id === "string" && saved.id
        ? { kind: saved.kind, id: saved.id } : null;
    } catch { /* Keep the current session's reference if storage is unavailable. */ }
    lastTitle = "";
    showResume();
  }
  readLastSource();
  window.addEventListener("storage", event => {
    if (event.key === resumeKey || event.key === null) { readLastSource(); renderHome(); }
  });
  window.addEventListener("learnnote:document", () => {
    const item = state.selected;
    if (!item?.id || !(item.kind === "material" || (item.kind === "task" && (item.status === "success" || item.note_path)))) return;
    lastReading = { kind: item.kind, id: item.id };
    lastTitle = item.title || "";
    try { localStorage.setItem(resumeKey, JSON.stringify(lastReading)); } catch {}
    showResume();
  });
  window.addEventListener("learnnote:selection", event => {
    if (!event.detail) renderHome();
  });
  resumeButton.onclick = async () => {
    const previous = lastReading, epoch = state.epoch;
    if (!previous || resumeButton.disabled) return;
    resumeButton.disabled = true;
    try {
      const item = await ctx.resolveSource(previous.kind, previous.id);
      if (epoch !== state.epoch || lastReading !== previous) return;
      if (item) await openItem(item);
      else {
        lastReading = null;
        try { localStorage.removeItem(resumeKey); } catch {}
        renderHome();
        notice("上次阅读的内容已移除。");
      }
    } catch (error) { notice(error.message); }
    finally { resumeButton.disabled = false; }
  };
  $("homeLocal").onclick = () => {
    $("newNote").click();
    document.querySelector('[data-input="file"]').click();
  };
  $("homeBrowser").onclick = () => {
    $("newNote").click();
    document.querySelector('[data-input="browser"]').click();
  };
  $("homePreferences").onclick = () => {
    $("settings").click();
    document.querySelector('[data-settings-section="notes"]')?.click();
  };
  $("runtimeSettings").onclick = () => $("settings").click();
  const depthDescriptions = {
    brief: "只看重点与时间轴",
    standard: "保留解释、例子与出处",
    deep: "展开推导与操作细节",
  };
  function syncDepth() {
    const depth = $("depth").value;
    for (const control of home.querySelectorAll("[data-home-depth]")) {
      const selected = depth === control.dataset.homeDepth;
      control.classList.toggle("active", selected);
      control.setAttribute("aria-pressed", String(selected));
    }
    $("homeModeSummary").textContent = depthDescriptions[depth];
  }
  for (const control of home.querySelectorAll("[data-home-depth]")) {
    control.onclick = () => {
      $("depth").value = control.dataset.homeDepth;
      $("depth").dispatchEvent(new Event("change", { bubbles: true }));
    };
  }
  $("depth").addEventListener("change", syncDepth);
  window.addEventListener("learnnote:settings", syncDepth);
  syncDepth();
  function renderHome() {
    const h = state.health;
    if (!h.app_version) return;
    home.dataset.ready = "true";
    const configured = state.model.use_saved_connection
      ? Boolean(state.modelConnectionReady)
      : Boolean(
          state.key ||
            (h.llm_model_configured &&
              (!state.model.base_url ||
                state.model.base_url === h.default_llm_base_url)),
        );
    $("runtimeSummary").textContent =
      (configured ? "文字模型已配置" : "文字模型待配置") +
      " · " +
      (h.local_asr_available ? "转写组件可用" : "优先字幕");
    if (!$("runtimeDetails").dataset.initialized) {
      const details = $("runtimeDetails");
      try { details.open = localStorage.getItem("learnnote.runtime.expanded") === "true"; } catch {}
      details.dataset.initialized = "true";
      details.addEventListener("toggle", () => {
        try { localStorage.setItem("learnnote.runtime.expanded", String(details.open)); } catch {}
      });
    }

    $("runtimeModel").textContent =
      (state.model.model || h.default_llm_model || "未选择模型") +
      (configured
        ? state.model.use_saved_connection
          ? " · 使用账号连接"
          : ""
        : state.model.use_saved_connection
          ? " · 账号连接待检查"
          : " · 尚未配置 Key");
    $("runtimeAsr").textContent = h.local_asr_available
      ? "本地转写组件可用"
      : "优先字幕 · 本地转写未就绪";
    $("runtimeExtension").textContent = state.connectionError
      ? "本机服务连接中断"
      : h.extension_connected
        ? "已连接"
        : "等待浏览器扩展";
    $("runtimeQueue").textContent =
      state.items.filter((i) =>
        ["queued", "running", "cancelling"].includes(i.status),
      ).length + " 个任务";
    $("homeLibraryCount").textContent = (state.items.filter(item => item.kind === "task").length + (state.materialTotal ?? state.items.filter(item => item.kind === "material").length)) + " 份内容";
    showResume();
    const recentItems = [...state.items.filter(item => item.kind === "task"), ...(state.recentMaterials || state.items.filter(item => item.kind === "material"))]
      .filter(item => !lastReading || item.id !== lastReading.id || item.kind !== lastReading.kind)
      .sort((a, b) => (b.updated_at || b.created_at || "").localeCompare(a.updated_at || a.created_at || "")).slice(0, 6);
    const recentMarkup = recentItems.map(noteRow).join("");
    const empty = !recentItems.length && !state.materialTotal && resumeButton.hidden;
    $("recentTitle").textContent = empty ? "从示例开始" : "最近学习";
    $("openLesson").hidden = !empty;
    $("revisitLesson").hidden = empty;
    $("homeLibraryCount").hidden = empty;
    if ($("homeRecentList").dataset.renderedRecent !== recentMarkup) {
      $("homeRecentList").innerHTML = recentMarkup;
      $("homeRecentList").dataset.renderedRecent = recentMarkup;
    }
    $("homeRecentList")
      .querySelectorAll("[data-recent]")
      .forEach(
        (b) =>
          (b.onclick = () =>
            openItem(recentItems[Number(b.dataset.recent)]).catch((e) =>
              notice(e.message),
            )),
      );
    onContextChange();
  }
  window.addEventListener("learnnote:library", renderHome);
  window.addEventListener("learnnote:settings", renderHome);
  renderHome();
  return renderHome;
}
