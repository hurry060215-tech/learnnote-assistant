"use strict";

// The unenhanced page exposes all three excerpts and ordinary fragment links.
const tabs = [...document.querySelectorAll(".note-tabs a")];
const panels = [...document.querySelectorAll(".sample-paper")];
const group = document.querySelector(".note-tabs");

function showPanel(id, focus = false) {
  const selected = tabs.find(tab => tab.hash === "#" + id);
  if (!selected) return;
  for (const tab of tabs) {
    tab.setAttribute("aria-selected", String(tab === selected));
    tab.tabIndex = tab === selected ? 0 : -1;
  }
  for (const panel of panels) panel.hidden = panel.id !== id;
  if (focus) selected.focus({ preventScroll: true });
}

function panelFromLocation() {
  const id = location.hash.slice(1);
  if (panels.some(panel => panel.id === id)) showPanel(id);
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
    showPanel(link.dataset.view, true);
    if (!link.closest(".notebook")) document.getElementById("workspace").scrollIntoView();
  });
});
showPanel("demo-note");
panelFromLocation();
window.addEventListener("hashchange", panelFromLocation);

const screenshot = document.querySelector(".product img");
screenshot.addEventListener("load", () => { screenshot.closest("a").href = screenshot.currentSrc; });
if (screenshot.complete && screenshot.currentSrc) screenshot.closest("a").href = screenshot.currentSrc;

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
