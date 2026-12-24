import { installReaderFind } from "/web/reader-find.js";
import { installReaderActions, renderAnswer } from "/web/reader-actions.js";
import { executionLabel, openSkillShelf } from "/web/skill-shelf.js";
import { installHome } from "/web/desk-home.js?v=reading-20261224";
import { assistantStream } from "/web/desk-chat-stream.js";
import { answerWarning, editLongReply, supplementAction } from "/web/assistant-supplement.js";
import { createDraftStore } from "/web/desk-drafts.js?v=study-20261214";
import { createAssistantConversations } from "/web/assistant-session.js";
import { installSummaryVersions } from "/web/desk-summary-versions.js";
import { createOutlineControls } from "/web/desk-note-controls.js?v=reading-20261224";
import { installAssistantOperations } from "/web/assistant-operations.js";
import { installAssistantRuns } from "/web/assistant-runs.js";
import { api, escapeHtml as esc, timestamp, taskAsset } from "/web/desk-api.js";
const svg = (paths) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths}</svg>`;
const icons = {
  book: svg('<path d="M3 4h7l2 2 2-2h7v16h-7l-2 1-2-1H3zM12 6v15"/>'),
  plus: svg('<path d="M12 5v14M5 12h14"/>'),
  ai: svg(
    '<path d="m12 3 2.6 6.4L21 12l-6.4 2.6L12 21l-2.6-6.4L3 12l6.4-2.6z"/>',
  ),
  settings: svg(
    '<path d="M4 7h16M4 17h16"/><circle cx="9" cy="7" r="3"/><circle cx="15" cy="17" r="3"/>',
  ),
  menu: svg('<path d="M4 6h16M4 12h16M4 18h16"/>'),
  refresh: svg('<path d="M20 8a8 8 0 1 0 0 8M20 3v5h-5"/>'),
  theme: svg('<path d="M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11z"/>'),
  history: svg('<path d="M3 5v5h5M3 10a9 9 0 1 1 1 8M12 7v5l4 2"/>'),
  outline: svg('<path d="M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1"/>'),
  review: svg('<path d="M5 4h14v17l-7-4-7 4zM8 9l3 3 5-5"/>'),
  folder: svg('<path d="M3 6h7l2 3h9v11H3z"/>'),
};
export function installProductWorkspace(ctx) {
  const {
      state,
      options,
      openItem,
      openSource,
      openInlineSource,
      refresh,
      notice,
      guard,
      loadKey,
    } = ctx,
    $ = (id) => document.getElementById(id);
  for (const [id, icon, label] of [
    ["newNote", "plus", "新建笔记"],
    ["settings", "settings", "设置"],
    ["review", "review", "复习"],
    ["courses", "folder", "学习空间"],

    ["refresh", "refresh", ""],
    ["theme", "theme", ""],
  ])
    if ($(id))
      $(id).innerHTML = icons[icon] + (label ? `<span>${label}</span>` : "");
  document.querySelector(".brand").innerHTML =
    '<img class="brand-mark" src="/web/learnnote-mark-128.png" width="32" height="32" alt=""><strong>LearnNote</strong>';
  for (const [id, path, label] of [
    ["edit", '<path d="m4 16 11-11 4 4L8 20H4zM13 7l4 4"/>', "编辑"],
    [
      "source",
      '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="m10 8 6 4-6 4z"/>',
      "来源",
    ],
    ["export", '<path d="M12 3v12M8 11l4 4 4-4M4 16v5h16v-5"/>', "导出"],
    [
      "moreTools",
      '<path d="M4 5h6v6H4zM14 5h6v6h-6zM4 15h6v6H4zM14 15h6v6h-6z"/>',
      "学习工具",
    ],
  ]) {
    const button = $(id);
    if (!button) continue;
    button.innerHTML = svg(path) + `<span>${label}</span>`;
    button.setAttribute("aria-label", label);
    button.title = label;
  }
  $("export").hidden = false;
  $("generationOptions").open = false;
  const playback = document.createElement("div");
  playback.className = "playback-controls";
  playback.innerHTML =
    '<label>播放速度<select id="playbackRate"><option value="0.75">0.75×</option><option value="1" selected>1×</option><option value="1.25">1.25×</option><option value="1.5">1.5×</option><option value="2">2×</option></select></label><label class="check"><input id="followTranscript" type="checkbox" checked>跟随字幕</label>';
  $("sourcePanel").querySelector("header").after(playback);
  $("playbackRate").onchange = () => {
    $("player").defaultPlaybackRate = Number($("playbackRate").value);
    $("player").playbackRate = Number($("playbackRate").value);
  };
  const toolbar = document.querySelector(".toolbar");
  const launch = document.createElement("button");
  launch.id = "aiAssistant";
  launch.className = "assistant-launch";
  launch.innerHTML = icons.ai + "<span>全局助手</span>";
  launch.title = "全局助手";
  launch.setAttribute("aria-expanded", "false");
  launch.setAttribute("aria-label", "全局助手");
  const shelfButton = document.createElement("button");
  shelfButton.id = "studySkills";
  shelfButton.type = "button";
  shelfButton.setAttribute("aria-label", "学习技能库");
  shelfButton.setAttribute("aria-keyshortcuts", "Control+k Meta+k");
  shelfButton.title = "学习技能与操作（Ctrl / ⌘ + K）";
  shelfButton.innerHTML = icons.book + "<span>技能库</span><kbd>" + (/Mac/.test(navigator.platform) ? "⌘ K" : "Ctrl K") + "</kbd>";
  toolbar.append(shelfButton, launch);
  const pane = document.createElement("aside");
  pane.id = "assistantPanel";
  pane.className = "assistant-panel";
  pane.hidden = true;
  pane.innerHTML = `<header><strong>${icons.ai} 全局助手</strong><span id="assistantSourceTag" class="assistant-source-tag">自由提问</span><div><button id="fullAssistant" title="铺满工作区">全屏</button><button id="closeAssistant" aria-label="关闭 全局助手">×</button></div></header><div id="assistantHistory" class="assistant-history" role="log" aria-live="polite"></div><div class="assistant-prompts"><header><span>可以试试</span><button id="hideAssistantPrompts" type="button" title="隐藏快捷建议">隐藏</button></header><div class="assistant-prompt-items"><span class="assistant-prompt-item"><button data-prompt="你有哪些功能？怎么使用？" data-prompt-key="help">使用帮助</button><button data-dismiss-prompt="help" aria-label="关闭使用帮助建议">×</button></span><span class="assistant-prompt-item"><button data-prompt="总结这份内容的核心观点，并给出对应出处" data-prompt-key="summary">总结要点</button><button data-dismiss-prompt="summary" aria-label="关闭总结要点建议">×</button></span><span class="assistant-prompt-item"><button data-prompt="解释这份内容中最重要的概念和它们的关系" data-prompt-key="explain">解释概念</button><button data-dismiss-prompt="explain" aria-label="关闭解释概念建议">×</button></span><span class="assistant-prompt-item"><button data-prompt="根据原文给出三道自测问题，并附上参考答案和出处" data-prompt-key="quiz">帮我自测</button><button data-dismiss-prompt="quiz" aria-label="关闭帮我自测建议">×</button></span></div></div><form id="aiForm"><label class="sr-only" for="aiQuestion">向全局助手提问</label><textarea id="aiQuestion" maxlength="1000" rows="3" required placeholder="问操作方法、查资料，或围绕当前内容提问…"></textarea><footer><small id="aiStatus" role="status"></small><button id="aiStop" type="button" hidden>停止</button><button id="aiSend" class="primary">发送</button></footer></form>`;
  document.body.append(pane);
  const assistantPrompts = pane.querySelector(".assistant-prompts");
  installAssistantOperations(ctx);
  installAssistantRuns(ctx);
  const conversations = createAssistantConversations();
  const newTopic = document.createElement("button");
  newTopic.type = "button";
  newTopic.textContent = "新话题";
  newTopic.title = "开始新话题，保留记录但不沿用之前的对话上下文";
  pane.querySelector("header > div").prepend(newTopic);
  newTopic.onclick = async () => {
    const source = state.selected;
    const topicScope = source ? `${source.kind}:${source.id}` : "global";
    conversations.reset(topicScope);
    previousSkill = "";
    cancelSourceRequest();
    setSkill("auto");
    const loading = loadHistory(), epoch = assistantEpoch;
    await loading;
    if (visibleSource !== topicScope || epoch !== assistantEpoch) return;
    $("aiStatus").textContent = "已开始新话题，历史记录和未发送草稿仍保留。";
    $("aiQuestion").focus();
  };
  const skillControls = document.createElement("div");
  skillControls.className = "assistant-skill-controls";
  skillControls.innerHTML =
    '<p id="skillExecution" role="status">发送后显示实际读取范围与处理方式</p><button id="skillCatalog" type="button">查看能力目录</button>';
  const assistantOptions = document.createElement("details");
  assistantOptions.className = "assistant-options";
  assistantOptions.innerHTML = "<summary>处理详情</summary>";
  assistantOptions.append(skillControls);
  pane.querySelector("#aiForm").before(assistantOptions);
  const scopeLabel = document.createElement("div");
  scopeLabel.id = "assistantScope";
  scopeLabel.className = "assistant-scope";
  scopeLabel.innerHTML = '<button type="button" id="chooseSkill">自动选择</button><button type="button" id="askThisSource" hidden>只问本篇</button><span id="activeSkillScope"></span><button type="button" id="resetSkill" aria-label="取消选定技能" hidden>×</button>';
  $("aiForm").prepend(scopeLabel);
  let skills = [], features = [], selectedSkill = "auto", skillRequest;
  function showSkill() {
    const skill = skills.find(item => item.id === selectedSkill);
    $("chooseSkill").textContent = skill?.name || (selectedSkill === "auto" ? "自动选择" : "技能待加载");
    $("resetSkill").hidden = selectedSkill === "auto";
    $("askThisSource").hidden = !state.selected || selectedSkill !== "auto" || !skills.some(item => item.id === "note.qa");
    $("askThisSource").textContent = state.selected?.kind === "material" ? "在本篇查找" : "问这篇笔记";
    $("activeSkillScope").textContent = skill ? executionLabel(skill, state.selected, state) : "";
  }
  function setSkill(id) {
    selectedSkill = id;
    showSkill();
    saveDraft();
  }
  async function loadSkills() {
    if (skillRequest) return skillRequest;
    skillRequest = api("/api/assistant/skills").then(catalog => {
      skills = catalog.skills;
      features = catalog.features || [];
      showSkill();
    }).catch(error => {
      $("skillExecution").textContent = "能力目录暂不可用：" + error.message;
    }).finally(() => { skillRequest = null; });
    return skillRequest;
  }
  loadSkills();
  window.addEventListener("learnnote:settings", showSkill);
  function skillInfo(id) {
    return (
      skills.find((s) => s.id === id) || {
        id: id || "note.qa",
        name: "历史内容问答",
        scope: "source",
        requires_source: true,
      }
    );
  }
  function openAction(id) {
    const settings = id.match(
      /^settings_(model|transcriber|notes|processing|appearance|storage)$/,
    );
    if (settings) {
      $("settings").click();
      document
        .querySelector(`[data-settings-section="${settings[1]}"]`)
        ?.click();
      return;
    }
    const actions = {
      create: () => $("newNote").click(),
      browser: () => {
        $("newNote").click();
        document.querySelector('[data-input="browser"]').click();
      },
      courses: () => $("courses").click(),
      review: () => $("review").click(),
      storage: () => ctx.tools.storage(),
      diagnostics: () =>
        state.selected?.kind === "task"
          ? ctx.tools.diagnostics()
          : ctx.tools.storage(),
      export: () =>
        state.selected
          ? $("export").click()
          : notice("先选择一份笔记，再导出。"),
      tools: () =>
        state.selected ? $("moreTools").click() : notice("先选择一份笔记。"),
      select_note: () => {
        if ($("menu").getAttribute("aria-expanded") !== "true") $("menu").click();
        $("search").focus();
      },
      home: () => ctx.showHome(),
    };
    if (Object.hasOwn(actions, id)) actions[id]();
  }
  const sourceRequest = document.createElement("button");
  sourceRequest.className = "skill-request";
  sourceRequest.hidden = true;
  $("sidebar").querySelector(".search").before(sourceRequest);
  let waitingForSource = null;
  let suggestion = "";
  function cancelSourceRequest() {
    waitingForSource = null;
    sourceRequest.hidden = true;
  }
  sourceRequest.onclick = cancelSourceRequest;
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !document.querySelector("dialog[open]")) cancelSourceRequest();
  });
  function useSkill(skill, question = skill.example) {
    if (pending) { notice("请等当前回答结束，或先停止回答。"); return; }
    cancelSourceRequest();
    if (!state.selected && skill.requires_source) {
      if (!state.items.length && !state.materialTotal && !$("openLesson").hidden) {
        if (!pane.hidden) toggleAssistant(false);
        $("openLesson").click();
        const lesson = document.querySelector(".sample-lesson");
        waitingForSource = { skill, question };
        lesson.addEventListener("close", () => {
          if (waitingForSource?.skill === skill) cancelSourceRequest();
        }, { once: true });
        return;
      }
      waitingForSource = { skill, question };
      sourceRequest.textContent = "选笔记使用“" + skill.name + "” ×";
      sourceRequest.setAttribute("aria-label", "取消选择笔记 · " + skill.name);
      sourceRequest.hidden = false;
      if (!pane.hidden) toggleAssistant(false);
      openAction("select_note");
      return;
    }
    if (pane.hidden) toggleAssistant(true);
    const field = $("aiQuestion");
    if (!field.value.trim() || field.value === suggestion) {
      field.value = question || "";
      suggestion = field.value;
    } else {
      $("aiStatus").textContent = "已保留你的提问，发送前可以继续修改。";
    }
    setSkill(skill.id);
    field.focus();
  }
  installReaderActions({
    state, notice,
    ask(text) {
      if (pending) { notice("请先等当前回答结束。"); return; }
      if (pane.hidden) toggleAssistant(true);
      const field = $("aiQuestion");
      const prompt = state.selected.kind === "material" ? text : `解释这段原文，并列出依据：\n${text}`;
      const combined = field.value.trim() ? `${field.value}\n\n${text}` : prompt;
      if (combined.length > field.maxLength) {
        notice("问题和选段合计超过 1,000 字，请缩短后再试。");
        return;
      }
      field.value = combined;
      suggestion = "";
      setSkill("note.qa");
      field.focus();
    },
  });
  async function openShelf() {
    if (!skills.length) await loadSkills();
    if (document.querySelector("dialog[open]")) return;
    openSkillShelf({
      skills, features, state, selected: state.selected, choose: useSkill, retry: openShelf,
      canTryLesson: !state.items.length && !state.materialTotal && !$("openLesson").hidden,
      navigate(id) {
        if (id === "select_note" && !pane.hidden) toggleAssistant(false);
        openAction(id);
      },
      async clearHistory() {
        await api("/api/assistant/history?confirm=clear_assistant_history", { method: "DELETE" });
        if (!pane.hidden) loadHistory();
      },
    });
  }
  $("askThisSource").onclick = () => {
    if (!state.selected || pending) return;
    setSkill("note.qa");
    $("aiQuestion").focus();
  };
  $("resetSkill").onclick = () => { setSkill("auto"); $("aiQuestion").focus(); };
  shelfButton.onclick = $("chooseSkill").onclick = $("skillCatalog").onclick = openShelf;
  document.addEventListener("keydown", event => {
    if (event.defaultPrevented || event.isComposing || event.altKey || event.shiftKey ||
        document.querySelector("dialog[open]")) return;
    const shortcut = (event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k";
    const slash = event.key === "/" && event.target === $("aiQuestion") && !event.target.value;
    if (shortcut || slash) {
      event.preventDefault();
      openShelf();
    }
  });
  function updateAssistantSourceTag() {
    const source = state.selected;
    $("assistantSourceTag").textContent = source ? `来源：${source.title}` : "自由提问";
    $("assistantSourceTag").title = source ? `${source.kind}:${source.id}` : "不自动读取笔记或资料";
  }

  let assistantEpoch = 0,
    pending = false,
    activeRequest = null;
  let draftStorage;
  try {
    draftStorage = localStorage;
  } catch {}
  const localThreads = new Map(),
    drafts = createDraftStore(draftStorage);
  let visibleSource = "",
    previousSkill = "";
  function promptPreferences() {
    try {
      const saved = JSON.parse(localStorage.getItem("learnnote.assistant.prompts") || "{}");
      return saved && typeof saved === "object" && !Array.isArray(saved) ? saved : {};
    } catch {
      return {};
    }
  }
  function renderPromptVisibility(historyCount = 0) {
    const group = assistantPrompts;
    const empty = $("assistantHistory").querySelector(".assistant-empty");
    if (empty && historyCount === 0) empty.after(group);
    else if (group.parentElement === $("assistantHistory")) assistantOptions.before(group);
    const preferences = promptPreferences();
    const hiddenGroup = preferences.hidden === true || historyCount > 0;
    group.hidden = hiddenGroup;
    group.querySelectorAll("[data-prompt-key]").forEach((button) => {
      const dismissed = Array.isArray(preferences.dismissed) && preferences.dismissed.includes(button.dataset.promptKey);
      button.closest(".assistant-prompt-item").hidden = dismissed;
    });
  }
  function savePromptPreferences(value) {
    try { localStorage.setItem("learnnote.assistant.prompts", JSON.stringify(value)); } catch {}
    renderPromptVisibility(0);
  }
  window.addEventListener("learnnote:assistant-prompts", () => {
    renderPromptVisibility($('assistantHistory')?.querySelectorAll('.assistant-turn').length || 0);
  });
  $("hideAssistantPrompts").onclick = () => savePromptPreferences({ ...promptPreferences(), hidden: true });
  pane.querySelectorAll("[data-dismiss-prompt]").forEach((button) => {
    button.onclick = () => {
      const preferences = promptPreferences();
      const dismissed = new Set(preferences.dismissed || []);
      dismissed.add(button.dataset.dismissPrompt);
      savePromptPreferences({ ...preferences, dismissed: [...dismissed] });
    };
  });
  renderPromptVisibility(0);
  const saveDraft = () => {
    if (
      visibleSource &&
      drafts.set(visibleSource, $("aiQuestion").value, selectedSkill) === false &&
      $("aiQuestion").value.trim()
    )
      $("aiStatus").textContent = "浏览器未能保存草稿，刷新前请先复制输入。";
  };
  $("aiQuestion").addEventListener("input", () => { suggestion = ""; saveDraft(); });
  window.addEventListener("pagehide", saveDraft);
  $("aiQuestion").addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    if (!pending) $("aiForm").requestSubmit();
  });
  $("aiSend").title = "发送 · Enter；换行 Shift + Enter；Ctrl / ⌘ + Enter 兼容";
  function renderMessage(question, result, originalSource = state.selected) {
    const messageSource =
      result.skill && !result.skill.requires_source
        ? null
        : originalSource
          ? { ...originalSource }
          : null;
    const usedSkill = result.skill || skillInfo(result.skill_id);
    LearnNoteMarkdown.configure({
      safeNoteMediaUrl: (value) =>
        messageSource?.kind === "task"
          ? taskAsset(value, messageSource.id)
          : "",
    });
    const block = document.createElement("section");
    block.className = "assistant-turn";
    const warning = answerWarning(result);
    block.innerHTML = `<div class="assistant-question">${esc(question)}</div><details class="skill-trace"><summary>来源与处理方式</summary><strong>${esc(usedSkill.name)}</strong><code>${esc(usedSkill.id)}</code><em>${esc({ completed: "已完成", needs_source: "等待来源", needs_configuration: "需要配置", failed: "失败", local_extract: "摘录模式" }[result.execution?.state] || "对话记录")}</em><span>${usedSkill.requires_source ? esc(messageSource?.title || "当前内容") : usedSkill.scope === "library" ? "本地资料库 · 按关键词检索" : usedSkill.scope === "conversation" ? "通用对话 · 未自动读取资料" : "软件功能与状态 · 未读取笔记正文"} · ${result.source === "llm" ? "文字模型" : "本地执行 / 摘录"}</span></details><div class="assistant-answer"></div>${warning ? `<p class="muted">${esc(warning)}</p>` : ""}<div class="assistant-citations">${(result.citations || []).map((c, i) => `<button data-citation="${i}">${esc(c.label || c.time_range || "出处 " + (i + 1))}</button>`).join("")}</div><button type="button" class="save-ai-note"></button>`;
    renderAnswer(block.querySelector(".assistant-answer"), result.answer || result.message || "没有返回回答。",
      usedSkill.id, LearnNoteMarkdown.markdownToHtml);
    const answers = block.querySelector(".assistant-answer details");
    if (usedSkill.id === "study.quiz" && answers) answers.append(block.querySelector(".assistant-citations"));
    if (result.created_at && Number.isFinite(Date.parse(result.created_at))) {
      const time = document.createElement("time");
      time.className = "assistant-message-time";
      time.dateTime = result.created_at;
      time.textContent = "历史对话 · " + new Date(result.created_at).toLocaleString();
      block.querySelector(".assistant-question").after(time);
    }
    block.querySelectorAll("[data-citation]").forEach((b) => {
      b.type = "button";
      b.onclick = async () => {
        const citation = result.citations[Number(b.dataset.citation)] || {};
        try {
          await ctx.openCitation(citation, messageSource);
          if (!pane.hidden && !$("sourcePanel").hidden && b.isConnected &&
              (innerWidth <= 1100 || document.body.classList.contains("assistant-full"))) {
            // A narrow or full-screen assistant would cover the cited passage.
            toggleAssistant(false);
            const back = $("backToAnswer");
            back.hidden = false;
            back.onclick = () => toggleAssistant(true, b);
            $("sourcePanel").scrollIntoView({ block: "start", behavior: "instant" });
            back.focus({ preventScroll: true });
          }
        }
        catch (error) { notice(error.message || "这条回答没有可靠的来源定位。"); }
      };
    });
    const button = block.querySelector(".save-ai-note");
    const action = messageSource && supplementAction(question, result);
    if (!action) button.remove();
    else {
      const s = messageSource;
      const revision = state.revision || "";
      button.textContent = action.label;
      button.setAttribute("aria-live", "polite");
      async function save(text) {
        if (!button.isConnected || s.kind !== state.selected?.kind || s.id !== state.selected.id ||
            revision !== (state.revision || "")) {
          throw new Error("当前笔记已变化。请回到原笔记，重新核对回答。");
        }
        button.disabled = true;
        try {
          await api('/api/personal/' + s.kind + '/' + encodeURIComponent(s.id), {
            method: "POST", body: JSON.stringify({ text, anchor: { source_revision: revision } }),
          });
        } catch (error) {
          button.disabled = false;
          throw error;
        }
        button.textContent = "已保存为补充";
        button.setAttribute("aria-label", "回答已保存为个人补充");
        window.dispatchEvent(new CustomEvent("learnnote:annotations"));
      }
      button.onclick = () => {
        if (action.kind === "revise") {
          const field = $("aiQuestion");
          if (pending || (field.value.trim() && field.value.trim() !== question)) {
            notice(pending ? "请等当前回答完成。" : "已保留正在写的问题。请先发送或清空它。");
          } else {
            field.value = question;
            setSkill("note.qa");
            field.dispatchEvent(new Event("input", { bubbles: true }));
          }
          field.focus();
        } else if (action.kind === "edit") editLongReply(action.text, save);
        else save(action.text).catch(error => notice(error.message || "未能保存，请重试。"));
      };
    }
    if (result.actions?.length) {
      const actions = document.createElement("div");
      actions.className = "assistant-action-links";
      for (const action of result.actions) {
        const b = document.createElement("button");
        b.textContent = action.label;
        b.onclick = () => openAction(action.id);
        actions.append(b);
      }
      block.append(actions);
    }
    return block;
  }
  function revealTurn(history, turn) {
    if (!turn || !history.clientHeight) return;
    // Only move the history pane. Keep the question in sight as the answer
    // grows, or leave space for the opening answer after an unusually long ask.
    const top = history.getBoundingClientRect().top;
    const inset = parseFloat(getComputedStyle(history).paddingTop) || 0;
    const question = turn.getBoundingClientRect().top;
    const answer = turn.querySelector(".assistant-answer").getBoundingClientRect().top;
    history.scrollTop += Math.max(question - inset, answer - history.clientHeight * .55) - top;
  }
  let historyPosition = null;
  function rememberHistory() {
    const history = $("assistantHistory");
    const top = history.getBoundingClientRect().top;
    const turns = [...history.querySelectorAll(".assistant-turn")];
    // Closed details can still return cached descendant rectangles in Edge.
    const index = turns.findIndex(turn => !turn.closest(".assistant-older:not([open])")
      && turn.getBoundingClientRect().bottom > top);
    if (index < 0) return null;
    // Reloading a turn inserts its timestamp between question and answer.
    const answer = turns[index].querySelector(".assistant-answer");
    const insideAnswer = answer.getBoundingClientRect().top <= top;
    return { scope: visibleSource, count: turns.length, index, insideAnswer,
      offset: (insideAnswer ? answer : turns[index]).getBoundingClientRect().top - top,
      expanded: !!history.querySelector(".assistant-older")?.open };
  }
  function restoreHistory(scope, position) {
    const history = $("assistantHistory");
    const turns = history.querySelectorAll(".assistant-turn");
    if (position?.scope !== scope || turns.length !== position.count) {
      revealTurn(history, turns[turns.length - 1]);
      return;
    }
    const turn = turns[position.index], older = history.querySelector(".assistant-older");
    if (older && (position.expanded || older.contains(turn))) older.open = true;
    const anchor = position.insideAnswer ? turn.querySelector(".assistant-answer") : turn;
    history.scrollTop += anchor.getBoundingClientRect().top - history.getBoundingClientRect().top - position.offset;
  }
  async function loadHistory(position = null) {
    activeRequest?.abort();
    activeRequest = null;
    $("aiStop").hidden = true;
    const epoch = ++assistantEpoch,
      s = state.selected;
    if (visibleSource) saveDraft();
    const nextScope = s ? `${s.kind}:${s.id}` : "global";
    if (visibleSource !== nextScope) {
      previousSkill = "";
      suggestion = "";
    }
    visibleSource = nextScope;
    $("aiQuestion").value = drafts.get(visibleSource) || "";
    selectedSkill = drafts.skill(visibleSource);
    showSkill();
    $("aiStatus").textContent = $("aiQuestion").value
      ? "已恢复未发送的草稿 · 仅保存在本机"
      : "";
    pending = false;
    $("aiSend").disabled = $("askThisSource").disabled = false;
    $("assistantHistory").replaceChildren();
    updateAssistantSourceTag();
    $("skillExecution").textContent = s ? "问题会根据措辞决定是否读取这份来源" : "自由提问不会自动读取笔记或资料";
    try {
      const globalItems = (await api("/api/assistant/history")).items;
      const sourceItems = [
        ...(localThreads.get(nextScope) || []),
        ...(
        s?.kind === "task"
          ? (await api(`/api/tasks/${s.id}/qa`)).items
          : []),
      ];
      const items = [
        ...globalItems.map((item) => ({ item, source: null })),
        ...sourceItems.map((item) => ({ item, source: s })),
      ].sort((a, b) =>
        (a.item.created_at || "").localeCompare(b.item.created_at || ""),
      );
      if (epoch !== assistantEpoch) return;
      const olderCount = Math.max(0, items.length - 6);
      let older = null;
      if (olderCount) {
        older = document.createElement("details"); older.className = "assistant-older";
        const label = document.createElement("summary"); label.textContent = `较早对话 · ${olderCount} 条`;
        older.append(label); $("assistantHistory").append(older);
      }
      items.forEach((entry,index) => (index < olderCount ? older : $("assistantHistory")).append(renderMessage(entry.item.question, entry.item, entry.source)));
      if (!items.length)
        $("assistantHistory").innerHTML =
          '<div class="assistant-empty"><strong>有什么想问的？</strong><p>直接提问，或输入 / 选择学习技能。</p></div>';
      renderPromptVisibility(items.length);
      restoreHistory(nextScope, position);
    } catch (e) {
      if (epoch === assistantEpoch) {
        $("aiStatus").textContent = e.message;
        const empty = document.createElement("div");
        empty.className = "assistant-empty";
        empty.innerHTML =
          '<strong>暂时无法读取对话记录</strong><p>草稿已保留，可以稍后重试。</p><button type="button">重新读取记录</button>';
        empty.querySelector("button").onclick = loadHistory;
        $("assistantHistory").replaceChildren(empty);
        renderPromptVisibility(1);
      }
    }
  }
  function toggleAssistant(open, answerButton = null) {
    if (!open && !pane.hidden) historyPosition = pending ? null : rememberHistory();
    pane.hidden = !open;
    document.body.classList.toggle("assistant-visible", open);
    launch.setAttribute("aria-expanded", String(open));
    window.LearnNoteLayout?.refresh();
    if (open) {
      const back = $("backToAnswer");
      back.hidden = true;
      back.onclick = null;
      if (answerButton?.isConnected && pane.contains(answerButton)) {
        answerButton.focus({ preventScroll: true });
        answerButton.scrollIntoView({ block: "nearest", behavior: "instant" });
        return;
      }
      const scope = state.selected
        ? `${state.selected.kind}:${state.selected.id}`
        : "global";
      if (!pending || visibleSource !== scope) loadHistory(historyPosition);
      historyPosition = null;
      $("aiQuestion").focus();
    } else if (pane.contains(document.activeElement)) launch.focus();
  }
  launch.onclick = () => toggleAssistant(pane.hidden);
  $("closeAssistant").onclick = () => toggleAssistant(false);
  pane.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !document.querySelector("dialog[open]")) {
      event.preventDefault();
      toggleAssistant(false);
    }
  });
  $("fullAssistant").onclick = () => {
    const full = document.body.classList.toggle("assistant-full");
    $("fullAssistant").textContent = full ? "还原" : "全屏";
    $("fullAssistant").setAttribute("aria-pressed", String(full));
    window.LearnNoteLayout?.refresh();
  };
  window.addEventListener("learnnote:selection", () => {
    $("askThisSource").disabled = false;
    $("backToAnswer").onclick = null;
    $("backToAnswer").hidden = true;
    if (!pane.hidden) loadHistory();
    else {
      activeRequest?.abort();
      activeRequest = null;
      assistantEpoch++;
      pending = false;
      if (visibleSource) saveDraft();
      visibleSource = "";
      previousSkill = "";
      suggestion = "";
      $("aiStop").hidden = true;
      $("aiSend").disabled = false;
    }
    updateReadingContext();
    if (waitingForSource && state.selected) {
      const { skill, question } = waitingForSource;
      useSkill(skill, question);
    } else cancelSourceRequest();
  });
  pane.querySelectorAll("[data-prompt]").forEach(
    (b) =>
      (b.onclick = () => {
        const routes = { help: "product.help", summary: "note.summary", explain: "note.qa", quiz: "study.quiz" };
        const id = routes[b.dataset.promptKey];
        useSkill(skills.find(skill => skill.id === id) || { id, requires_source: id !== "product.help" }, b.dataset.prompt);
      }),
  );
  $("aiStop").onclick = () => activeRequest?.abort();
  $("aiForm").onsubmit = async (e) => {
    e.preventDefault();
    if (pending) return;
    const s = state.selected;
    const question = $("aiQuestion").value.trim();
    if (!question) return;
    const requestedSkill = selectedSkill;
    if (requestedSkill !== "auto" && !skills.some(skill => skill.id === requestedSkill)) {
      $("aiStatus").textContent = "请重新选择技能，或切回自动选择。";
      return;
    }
    saveDraft();
    const epoch = ++assistantEpoch;
    pending = true;
    $("aiSend").disabled = true;
    $("askThisSource").disabled = true;
    const controller = new AbortController();
    activeRequest = controller;
    const timeout = setTimeout(() => controller.abort("timeout"), 185000);
    $("aiStop").hidden = false;
    $("aiStatus").textContent = "正在判断问题范围…";
    const streamBlock = document.createElement("section");
    streamBlock.className = "assistant-turn streaming-turn";
    streamBlock.setAttribute("aria-live", "off");
    streamBlock.innerHTML = `<div class="assistant-question">${esc(question)}</div><div class="assistant-thinking"><span class="thinking-dots" aria-hidden="true"><i></i><i></i><i></i></span><span>正在判断问题范围…</span></div><div class="assistant-answer"></div>`;
    $("assistantHistory").querySelector(".assistant-empty")?.remove();
    const history = $("assistantHistory");
    history.append(streamBlock);
    renderPromptVisibility(1);
    revealTurn(history, streamBlock);
    let alignedTop = history.scrollTop, following = true, completedTurn = null;
    const checkPosition = () => {
      const expected = Math.min(alignedTop, Math.max(0, history.scrollHeight - history.clientHeight));
      if (Math.abs(history.scrollTop - expected) > 2) following = false;
    };
    let streamedText = "",
      paintTimer = 0;
    const paint = () => {
      paintTimer = 0;
      if (epoch !== assistantEpoch) return;
      checkPosition();
      streamBlock.querySelector(".assistant-thinking").hidden = true;
      LearnNoteMarkdown.configure({
        safeNoteMediaUrl: (value) =>
          s?.kind === "task" ? taskAsset(value, s.id) : "",
      });
      renderAnswer(streamBlock.querySelector(".assistant-answer"), streamedText, previousSkill, LearnNoteMarkdown.markdownToHtml);
      if (following) {
        revealTurn(history, streamBlock);
        alignedTop = history.scrollTop;
      }
    };
    const streamingOptions = {
      signal: controller.signal,
      onDelta(text) {
        if (epoch !== assistantEpoch) return;
        streamedText += text;
        $("aiStatus").textContent = "正在回答…";
        if (!paintTimer) paintTimer = setTimeout(paint, 60);
      },
      onStatus(message) {
        if (epoch === assistantEpoch && !streamedText)
          streamBlock.querySelector(
            ".assistant-thinking > span:last-child",
          ).textContent = message;
      },
    };
    try {
      $("skillExecution").textContent = "正在判断问题范围…";
      const plan = await api("/api/assistant/route", {
        method: "POST",
        signal: controller.signal,
        body: JSON.stringify({
          question,
          skill: requestedSkill,
          has_source: Boolean(s),
          previous_skill: previousSkill,
        }),
      });
      if (epoch !== assistantEpoch) return;
      previousSkill = plan.skill.id;
      $("skillExecution").textContent = plan.needs_source
        ? `${plan.skill.name} · 需要先选择来源`
        : plan.skill.id === "library.search"
          ? `${plan.skill.name} · 正在检索本地资料`
          : plan.skill.requires_source
            ? `${plan.skill.name} · 正在读取当前${s?.kind === "material" ? "资料" : "笔记与字幕"}`
            : plan.skill.execution === "local"
              ? `${plan.skill.name} · 正在读取本机说明`
              : `${plan.skill.name} · 正在整理回答`;
      let result;
      if (plan.needs_source) {
        result = {
          answer: "先选择一份笔记或资料，再围绕它提问。",
          skill: plan.skill,
          source: "local",
          actions: [{ id: "select_note", label: "选择笔记" }],
          execution: { state: "needs_source" },
        };
      } else if (!plan.skill.requires_source) {
        result = await assistantStream(
          "/api/assistant/execute/stream",
          {
            question,
            skill: plan.skill.id,
            conversation_id: conversations.id(s ? `${s.kind}:${s.id}` : "global"),
            ...(plan.skill.id === "general.chat" ? { options: options() } : {}),
          },
          streamingOptions,
        );
      } else if (plan.skill.id === "note.outline") {
        result = await api(`/api/assistant/outline/${s.kind}/${encodeURIComponent(s.id)}?revision=${encodeURIComponent(state.revision || "")}`, {
          signal: controller.signal,
        });
      } else {
        result =
          s.kind === "task"
            ? await assistantStream(
                `/api/tasks/${s.id}/qa/stream`,
                { question, skill_id: plan.skill.id, options: options(), conversation_id: conversations.id(`task:${s.id}`) },
                streamingOptions,
              )
            : await api(`/api/library/materials/${s.id}/ask`, {
                method: "POST",
                signal: controller.signal,
                body: JSON.stringify({ question, skill_id: plan.skill.id }),
              });
        result = { ...result, skill: plan.skill };
        if (
          ["study.quiz", "note.summary"].includes(plan.skill.id) &&
          result.source !== "llm" && result.mode !== "local_source_practice"
        ) {
          result.execution = { state: "local_extract" };
          result.warning =
            s.kind === "material" ? "文档采用本机原文摘录。可以选中段落写补充，或从学习工具创建复习卡。"
              : "本次仅返回原文摘录。配置文字模型后可生成总结或自测题。";
        }
      }
      if (epoch === assistantEpoch)
        $("skillExecution").textContent =
          `${plan.skill.name} · ${plan.skill.id} → ${result.execution?.state === "needs_source" ? "等待上下文" : result.execution?.state === "needs_configuration" ? "需要配置模型" : result.execution?.state === "failed" ? "执行失败" : result.execution?.state === "local_extract" ? "原文检索完成，未生成模型内容" : result.source === "llm" ? "模型回答完成" : "本地执行完成"}`;
      if (epoch !== assistantEpoch) return;
      $("assistantHistory").querySelector(".assistant-empty")?.remove();
      clearTimeout(paintTimer);
      checkPosition();
      completedTurn = renderMessage(question, result, s);
      streamBlock.replaceWith(completedTurn);
      if (s && result.skill?.requires_source && (s.kind === "material" || plan.skill.id === "note.outline"))
        localThreads.set(`${s.kind}:${s.id}`, [
          ...(localThreads.get(`${s.kind}:${s.id}`) || []),
          { question, ...result, created_at: new Date().toISOString() },
        ]);
      if (
        selectedSkill === requestedSkill && $("aiQuestion").value.trim() === question &&
        !["failed", "needs_configuration", "needs_source"].includes(
          result.execution?.state,
        )
      ) {
        $("aiQuestion").value = "";
        selectedSkill = "auto";
        suggestion = "";
        showSkill();
      }
      saveDraft();
      $("aiStatus").textContent = result.source === "llm"
        ? (result.citations?.length ? "已加入对话，可查看出处" : "已加入对话")
        : result.execution?.state === "needs_source" ? "请选择来源" : "";
    } catch (error) {
      if (epoch === assistantEpoch) {
        clearTimeout(paintTimer);
        paint();
        streamBlock.querySelector(".assistant-thinking").hidden = true;
        const interrupted = controller.signal.aborted
          ? controller.signal.reason === "timeout"
            ? "等待回答超时，可以重新发送。"
            : "已停止。未完成的内容没有保存为回答。"
          : error.message || "回答中断，请重试。";
        const message = document.createElement("p");
        message.className = "muted";
        message.textContent = interrupted;
        streamBlock.append(message);
        $("aiStatus").textContent = interrupted;
        $("skillExecution").textContent =
          "本次调用失败，没有自动执行其他操作。";
      }
    } finally {
      clearTimeout(timeout);
      clearTimeout(paintTimer);
      if (activeRequest === controller) activeRequest = null;
      if (epoch === assistantEpoch) {
        $("aiStop").hidden = true;
        if (following && completedTurn) revealTurn(history, completedTurn);
        pending = false;
        $("aiSend").disabled = $("askThisSource").disabled = false;
      }
    }
  };
  const readerNav = document.createElement("div");
  readerNav.className = "reader-strip";
  readerNav.id = "readerStrip";
  readerNav.hidden = true;
  readerNav.innerHTML = `<div id="readerMetadata"></div><div class="reader-actions"><button type="button" id="findInNote" title="查找正文 (Ctrl / ⌘ + F)" aria-label="查找正文" aria-controls="readerFind" aria-expanded="false" aria-keyshortcuts="Control+F Meta+F">${svg('<circle cx="10" cy="10" r="7"/><path d="m15.5 15.5 6 6"/>')}<span>查找</span></button><button type="button" id="toAnnotations" aria-label="我的补充" title="我的补充" aria-controls="annotations">${svg('<path d="M4 4h16v13H9l-5 4zM8 9h8m-8 4h5"/>')}<span>补充</span></button><button id="openOutline" type="button">${icons.outline} 内容目录</button><details id="readerOptions" class="reader-options"><summary>更多操作</summary><div class="reader-options-menu"><div id="readerDocumentActions" class="reader-options-group" role="group" aria-label="笔记操作"></div><div class="reader-options-group" role="group" aria-label="阅读设置"><button id="readingLayout" type="button">正文排版</button><button id="sourceFrames" type="button">画面索引</button><button id="openVersions" type="button">${icons.history} 历史版本</button><button id="focusReading" type="button">专注阅读</button></div></div></details></div>`;
  toolbar.after(readerNav);
  installReaderFind({ state, notice });
  $("readerDocumentActions").append($("export"), $("moreTools"));
  const readerOptions = $("readerOptions"), readerOptionsTrigger = readerOptions.querySelector("summary");
  readerOptions.addEventListener("click", event => {
    if (!event.target.closest("button")) return;
    // Restore a visible focus target before an action opens its own dialog.
    readerOptions.open = false;
    readerOptionsTrigger.focus();
  }, true);
  readerOptions.addEventListener("keydown", event => {
    if (event.key !== "Escape" || !readerOptions.open) return;
    event.preventDefault(); event.stopPropagation(); readerOptions.open = false; readerOptionsTrigger.focus();
  });
  document.addEventListener("pointerdown", event => {
    if (readerOptions.open && !readerOptions.contains(event.target)) {
      if (readerOptions.contains(document.activeElement)) readerOptionsTrigger.focus();
      readerOptions.open = false;
    }
  });
  window.addEventListener("learnnote:selection", () => { readerOptions.open = false; });
  $("readingLayout").onclick = () => {
    $("settings").click();
    document.querySelector('[data-settings-section="appearance"]').click();
  };
  const pageContents = document.createElement("nav");
  pageContents.id = "pageContents";
  pageContents.setAttribute("aria-label", "当前笔记章节");
  pageContents.hidden = true;
  document.body.append(pageContents);
  function drawContents() {
    const headings = [...$("document").querySelectorAll("h2,h3")].filter(
      (h) => !h.closest("details:not([open])"),
    );
    pageContents.hidden =
      !state.selected ||
      !headings.length ||
      Number(state.reading?.width || 940) > 940;
    pageContents.innerHTML =
      "<span>目录</span>" +
      headings
        .map(
          (h, index) =>
            `<button data-section-index="${index}" style="--level:${Number(h.tagName.slice(1)) - 2}">${esc(h.textContent)}</button>`,
        )
        .join("");
    pageContents.querySelectorAll("button").forEach((button) => {
      button.onclick = () =>
        headings[Number(button.dataset.sectionIndex)].scrollIntoView({
          block: "start",
          behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
            ? "instant"
            : "smooth",
        });
    });
  }
  window.addEventListener("learnnote:document", drawContents);
  window.addEventListener("learnnote:settings", drawContents);
  window.addEventListener("learnnote:selection", () => {
    updateAssistantSourceTag();
    pageContents.hidden = true;
  });
  const outline = document.createElement("dialog");
  outline.id = "outlineDialog";
  document.body.append(outline);
  const outlineControls = createOutlineControls(outline);
  function updateReadingContext() {
    const s = state.selected;
    readerNav.hidden = !s;
    if (!s) return;
    $("sourceFrames").hidden = s.kind !== "task";
    $("openVersions").hidden = s.kind !== "task";
    const stateLabel = { cancelled: "已停止", cancelling: "正在停止", failed: "处理失败", success: "处理已完成" }[s.status] || "";
    const contentType =
      s.summary_source === "subtitle-extract"
        ? "字幕原文 · 未调用模型"
        : s.summary_source === "local-template"
          ? "字幕摘录 · 尚未总结"
          : ["text-llm", "vision-llm", "page-text-llm"].includes(s.summary_source)
            ? "AI 整理笔记"
            : s.transcript_path
              ? (stateLabel ? "字幕已保留" : "字幕已取得 · 等待总结")
              : stateLabel
                ? (s.artifact_status?.draft_available ? "草稿已保留" : "")
                : "正在准备内容";
    const fullLabel = s.kind === "material"
      ? (state.edition ? (state.edition.edited ? "我的修订" : "原始资料") : "资料笔记")
      : [stateLabel, contentType, s.media_integrity?.duration ? timestamp(s.media_integrity.duration) : ""].filter(Boolean).join(" · ");
    const narrow = window.matchMedia?.("(max-width: 760px)")?.matches;
    $("readerMetadata").textContent = narrow && s.kind === "task" && s.status === "success" && contentType === "AI 整理笔记"
      ? (state.edition?.edited ? "我的修订" : "AI 笔记") : fullLabel;
    $("readerMetadata").title = fullLabel;
    $("sourceFrames").hidden =
      s.kind !== "task" || !(s.frame_grids || []).length;
  }
  window.matchMedia?.("(max-width: 760px)")?.addEventListener("change", updateReadingContext);
  window.addEventListener("learnnote:document", () => {
    if (state.selected) updateReadingContext();
  });
  window.addEventListener("learnnote:metadata", event => {
    const source = event.detail;
    if (source?.epoch === state.epoch && source.id === state.selected?.id && source.kind === state.selected?.kind) updateReadingContext();
  });
  $("sourceFrames").onclick = async () => {
    const s = state.selected;
    if (!s || s.kind !== "task") return;
    await openSource();
    if (state.selected?.id !== s.id) return;
    $("sourcePanel").dataset.contentMode = "frames";
    if ($("sourceWindow")) $("sourceWindow").hidden = true;
    if ($("sourceTranscript")) $("sourceTranscript").open = true;
    $("sourceContent").innerHTML =
      (s.frame_grids || [])
        .map(
          (grid, i) =>
            `<figure><img loading="lazy" src="${esc(taskAsset(grid.url, s.id))}" alt="画面窗口 ${i + 1}" style="width:100%"><figcaption><button data-frame-start="${Number(grid.start) || 0}">${timestamp(grid.start)} – ${timestamp(grid.end)} · 回看视频</button></figcaption></figure>`,
        )
        .join("") ||
      '<p class="muted">当前笔记没有画面网格。可在创建或重新整理时启用画面处理。</p>';
    $("sourceContent")
      .querySelectorAll("[data-frame-start]")
      .forEach(
        (button) =>
          (button.onclick = () => {
            $("player").currentTime = Number(button.dataset.frameStart);
            $("player")
              .play()
              .catch(() => {});
          }),
      );
  };
  $("focusReading").onclick = () => {
    const on = document.body.classList.toggle("focus-reading");
    $("focusReading").textContent = on ? "退出专注" : "专注阅读";
  };
  $("openOutline").onclick = () => {
    const headings = [...$("document").querySelectorAll("h2,h3,h4")];
    outline.innerHTML =
      '<header><h2>笔记结构</h2><button aria-label="关闭">×</button></header><p class="muted">选择章节，直接跳到笔记对应位置。</p><nav class="outline-tree">' +
      headings
        .map(
          (h, i) =>
            `<button data-heading="${i}" style="--level:${Number(h.tagName.slice(1)) - 2}">${esc(h.textContent)}</button>`,
        )
        .join("") +
      (headings.length
        ? ""
        : '<p class="muted">当前内容还没有章节标题。完成总结后，这里会列出正文目录。</p>') +
      "</nav>";
    outline.querySelector("header button").onclick = () => outline.close();
    outline.querySelectorAll("[data-heading]").forEach(
      (b) =>
        (b.onclick = () => {
          outline.close();
          const heading = headings[Number(b.dataset.heading)];
          for (let parent = heading.parentElement; parent; parent = parent.parentElement)
            if (parent.tagName === "DETAILS") parent.open = true;
          heading.scrollIntoView({
            behavior: matchMedia("(prefers-reduced-motion: reduce)").matches
              ? "instant"
              : "smooth",
            block: "start",
          });
        }),
    );
    outlineControls.mount();
    outline.showModal();
  };
  installSummaryVersions({ state, openItem, notice });
  const renderHome = installHome(ctx, updateReadingContext);
  window.LearnNoteAssistant = { open: () => toggleAssistant(true) };
  return { toggleAssistant, renderHome };
}
