"use strict";
const mode = document.documentElement.dataset.mode;
const book = mode === "handbook";
const direction = book ? "阅读手册" : "课程工作桌";
const alternate = book ? "workbench" : "handbook";
const screens = { site: "官网首页", desk: "工作台", extension: "扩展侧栏", reader: "阅读页" };
const lesson = "街区温度，从哪里读起？";
const sources = [
  { id: "video", file: "../../web/samples/microclimate.mp4#t=134,162", link: "从 02:14 播放课程", kind: "课程片段", title: "测温时，先看测的是什么", locator: "02:14–02:42", author: "示例课程 · 街区微气候", quote: "红外测温仪指向路面时，记录的是表面温度。要描述行人呼吸高度的空气，需要在通风、遮阳的位置测量。", heading: "先分清路面与空气", body: "一份温度记录需要同时写清测量对象和位置。路面温度能提示脚下的材料吸收了多少热量，空气温度回答的是另一个问题。", tag: "字幕" },
  { id: "pdf", file: "samples/observations.pdf#page=2", link: "打开 PDF 第 2 页", kind: "PDF", title: "街区午后温度观测表", locator: "第 2 页 · 表 1", author: "配套资料 · 共 3 页", quote: "14:00，同一路段，相邻测点。无遮阴路面 42°C，树荫路面 34°C；无遮阴处空气 31°C，树荫处空气 30°C。每点各测一次。", heading: "用同一时刻的数据作比较", body: "这组演示观测中，树荫下的路面低了 8°C，空气低了 1°C。两组差值分别对应不同测量对象。单次记录还不能代表整条街或全天的情况。", tag: "观测表" },
  { id: "old", file: "samples/field-notes.html#entry-3", link: "打开手记第 3 段", kind: "旧笔记", title: "上次测温时漏记了什么", locator: "田野手记 · 第 3 段", author: "个人旧笔记 · 观察记录", quote: "上一次只写了热和凉，后来已分不清测温仪当时指向地面还是空气。下次一起记：测量时间、位置、对象和遮阴情况。", heading: "下次观测多记四项", body: "把旧笔记里的遗漏变成下一次可以执行的记录项。给每条温度添上时间、位置、对象和遮阴条件，再决定哪些记录适合比较。", tag: "个人记录" }
];
const key = "learnnote-local-prototype-v1-" + mode;
const defaults = { added: ["video"], chosen: ["video"], note: "", draft: "", organized: false, section: "video", font: 17 };
let state = structuredClone(defaults);
let persistence = true;
try {
  const saved = JSON.parse(localStorage.getItem(key) || "null");
  if (saved && typeof saved === "object") {
    for (const field of ["added", "chosen"]) {
      if (Array.isArray(saved[field])) state[field] = sources.filter(s => saved[field].includes(s.id)).map(s => s.id);
    }
    for (const field of ["draft", "note"]) if (typeof saved[field] === "string") state[field] = saved[field];
    state.organized = saved.organized === true;
    if (sources.some(s => s.id === saved.section)) state.section = saved.section;
    if ([17, 20, 22].includes(saved.font)) state.font = saved.font;
    if (["light", "dark"].includes(saved.theme)) state.theme = saved.theme;
  }
} catch { persistence = false; }
const main = document.querySelector("#content");
const dialog = document.querySelector("#dialog");
let sourceId = state.section;
let currentPage;
let flash = "";
let lastOpener;
let courseFocus = false;
let resumeRequested = false;
function save() {
  try { localStorage.setItem(key, JSON.stringify(state)); } catch { persistence = false; }
}
function esc(value) {
  return String(value).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function source(id) { return sources.find(s => s.id === id) || sources[0]; }
function brand() { return '<span class="brand"><img src="learnnote-mark.png" width="29" height="29" alt="">LearnNote</span>'; }
function button(text, action, extra = "") { return '<button type="button" class="button ' + extra + '" data-act="' + action + '">' + text + '</button>'; }
function go(id, label, style = "button") { return '<a class="' + style + '" href="#' + id + '">' + label + '</a>'; }
function nav() {
  return '<div class="prototype-toolbar"><div><a href="index.html">原型对比</a><span class="slash">/</span><strong>' + direction + '</strong></div><div><a href="' + alternate + '.html#' + currentPage + '">切换为' + (book ? "课程工作桌" : "阅读手册") + '</a>' + button("切换明暗", "theme", "quiet") + '</div></div>' +
    '<div class="main-nav"><a class="brand-link" aria-label="LearnNote 官网首页" href="#site">' + brand() + '</a><nav aria-label="试用入口">' + Object.entries(screens).map(([id, name]) => '<a ' + (currentPage === id ? 'aria-current="page"' : '') + ' href="#' + id + '">' + name + '</a>').join("") + '</nav></div>';
}
function chart() {
  return '<figure class="observation"><figcaption>两处路面与空气温度 <small>14:00 · 演示观测</small></figcaption><table><caption class="sr">合成测量数据，单位为摄氏度</caption><thead><tr><th scope="col">测量对象</th><th scope="col">无遮挡</th><th scope="col">树荫下</th></tr></thead><tbody><tr><th scope="row">路面</th><td><b>42°</b></td><td><b>34°</b></td></tr><tr><th scope="row">空气</th><td>31°</td><td>30°</td></tr></tbody></table></figure>';
}
function sourceCard(s) {
  let body = '<blockquote>“' + s.quote + '”</blockquote>';
  if (s.id === "pdf") body = chart();
  return '<section class="source-card" aria-label="来源预览"><div class="stamp">' + s.kind + ' <span>／</span> ' + s.locator + '</div><h3>' + s.title + '</h3>' + body + '<p class="caption">' + s.author + '</p><a class="button source-file" data-file="' + s.id + '" href="' + s.file + '" target="_blank" rel="noopener">' + s.link + '</a></section>';
}
function landing() {
  const hero = book ? '读笔记，也读得回原文。' : '把资料和笔记放在同一张桌上。';
  const intro = book ? '从一段课程开始，把学到的内容写成一本可以翻回来源的阅读手册。' : '把视频、PDF 和旧笔记放进一门课，边写边对照每个判断的出处。';
  const sample = book ? '<div class="paper-preview"><h2>先分清路面与空气</h2><p>' + sources[0].body + '</p><div class="inline-preview"><span class="locator">02:14</span>「红外测温仪指向路面时，记录的是表面温度。」</div><a href="#reader" class="text-link">翻开阅读手册 →</a></div>' :
    '<div class="mini-desk"><div><div class="stamp">课程资料 · PDF</div>' + chart() + '</div><div><div class="stamp">学习笔记</div><h3>同一时刻的两组差值</h3><p>路面相差 8°C，空气相差 1°C。需要分开解读。</p><a href="#reader" class="text-link">在工作桌对照 →</a></div></div>';
  return '<div class="landing"><section class="hero"><div class="hero-copy"><h1>' + hero + '</h1><p class="lead">' + intro + '</p><div class="actions">' + go("desk", "打开工作台", "button primary") + go("reader", "阅读示例 →", "text-link") + '</div></div>' + sample + '</section><section class="source-strip"><h2>这堂课的三份资料</h2><div class="three">' + sources.map(s => '<a data-open-source="' + s.id + '" href="#reader"><small>' + s.kind + '</small><strong>' + s.title + '</strong><span>' + s.locator + ' →</span></a>').join("") + '</div></section></div>';
}
function libraryRows() {
  return sources.map(s => '<div class="library-row"><span class="file-type">' + s.kind + '</span><div><strong>' + s.title + '</strong><small>' + s.locator + '</small></div>' + (state.added.includes(s.id) ? '<span class="status">已添加</span>' : button("添加", "add-one-" + s.id, "small")) + '</div>').join("");
}
function workspace() {
  const next = '<section class="continue"><h2>' + lesson + '</h2><p>上次阅读 · ' + source(state.section).heading + '</p>' + '<a class="button primary" data-continue href="#reader">继续阅读 →</a>' + '</section>';
  const library = '<section class="collection"><div class="section-title"><h2>课程资料</h2><small>' + state.added.length + ' / 3 已添加</small></div>' + libraryRows() + '</section>';
  const actions = '<div class="actions">' + button("添加资料", "add", "primary") + button("整理笔记", "organize") + '</div>';
  const note = '<section class="latest"><h2>我的笔记</h2><a class="note-row" href="#reader"><div><strong>' + lesson + '</strong><small>' + (state.organized ? "已按所选来源整理" : "示例笔记 · 可直接阅读") + '</small></div><span aria-hidden="true">→</span></a></section>';
  return '<div class="frame"><div class="page-title"><div><h1>' + (book ? "我的阅读手册" : "街区微气候") + '</h1><p class="lead">' + (book ? '继续上次的阅读，或把新资料整理成笔记。' : '课程资料、学习笔记和自己的观察都在这里。') + '</p></div>' + actions + '</div><div class="workspace-grid">' + (book ? next + library + note : '<div>' + library + '</div><div>' + next + note + '</div>') + '</div></div>';
}
function extension() {
  const handoffLabel = book ? "交接到阅读手册" : "加入这门课的资料";
  return '<div class="frame"><div class="page-title"><div><h1>交接当前课程</h1></div></div><div class="extension-grid"><section class="course-page"><h2>测温时，先看测的是什么</h2><video class="course-video" controls preload="metadata" poster="samples/course-frame.jpg" playsinline aria-label="街区微气候示例课程，有中文语音与画面字幕" src="../../web/samples/microclimate.mp4#t=134"></video><h3>02:14–02:42 的字幕</h3><blockquote>' + sources[0].quote + '</blockquote></section><aside class="extension-panel"><div class="panel-brand">' + brand() + '</div><div class="padded"><h2>测温时，先看测的是什么</h2><dl class="facts"><dt>交接内容</dt><dd>这段示例课程的链接和字幕</dd><dt>发送到</dt><dd>本浏览器中的演示工作台</dd><dt>引用位置</dt><dd>02:14–02:42</dd></dl>' + button(handoffLabel, "send", "primary fill") + '</div></aside></div></div>';
}
function subsection(s) {
  const expanded = sourceId === s.id && (courseFocus || !book);
  const action = 'source-' + s.id;
  return '<section class="paragraph" id="para-' + s.id + '"><h2>' + s.heading + '</h2><p>' + s.body + '</p><button type="button" class="ref" data-act="' + action + '" aria-expanded="' + expanded + '" aria-controls="' + (book ? 'evidence-' + s.id : 'source-panel') + '">' + s.kind + ' · ' + s.locator + ' <span aria-hidden="true">' + (book && expanded ? "−" : "↗") + '</span></button>' + (book ? '<div id="evidence-' + s.id + '"' + (expanded ? '' : ' hidden') + '>' + (expanded ? sourceCard(s) : '') + '</div>' : '') + '</section>';
}
function personal() {
  return '<section class="personal"><h2>我的补充</h2><label class="sr" for="my-note">我的补充</label><textarea id="my-note" rows="3" placeholder="把下一次想核对的问题记在这里。">' + esc(state.draft) + '</textarea><div class="actions">' + button("保存补充", "save-note") + '<span id="annotation-status" role="status" class="caption">' + (state.draft !== state.note ? "有未保存的修改" : state.note ? "补充已保存" : "") + '</span></div></section>';
}
function reading() {
  const selected = state.organized ? sources.filter(s => state.chosen.includes(s.id)) : sources;
  const first = selected.find(s => s.id === sourceId) || selected[0] || sources[0];
  sourceId = first.id;
  const header = '<div class="reader-title"><div><a class="crumb" href="#desk">工作台</a> <span class="slash">/</span> 街区微气候</div><div>' + button("字号 " + state.font, "font", "small") + '</div></div>';
  const article = '<article class="reader-paper"><h1>' + lesson + '</h1><p class="intro">同一条街、同一个下午，两种测量对象给出了不同答案。</p><div class="byline">' + selected.length + ' 份来源 <span>·</span> ' + (state.organized ? "按所选资料生成的演示笔记" : "示例笔记") + '</div>' + selected.map(subsection).join("") + personal() + '</article>';
  const side = '<aside class="source-pane" id="source-panel"><h2>对照资料</h2><div class="source-tabs" role="group" aria-label="选择对照资料">' + selected.map(s => '<button class="button small" type="button" data-act="source-' + s.id + '" aria-pressed="' + (s.id === sourceId) + '">' + s.kind + '</button>').join("") + '</div>' + sourceCard(first) + '<a class="text-link" href="#para-' + first.id + '" data-act="back-paragraph">返回对应段落 ↑</a></aside>';
  return '<div class="reading">' + header + (book ? article : '<div class="reading-split">' + side + article + '</div>') + '</div>';
}
function openDialog(type) {
  lastOpener = document.activeElement;
  const add = type === "add";
  const rows = sources.filter(s => add || state.added.includes(s.id));
  dialog.innerHTML = '<form id="source-form" data-mode="' + type + '"><div class="section-title"><h2 id="dialog-title">' + (add ? "添加演示资料" : "选择整理来源") + '</h2><button type="button" data-act="close" class="button quiet" aria-label="关闭">关闭</button></div><p>' + (add ? '选中的演示资料将出现在本地工作台。' : '选择本次笔记引用的资料。这里使用预设段落模拟整理。') + '</p><div class="selector">' + rows.map(s => '<label><input type="checkbox" name="source" value="' + s.id + '"' + (add ? (state.added.includes(s.id) ? " checked disabled" : "") : " checked") + '><span><strong>' + s.title + '</strong><small>' + s.kind + ' · ' + s.locator + '</small></span></label>').join("") + '</div><p id="choice-error" class="error" role="alert"></p><div class="actions"><button class="button primary" type="submit">' + (add ? "确认添加" : "整理并阅读") + '</button>' + button("取消", "close") + '</div></form>';
  dialog.showModal();
}
function applyTheme() {
  if (state.theme) document.documentElement.dataset.theme = state.theme;
  else delete document.documentElement.dataset.theme;
  document.documentElement.style.setProperty("--reader-size", state.font + "px");
}
function render(moveFocus = false) {
  const key = location.hash.slice(1);
  currentPage = Object.hasOwn(screens, key) ? key : "site";
  applyTheme();
  document.title = screens[currentPage] + " · " + direction + " · LearnNote";
  document.querySelector("#top").innerHTML = nav();
  main.innerHTML = (flash || !persistence ? '<div class="notice" role="status">' + esc(flash || '浏览器存储不可用，本次试用进度只保留在当前页面。') + '</div>' : '') +
    ({site:landing, desk:workspace, extension, reader:reading}[currentPage])();
  flash = "";
  if (moveFocus) { main.focus({preventScroll:true}); window.scrollTo(0, 0); }
}
function closeDialog() { dialog.close(); lastOpener?.focus(); }
document.addEventListener("click", e => {
  const specific = e.target.closest("[data-open-source]");
  if (specific) {
    e.preventDefault();
    lastOpener = specific;
    const s = source(specific.dataset.openSource);
    dialog.innerHTML = '<div class="section-title"><h2 id="dialog-title">查看来源</h2>' + button("关闭", "close") + '</div>' + sourceCard(s);
    dialog.showModal();
    return;
  }
  if (e.target.closest("[data-continue]")) resumeRequested = true;
  const el = e.target.closest("[data-act]");
  if (!el) return;
  e.preventDefault();
  const a = el.dataset.act;
  if (a === "theme") {
    const dark = state.theme ? state.theme === "dark" : matchMedia("(prefers-color-scheme:dark)").matches;
    state.theme = dark ? "light" : "dark"; save(); applyTheme(); return;
  }
  if (a === "font") {
    state.font = ({17:20,20:22,22:17})[state.font]; save(); applyTheme(); el.textContent = "字号 " + state.font; return;
  }
  if (a === "close") { closeDialog(); return; }
  if (a === "add" || a === "organize") { openDialog(a); return; }
  if (a.startsWith("add-one-")) {
    const id = a.slice(8);
    if (!state.added.includes(id)) state.added.push(id);
    save(); flash = '已添加《' + source(id).title + '》。'; render(); main.focus({preventScroll:true}); return;
  }
  if (a === "send") {
    if (!state.added.includes("video")) state.added.push("video");
    save(); flash = "课程与字幕已交接到工作台。"; location.hash = "desk"; return;
  }
  if (a.startsWith("source-")) {
    const id = a.slice(7), wasOpen = courseFocus && sourceId === id;
    sourceId = state.section = id; courseFocus = book ? !wasOpen : true; save(); render();
    const focusTarget = book ? document.querySelector('#para-' + id + ' .ref') :
      document.querySelector('#source-panel .source-card');
    if (focusTarget) {
      if (!book) focusTarget.tabIndex = -1;
      focusTarget.focus({preventScroll:true});
      if (!book) focusTarget.scrollIntoView({block:"nearest"});
    }
    return;
  }
  if (a === "back-paragraph") {
    const target = document.querySelector("#para-" + sourceId + " .ref"); target.focus(); return;
  }
  if (a === "save-note") {
    state.note = state.draft = document.querySelector("#my-note").value;
    save(); document.querySelector("#annotation-status").textContent = persistence ? "补充已保存" : "补充已保留在当前页面"; return;
  }
});
document.addEventListener("input", e => {
  if (e.target.id !== "my-note") return;
  state.draft = e.target.value;
  document.querySelector("#annotation-status").textContent = state.note === state.draft ? "与已保存的补充一致" : "有未保存的修改";
});
dialog.addEventListener("submit", e => {
  e.preventDefault();
  const add = e.target.dataset.mode === "add";
  const selected = [...e.target.querySelectorAll("input:checked")].map(i => i.value);
  if (!selected.length) { document.querySelector("#choice-error").textContent = "请至少选择一份资料。"; return; }
  if (add) {
    state.added = selected; flash = "已添加 " + selected.length + " 份演示资料。";
  } else {
    state.chosen = selected; state.organized = true; sourceId = state.section = selected[0]; courseFocus = false;
    flash = "整理完成，可以阅读笔记并核对所选来源。";
  }
  save(); closeDialog();
  if (add) render(true); else location.hash = "reader";
});
window.addEventListener("hashchange", () => {
  render(true);
  if (resumeRequested && currentPage === "reader") {
    resumeRequested = false;
    const last = document.querySelector("#para-" + state.section + " .ref");
    if (last) last.focus();
  }
});
render();
