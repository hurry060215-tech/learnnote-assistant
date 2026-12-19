"use strict";

// The unenhanced page exposes all three excerpts and ordinary fragment links.
const tabs = [...document.querySelectorAll(".note-tabs a")];
const panels = [...document.querySelectorAll(".sample-paper")];
const group = document.querySelector(".note-tabs");

const video = document.getElementById("sample-video");
const measureControls = document.querySelectorAll("[data-measure], [data-clip]");
const observations = {
  surface: { name: "路面", sun: 42, shade: 34, time: "00:44" },
  air: { name: "空气", sun: 31, shade: 30, time: "01:05" },
};
function selectObservation(key) {
  const row = observations[key];
  if (!row) return;
  const link = document.getElementById("observation-source");
  for (const name of Object.keys(observations)) document.getElementById("cue-" + name).hidden = name !== key;
  video.pause();
  video.poster = "./assets/microclimate-" + key + ".jpg";
  const source = "./assets/microclimate-" + key;
  if (video.getAttribute("src") !== source + ".mp4") {
    video.querySelector("track").src = source + ".vtt";
    video.setAttribute("src", source + ".mp4");
  } else if (video.readyState >= 1) video.currentTime = 0;
  for (const place of ["sun", "shade"]) {
    const value = row[place], reading = document.getElementById(place + "-reading");
    reading.textContent = value + "°C";
    reading.parentElement.style.setProperty("--position", ((value - 25) * 5) + "%");
  }
  link.href = "#cue-" + key;
  link.dataset.cue = key;
  link.querySelector("time").textContent = row.time;
  document.getElementById("measure-result").textContent = row.name + "相差 " + (row.sun - row.shade) + "°C";
  for (const button of measureControls) {
    button.setAttribute("aria-pressed", String((button.dataset.measure || button.dataset.clip) === key));
  }
}
document.getElementById("measure-choices").hidden = false;
document.getElementById("cue-choices").hidden = false;
measureControls.forEach(button => {
  button.addEventListener("click", () => {
    selectObservation(button.dataset.measure || button.dataset.clip);
    if (button.dataset.clip || location.hash.startsWith("#cue-")) {
      // An explicit jump to another clip should be reversible. Repeated
      // measurement changes on the overview still share one history entry.
      rememberPanel("demo-source", Boolean(button.dataset.clip));
    }
  });
});
selectObservation("surface");

// Keep each shared time link aligned with its reading, clip and transcript.
// Arrow-key tab changes should not add a history entry per keystroke.
function rememberPanel(id, push) {
  const hash = id === "demo-source" ? document.getElementById("observation-source").hash
    : id === "demo-note" ? "#workspace" : "#" + id;
  if (location.hash !== hash) history[push ? "pushState" : "replaceState"](null, "", hash);
}

function showPanel(id, focus = false) {
  const selected = tabs.find(tab => tab.hash === "#" + id);
  if (!selected) return;
  if (id !== "demo-source") video.pause();
  for (const tab of tabs) {
    tab.setAttribute("aria-selected", String(tab === selected));
    tab.tabIndex = tab === selected ? 0 : -1;
  }
  for (const panel of panels) panel.hidden = panel.id !== id;
  if (focus) selected.focus();
}

function panelFromLocation() {
  const id = location.hash.slice(1);
  if (id === "cue-surface" || id === "cue-air") {
    selectObservation(id.slice(4));
    showPanel("demo-source");
  } else if (!id || id === "workspace") showPanel("demo-note");
  else if (panels.some(panel => panel.id === id)) showPanel(id);
  else video.pause();
}

group.setAttribute("role", "tablist");
tabs.forEach((tab, index) => {
  const panel = document.getElementById(tab.hash.slice(1));
  tab.setAttribute("role", "tab");
  tab.setAttribute("aria-controls", panel.id);
  panel.setAttribute("role", "tabpanel");
  panel.tabIndex = 0;
  tab.addEventListener("click", event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    showPanel(panel.id, true);
    rememberPanel(panel.id, true);
  });
  tab.addEventListener("keydown", event => {
    let next;
    if (event.key === " ") next = index;
    else if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
    else if (event.key === "ArrowLeft") next = (index + tabs.length - 1) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    else return;
    event.preventDefault();
    const target = tabs[next].hash.slice(1);
    showPanel(target, true);
    rememberPanel(target, false);
  });
});
document.querySelectorAll("[data-view]").forEach(link => {
  link.addEventListener("click", event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (link.dataset.cue) selectObservation(link.dataset.cue);
    showPanel(link.dataset.view, true);
    rememberPanel(link.dataset.view, true);
    if (!link.closest(".notebook")) document.getElementById("workspace").scrollIntoView();
  });
});
showPanel("demo-note");
panelFromLocation();
window.addEventListener("hashchange", panelFromLocation);
window.addEventListener("pagehide", () => video.pause());

const product = document.querySelector(".product");
const screenshot = product.querySelector("img");
const darkScreenshot = product.querySelector("source");
const screenshotLink = screenshot.closest("a");
const views = [...product.querySelectorAll("[data-product-view]")];
function showProduct(view) {
  const base = "./assets/microclimate-" + view;
  darkScreenshot.srcset = base + "-dark.png";
  screenshot.src = base + "-light.png";
  screenshot.alt = view === "source"
    ? "内置示例课暂停在 00:44，旁边列有测温笔记与对应原话。"
    : "本机工作台的街区测温笔记，三个时间点可回到示例课程。";
  screenshotLink.href = matchMedia("(prefers-color-scheme: dark)").matches ? darkScreenshot.srcset : screenshot.src;
  for (const button of views) button.setAttribute("aria-pressed", String(button.dataset.productView === view));
}
screenshot.addEventListener("load", () => { screenshotLink.href = screenshot.currentSrc; });
if (screenshot.complete && screenshot.currentSrc) screenshotLink.href = screenshot.currentSrc;
product.querySelector(".product-views").hidden = false;
views.forEach(button => button.addEventListener("click", () => showProduct(button.dataset.productView)));

const editReflection = document.getElementById("edit-reflection");
const reflectionText = document.getElementById("reflection-text");
const reflectionInput = document.getElementById("reflection-input");
const reflectionForm = document.getElementById("reflection-form");
const reflectionStatus = document.getElementById("reflection-status");
let savedReflection = "";
editReflection.hidden = false;
editReflection.addEventListener("click", () => {
  reflectionStatus.textContent = "";
  reflectionInput.setCustomValidity("");
  reflectionInput.value = savedReflection;
  reflectionForm.hidden = false;
  editReflection.hidden = true;
  reflectionInput.focus();
});
function closeReflectionEditor() {
  reflectionForm.hidden = true;
  editReflection.hidden = false;
  editReflection.focus();
}
reflectionForm.addEventListener("submit", event => {
  event.preventDefault();
  const text = reflectionInput.value.trim();
  if (!text) {
    reflectionInput.setCustomValidity("请先写下你的理解。");
    reflectionInput.reportValidity();
    return;
  }
  savedReflection = text;
  reflectionText.textContent = text;
  reflectionStatus.textContent = "已放入本页示例。";
  editReflection.textContent = "修改我的补充";
  closeReflectionEditor();
});
reflectionInput.addEventListener("input", () => reflectionInput.setCustomValidity(""));
document.getElementById("cancel-reflection").addEventListener("click", closeReflectionEditor);
reflectionForm.addEventListener("keydown", event => {
  if (event.key === "Escape") { event.preventDefault(); closeReflectionEditor(); }
});
