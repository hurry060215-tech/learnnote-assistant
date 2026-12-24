import { mountCitedRelations } from "/web/cited-relations.js";
import { canOcrMaterial, mountMaterialOcr } from "/web/material-ocr.js";
import { mountSupportSummary } from "/web/support-summary.js";
import { mountTaskSpace } from "/web/task-space.js";
import { mountScreenSubtitles } from "/web/screen-subtitles.js";
import { mountMaterialCatalogRecovery } from "/web/material-catalog-recovery.js";
import { eventLogHtml, timelineHtml } from "/web/desk-progress.js";
import { fullVideoSource, requestedRangeDuration } from "/web/range-source.js?v=decimal-range-20261016";
import { localPlaybackPosition, localMediaSource } from "/web/local-player.js?v=media-revision-20261016";
import { canRedecodeMaterial, installMaterialEncoding } from "/web/desk-material-encoding.js";
import { installCommunityBrowser } from "/web/community-browser.js";
import { installCommunityQuestion } from "/web/community-question.js";
import { installCourseQuestion } from "/web/course-question.js";
import { installCourseSynthesis } from "/web/course-synthesis.js";
import { installCourseRetry } from "/web/course-episode-retry.js";
import { episodeActionsHtml, installCourseEpisodes } from "/web/course-episodes.js";
import { installSectionReview } from "/web/section-review.js";
import { mountConceptControls, relationPresentation, literalText } from "/web/course-concepts.js";
import { relationshipGraph as snapshotRelationshipGraph, mountGraphCompleteness, mountGraphSnapshotExport, mountGraphSnapshotImport } from "/web/course-graph-snapshot.js";
import {
  api as request,
  escapeHtml as esc,
  timestamp,
  taskAsset,
} from "/web/desk-api.js";

export function installTools(ctx) {
  const { state, options, openItem, refresh, notice, guard } = ctx;
  const $ = (id) => document.getElementById(id);
  const dialog = document.createElement("dialog");
  dialog.id = "toolsDialog";
  dialog.className = "tools-dialog";
  document.body.append(dialog);
  let courseEpisodeActions, generation = 0,
    comparisonSequence = 0,
    course = null,
    courses = [],
    courseEpisodes = [],
    courseDeletion = null,
    proposals = [],
    batchRunning = false,
    cleanupPolicy = null,
    backAction = null,
    rangeSelection = null;
  async function api(path, options) {
    const token = generation;
    const result = await request(path, options);
    if (token !== generation)
      throw new Error("已离开此操作页面；已提交的操作可在重新打开后查看。");
    return result;
  }
  function show(title, body) {
    globalThis.LearnNoteDiagnosticExport?.invalidate();
    courseEpisodeActions?.invalidate();
    communityBrowser?.invalidate();
    generation++;
    backAction = state.selected ? more : null;
    dialog.innerHTML = `<header><button data-tool-back type="button" aria-label="返回">← 返回</button><h2>${esc(title)}</h2><button data-close-tool aria-label="关闭">×</button></header><div id="toolBody">${body}</div><p id="toolStatus" role="status"></p>`;
    if (!dialog.open) dialog.showModal();
    return generation;
  }
  function status(text) {
    const el = $("toolStatus");
    if (el) el.textContent = text;
  }
  const communityQuestion = installCommunityQuestion({ state, dialog, generation: () => generation });
  const communityBrowser = installCommunityBrowser({ state, dialog, show, api, generation: () => generation, question: communityQuestion });
  const retryCourseEpisode = installCourseRetry({ state, dialog, status, generation: () => generation, options, guard, refresh, openCourse });
  courseEpisodeActions = installCourseEpisodes({ state, dialog, show, status, generation: () => generation, options, guard, refresh, openCourse: id => run(null, () => openCourse(id)), openItem, setCourseBack: id => { backAction = () => openCourse(id); } });
  const materialEncoding = installMaterialEncoding({ state, dialog, show, status, refresh, generation: () => generation });
  const synthesizeCourse = installCourseSynthesis({ state, dialog, show, status, generation: () => generation, openEvidence: ctx.openEvidence, notice });
  const reviewSection = installSectionReview({ state, dialog, show, status, generation: () => generation });
  const courseQuestion = installCourseQuestion({ state, dialog, show, status, generation: () => generation, openEvidence: ctx.openEvidence, notice, synthesizeCourse });
  async function run(button, work) {
    const token = generation;
    if (button) button.disabled = true;
    try {
      await work(token);
    } catch (error) {
      if (token === generation) { status(error.message); communityBrowser.mutationFailed(error.message); }
    } finally {
      if (button?.isConnected) button.disabled = false;
    }
  }
  const safeLink = (url) => (/^\/api\//.test(url) ? url : "#");
  function links(items) {
    return items
      .map(
        ([label, url]) =>
          `<a class="tool-link" href="${esc(safeLink(url))}" download>${esc(label)} ↗</a>`,
      )
      .join("");
  }
  function current() {
    if (!state.selected) throw new Error("请先打开一份笔记。");
    return { ...state.selected };
  }
  function selectItems(selected = []) {
    const choices = [...state.items, ...selected.filter(source => ["task", "material"].includes(source.kind)
      && !state.items.some(item => item.kind === source.kind && item.id === source.id))];
    return choices
      .map(
        (item) =>
          `<label class="tool-choice"><input type="checkbox" data-source="${esc(item.id)}" data-kind="${item.kind}" ${selected.some((s) => s.kind === item.kind && s.id === item.id) ? "checked" : ""}><span>${esc(item.title)}<small>${item.kind === "task" ? "视频笔记" : "学习资料"}</small></span></label>`,
      )
      .join("");
  }
  async function saveCourse(next) {
    const result = await api(`/api/courses${course ? "/" + course.id : ""}`, {
      method: course ? "PUT" : "POST",
      body: JSON.stringify({
        title: next.title,
        sources: next.sources,
        paused: next.paused,
        revision: course?.revision || 0,
      }),
    });
    course = result.course;
    courseEpisodes = result.episodes || [];
    window.LearnNoteDialogs?.markSaved(dialog);
    return course;
  }
  async function listCourses() {
    const token = show("课程", '<button data-action="library-relations" type="button">全库引用关系</button><button data-action="graph-snapshot" data-graph-snapshot-import type="button">导入关系图快照（只读预览）</button><div id="courseCatalog"><p class="muted">正在读取课程…</p></div>');
    backAction = null;
    // Import stays available even when the live catalog is empty or unreadable.
    const result = await api("/api/courses");
    if (token !== generation) return;
    courses = result.courses;
    backAction = null;
    $("courseCatalog").innerHTML =
      `<p class="muted">把相关笔记放在一起，按自己的顺序学习。</p><button class="primary" data-action="new-course">＋ 新建课程</button><div class="tool-list">${courses.map((c) => `<button class="tool-row" data-course="${c.id}"><strong>${esc(c.title)}</strong><small>${c.paused ? "已暂停" : "学习中"}</small><span>›</span></button>`).join("") || '<p class="muted">还没有课程。</p>'}</div>`;
  }
  function citedRelations(selectedCourse = null) {
    const token = show("引用关系 · 待核对线索", "");
    backAction = selectedCourse ? courseView : listCourses;
    mountCitedRelations($("toolBody"), { api, course: selectedCourse, isCurrent: () => token === generation && dialog.open, openEvidence: async id => { dialog.close(); await ctx.openEvidence(id); } });
  }
  function graphSnapshot() {
    const token = show("关系图快照 · 只读预览", "");
    backAction = listCourses;
    mountGraphSnapshotImport($("toolBody"), { api, isCurrent: () => token === generation && dialog.open });
  }
  function courseEditor() {
    show(
      course ? "编辑课程" : "新建课程",
      `<form id="courseForm"><label for="courseTitle">课程名称</label><input id="courseTitle" required maxlength="200" value="${esc(course?.title || "")}"><label>选择已有笔记</label><div class="source-picker">${selectItems(course?.sources || []) || '<p class="muted">还没有笔记，可先添加视频链接。</p>'}</div><label for="courseLinks">视频链接 · 每行一个</label><textarea id="courseLinks" rows="4" placeholder="https://…">${esc(
        (course?.sources || [])
          .filter((s) => s.kind === "url")
          .map((s) => s.url)
          .join("\n"),
      )}</textarea><details><summary>从公开播放列表展开</summary><label for="playlistUrl">播放列表地址</label><input id="playlistUrl" type="url"><button type="button" data-action="playlist">预览链接</button><div id="playlistResult"></div></details><footer><button class="primary">保存课程</button></footer></form>`,
    );
    backAction = course ? courseView : listCourses;
  }
  async function openCourse(id) {
    const token = show("课程", '<p class="muted">正在读取…</p>');
    const result = await api(`/api/courses/${id}`);
    if (token !== generation) return;
    course = result.course;
    courseEpisodes = result.episodes || [];
    courseView();
  }
  function episodeLabel(source, position) {
    const episode = courseEpisodes.find(item => item.position === position);
    if (!episode) return source.kind === "url" ? "待整理链接" : source.kind === "task" ? "视频笔记" : "学习资料";
    const label = { pending:"待提交", queued:"排队中", running:"处理中", success:"已完成", failed:"处理失败", cancelled:"已取消", interrupted:"等待恢复", source_missing:"任务已移除，可重新提交", identity_conflict:"来源冲突，请核对" }[episode.status] || episode.status;
    return `${label}${episode.checkpoint ? ` · ${episode.checkpoint}` : ""}${episode.resource_budget_mb ? ` · 预算 ${episode.resource_budget_mb} MB` : ""}`;
  }
  function courseView() {
    show(
      course.title,
      `<div class="tool-actions"><button data-action="courses">所有课程</button><button data-action="course-relations">课程引用关系</button><button data-action="refresh-course">刷新分集状态</button><button data-action="edit-course">编辑来源</button><button data-action="pause-course">${course.paused ? "继续课程" : "暂停课程"}</button><button data-action="batch" ${course.paused ? "disabled" : ""}>整理待处理链接</button></div><div class="tool-list">${course.sources.map((s, i) => `<section><div class="tool-row"><button class="grow" data-open-source="${i}"><strong>${esc(s.title || s.url || s.id)}</strong><small>${esc(episodeLabel(s, i))}</small></button><button data-move="${i}" data-direction="-1" aria-label="上移" ${i === 0 ? "disabled" : ""}>↑</button><button data-move="${i}" data-direction="1" aria-label="下移" ${i === course.sources.length - 1 ? "disabled" : ""}>↓</button></div>${episodeActionsHtml(courseEpisodes.find(item => item.position === i), course.paused)}</section>`).join("")}</div><details><summary>对照不同来源</summary><form id="compareForm"><label for="compareQuery">查找共同讨论的内容</label><input id="compareQuery" required placeholder="输入关键词"><label for="compareSourceKind">来源类型</label><select id="compareSourceKind"><option value="">全部来源</option><option value="task">视频</option><option value="material">文档</option></select><label for="compareSourceId">具体来源</label><select id="compareSourceId"><option value="">全部来源</option>${course.sources.filter(item => item.kind !== "url").map(item => `<option value="${esc(item.id)}">${esc(item.title || item.id)}</option>`).join("")}</select><label for="compareStart">起点（秒，可留空）</label><input id="compareStart" type="number" min="0" step="0.1"><label for="compareEnd">终点（秒，可留空）</label><input id="compareEnd" type="number" min="0" step="0.1"><button>查找出处</button></form><div id="compareResults"></div></details><footer><button data-action="course-review">复习这门课程</button><button class="danger" data-action="delete-course">删除课程分组</button></footer>`,
    );
    const askCourse = document.createElement("button");
    askCourse.type = "button";
    askCourse.dataset.action = "course-question";
    askCourse.textContent = "在课程中提问";
    $("toolBody").querySelector(".tool-actions").prepend(askCourse);
    backAction = listCourses;
  }
  const deletionReason = (reason) => ({
    shared_task: "其他课程仍在使用，已保护",
    dependent_task: "其他任务或视频片段仍依赖此来源，已保护",
    active_task: "仍在排队或处理中，请先停止任务",
    busy_task: "后台仍在使用，请稍后刷新",
    source_missing: "任务已不存在，无需删除",
    source_unreadable: "任务记录不可读，暂不能删除",
    identity_conflict: "任务身份不一致，暂不能删除",
    references_unavailable: "无法核对全部课程引用或后台状态，暂不能删除",
    pending: "尚未生成任务",
  }[reason] || "来源不可用，暂不能删除");
  function updateCourseDeletionCount() {
    const count = dialog.querySelectorAll("[data-delete-course-task]:checked").length;
    $("courseDeletionCount").textContent = count
      ? `已选择 ${count} 个子任务。确认后永久删除这些任务、笔记修订、相关复习卡和本机生成文件；应用内上传副本也可能被清理。`
      : "已选择 0 个子任务。只删除课程分组，保留全部任务和笔记。";
    $("confirmCourseDeletion").textContent = count ? `确认删除课程及 ${count} 个子任务` : "仅删除课程，保留全部任务";
  }
  async function reviewCourseDeletion() {
    const id = course.id;
    const token = show("确认删除课程", '<p class="muted">正在核对课程与子任务…</p>');
    backAction = () => openCourse(id);
    courseDeletion = null;
    let result;
    try { result = await api(`/api/courses/${id}/deletion-preview`); }
    catch (error) { if (token === generation) status(error.message); return; }
    if (token !== generation) return;
    courseDeletion = { ...result, generation: token, submitting: false };
    $("toolBody").innerHTML = `<p><strong>${esc(result.title)}</strong></p><p>默认保留全部子任务。仅勾选你明确要永久删除的任务；未勾选和受保护的任务会保留。</p><p class="muted">独立资料文档和应用数据目录外的原文件保留。确认前关闭或取消此页面不会删除内容。</p><div class="source-picker">${result.tasks.map(item => `<label class="tool-choice"><input type="checkbox" data-delete-course-task="${esc(item.task_id)}" ${item.eligible ? "" : "disabled"}><span>${esc(item.title)}<small>${esc(item.eligible ? "可以选择删除" : deletionReason(item.reason))}</small></span></label>`).join("") || '<p class="muted">没有可删除的子任务。</p>'}</div>${result.unlinked.map(item => `<p class="muted">${esc(item.title)} · ${esc(deletionReason(item.status))}</p>`).join("")}<p id="courseDeletionCount" role="status" aria-live="polite"></p><div class="tool-actions"><button data-action="cancel-delete-course">取消</button><button data-action="delete-course">重新核对删除范围</button><button class="danger" id="confirmCourseDeletion" data-action="confirm-delete-course"></button></div>`;
    updateCourseDeletionCount();
  }
  async function confirmCourseDeletion() {
    const review = courseDeletion;
    if (!review || review.generation !== generation || review.course_id !== course?.id || review.submitting || !guard()) return;
    const taskIds = [...dialog.querySelectorAll("[data-delete-course-task]:checked")].map(input => input.dataset.deleteCourseTask);
    review.submitting = true;
    const controls = [...dialog.querySelectorAll("#toolBody button, #toolBody input:not(:disabled)")];
    controls.forEach(input => { input.disabled = true; });
    try {
      const result = await request(`/api/courses/${review.course_id}`, { method: "DELETE", body: JSON.stringify({ confirm: "delete_course", revision: review.revision, snapshot: review.snapshot, task_ids: taskIds }) });
      let refreshWarning = "";
      try { await refresh(); } catch { refreshWarning = " 资料列表暂未刷新，请稍后重新打开。"; }
      if (review.generation !== generation) return;
      if (state.selected?.kind === "task" && result.deleted_task_ids?.includes(state.selected.id)) ctx.showHome({ check: false });
      if (result.deleted) {
        course = null;
        const listGeneration = generation + 1;
        try { await listCourses(); }
        catch { if (generation !== listGeneration) return; refreshWarning = " 课程列表暂不可用，请稍后重新打开。"; }
        status(`课程已删除；删除了 ${result.deleted_task_ids?.length || 0} 个子任务，其余内容保留。${refreshWarning}`);
      } else {
        const names = new Map(review.tasks.map(item => [item.task_id, item.title]));
        const details = (result.task_outcomes || []).map(item => `${names.get(item.task_id) || item.task_id}：${item.error ? (item.deleted ? "任务已移除，但清理未完成" : "清理未完成，请核对剩余内容") : "已删除"}`).join("；");
        await reviewCourseDeletion();
        status(`删除未全部完成，课程仍保留。${details ? details + "。" : ""}请核对剩余任务后重新选择。${refreshWarning}`);
      }
    } finally {
      review.submitting = false;
      if (review.generation === generation) controls.forEach(input => { input.disabled = false; });
    }
  }
  async function studySettings(courseId = "", taskId = "") {
    const token = show("复习与计划", '<p class="muted">正在读取…</p>');
    await api("/api/study/plan/initialize", {
      method: "POST",
      body: JSON.stringify({
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      }),
    });
    const [plan, history, dashboard] = await Promise.all([
      api("/api/study/plan"),
      api("/api/study/reviews?limit=20"),
      api("/api/study/dashboard?limit=12&course_id=" + encodeURIComponent(courseId) + "&task_id=" + encodeURIComponent(taskId)),
    ]);
    if (token !== generation) return;
    const p = plan.plan;
    $("toolBody").innerHTML =
      `<div class="study-overview"><p><span>当前到期</span><strong>${dashboard.today?.due_count ?? 0}</strong></p><p><span>今日已复习</span><strong>${dashboard.today?.reviewed_count ?? 0}</strong></p><p><span>每日目标</span><strong>${p.daily_target}</strong></p></div><div class="tool-actions"><button class="primary" data-action="${p.paused ? "resume-study" : "start-review"}" data-course-id="${esc(courseId)}" data-task-id="${esc(taskId)}">${p.paused ? "继续计划" : "开始复习"}</button></div><details class="study-plan"><summary>调整每日目标与时区</summary><form id="planForm"><label for="dailyTarget">每日目标</label><input id="dailyTarget" type="number" min="1" max="200" value="${p.daily_target}"><label for="studyTimezone">复习时区</label><input id="studyTimezone" value="${esc(p.timezone)}" required><label class="check"><input id="studyPaused" type="checkbox" ${p.paused ? "checked" : ""}>暂停学习记录、提醒与评分</label><button class="primary">保存计划</button></form></details><div class="tool-actions">${links([["导出学习记录", "/api/study/export"]])}</div><details><summary>最近评分记录</summary><div>${history.reviews.map((r) => `<p class="record">${esc(r.reviewed_at || r.created_at || "")} · 评分 ${esc(r.rating)}</p>`).join("") || '<p class="muted">还没有评分记录。</p>'}</div></details><details><summary>修复旧版复习调度</summary><p class="muted">根据完整评分历史重新计算计划，并在本地保存原调度备份。</p><button data-action="rebuild-study">按历史重建</button></details>`;
    const videoLabel=document.createElement("label");videoLabel.htmlFor="studyVideoFilter";videoLabel.textContent="视频范围";
    const videoFilter=document.createElement("select");videoFilter.id="studyVideoFilter";
    videoFilter.append(Object.assign(document.createElement("option"),{value:"",textContent:"全部视频与资料"}));
    for(const source of state.items.filter(item=>item.kind === "task"))videoFilter.append(Object.assign(document.createElement("option"),{value:source.id,textContent:source.title}));
    videoFilter.value=taskId;videoFilter.onchange=()=>studySettings(courseId,videoFilter.value).catch(error=>status(error.message));
    const scopeHint=document.createElement("p");scopeHint.className="muted";scopeHint.textContent="到期和题目使用所选范围；每日目标与活动统计仍覆盖全部本地资料。";
    $("toolBody").append(videoLabel,videoFilter,scopeHint);
    const recentActivity = (dashboard.progress?.activity || []).reduce((sum, day) => ({
      reading: sum.reading + Number(day.reading_count || 0),
      answer: sum.answer + Number(day.answer_count || 0),
      selfAssessment: sum.selfAssessment + Number(day.self_assessment_count || 0),
      review: sum.review + Number(day.review_count || 0),
    }), { reading: 0, answer: 0, selfAssessment: 0, review: 0 });
    const progress = document.createElement("section"); progress.className = "study-progress-summary";
    const progressTitle = document.createElement("h3"); progressTitle.textContent = "近 14 天的本地学习活动";
    const activityText = document.createElement("p"); activityText.textContent = `阅读 ${recentActivity.reading} 次 · 未评分作答 ${recentActivity.answer} 次 · 自我解释 ${recentActivity.selfAssessment} 次 · 复习 ${recentActivity.review} 张`;
    const mastery = dashboard.progress?.mastery || {};
    const masteryText = document.createElement("p"); masteryText.textContent = `FSRS 复习稳定度（来自记忆自评）：全部资料卡片：新卡 ${Number(mastery.new || 0)} · 学习中 ${Number(mastery.learning || 0)} · 需重温 ${Number(mastery.needs_attention || 0)} · 已稳定 ${Number(mastery.retained || 0)}`;
    const heatmap = document.createElement("ol"); heatmap.className = "study-activity-grid";
    heatmap.setAttribute("aria-label", "近 14 天本地复习记录，按计划时区统计");
    for (const day of dashboard.progress?.activity || []) {
      const cell = document.createElement("li"), count = Number(day.review_count || 0);
      cell.dataset.level = String(Math.min(3, count));
      cell.setAttribute("aria-label", `${day.date} · 复习 ${count} 张`);
      const date = document.createElement("small"); date.textContent = String(day.date).slice(5);
      const value = document.createElement("strong"); value.textContent = String(count);
      cell.append(date, value); heatmap.append(cell);
    }
    const measures = document.createElement("p"); measures.className = "study-measures"; measures.textContent = globalThis.LearnNoteQuiz.measuresText(dashboard.progress?.measures);
    const meaning = document.createElement("p"); meaning.className = "muted"; meaning.textContent = "看过、答对、自评和复习稳定度分开记录；稳定度不是正确率。已有评分只保留自评含义，不补算答对。";
    progress.append(progressTitle, activityText, measures, masteryText, meaning, heatmap); $("toolBody").append(progress);
    const backupPanel = document.createElement("details");
    backupPanel.className = "study-backup";
    const backupSummary = document.createElement("summary"); backupSummary.textContent = "备份与恢复";
    const backupHint = document.createElement("p"); backupHint.className = "muted";
    backupHint.textContent = "包含填空作答、评分历史、计划、个人批注、笔记修改和本机个人核对记录。恢复只合并缺失内容，不覆盖本机现有记录；导入的核对记录需要本人重新核对，原始资料需要先恢复到本机。";
    const backupActions = document.createElement("div"); backupActions.className = "tool-actions";
    const backupFeedback = document.createElement("p"); backupFeedback.className = "muted";
    backupFeedback.dataset.backupStatus = ""; backupFeedback.setAttribute("role", "status"); backupFeedback.hidden = true;
    const exportBackup = document.createElement("button"); exportBackup.type = "button"; exportBackup.textContent = "导出学习备份";
    exportBackup.onclick = () => run(exportBackup, async token => {
      backupFeedback.hidden = true;
      const backup = await api("/api/study/backup").catch(error => {
        if (token === generation && dialog.open) {
          backupFeedback.textContent = error.message; backupFeedback.hidden = false;
          backupFeedback.scrollIntoView({ block: "nearest" });
        }
        throw error;
      });
      if (token !== generation || !dialog.open) return;
      const url = URL.createObjectURL(new Blob([JSON.stringify(backup, null, 2)], { type: "application/json" }));
      const link = document.createElement("a"); link.href = url;
      link.download = `learnnote-learning-backup-${new Date().toISOString().slice(0, 10)}.json`;
      document.body.append(link);
      try { link.click(); status("学习备份已导出。"); }
      finally { link.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
    });
    const restoreButton = document.createElement("button"); restoreButton.type = "button"; restoreButton.textContent = "选择备份并恢复";
    const backupFile = document.createElement("input"); backupFile.type = "file"; backupFile.accept = "application/json,.json"; backupFile.hidden = true; backupFile.setAttribute("aria-label", "选择 LearnNote 学习备份");
    restoreButton.onclick = () => backupFile.click();
    backupFile.onchange = async () => {
      const file = backupFile.files?.[0];
      if (!file) return;
      if (file.size > 100_000_000) { status("学习备份超过 100 MB，未写入任何数据。"); backupFile.value = ""; return; }
      if (!confirm("将评分、计划、个人批注、笔记修改和个人核对记录合并到本机；现有条目不会被覆盖。导入的核对记录不会自动成为本人确认。原始资料需要先恢复，继续吗？")) { backupFile.value = ""; return; }
      try {
        const payload = JSON.parse(await file.text());
        const result = await api("/api/study/backup/restore", { method: "POST", body: JSON.stringify(payload) });
        const merge = result.merge || {};
        status(`已恢复 ${merge.restored_reviews || 0} 条评分、${merge.restored_annotations || 0} 条批注和 ${merge.restored_editions || 0} 份修改、${merge.restored_personal_reviews || 0} 条待重新核对的个人记录。`);
        await studySettings(courseId,taskId);
      } catch (error) { status(error.message || "备份无效或无法恢复。"); }
      finally { backupFile.value = ""; }
    };
    backupActions.append(exportBackup, restoreButton, backupFile);
    backupPanel.append(backupSummary, backupHint, backupActions, backupFeedback);
    const deleteStudy = document.createElement("button"); deleteStudy.type = "button"; deleteStudy.className = "danger";
    deleteStudy.textContent = "永久删除学习记录";
    deleteStudy.onclick = async () => {
      if (!confirm("永久删除全部卡片、填空作答、评分、自评动作、计划和调度备份？原始资料、正文及个人批注保留。此操作不能撤销。")) return;
      deleteStudy.disabled = true;
      try { await api("/api/study/data?confirm=delete_all_study_data", { method: "DELETE" }); await studySettings(courseId,taskId); }
      catch (error) { status(error.message); deleteStudy.disabled = false; }
    };
    backupPanel.append(deleteStudy);
    $("toolBody").append(backupPanel);
    const mistakes = [...(dashboard?.objective_mistakes || []), ...(dashboard?.mistakes || [])];
    if (mistakes.length) {
      const details = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "填空错题与自评重温 · " + mistakes.length + " 条";
      details.append(summary);
      for (const mistake of mistakes) {
        const item = document.createElement("article");
        item.className = "record";
        item.textContent = (mistake.basis === "objective_answer" ? "填空未匹配原文（作答时的题目） · " : "自评忘记（非客观答错） · ") + mistake.question + " · " + mistake.reviewed_at;
        const answer = document.createElement("details");
        const answerSummary = document.createElement("summary");
        answerSummary.textContent = "显示答案与复习提示";
        const answerText = document.createElement("p");
        answerText.textContent = mistake.answer || "没有保存答案，请重新生成这张卡片。";
        answer.append(answerSummary, answerText);
        item.append(answer);
        if (mistake.source_evidence_ids?.length) {
          const source = document.createElement("button");
          source.type = "button";
          source.textContent = "查看依据";
          source.onclick = async () => {
            dialog.close();
            try { await ctx.openEvidence(mistake.source_evidence_ids[0]); }
            catch (error) { notice(error.message || "引用出处暂不可用。"); }
          };
          item.append(source);
        }
        details.append(item);
      }
      $("toolBody").append(details);
    }
    backAction = courseId
      ? () => openCourse(courseId)
      : () => {
          dialog.close();
          $("settings").click();
          document.querySelector('[data-settings-section="storage"]')?.click();
        };
  }
  async function propose() {
    const s = current(),
      token = show(
        "从当前内容创建复习卡",
        '<p class="muted">正在读取来源证据…</p>',
      );
    let result;
    if (s.kind === "task")
      result = await api(`/api/tasks/${s.id}/study-proposals`, {
        method: "POST",
      });
    else {
      const data = await api(`/api/library/materials/${s.id}/anchors`);
      result = await api("/api/study/proposals", {
        method: "POST",
        body: JSON.stringify({
          evidence_ids: data.anchors.map((a) => a.evidence_id).slice(0, 100),
          limit: 12,
        }),
      });
    }
    if (token !== generation) return;
    proposals = result.proposals || [];
    $("toolBody").innerHTML =
      `<p class="muted">先检查问题、答案和原始出处，再加入复习。</p><form id="cardsForm">${proposals.map((c, i) => `<section class="proposal"><label class="check"><input type="checkbox" data-card-index="${i}" checked>加入这张卡片</label><label for="front${i}">问题</label><input id="front${i}" maxlength="1000" value="${esc(c.front)}"><label for="back${i}">答案</label><textarea id="back${i}" maxlength="4000">${esc(c.back)}</textarea><button type="button" data-evidence="${esc(c.source_evidence_ids[0] || "")}">查看原始出处</button></section>`).join("") || "<p>没有可用的来源证据，请先完成内容处理。</p>"}<footer><button class="primary" ${proposals.length ? "" : "disabled"}>加入复习库</button></footer></form>`;
  }
  function rangeIsCurrent(selection) {
    return selection && selection === rangeSelection && dialog.open &&
      selection.token === generation && selection.epoch === state.epoch &&
      state.selected?.kind === "task" && state.selected.id === selection.source.id;
  }
  function range() {
    const s = current();
    if (s.kind !== "task" || !(s.media_path || s.source_media_path)) throw new Error("片段学习需要已保存的本地视频。");
    const encodedDuration = Number(s.media_integrity?.duration);
    if (!Number.isFinite(encodedDuration) || encodedDuration <= 0) throw new Error("本地视频时长尚未确认，请等待处理完成后重试。");
    const selected = s.learning_range || {};
    let duration = encodedDuration;
    if ("start" in selected && "end" in selected) {
      const logicalDuration = requestedRangeDuration(selected);
      if (!Number.isFinite(logicalDuration) || logicalDuration <= 0) throw new Error("原片段范围无效，请重新打开原视频。");
      duration = Math.min(duration, logicalDuration);
    }
    const media = localMediaSource(s);
    const currentPosition = (media ? localPlaybackPosition($("player"), s.id, media.revision) : null) ?? 0;
    const position = currentPosition <= duration ? currentPosition : "";
    const token = show(
      "只整理一段视频",
      `<p><strong>${esc(s.title || "本地视频")}</strong></p><p class="muted">起止位置以当前视频的秒数计算（0–${duration} 秒），支持小数。新片段会创建独立笔记。${Object.keys(selected).length ? ` 当前片段对应原视频 ${Number(selected.original_start ?? selected.start)}–${Number(selected.original_end ?? selected.end)} 秒；下方从当前片段起点计时。` : ""}${duration < encodedDuration ? ` 编码媒体时长 ${encodedDuration} 秒；补帧部分不能扩展原片段范围。` : ""}</p>${Object.keys(selected).length ? '<button data-action="learn-full-source">整理完整原视频（复用已保存媒体）</button>' : ""}<form id="rangeForm"><label for="rangeStart">开始（秒）</label><input id="rangeStart" type="number" min="0" max="${duration}" step="any" required value="${position}"><label for="rangeEnd">结束（秒）</label><input id="rangeEnd" type="number" min="0" max="${duration}" step="any" required><button type="button" data-action="range-position">用当前播放位置填入开始</button><footer><button class="primary">整理此片段</button></footer></form>`,
    );
    rangeSelection = { source: s, duration, token, epoch: state.epoch, submitting: false };
    dialog.dataset.sourceId = s.id;
    dialog.dataset.sourceKind = s.kind;
  }
  async function submitRange(selection, work) {
    if (!rangeIsCurrent(selection) || selection.submitting) return;
    selection.submitting = true;
    try {
      const result = await work();
      if (!result || !rangeIsCurrent(selection)) return;
      dialog.close();
      await openItem({ ...result.task, id: result.task_id, kind: "task" });
      await refresh();
    } finally { selection.submitting = false; }
  }
  async function ocr() {
    const s = current();
    const token = show(
      "画面文字",
      '<p class="muted">正在读取本地 OCR 结果…</p>',
    );
    const result = await api(`/api/tasks/${s.id}/ocr`);
    if (token !== generation) return;
    $("toolBody").innerHTML =
      `<p class="muted">识别文字可能有错；置信度不代表已经核验。请对照原图。</p>${result.frames?.length ? result.frames.map((f) => `<section class="ocr-frame"><h3>${timestamp(f.timestamp)}</h3>${taskAsset(f.image_url, s.id) ? `<img src="${esc(taskAsset(f.image_url, s.id))}" alt="${timestamp(f.timestamp)} 原始画面" loading="lazy">` : ""}${f.lines.map((l) => `<p>${esc(l.text)} <small>置信度 ${Math.round(l.confidence * 100)}% · 未核验</small></p>`).join("")}</section>`).join("") : '<p>当前笔记还没有 OCR 结果。可开启本地 OCR，使用缓存视频重新整理。</p><button data-action="run-ocr">开启 OCR 并重新整理</button>'}${links([["导出 OCR 数据", `/api/tasks/${s.id}/ocr`]])}`;
    dialog.dataset.sourceId = s.id;
  }
  function exports() {
    const s = current();
    const exportBase = s.kind === "task" ? `/api/tasks/${s.id}/exports` : `/api/library/materials/${s.id}/exports`;
    const savedRevision = state.edition?.edited ? state.revision : "";
    const editionControl = savedRevision
      ? '<label>正文版本<select id="exportEdition"><option value="saved">我的修订</option><option value="original">原始正文</option></select></label>' : "";
    const hint = state.editing ? '<p role="status">导出使用已保存的正文。请先保存想要保留的编辑。</p>' : "";
    const claimControl = s.kind === "task" && s.source_type !== "page_text" && s.mode !== "page_text"
      && s.claim_evidence?.path !== ""
      ? '<label class="check"><input id="exportClaimDetails" type="checkbox">逐条核对清单（含编号）</label>' : "";
    const token = show("统一导出", `
      <div id="exportPanel">
        ${hint}
        <div class="unified-export-grid">
          ${editionControl}
          <label>格式<select id="unifiedExportFormat"><option value="html">HTML</option><option value="docx">Word</option><option value="pdf">PDF</option><option value="markdown">Markdown</option></select></label>
        </div>
        <div class="unified-export-options"><label class="check"><input id="exportIncludeNote" type="checkbox" checked>笔记正文</label>
          <label class="check"><input id="exportAnnotations" type="checkbox" checked>个人补充</label>
          <label class="check"><input id="exportSourceLink" type="checkbox" checked>来源链接</label>
          <label class="check"><input id="exportTimestamps" type="checkbox" checked>时间点</label>
          <label class="check"><input id="exportImages" type="checkbox" checked>图片</label>
          <label class="check"><input id="exportToc" type="checkbox">目录</label>
          <label class="check"><input id="exportTranscript" type="checkbox">完整字幕</label>
          ${claimControl}
          <label class="check"><input id="exportPractice" type="checkbox">学习空间练习</label>
          <label class="check"><input id="exportDiagnostics" type="checkbox">脱敏诊断</label></div>
        <details class="export-layout">
          <summary>排版与预设</summary>
          <div class="unified-export-grid">
            <label>字体<select id="unifiedExportFont"><option>Microsoft YaHei</option><option>Noto Sans SC</option><option>SimSun</option><option>Arial</option></select></label>
            <label>字号<input id="unifiedExportSize" type="number" min="8" max="36" step="0.5" value="10.5"></label>
            <label>行距<input id="unifiedExportLeading" type="number" min="1" max="3" step="0.1" value="1.6"></label>
            <label>方向<select id="unifiedExportOrientation"><option value="portrait">纵向</option><option value="landscape">横向</option></select></label>
          </div>
        </details>
        <div class="unified-export-actions">
          <button id="previewUnifiedExport">更新预览</button>
          <button id="downloadUnifiedExport" class="primary">导出文件</button>
        </div>
        <p id="unifiedExportStatus" class="muted" role="status"></p>
        <iframe id="unifiedExportPreview" title="导出预览"></iframe>
      </div>`);
    dialog.dataset.sourceId = s.id;
    dialog.dataset.sourceKind = s.kind;
    const formatGrid = $("unifiedExportFont")?.closest(".unified-export-grid");
    const presetBar = document.createElement("div"); presetBar.className = "unified-export-presets";
    presetBar.innerHTML = '<label>导出预设<select id="unifiedExportPreset"><option value="">不使用预设</option></select></label><label>预设名称<input id="unifiedExportPresetName" maxlength="80" placeholder="例如：打印讲义"></label><button type="button" id="saveUnifiedExportPreset">保存当前排版</button><button type="button" id="deleteUnifiedExportPreset" disabled>删除预设</button>';
    formatGrid?.before(presetBar);
    const spacing = document.createElement("div"); spacing.className = "unified-export-spacing";
    spacing.innerHTML = '<label>段前距（pt）<input id="unifiedExportBefore" type="number" min="0" max="60" step="1" value="0"></label><label>段后距（pt）<input id="unifiedExportAfter" type="number" min="0" max="60" step="1" value="7"></label><label>上边距（mm）<input id="unifiedExportTop" type="number" min="5" max="50" step="1" value="18"></label><label>下边距（mm）<input id="unifiedExportBottom" type="number" min="5" max="50" step="1" value="18"></label><label>左边距（mm）<input id="unifiedExportLeft" type="number" min="5" max="50" step="1" value="18"></label><label>右边距（mm）<input id="unifiedExportRight" type="number" min="5" max="50" step="1" value="18"></label>';
    formatGrid?.after(spacing);
    const presetSelect = $("unifiedExportPreset");
    const claimDetails = $("exportClaimDetails");
    const resetDetails = () => {
      if (!claimDetails) return;
      claimDetails.checked = false;
      claimDetails.disabled = !$("exportIncludeNote").checked;
    };
    $("exportIncludeNote").addEventListener("change", resetDetails);
    $("exportEdition")?.addEventListener("change", resetDetails);
    const downloadButton = $("downloadUnifiedExport");
    const statusNode = $("unifiedExportStatus");
    const previewFrame = $("unifiedExportPreview");
    previewFrame.title = s.title ? "导出预览 · " + s.title : "导出预览";
    let selectedTemplate = "print", previewSequence = 0, statusSequence = 0, downloading = false;
    const changedPresets = new Set();
    const active = () => token === generation && dialog.open &&
      state.selected?.id === s.id && state.selected?.kind === s.kind;
    const statusText = (message) => { if (active()) statusNode.textContent = message; };
    const warningText = (warnings = []) => {
      const messages = {
        non_bmp_symbols_rendered_as_unicode_names: "PDF 中的部分表情与特殊符号已替换为可读名称，以免显示为空白。",
        docx_toc_page_numbers_require_field_update: "Word 目录页码需要在打开文件后右键目录，选择“更新域/更新整个目录”。",
        claim_citations_require_current_map: "部分结论引用需要按当前笔记重建，请回来源页核对。",
        unrecognized_math_commands_preserved_as_source: "少量公式命令已保留原文，请核对。",
        requested_docx_font_unavailable_using_host_fallback: "所选 Word 字体未安装，将使用打开文件设备上的替代字体；排版可能变化。",
        emoji_font_unavailable_using_host_fallback: "表情字体未安装，将使用打开文件设备上的替代字体。",
        requested_pdf_font_unavailable_using_cjk_fallback: "所选 PDF 字体未安装，已使用中文替代字体；排版可能变化。",
        embedded_system_cjk_font_unavailable_using_pdf_cid_fallback: "未找到可嵌入的中文字体，PDF 已使用兼容字体；请检查中文显示。",
        embedded_html_font_unavailable_using_system_fallback: "离线 HTML 字体无法嵌入，将使用设备上的替代字体。",
        empty_export_content: "所选内容为空，请勾选笔记正文或其他有内容的项目。",
      };
      return [...new Set(warnings.map(code => String(code).trim()).filter(Boolean))]
        .map(code => messages[code] || `导出提示：${code}`).join(" ");
    };
    const collect = () => ({
      format: $("unifiedExportFormat").value,
      options: {
        template: selectedTemplate,
        include_note: $("exportIncludeNote").checked,
        include_annotations: $("exportAnnotations").checked,
        include_source_link: $("exportSourceLink").checked,
        include_timestamps: $("exportTimestamps").checked,
        include_images: $("exportImages").checked,
        include_toc: $("exportToc").checked,
        include_transcript: $("exportTranscript").checked,
        include_practice: $("exportPractice").checked,
        include_diagnostics: $("exportDiagnostics").checked,
        font_family: $("unifiedExportFont").value,
        font_size: Number($("unifiedExportSize").value),
        line_height: Number($("unifiedExportLeading").value),
        paragraph_before: Number($("unifiedExportBefore").value),
        paragraph_after: Number($("unifiedExportAfter").value),
        margin_top: Number($("unifiedExportTop").value),
        margin_bottom: Number($("unifiedExportBottom").value),
        margin_left: Number($("unifiedExportLeft").value),
        margin_right: Number($("unifiedExportRight").value),
        orientation: $("unifiedExportOrientation").value,
      },
    });
    const ensureFont = (name) => {
      const select = $("unifiedExportFont");
      if (name && ![...select.options].some(option => option.value === name)) {
        select.append(Object.assign(document.createElement("option"), { value: name, textContent: name }));
      }
    };
    const setOptions = (options = {}) => {
      selectedTemplate = ["print", "academic", "compact"].includes(options.template) ? options.template : "print";
      ensureFont(options.font_family);
      const values = {
        unifiedExportFont: options.font_family, unifiedExportSize: options.font_size,
        unifiedExportLeading: options.line_height, unifiedExportBefore: options.paragraph_before,
        unifiedExportAfter: options.paragraph_after, unifiedExportTop: options.margin_top,
        unifiedExportBottom: options.margin_bottom, unifiedExportLeft: options.margin_left,
        unifiedExportRight: options.margin_right, unifiedExportOrientation: options.orientation,
      };
      Object.entries(values).forEach(([id, value]) => { if (value !== undefined) $(id).value = value; });
      const checks = {
        exportIncludeNote: "include_note", exportAnnotations: "include_annotations",
        exportSourceLink: "include_source_link", exportTimestamps: "include_timestamps",
        exportImages: "include_images", exportToc: "include_toc",
        exportTranscript: "include_transcript", exportPractice: "include_practice",
        exportDiagnostics: "include_diagnostics",
      };
      Object.entries(checks).forEach(([id, key]) => { $(id).checked = Boolean(options[key]); });
    };
    const updateDelete = () => {
      const selected = presetSelect.selectedOptions[0];
      $("deleteUnifiedExportPreset").disabled = !selected?.dataset.name || selected.dataset.readOnly === "true";
    };
    const upsertPreset = (item, builtIn = false) => {
      const value = `${builtIn ? "builtin" : "user"}:${builtIn ? item.id : item.name}`;
      let option = [...presetSelect.options].find(option => option.value === value);
      if (!option) { option = document.createElement("option"); presetSelect.append(option); }
      option.value = value;
      option.textContent = builtIn ? `${item.name}（内置）` : item.name;
      option.dataset.name = item.name;
      option.dataset.readOnly = String(builtIn || item.read_only === true);
      option.dataset.options = JSON.stringify(item.options || {});
      return option;
    };
    api("/api/study/export-presets").then(result => {
      if (!active()) return;
      for (const item of result.built_in_presets || []) upsertPreset(item, true);
      for (const item of result.presets || []) if (!changedPresets.has(item.name)) upsertPreset(item);
      updateDelete();
    }).catch(() => {});
    api("/api/study/export-fonts").then(result => {
      if (!active()) return;
      // Keep a preset's chosen font even when this host lacks it. Export warnings
      // explain fallback rather than silently changing the saved preference.
      for (const item of result.fonts || []) if (item.available) ensureFont(item.name);
    }).catch(() => {});
    presetSelect.addEventListener("change", () => {
      const selected = presetSelect.selectedOptions[0];
      if (selected?.dataset.options) setOptions(JSON.parse(selected.dataset.options));
      else selectedTemplate = "print";
      resetDetails();
      updateDelete();
    });
    $("saveUnifiedExportPreset").addEventListener("click", async (event) => {
      if (!active() || event.currentTarget.disabled) return;
      const name = $("unifiedExportPresetName").value.trim();
      if (!name) { statusText("请先填写预设名称。"); return; }
      const button = event.currentTarget, settings = collect(), statusToken = ++statusSequence;
      button.disabled = true;
      try {
        const result = await api(`/api/study/export-presets/${encodeURIComponent(name)}`, { method: "PUT", body: JSON.stringify(settings) });
        if (!active()) return;
        const item = { name: result.name || name, options: result.options || settings.options };
        changedPresets.add(item.name);
        const option = upsertPreset(item);
        // A late save must not undo a new selection, especially annotation opt-out.
        if (JSON.stringify(collect()) === JSON.stringify(settings) && $("unifiedExportPresetName").value.trim() === name) {
          presetSelect.value = option.value;
          setOptions(item.options);
        }
        updateDelete();
        if (statusToken === statusSequence) statusText(`已保存导出预设“${item.name}”。`);
      } catch (error) {
        if (statusToken === statusSequence) statusText(error.message);
      } finally { if (active()) button.disabled = false; }
    });
    $("deleteUnifiedExportPreset").addEventListener("click", async (event) => {
      if (!active() || event.currentTarget.disabled) return;
      const selected = presetSelect.selectedOptions[0];
      if (!selected?.dataset.name || selected.dataset.readOnly === "true") {
        statusText("内置预设只读，不能删除；可另存为个人预设。");
        return;
      }
      const name = selected.dataset.name, statusToken = ++statusSequence, button = event.currentTarget;
      button.disabled = true;
      try {
        await api(`/api/study/export-presets/${encodeURIComponent(name)}`, { method: "DELETE" });
        if (!active()) return;
        changedPresets.add(name);
        const wasSelected = presetSelect.value === selected.value;
        selected.remove();
        if (wasSelected) { presetSelect.value = ""; selectedTemplate = "print"; }
        if (statusToken === statusSequence) statusText(`已删除导出预设“${name}”。`);
      } catch (error) {
        if (statusToken === statusSequence) statusText(error.message);
      } finally { if (active()) updateDelete(); }
    });
    // Presets never carry a previous revision or permission to share claim IDs.
    const collectOutput = () => {
      const settings = collect();
      if (s.kind === "task")
        settings.options.include_claim_details = Boolean(settings.options.include_note && claimDetails?.checked);
      if (savedRevision && settings.options.include_note && $("exportEdition")?.value === "saved")
        settings.options.edition_revision = savedRevision;
      return settings;
    };
    const preview = async () => {
      if (!active()) return;
      const sequence = ++previewSequence, statusToken = ++statusSequence;
      previewFrame.ariaBusy = "true";
      statusText("正在整理预览…");
      try {
        const result = await api(`${exportBase}/preview`, { method: "POST", body: JSON.stringify(collectOutput()) });
        if (!active() || sequence !== previewSequence) return;
        if (typeof result?.html !== "string" || !result.html.trim()) throw new Error("未收到预览内容，请点「更新预览」重试。");
        // Without this preview-only base, a #section link loads the workspace
        // into its own iframe. Standalone downloads keep ordinary file anchors.
        previewFrame.srcdoc = result.html.replace("<head>", '<head><base href="about:srcdoc">');
        previewFrame.hidden = false;
        if (statusToken === statusSequence) statusText(result.warnings?.length ? `预览已生成。${warningText(result.warnings)}` : "预览已更新");
      } catch (error) {
        if (!active() || sequence !== previewSequence) return;
        previewFrame.srcdoc = "";
        previewFrame.hidden = true;
        if (statusToken === statusSequence) statusText(error.message);
      } finally {
        if (active() && sequence === previewSequence) previewFrame.ariaBusy = "false";
      }
    };
    const edition = $("exportEdition");
    $("exportPanel").addEventListener("change", event => {
      if (!active() || event.target === $("unifiedExportPresetName")) return;
      if (edition) edition.disabled = downloading || !$("exportIncludeNote").checked;
      previewFrame.srcdoc = "";
      preview();
    });
    $("previewUnifiedExport").onclick = preview;
    downloadButton.onclick = async () => {
      if (!active() || downloading) return;
      const settings = collectOutput(), statusToken = ++statusSequence;
      downloading = true;
      if (edition) edition.disabled = true;
      downloadButton.disabled = true;
      downloadButton.textContent = "正在导出…";
      statusText("正在生成文件…");
      try {
        const response = await fetch(`${exportBase}/${settings.format}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(settings) });
        if (!active()) return;
        if (!response.ok) {
          const reason = await response.text();
          let detail;
          try { detail = JSON.parse(reason).detail; } catch { /* Older servers may return plain text. */ }
          throw new Error(detail?.message || (typeof detail === "string" ? detail : reason) || "导出失败");
        }
        const blob = await response.blob();
        if (!active()) return;
        if (JSON.stringify(collectOutput()) !== JSON.stringify(settings)) {
          statusText("导出选项已改变，请核对后重新导出。");
          return;
        }
        if (blob.size === 0) throw new Error("生成的文件为空，请检查导出内容后重试。");
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `${s.title || "笔记"}.${settings.format === "markdown" ? "md" : settings.format}`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
        const warnings = warningText((response.headers.get("X-LearnNote-Export-Warning") || "").split(","));
        if (statusToken === statusSequence) statusText(warnings ? `文件已生成。${warnings}` : "文件已生成。");
      } catch (error) {
        if (statusToken === statusSequence) statusText(error.message);
      } finally {
        downloading = false;
        if (active()) {
          downloadButton.disabled = false;
          downloadButton.textContent = "导出文件";
          if (edition) edition.disabled = !$("exportIncludeNote").checked;
        }
      }
    };
    preview();
  }
  async function annotations() {
    const s = current(),
      token = show("管理我的补充", "<p>正在读取…</p>");
    const result = await api(`/api/personal/${s.kind}/${s.id}`);
    if (token !== generation) return;
    $("toolBody").innerHTML =
      result.annotations
        .map(
          (a) =>
            `<form class="annotation-edit" data-annotation-id="${a.id}"><label>我的补充</label><textarea name="text" required maxlength="8000">${esc(a.text)}</textarea><footer><button>保存</button><button type="button" class="danger" data-delete-annotation="${a.id}">删除这条补充</button></footer></form>`,
        )
        .join("") ||
      "<p>还没有补充。在正文下方写下自己的理解后即可在这里编辑。</p>";
    dialog.dataset.sourceId = s.id;
    dialog.dataset.sourceKind = s.kind;
  }
  function ask() {
    if (window.LearnNoteAssistant) {
      dialog.close();
      window.LearnNoteAssistant.open();
      return;
    }
    const s = current();
    show(
      "围绕当前内容提问",
      `<p class="muted">回答使用当前来源；重要内容仍需回看原文。使用远程模型时会发送必要的材料。</p><form id="askForm"><label for="question">你的问题</label><textarea id="question" required maxlength="1000" placeholder="这段内容中的两个概念有什么区别？"></textarea><button class="primary">查找与回答</button></form><div id="askResult" class="answer"></div>`,
    );
    dialog.dataset.sourceId = s.id;
    dialog.dataset.sourceKind = s.kind;
  }
  function cleanupSummary(result) {
    const items = result.candidates || [];
    if (!items.length) return "没有符合当前规则的旧任务。";
    const size = (bytes) =>
      (Number(bytes || 0) / 1024 / 1024).toFixed(1) + " MB";
    return (
      `${result.dry_run ? "将清理" : "已清理"} ${items.length} 个任务 · ${size(result.dry_run ? result.reclaimable_bytes : result.reclaimed_bytes)}\n\n` +
      items
        .map(
          (item) =>
            `${item.title}\n${String(item.created_at).slice(0, 10)} · ${size(item.bytes)}`,
        )
        .join("\n\n")
    );
  }
  async function storage() {
    cleanupPolicy = null;
    const token = show("存储与诊断", '<p class="muted">正在检查本地存储…</p>');
    const result = await api("/api/storage");
    if (token !== generation) return;
    const formatBytes = (bytes) => {
      const value = Number(bytes || 0);
      if (value >= 1024 ** 3) return `${(value / 1024 ** 3).toFixed(1)} GB`;
      return `${(value / 1024 ** 2).toFixed(1)} MB`;
    };
    const upload = result.upload_policy || {};
    const uploadNotice = upload.free_disk_bytes
      ? `上传保护：单个文件 ≤ ${formatBytes(upload.max_video_bytes)}；当前并发预算剩余 ${formatBytes(upload.available_upload_budget_bytes)}；磁盘剩余 ${formatBytes(upload.free_disk_bytes)}（至少保留 ${formatBytes(upload.required_free_disk_bytes)}）。`
      : "上传保护状态暂不可用；提交文件前仍会执行大小和磁盘检查。";
    $("toolBody").innerHTML =
      `<p class="muted">${uploadNotice}</p><p class="muted">清理前先预览范围。学习资料保存在本机，不会因关闭窗口而删除。</p><details><summary>查看本地存储信息</summary><pre>${esc(JSON.stringify(result, null, 2))}</pre></details><div class="tool-actions"><button data-action="open-folder">打开数据文件夹</button><button data-action="backup">备份资料索引</button></div><p class="muted">索引备份包含任务与资料目录、已索引的原文/笔记文字；不含原始视频/文档文件、个人修订和复习数据库。请按私密学习资料保管；完整备份请复制数据文件夹。</p><details><summary>恢复任务索引</summary><form id="restoreForm"><input id="restoreFile" type="file" accept=".sqlite3" required><button>选择备份并恢复</button></form></details><details><summary>清理旧任务</summary><form id="cleanupForm"><label for="retention">保留最近多少天</label><input id="retention" type="number" min="1" max="3650" value="30"><label for="keepRecent">至少保留最近多少个任务</label><input id="keepRecent" type="number" min="0" max="1000" value="10"><button>预览清理范围</button></form><pre id="cleanupPreview"></pre><button id="executeCleanup" hidden class="danger" data-action="cleanup">确认执行清理</button></details>`;
    mountMaterialCatalogRecovery($("toolBody"), { api, isCurrent: () => token === generation && dialog.open, onRecovered: refresh });
    await mountSupportSummary($("toolBody"), api);
    if (token !== generation || !dialog.open) return;
    backAction = () => {
      dialog.close();
      $("settings").click();
      document.querySelector('[data-settings-section="storage"]')?.click();
    };
  }
  async function diagnostics() {
    const s = current(), epoch = state.epoch;
    const token = show("这份笔记的处理记录", '<p class="muted">正在读取…</p>');
    const [result, eventResult] = await Promise.all([
      api(`/api/tasks/${s.id}`),
      api(`/api/tasks/${s.id}/events?limit=500`),
    ]);
    if (token !== generation || epoch !== state.epoch || state.selected?.id !== s.id || state.selected?.kind !== s.kind || !dialog.open) return;
    const t = result.task;
    $("toolBody").innerHTML =
      `<p><strong>${esc(t.title)}</strong></p>${timelineHtml(t, eventResult.events || [])}${eventLogHtml(eventResult.events || [])}<details><summary>诊断详情与安全报告</summary><p class="muted">当前阶段：${esc(t.phase)} · 错误代码：${esc(t.error_code || "无")}</p><button data-safe-diagnostic-report type="button">预览安全诊断报告</button><p class="muted">报告不包含学习正文；普通笔记与资料导出仍包含所选内容。分享由你决定。</p></details>`;
    const active = () => token === generation && epoch === state.epoch && state.selected?.id === s.id && state.selected?.kind === s.kind;
    $("toolBody").querySelector("[data-safe-diagnostic-report]").onclick = () => globalThis.LearnNoteDiagnosticExport.open({ taskId: s.id, parent: dialog, isCurrent: active });
    if (t.status === "success" && t.transcript_path && ["local", "desktop"].includes(state.health?.deployment_mode))
      mountTaskSpace($("toolBody"), s.id, api, () => active() && dialog.open);
  }
  function more() {
    const s = current();
    show(
      "笔记工具",
      `<div class="tool-menu"><button data-action="exports">导出笔记与原始资料</button><button data-action="propose">创建复习卡</button><button data-action="ask">围绕内容提问</button><button data-action="annotations">管理我的补充</button><button data-action="add-to-course">归入课程</button>${s.kind === "task" ? '<button data-action="section-review">核对章节概括</button><button data-action="regenerate">重新整理视频笔记</button><button data-action="range">学习视频片段</button><button data-action="ocr">查看画面文字</button><button data-action="diagnostics">查看处理记录</button><button data-action="community">独立社区观点</button>' : ""}<button class="danger" data-action="delete-source">删除当前内容</button></div>`,
    );
    const courseTools = document.createElement("button");
    courseTools.type = "button";
    courseTools.dataset.action = "courses";
    courseTools.textContent = "课程与提问";
    $("toolBody").querySelector(".tool-menu").append(courseTools);
    if (s.kind === "task") {
      const subtitlesButton = document.createElement("button");
      subtitlesButton.type = "button";
      subtitlesButton.dataset.action = "screen-subtitles";
      subtitlesButton.textContent = "提取已保存视频的画面字幕";
      $("toolBody").querySelector(".tool-menu").append(subtitlesButton);
    }
    if (canOcrMaterial(s)) {
      const ocrButton = document.createElement("button");
      ocrButton.dataset.action = "run-material-ocr";
      ocrButton.textContent = "查看扫描 PDF 的 OCR 与置信度";
      $("toolBody").querySelector(".tool-menu")?.append(ocrButton);
    }
    if (s.kind === "material" && !s.linked_task_id) {
      const rebuildButton = document.createElement("button");
      rebuildButton.dataset.action = "rebuild-material";
      rebuildButton.textContent = "从本机原文件重建出处索引";
      $("toolBody").querySelector(".tool-menu")?.append(rebuildButton);
    }
    if (canRedecodeMaterial(s)) {
      const encodingButton = document.createElement("button");
      encodingButton.dataset.action = "material-encoding";
      encodingButton.textContent = "重新选择原文编码";
      $("toolBody").querySelector(".tool-menu")?.append(encodingButton);
    }
    backAction = null;
  }
  async function batch() {
    if (batchRunning) return;
    if (course.paused) throw new Error("请先继续课程。");
    const snapshot = await api(`/api/courses/${course.id}`);
    // A legacy course or a lost bind acknowledgement may resolve by manifest
    // alone. This explicit action durably adopts reuse before skipping it.
    for (const episode of snapshot.episodes || []) {
      if (episode.source_kind === "url" && episode.task_id) {
        await api(`/api/courses/${snapshot.course.id}/episodes/${episode.episode_id}/prepare`, { method: "POST" });
      }
    }
    const pending = (snapshot.episodes || []).filter(item => item.source_kind === "url" && !item.task_id && item.status !== "identity_conflict").slice(0, 24);
    if (!pending.length) { status("没有待提交分集；失败或中断的分集可单独恢复。"); return; }
    if (!confirm(`将提交 ${pending.length} 个分集，字幕优先且不分析画面。每集使用当前资源预算；重复点击会复用已有任务。继续？`)) return;
    batchRunning = true;
    const id = course.id, allowedIds = new Set(pending.map(item=>item.episode_id));
    try {
      for (let submitted=0;submitted<pending.length;submitted++) {
        const fresh = await api(`/api/courses/${id}`);
        if (fresh.course.paused) { status("课程已暂停，剩余分集未提交。"); break; }
        const candidate=(fresh.episodes || []).find(item=>allowedIds.has(item.episode_id)&&!item.task_id&&item.status!=="identity_conflict");
        if(!candidate)break;
        const { episode } = await api(`/api/courses/${id}/episodes/${candidate.episode_id}/prepare`, { method:"POST" });
        if (episode.task_id) continue;
        const task = await api("/api/tasks/from-current-page", { method:"POST", body:JSON.stringify({ page_url:episode.url, title:episode.title, handoff_id:episode.handoff_id, options:{ ...options(), content_mode:"text", visual_understanding:false } }) });
        await api(`/api/courses/${id}/episodes/${candidate.episode_id}/bind`, { method:"POST", body:JSON.stringify({task_id:task.task_id}) });
        status("已提交：" + episode.title);
      }
      await refresh();
      if (course?.id === id && dialog.open) await openCourse(id);
    } finally { batchRunning = false; }
  }
  const community = () => communityBrowser.open();

  function relationshipGraph(result) { return snapshotRelationshipGraph(result); }
  async function compareSources(form, token) {
    const sequence = ++comparisonSequence;
    const filters = new URLSearchParams({ q: $("compareQuery").value, source_kind: $("compareSourceKind").value, source_id: $("compareSourceId").value });
    if ($("compareStart").value !== "") filters.set("start", $("compareStart").value);
    if ($("compareEnd").value !== "") filters.set("end", $("compareEnd").value);
    const selectedCourse = { ...course };
    const r = await api(`/api/courses/${selectedCourse.id}/compare?${filters}`);
    const active = () => token === generation && sequence === comparisonSequence && dialog.open && form.isConnected;
    if (!active()) return;
    const root = $("compareResults");
    root.innerHTML = `<p class="muted">${esc(r.warning)}</p>${r.matches.map((m) => `<blockquote><strong data-user-content>${esc(m.title)}</strong><small data-user-content>${esc(m.locator)}</small><p data-user-content>${esc(m.excerpt)}</p><button data-evidence="${esc(m.evidence_id)}">核对出处</button></blockquote>`).join("") || "没有匹配出处。"}`;
    if (r.total_matches > r.matches.length) {
      const hint = document.createElement("p");
      hint.textContent = `显示前 ${r.matches.length} 条出处，共 ${r.total_matches} 条；可缩小筛选范围。`;
      root.append(hint);
    }
    mountGraphCompleteness(root, r);
    mountGraphSnapshotExport(root, { api, course: selectedCourse, scope: filters, isCurrent: active });
    const graphView = relationshipGraph(r);
    if (graphView) root.append(graphView);
    if (r.edges?.length) {
      const graph = document.createElement("details"), summary = document.createElement("summary"), list = document.createElement("ol");
      summary.textContent = "关系列表（虚线为关键词共现；不表示事实关系）";
      graph.append(summary);
      const nodes = new Map((r.nodes || []).map(node => [node.id, node.title]));
      for (const edge of r.edges) {
        const item = document.createElement("li");
        item.append(literalText(nodes.get(edge.from) || edge.from), document.createTextNode(" ↔ "), literalText(nodes.get(edge.to) || edge.to),
          document.createTextNode(` · ${relationPresentation(edge).label}：`), literalText((edge.terms || []).join("、")));
        for (const citation of edge.citations || []) {
          const source = document.createElement("button");
          source.dataset.evidence = citation.evidence_id;
          source.append(document.createTextNode("核对出处："), literalText(`${citation.title} · ${citation.locator}`));
          item.append(source);
        }
        list.append(item);
      }
      graph.append(list);
      root.append(graph);
    }
    mountConceptControls(root, r, { api, course: selectedCourse, isCurrent: active, reload: () => compareSources(form, token), openEvidence: async id => { dialog.close(); await ctx.openEvidence(id); } });
  }
  async function about() {
    const token = show("关于与更新", "<p>正在读取版本信息…</p>");
    const h = await api("/health");
    if (token !== generation) return;
    $("toolBody").innerHTML =
      `<h3>LearnNote ${esc(h.app_version)}</h3><p>统一阅读工作台 · 数据保存在本机</p><button data-action="check-update">检查正式发布版</button><p id="updateResult" role="status"></p><a class="tool-link" href="https://github.com/hurry060215-tech/learnnote-assistant/releases/latest" target="_blank" rel="noreferrer">打开官方下载页 ↗</a>`;
  }
  const ocrMaterial = () => {
    const selected = current();
    const token = show("扫描 PDF 的 OCR 与置信度", "");
    mountMaterialOcr($("toolBody"), {
      material: selected, api,
      isCurrent: () => token === generation && dialog.open && state.selected?.kind === selected.kind && state.selected?.id === selected.id,
      onUpdated: async () => { await refresh(); },
    });
  };
  const actions = {
    "section-review": reviewSection,
    "graph-snapshot": graphSnapshot,
    "library-relations": () => citedRelations(),
    "course-relations": () => citedRelations({ ...course }),
    "material-encoding": materialEncoding,
    community,
    "toggle-community": async (button) => {
      communityBrowser.beginMutation();
      await api("/api/study/community/settings", {
        method: "PUT",
        body: JSON.stringify({ enabled: button.dataset.enabled !== "true" }),
      });
      await communityBrowser.refresh();
    },
    "delete-community-item": async (button) => {
      if (!confirm("删除这条社区观点？")) return;
      communityBrowser.beginMutation();
      await api(`/api/tasks/${encodeURIComponent(dialog.dataset.sourceId)}/community-context/${encodeURIComponent(button.dataset.itemId)}`, { method: "DELETE" });
      await communityBrowser.refresh();
    },
    "clear-community": async () => {
      if (confirm("清空当前任务的社区观点？")) {
        communityBrowser.beginMutation();
        await api(
          `/api/tasks/${dialog.dataset.sourceId}/community-context?confirm=clear_community_context`,
          { method: "DELETE" },
        );
        await communityBrowser.refresh();
      }
    },
    "check-update": async () => {
      if (!window.pywebview?.api?.check_update) {
        $("updateResult").textContent = "请打开官方下载页查看最新正式版。";
        return;
      }
      const r = await window.pywebview.api.check_update();
      $("updateResult").textContent = r.ok
        ? `最新正式版：${r.latest_version}。当前预览版可能比正式版更新。`
        : "暂时无法检查更新，请使用官方下载页。";
    },

    "run-material-ocr": ocrMaterial,
    "rebuild-material": async () => {
      const selected = current();
      const token = generation;
      const result = await api(`/api/library/materials/${encodeURIComponent(selected.id)}/rebuild`, { method: "POST" });
      await refresh();
      if (token !== generation || state.selected?.id !== selected.id || state.selected?.kind !== selected.kind) return;
      await openItem({ ...selected, ...result.material, id: selected.id, kind: "material" });
      if (token !== generation || state.selected?.id !== selected.id || state.selected?.kind !== selected.kind) return;
      notice(`已从本机原文件恢复 ${result.material.anchor_count} 条出处；现有引用 ID 保留。`);
      more();
    },
    regenerate: () => {
      dialog.close();
      $("regenerate").click();
    },
    courses: listCourses,
    "course-question": () => {
      const work = courseQuestion(course);
      backAction = listCourses;
      return work;
    },
    "new-course": () => {
      course = null;
      courseEditor();
    },
    "edit-course": courseEditor,
    "pause-course": async () => {
      await saveCourse({ ...course, paused: !course.paused });
      courseView();
    },
    "delete-course": reviewCourseDeletion,
    "cancel-delete-course": () => openCourse(courseDeletion.course_id),
    "confirm-delete-course": confirmCourseDeletion,
    batch,
    "course-review": () => studySettings(course.id),
    "refresh-course": () => openCourse(course.id),
    "resume-study": async (button) => {
      const { plan } = await api("/api/study/plan");
      await api("/api/study/plan", { method: "PUT", body: JSON.stringify({ title: plan.title, daily_target: plan.daily_target, timezone: plan.timezone, paused: false }) });
      await studySettings(button.dataset.courseId || "",button.dataset.taskId || "");
    },
    "start-review": async (button) => {
      dialog.close();
      await ctx.startReview(button.dataset.courseId || "",button.dataset.taskId || "");
    },
    "range-position": () => {
      if (!rangeIsCurrent(rangeSelection)) return;
      const media = localMediaSource(rangeSelection.source);
      const position = media ? localPlaybackPosition($("player"), rangeSelection.source.id, media.revision) : null;
      if (position === null) throw new Error("请先打开当前视频并等待播放器就绪，未使用其他来源的播放位置。");
      if (position > rangeSelection.duration) throw new Error("当前播放位置超过原片段的学习范围，请选择范围内的位置。");
      $("rangeStart").value = String(position);
    },
    "screen-subtitles": async () => {
      const source = current();
      const epoch = state.epoch;
      const token = show("提取画面字幕", "");
      await mountScreenSubtitles($("toolBody"), {
        source, api: request, options, refresh, status,
        isCurrent: () => token === generation && dialog.open && state.epoch === epoch && state.selected?.id === source.id,
        openTask: async result => {
          dialog.close();
          await openItem({ ...result.task, id: result.task_id, kind: "task" });
        },
      });
    },
    "run-ocr": async () => {
      if (!confirm("使用缓存视频创建一份开启本地 OCR 的新笔记？")) return;
      const result = await api(
        `/api/tasks/${dialog.dataset.sourceId}/rerun-from-media`,
        {
          method: "POST",
          body: JSON.stringify({ ...options(), local_ocr: true }),
        },
      );
      dialog.close();
      await openItem({ ...result.task, id: result.task_id, kind: "task" });
      await refresh();
    },
    "rebuild-study": async () => {
      if (confirm("按完整评分历史重建复习调度？当前调度会先备份。")) {
        await api("/api/study/rebuild-schedule?confirm=rebuild_from_history", {
          method: "POST",
        });
        status("调度已重建。");
      }
    },
    "open-folder": async () => {
      if (window.pywebview?.api?.open_data_folder)
        await window.pywebview.api.open_data_folder();
      else
        status(
          "请在桌面客户端打开数据文件夹；浏览器模式请查看存储信息中的路径。",
        );
    },
    backup: async () => {
      const r = await api("/api/library/backup", { method: "POST" });
      $("toolBody").insertAdjacentHTML(
        "beforeend",
        links([["下载索引备份", r.download_url]]),
      );
    },
    cleanup: async () => {
      if (!cleanupPolicy)
        throw new Error("请先预览清理范围。修改规则后需要重新预览。");
      if (!confirm("永久删除预览范围中的旧任务及其文件？")) return;
      const r = await api("/api/storage/cleanup", {
        method: "POST",
        body: JSON.stringify({
          ...cleanupPolicy,
          dry_run: false,
        }),
      });
      $("cleanupPreview").textContent = cleanupSummary(r);
      $("executeCleanup").hidden = true;
      await refresh();
    },
    playlist: async () => {
      const r = await api("/api/courses/playlist-preview", {
        method: "POST",
        body: JSON.stringify({ url: $("playlistUrl").value }),
      });
      $("playlistResult").innerHTML =
        `<p>找到 ${r.sources.length} 个链接，保存课程后才会提交处理。</p>`;
      $("courseLinks").value = [
        $("courseLinks").value,
        ...r.sources.map((s) => s.url),
      ]
        .filter(Boolean)
        .join("\n");
    },
    "learn-full-source": async () => {
      const selection = rangeSelection;
      await submitRange(selection, async () => {
        const source = await fullVideoSource(selection.source.id, id => api(`/api/tasks/${encodeURIComponent(id)}`));
        if (!rangeIsCurrent(selection)) return;
        if (!confirm(`使用已保存的完整原视频“${source.title}”和当前模型设置创建全片笔记？`)) return;
        if (!rangeIsCurrent(selection)) return;
        return api(`/api/tasks/${encodeURIComponent(source.id)}/rerun-from-media`, { method: "POST", body: JSON.stringify(options()) });
      });
    },
    "add-to-course": async () => {
      const s = current();
      const r = await api("/api/courses");
      show(
        "将当前笔记归入课程",
        r.courses
          .map(
            (c) =>
              `<button class="tool-row" data-add-course="${c.id}">${esc(c.title)}</button>`,
          )
          .join("") ||
          '<p>还没有课程。</p><button data-action="new-course">新建课程</button>',
      );
      dialog.dataset.sourceId = s.id;
      dialog.dataset.sourceKind = s.kind;
    },
    "delete-source": async () => {
      const s = current();
      if (
        !guard() ||
        !confirm("永久删除这份内容及其本地文件？请先导出需要保留的修改。")
      )
        return;
      await api(
        s.kind === "task"
          ? `/api/tasks/${s.id}`
          : `/api/library/materials/${s.id}?confirm=delete_material`,
        { method: "DELETE" },
      );
      dialog.close();
      location.href = "/";
    },
    exports,
    propose,
    range,
    ocr,
    ask,
    annotations,
    diagnostics,
  };
  dialog.addEventListener("click", (event) => {
    const b = event.target.closest("button,a");
    if (!b) return;
    if (b.hasAttribute("data-tool-back")) {
      if (window.LearnNoteDialogs && !window.LearnNoteDialogs.canLeave(dialog))
        return;
      window.LearnNoteDialogs?.markSaved(dialog);
      communityBrowser.invalidate();
      if (backAction) run(b, backAction);
      else dialog.close();
      return;
    }
    if (b.hasAttribute("data-close-tool")) {
      communityBrowser.invalidate();
      generation++;
      dialog.close();
      return;
    }
    if (b.dataset.action) {
      event.preventDefault();
      run(b, () => actions[b.dataset.action]?.(b));
    } else if (b.dataset.course) run(b, () => openCourse(b.dataset.course));
    else if (b.dataset.move !== undefined)
      run(b, async () => {
        const i = Number(b.dataset.move),
          j = i + Number(b.dataset.direction);
        const sources = [...course.sources];
        [sources[i], sources[j]] = [sources[j], sources[i]];
        await saveCourse({ ...course, sources });
        courseView();
      });
    else if (b.dataset.retryEpisode)
      run(b, () => retryCourseEpisode(course, courseEpisodes.find(item => item.episode_id === b.dataset.retryEpisode)));
    else if (b.dataset.upgradeEpisode)
      run(b, () => courseEpisodeActions.review(course, courseEpisodes.find(item => item.episode_id === b.dataset.upgradeEpisode)));
    else if (b.dataset.openUpgrade)
      run(b, () => courseEpisodeActions.openLinked(b.dataset.openUpgrade));
    else if (b.dataset.openSource !== undefined)
      run(b, async () => {
        const source = course.sources[Number(b.dataset.openSource)];
        const episode = courseEpisodes.find(item => item.position === Number(b.dataset.openSource));
        const sourceId = source.kind === "url" ? episode?.task_id : source.id;
        const sourceKind = source.kind === "url" ? "task" : source.kind;
        if (!sourceId) { status("点击“整理待处理链接”开始生成笔记。"); return; }
        const item = state.items.find(i => i.id === sourceId && i.kind === sourceKind) || await ctx.resolveSource(sourceKind, sourceId);
        if (!item) throw new Error("来源已被删除或不在当前资料库。");
        dialog.close();
        await openItem(item);
      });
    else if (b.dataset.evidence)
      run(b, async () => {
        dialog.close();
        await ctx.openEvidence(b.dataset.evidence);
      });
    else if (b.dataset.addCourse)
      run(b, async () => {
        const r = await api(`/api/courses/${b.dataset.addCourse}`);
        course = r.course;
        const s = state.items.find(
          (i) =>
            i.id === dialog.dataset.sourceId &&
            i.kind === dialog.dataset.sourceKind,
        ) || await ctx.resolveSource(dialog.dataset.sourceKind, dialog.dataset.sourceId);
        if (!s) throw new Error("来源已被删除或无法读取。");
        await saveCourse({
          ...course,
          sources: [
            ...course.sources,
            { kind: s.kind, id: s.id, title: s.title },
          ],
        });
        courseView();
      });
    else if (b.dataset.export)
      run(b, async () => {
        const url = `/api/tasks/editions/${dialog.dataset.sourceKind}/${dialog.dataset.sourceId}/exports/${b.dataset.export}?include_annotations=${$("exportAnnotations").checked}`;
        const response = await fetch(url);
        if (!response.ok) {
          const data = await response.json();
          throw new Error(data.detail?.message || data.detail || "导出失败");
        }
        const blob = await response.blob(),
          link = document.createElement("a"),
          object = URL.createObjectURL(blob);
        link.href = object;
        link.download = `笔记.${b.dataset.export === "markdown" ? "md" : b.dataset.export}`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(object), 1000);
      });
    else if (b.dataset.deleteAnnotation)
      run(b, async () => {
        if (!confirm("删除这条补充？")) return;
        await api(
          `/api/personal/${dialog.dataset.sourceKind}/${dialog.dataset.sourceId}/${b.dataset.deleteAnnotation}`,
          { method: "DELETE" },
        );
        await annotations();
        ctx.reloadAnnotations();
      });
  });
  dialog.addEventListener("change", (event) => {
    if (event.target.matches("[data-delete-course-task]")) updateCourseDeletionCount();
  });
  dialog.addEventListener("submit", (event) => {
    event.preventDefault();
    const form = event.target;
    run(event.submitter, async (token) => {
      if (form.id === "communityForm") {
        communityBrowser.beginMutation();
        await api(`/api/tasks/${dialog.dataset.sourceId}/community-context`, {
          method: "POST",
          body: JSON.stringify({
            items: $("communityText")
              .value.split(/\n/)
              .map((text) => text.trim())
              .filter(Boolean)
              .map((text) => ({ kind: "comment", text })),
          }),
        });
        await communityBrowser.refresh();
      } else if (form.id === "courseForm") {
        const checked = [...form.querySelectorAll("[data-source]:checked")]
          .map((el) =>
            [...state.items, ...(course?.sources || [])].find(
              (i) => i.id === el.dataset.source && i.kind === el.dataset.kind,
            ),
          )
          .map((s) => ({ kind: s.kind, id: s.id, title: s.title }));
        const selected = new Map(checked.map((s) => [s.kind + ":" + s.id, s]));
        const ordered = (course?.sources || []).filter(
          (s) => s.kind !== "url" && selected.has(s.kind + ":" + s.id),
        );
        const known = new Set(ordered.map((s) => s.kind + ":" + s.id));
        const sources = [
          ...ordered,
          ...checked.filter((s) => !known.has(s.kind + ":" + s.id)),
          ...$("courseLinks")
            .value.split(/\n/)
            .map((s) => s.trim())
            .filter(Boolean)
            .map((url) => ({ kind: "url", url, title: url })),
        ];
        await saveCourse({
          title: $("courseTitle").value,
          sources,
          paused: course?.paused || false,
        });
        courseView();
      } else if (form.id === "compareForm") {
        await compareSources(form, token);
      } else if (form.id === "planForm") {
        await api("/api/study/plan", {
          method: "PUT",
          body: JSON.stringify({
            daily_target: Number($("dailyTarget").value),
            timezone: $("studyTimezone").value,
            paused: $("studyPaused").checked,
          }),
        });
        status("复习计划已保存。");
      } else if (form.id === "cardsForm") {
        const cards = [
          ...form.querySelectorAll("[data-card-index]:checked"),
        ].map((el) => {
          const i = Number(el.dataset.cardIndex);
          return {
            ...proposals[i],
            front: $("front" + i).value,
            back: $("back" + i).value,
          };
        });
        await api("/api/study/cards", {
          method: "POST",
          body: JSON.stringify({ cards }),
        });
        status(`已加入 ${cards.length} 张卡片。`);
        form
          .querySelectorAll("input,textarea,button")
          .forEach((el) => (el.disabled = true));
      } else if (form.id === "rangeForm") {
        const selection = rangeSelection;
        if (!rangeIsCurrent(selection)) return;
        const start = Number($("rangeStart").value), end = Number($("rangeEnd").value);
        if (!$("rangeStart").value.trim() || !$("rangeEnd").value.trim() || !Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end <= start || end > selection.duration)
          throw new Error("请选择当前视频时长内的有效起止秒数，结束位置必须晚于开始位置。");
        await submitRange(selection, () => api(
          `/api/tasks/${encodeURIComponent(selection.source.id)}/learn-range`,
          { method: "POST", body: JSON.stringify({ start, end, options: options() }) },
        ));
      } else if (form.id === "askForm") {
        const s = {
            id: dialog.dataset.sourceId,
            kind: dialog.dataset.sourceKind,
          },
          question = $("question").value;
        const r =
          s.kind === "task"
            ? await api(`/api/tasks/${s.id}/qa`, {
                method: "POST",
                body: JSON.stringify({ question, options: options() }),
              })
            : await api(`/api/library/materials/${s.id}/ask`, {
                method: "POST",
                body: JSON.stringify({ question }),
              });
        if (token !== generation) return;
        $("askResult").textContent =
          r.answer || r.message || JSON.stringify(r, null, 2);
      } else if (form.id === "restoreForm") {
        if (!confirm("恢复所选任务索引？当前索引会先备份，文档和证据保留。"))
          return;
        const data = new FormData();
        data.append("file", $("restoreFile").files[0]);
        await api("/api/library/restore", { method: "POST", body: data });
        status("索引已恢复。");
        await refresh();
      } else if (form.id === "cleanupForm") {
        const r = await api("/api/storage/cleanup", {
          method: "POST",
          body: JSON.stringify({
            retention_days: Number($("retention").value),
            keep_recent: Number($("keepRecent").value),
            dry_run: true,
          }),
        });
        $("cleanupPreview").textContent = cleanupSummary(r);
        cleanupPolicy = {
          retention_days: Number($("retention").value),
          keep_recent: Number($("keepRecent").value),
        };
        $("executeCleanup").hidden = !r.candidates?.length;
      } else if (form.dataset.annotationId) {
        await api(
          `/api/personal/${dialog.dataset.sourceKind}/${dialog.dataset.sourceId}`,
          {
            method: "POST",
            body: JSON.stringify({
              id: form.dataset.annotationId,
              text: form.elements.text.value,
            }),
          },
        );
        window.LearnNoteDialogs?.markSaved(dialog);
        status("补充已更新。");
        ctx.reloadAnnotations();
      }
    });
  });
  dialog.addEventListener("input", (event) => {
    if (event.target.closest("#cleanupForm")) {
      cleanupPolicy = null;
      $("executeCleanup").hidden = true;
    }
  });
  dialog.addEventListener("learnnote:dialog-closed", () => {
    generation++;
  });
  dialog.addEventListener("cancel", () => {
    generation++;
  });
  const courseButton = document.createElement("button");
  courseButton.id = "courses";
  courseButton.textContent = "学习空间";
  document.querySelector(".sidebar footer").prepend(courseButton);
  courseButton.onclick = () => {
    if (window.LearnNoteLearningSpaces) {
      window.LearnNoteLearningSpaces.open({
        currentSource: () => state.selected ? { kind: state.selected.kind, id: state.selected.id, title: state.selected.title } : null,
        availableSources: () => state.items.map(item => ({ kind: item.kind, id: item.id, title: item.title })),
        onOpenSource: (source) => openItem(source).catch((e) => notice(e.message)),
      }).catch((e) => notice(e.message));
    } else listCourses().catch((e) => notice(e.message));
  };
  $("review").hidden = true;
  const moreButton = document.createElement("button");
  moreButton.id = "moreTools";
  moreButton.textContent = "更多";
  $("noteActions").append(moreButton);
  moreButton.onclick = more;
  $("export").onclick = exports;
  $("export").hidden = true;
  $("regenerate").classList.add("tool-only");
  const settingsTools = $("settingsDialog").querySelector("details");
  settingsTools.innerHTML =
    '<summary>数据与学习管理</summary><div class="tool-actions"><button type="button" id="storageTools">存储与诊断</button><button type="button" id="studyTools">复习计划</button><button type="button" id="aboutTools">关于与更新</button></div>';
  $("storageTools").onclick = () => {
    $("settingsDialog").close();
    storage().catch((e) => notice(e.message));
  };
  $("studyTools").onclick = () => {
    $("settingsDialog").close();
    studySettings().catch((e) => notice(e.message));
  };
  $("aboutTools").onclick = () => {
    $("settingsDialog").close();
    about().catch((e) => notice(e.message));
  };
  const setup = document.createElement("button");
  setup.type = "button";
  setup.id = "setupExtension";
  setup.textContent = "连接浏览器扩展";
  $("browserInput").append(setup);
  setup.onclick = async () => {
    setup.disabled = true;
    try {
      if (window.pywebview?.api?.setup_browser_extension) {
        const r = await window.pywebview.api.setup_browser_extension();
        notice(r.message || "已打开扩展设置");
      } else notice("请安装扩展并保持桌面客户端运行，在扩展中连接本机服务。");
    } catch (e) {
      notice(e.message);
    } finally {
      setup.disabled = false;
    }
  };
  const prefs = document.createElement("label");
  prefs.className = "check";
  prefs.innerHTML =
    '<input id="localOcr" type="checkbox">本地识别画面文字（OCR）';
  $("generationOptions").append(prefs);
  const questionPreference = document.createElement("label");
  questionPreference.className = "check";
  questionPreference.innerHTML = '<input id="generateQuestions" type="checkbox">本次明确生成自测题（题目独立于笔记正文）';
  $("generationOptions").append(questionPreference);
  return { listCourses, studySettings, storage, diagnostics, ocr };
}
