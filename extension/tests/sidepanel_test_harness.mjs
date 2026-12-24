import vm from "node:vm";
import { readFile } from "node:fs/promises";

function classList() {
  const values = new Set();
  return {
    add(...items) { items.forEach(item => values.add(item)); },
    remove(...items) { items.forEach(item => values.delete(item)); },
    toggle(item, force) {
      if (force === true) values.add(item);
      else if (force === false) values.delete(item);
      else if (values.has(item)) values.delete(item);
      else values.add(item);
    },
    contains(item) { return values.has(item); }
  };
}

function element() {
  const listeners = new Map();
  const attributes = new Map();
  return {
    dataset: {},
    style: {},
    classList: classList(),
    textContent: "",
    innerHTML: "",
    hidden: false,
    disabled: false,
    value: "",
    children: [],
    append(...children) { this.children.push(...children); },
    appendChild(child) { this.children.push(child); },
    replaceChildren(...children) { this.children = children; },
    getBoundingClientRect() { return { top: 0, bottom: 100 }; },
    scrollTop: 0,
    addEventListener(type, callback) { listeners.set(type, callback); },
    dispatch(type, event = {}) { return listeners.get(type)?.({ preventDefault() {}, target: this, ...event }); },
    setAttribute(name, value) { attributes.set(name, String(value)); },
    getAttribute(name) { return attributes.get(name) ?? null; },
    querySelector() { return null; },
    querySelectorAll() { return []; }
  };
}

export async function createSidepanelHarness({ contexts = [], preflight = null, start = null, starts = [], startDelayMs = 0, health = null, focus = null, tabs = [], healthByUrl = null, healthDelayMs = 0, fetchOverride = null, stored = {}, paired = true, permissions = {}, locale = "zh-CN", missingMessages = [], beforeLoad = null } = {}) {
  const selectors = [
    "#workspacePicker", "#workspaceChoices", "#workspaceAddress", "#workspaceFeedback", "#selectWorkspace",
    "#pairingCard", "#pairingCode", "#confirmPairing", "#pairingStatus",
    "#connectionCard", "#connectionTitle", "#connectionDetail", "#openClientButton", "#openClientBrand", "#clientInstallHelp",
    "#refreshButton", "#platformLabel", "#playingBadge", "#videoTitle", "#videoMeta", "#integrityGrid",
    "#candidateCount", "#durationValue", "#estimateValue", "#preflightMessage", "#modeDescription", "#actionDestination", "#modelDataDetail", "#sendButton", "#sendButtonLabel",
    "#handoffProgress", "#handoffStatus", "#handoffPercent", "#openTaskButton", "#quickResultStatus",
    "#quickAskForm", "#quickAskQuestion", "#quickAskConversation", "#quickSummaryPanel", "#quickTranscriptPanel", "#quickResultCard",
    "#progressiveCard", "#progressiveStatus", "#progressiveSections", "#progressiveRetry",
    "#modelReadiness", "#modelReadinessText", "#configureModelButton",
    "#sourcePreviewCard", "#sourcePreviewContent", "#sourcePreviewCount", "#subtitleSearch", "#sourceSeekStatus",
    "#learningRangeSummary", "#learningRangeMode", "#learningRangeOptions", "#learningRangeStart", "#learningRangeEnd",
    "#learningRangeStatus", "#learningChapterHint", "#useCurrentPositionAsRangeStart", "#useCurrentPositionAsRangeEnd",
    "#permissionDetails", "#permissionList", "#permissionStatus"
  ];
  const elements = new Map(selectors.map(selector => [selector, element()]));
  elements.get("#learningRangeMode").value = "whole";
  elements.get("#sourcePreviewCard").hidden = true;
  const integrityItems = new Map(["video", "audio", "subtitle"].map(kind => {
    const item = element();
    const strong = element();
    item.querySelector = selector => selector === "strong" ? strong : null;
    item.strong = strong;
    return [kind, item];
  }));
  elements.get("#integrityGrid").querySelector = selector => {
    const match = /data-kind="([^"]+)"/.exec(selector);
    return match ? integrityItems.get(match[1]) || null : null;
  };
  const progressBar = element();
  elements.get("#handoffProgress").querySelector = selector => selector === "span" ? progressBar : null;
  const clientLinks = [element(), element()];
  clientLinks[0].dataset.clientView = "settings";
  clientLinks[1].dataset.clientView = "diagnostics";

  const sentMessages = [];
  const openedTabs = [];
  const updatedTabs = [];
  let contextIndex = 0;
  let startIndex = 0;
  const runtimeListeners = [];
  const fetchCalls = [];
  const storageWrites = [];
  const permissionRequests = [];
  let sitePermissionGranted = permissions.granted ?? true;
  const documentStub = {
    addEventListener() {}, removeEventListener() {},
    createElement() { return element(); },
    querySelector(selector) { return elements.get(selector) || null; },
    querySelectorAll(selector) { return selector === "[data-client-view]" ? clientLinks : []; }
  };
  const catalog = JSON.parse(await readFile(new URL(`../_locales/${locale.startsWith("en") ? "en" : "zh_CN"}/messages.json`, import.meta.url), "utf8"));
  const context = {
    console,
    Date,
    URL,
    AbortController, TextDecoder, navigator: { userAgent:"Edg/123" },
    document: documentStub,
    location: { href: "chrome-extension://learnnote/sidepanel.html" },
    window: { addEventListener() {}, open() { return true; } },
    setTimeout,
    clearTimeout,
    setInterval,
    clearInterval,
    fetch: async (url, options = {}) => {
      fetchCalls.push({ url: String(url), options });
      if (fetchOverride) {
        const result = await fetchOverride(String(url), options);
        if (result) return result;
      }
      if (String(url).endsWith("/health")) {
        if (healthDelayMs) await new Promise(resolve => setTimeout(resolve, healthDelayMs));
        if (healthByUrl) { const value = healthByUrl[String(url)]; if (!value) throw new Error("offline"); return {ok:true,json:async()=>({extension_pairing:{method:"workspace_code"},extension_paired:paired,...value})}; }
        if (health instanceof Error) throw health;
        return { ok: true, json: async () => ({ extension_pairing:{method:"workspace_code"},extension_paired:paired, ...(health || { service: "learnnote", app_version: "0.2.3", backend_version: "0.2.3", protocol_version: 1 }) }) };
      }
      if (String(url).endsWith("/api/extension/heartbeat")) return {ok:true, json:async()=>({ok:true, extension_connected:true, protocol_version:1})};
      if (String(url).endsWith("/api/desktop/focus")) {
        return { ok: true, json: async () => focus || ({ ok: false, available: false, focused: false }) };
      }
      if (/\/api\/tasks\/[^/]+\/note$/.test(String(url))) {
        return { ok: true, text: async () => "# 快速速记\n\n- 关键知识点" };
      }
      if (/\/api\/tasks\/[^/]+\/transcript$/.test(String(url))) {
        return { ok: true, json: async () => ({ segments: [{ start: 0, end: 2, text: "字幕" }] }) };
      }
      if (/\/api\/tasks\/[^/]+$/.test(String(url))) {
        return { ok: true, json: async () => ({ task: { id: "abc123def456", status: "success", note_path: "note.md" } }) };
      }
      throw new Error(`Unexpected fetch: ${url}`);
    },
    chrome: {
      i18n: { getUILanguage: () => locale, getMessage: key => missingMessages.includes(key) ? "" : catalog[key]?.message || "" },
      storage: { local: {
        async get(defaults) {
          const key = Object.keys(defaults).find(key => key.startsWith("workbenchGrant:"));
          const fixture = key && paired ? { [key]: { token:"test-pair", expiresAt:Date.now()+600000 } } : {};
          return { ...defaults, ...fixture, ...stored };
        },
        async set(value) { storageWrites.push(value); Object.assign(stored, value); },
        async setAccessLevel(options) { if (options.accessLevel !== "TRUSTED_CONTEXTS") throw Error("Unrestricted grant store"); },
        async remove(key) { delete stored[key]; }
      } },
      tabs: { async query() { return tabs; }, async create(options) { openedTabs.push(options); return options; }, async update(id, options) { updatedTabs.push({id, ...options}); return options; } },
      permissions: {
        async getAll() { return { origins: permissions.origins || [] }; },
        async contains(details) {
          if (typeof permissions.contains === "function") return permissions.contains(details);
          return sitePermissionGranted;
        },
        async request(details) {
          permissionRequests.push(structuredClone(details));
          const granted = typeof permissions.request === "function"
            ? await permissions.request(details)
            : Boolean(permissions.requestResult ?? true);
          if (granted) sitePermissionGranted = true;
          return granted;
        },
        async remove(details) {
          return typeof permissions.remove === "function" ? permissions.remove(details) : true;
        }
      },
      runtime: {
        id:"a".repeat(32), getManifest:()=>({ version:"0.2.26" }),
        onMessage: { addListener(listener) { runtimeListeners.push(listener); } },
        async sendMessage(message) {
          sentMessages.push(message);
          if (message.type === "get-current-context") {
            const value = contexts[Math.min(contextIndex, Math.max(0, contexts.length - 1))] || {};
            contextIndex += 1;
            return structuredClone(typeof value === "function" ? await value(message) : value);
          }
          if (message.type === "preflight-current-page") {
            if (typeof preflight === "function") return preflight(message);
            return structuredClone(preflight || { report: { ok: true, ready: true, message: "预检通过" } });
          }
          if (message.type === "start-current-task") {
            if (startDelayMs) await new Promise(resolve => setTimeout(resolve, startDelayMs));
            const value = starts.length
              ? starts[Math.min(startIndex++, starts.length - 1)]
              : (start || { task_id: "abc123def456", accepted: true, task: { awaiting_confirmation: true } });
            if (value instanceof Error) throw value;
            return structuredClone(value);
          }
          throw new Error(`Unexpected message: ${message.type}`);
        }
      }
    }
  };
  vm.createContext(context);
  if (beforeLoad) await beforeLoad(context, { elements, catalog });
  vm.runInContext(await readFile(new URL("../i18n.js", import.meta.url), "utf8"), context);
  vm.runInContext(await readFile(new URL("../sidepanel-progress.js", import.meta.url), "utf8"), context);
  vm.runInContext(await readFile(new URL("../backend-transport.js", import.meta.url), "utf8"), context);
  const code = await readFile(new URL("../sidepanel.js", import.meta.url), "utf8");
  vm.runInContext(code, context);
  await new Promise(resolve => setTimeout(resolve, 20));
  return {
    context,
    api: context.__learnnoteSidepanel,
    elements,
    integrityItems,
    progressBar,
    clientLinks,
    sentMessages,
    openedTabs,
    updatedTabs,
    fetchCalls,
    storageWrites,
    permissionRequests,
    emit(message) { runtimeListeners.forEach(listener => listener(message)); }
  };
}

export function videoContext({ tabId = 7, bvid = "BV1ABCDEF123", title = "示例课程", resource = "https://cdn.example.com/video.m4s?token=one", audio = true, subtitle = true } = {}) {
  const pageUrl = `https://www.bilibili.com/video/${bvid}/?p=1&utm_source=test`;
  const resources = [{ url: resource, kind: "video", score: 100, mime: "video/mp4" }];
  if (audio) resources.push({ url: "https://cdn.example.com/audio.m4s?token=one", kind: "audio", score: 90, mime: "audio/mp4" });
  if (subtitle) resources.push({ url: "https://cdn.example.com/subtitle.vtt", kind: "subtitle", score: 70, mime: "text/vtt" });
  return {
    tab: { id: tabId, url: pageUrl, title },
    page: {
      title,
      page_url: pageUrl,
      active_video: { src: resource, duration: 631, current_time: 12, paused: false },
      browser_subtitles: subtitle ? [{ start: 0, end: 2, text: "字幕" }] : []
    },
    resources
  };
}
