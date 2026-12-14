import { exportSkill, personalEditor, savedSkills } from "/web/personal-skills.js";
import { escapeHtml as esc } from "/web/desk-api.js";

export function executionLabel(skill, source, state) {
  if (skill.scope === "library") return "本机搜索 · 资料库";
  if (skill.requires_source && !source) return "先选一份笔记或资料";
  if (skill.id === "note.outline") return "本机读取 · 已保存的正文";
  if (skill.requires_source && source.kind === "material") {
    return skill.id === "study.quiz" ? "本机填空 · 当前资料" : "本机摘录 · 当前资料";
  }
  if (skill.execution === "local") return "仅在本机处理";
  const scope = skill.requires_source ? "当前笔记与来源" : "仅本次对话";
  const base = state.model.base_url || state.health.default_llm_base_url;
  try {
    const host = new URL(base).host;
    return scope + " · 模型地址 " + host;
  } catch {
    return scope + " · 模型待配置";
  }
}

export function openSkillShelf({ skills, features, state, selected, choose, navigate, clearHistory, retry, canTryLesson }) {
  const modal = document.createElement("dialog");
  modal.className = "skill-catalog-dialog";
  modal.setAttribute("aria-labelledby", "shelfTitle");
  modal.innerHTML = `
    <header><h2 id="shelfTitle">学习技能</h2><button type="button" aria-label="关闭">×</button></header>
    <div class="skill-search">
      <input type="search" autofocus autocomplete="off" aria-label="搜索技能和操作" placeholder="搜索技能和操作">
      <button type="button" data-new-skill>新建技能</button>
    </div>
    <div class="shelf-content">
      <div class="skill-catalog"></div>
      <section class="skill-detail" aria-live="polite"></section>
    </div>
    <details class="shelf-features">
      <summary>工作台功能入口</summary>
      <div class="assistant-action-links"></div>
    </details>
    <footer><button id="clearGlobalAssistant" type="button">清空全局对话记录</button></footer>`;
  document.body.append(modal);
  modal.addEventListener("close", () => modal.remove(), { once: true });
  const input = modal.querySelector("input");
  const list = modal.querySelector(".skill-catalog");
  const detail = modal.querySelector(".skill-detail");
  const buttons = modal.querySelector(".assistant-action-links");
  const menu = modal.querySelector(".shelf-features");
  modal.querySelector("header button").onclick = () => modal.close();
  modal.querySelector("#clearGlobalAssistant").onclick = async event => {
    if (!confirm("清空全局帮助与通用问答历史？各笔记原有的内容问答记录仍保留。")) return;
    const control = event.currentTarget;
    control.disabled = true;
    try {
      await clearHistory();
      modal.close();
    } catch {
      control.textContent = "清空失败，点此重试";
      control.disabled = false;
    }
  };
  const addSkill = modal.querySelector("[data-new-skill]");
  addSkill.disabled = !skills.length;
  function edit(card) {
    personalEditor({ card, skills, refresh(slug) {
      input.value = "";
      draw(slug);
      input.focus();
    } });
  }
  addSkill.onclick = () => edit();
  function select(skill) {
    for (const option of list.children) {
      option.setAttribute("aria-pressed", String(option.dataset.pickSkill === (skill.saved ? skill.slug : skill.id)));
    }
    const needsNote = skill.requires_source && !selected;
    const action = needsNote ? (canTryLesson ? "先试读示例" : "选择笔记") : "用这个技能";
    const localDocument = selected?.kind === "material" && skill.id === "note.summary";
    const guide = localDocument
      ? "文档在本机按关键词查找原文。要用模型整理重点或生成题目，请打开一份视频笔记。"
      : selected?.kind === "material" && skill.id === "study.quiz"
        ? "从资料原句中遮住术语或数值。先自己回想，再展开原句对照。找不到适合的句子时展示摘录。"
        : skill.description;
    detail.innerHTML = `
      <h3>${esc(skill.name)}</h3>
      <p class="skill-scope">${esc(executionLabel(skill, selected, state))}</p>
      <p>${esc(skill.saved ? "我的技能 · " + skill.handlerName : guide)}</p>
      ${skill.example ? `<blockquote>${esc(skill.example)}</blockquote>` : ""}
      <button class="primary" type="button">${action}</button>
      ${skill.saved ? '<button type="button" data-edit>编辑</button><button type="button" data-export>导出 SKILL.md</button>' : ""}`;
    if (skill.saved) {
      detail.querySelector("[data-edit]").onclick = () => edit(skill);
      detail.querySelector("[data-export]").onclick = () => exportSkill(skill);
    }
    detail.querySelector("button").onclick = () => {
      modal.close();
      choose(skill);
    };
  }
  function draw(preferredSlug) {
    const query = input.value.trim().toLowerCase();
    const matches = (...values) => values.some(value => String(value || "").toLowerCase().includes(query));
    const visible = skills.filter(skill => matches(skill.name, skill.slug, skill.id, skill.description, skill.example));
    if (selected) visible.sort((a, b) => Number(b.requires_source) - Number(a.requires_source));
    const personal = [];
    try {
      for (const saved of savedSkills(localStorage)) {
        const handler = skills.find(item => item.id === saved.id);
        if (handler && matches(saved.name, saved.example, handler.name)) {
          personal.push({ ...handler, ...saved, handlerName: handler.name });
        }
      }
    } catch { /* Built-in skills also work without local storage. */ }
    visible.unshift(...personal);
    list.replaceChildren();
    detail.replaceChildren();
    buttons.replaceChildren();
    for (const skill of visible) {
      const option = document.createElement("button");
      option.type = "button";
      option.dataset.pickSkill = skill.saved ? skill.slug : skill.id;
      if (skill.saved) option.className = "my-skill";
      option.textContent = skill.name;
      option.onclick = () => select(skill);
      list.append(option);
    }
    if (visible.length) select(visible.find(item => item.slug === preferredSlug) || visible[0]);
    else if (!skills.length) {
      const reload = document.createElement("button");
      reload.textContent = "技能暂时无法读取，重新加载";
      reload.onclick = () => { modal.close(); retry(); };
      detail.append(reload);
    } else {
      detail.textContent = "没有匹配的技能，试试“总结”或“搜索”。";
    }
    for (const feature of features) {
      if (!matches(feature.name, feature.description)) continue;
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = feature.name;
      button.onclick = () => { modal.close(); navigate(feature.action); };
      buttons.append(button);
    }
    menu.hidden = !buttons.childElementCount;
    menu.open = Boolean(query) && !menu.hidden;
  }
  input.oninput = () => draw();
  modal.onkeydown = event => {
    if (event.isComposing) return;
    if (event.target === input && event.key === "Enter") {
      event.preventDefault();
      (detail.querySelector("button") || buttons.firstElementChild)?.click();
    }
    if (!["ArrowUp", "ArrowDown"].includes(event.key) ||
        !(event.target === input || list.contains(event.target)) || !list.childElementCount) return;
    event.preventDefault();
    const nodes = [...list.children];
    const index = nodes.indexOf(event.target);
    const next = event.key === "ArrowUp" ? (index <= 0 ? nodes.length - 1 : index - 1) : (index + 1) % nodes.length;
    nodes[next].focus();
    nodes[next].click();
  };
  draw();
  modal.showModal();
}
