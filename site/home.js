"use strict";

// The unenhanced page exposes all three excerpts and ordinary fragment links.
const tabs = [...document.querySelectorAll(".note-tabs a")];
const panels = [...document.querySelectorAll(".sample-paper")];
const group = document.querySelector(".note-tabs");

const video = document.getElementById("sample-video");
const observations = {
  surface: { name: "路面", sun: 42, shade: 34, time: "00:44" },
  air: { name: "空气", sun: 31, shade: 30, time: "01:05" },
};
function selectCue(key) {
  const row = observations[key];
  if (!row) return;
  for (const name of Object.keys(observations)) document.getElementById("cue-" + name).hidden = name !== key;
  video.pause();
  video.poster = "./assets/microclimate-" + key + ".jpg";
  const source = "./assets/microclimate-" + key;
  if (video.getAttribute("src") !== source + ".mp4") {
    video.querySelector("track").src = source + ".vtt";
    video.setAttribute("src", source + ".mp4");
  } else if (video.readyState >= 1) video.currentTime = 0;
}
function showObservation(key) {
  const row = observations[key], link = document.getElementById("observation-source");
  for (const place of ["sun", "shade"]) {
    const value = row[place], reading = document.getElementById(place + "-reading");
    reading.textContent = value + "°C";
    reading.parentElement.style.setProperty("--position", ((value - 25) * 5) + "%");
  }
  link.href = "#cue-" + key;
  link.dataset.cue = key;
  link.querySelector("time").textContent = row.time;
  document.getElementById("measure-result").textContent = row.name + "相差 " + (row.sun - row.shade) + "°C";
  for (const button of document.querySelectorAll("[data-measure]")) {
    button.setAttribute("aria-pressed", String(button.dataset.measure === key));
  }
}
document.getElementById("measure-choices").hidden = false;
document.querySelectorAll("[data-measure]").forEach(button => {
  button.addEventListener("click", () => showObservation(button.dataset.measure));
});
selectCue("surface");

function showPanel(id, focus = false) {
  const selected = tabs.find(tab => tab.hash === "#" + id);
  if (!selected) return;
  if (id !== "demo-source") video.pause();
  for (const tab of tabs) {
    tab.setAttribute("aria-selected", String(tab === selected));
    tab.tabIndex = tab === selected ? 0 : -1;
  }
  for (const panel of panels) panel.hidden = panel.id !== id;
  if (focus) selected.focus({ preventScroll: true });
}

function panelFromLocation() {
  const id = location.hash.slice(1);
  if (id === "cue-surface" || id === "cue-air") {
    selectCue(id.slice(4));
    showPanel("demo-source");
  } else if (panels.some(panel => panel.id === id)) showPanel(id);
}

group.setAttribute("role", "tablist");
tabs.forEach((tab, index) => {
  const panel = document.getElementById(tab.hash.slice(1));
  tab.setAttribute("role", "tab");
  tab.setAttribute("aria-controls", panel.id);
  panel.setAttribute("role", "tabpanel");
  panel.tabIndex = 0;
  tab.addEventListener("click", event => {
    event.preventDefault();
    showPanel(panel.id, true);
  });
  tab.addEventListener("keydown", event => {
    let next;
    if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
    else if (event.key === "ArrowLeft") next = (index + tabs.length - 1) % tabs.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = tabs.length - 1;
    else return;
    event.preventDefault();
    showPanel(tabs[next].hash.slice(1), true);
  });
});
document.querySelectorAll("[data-view]").forEach(link => {
  link.addEventListener("click", event => {
    event.preventDefault();
    if (link.dataset.cue) selectCue(link.dataset.cue);
    showPanel(link.dataset.view, true);
    if (!link.closest(".notebook")) document.getElementById("workspace").scrollIntoView();
  });
});
showPanel("demo-note");
panelFromLocation();
window.addEventListener("hashchange", panelFromLocation);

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
