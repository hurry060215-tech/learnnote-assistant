import { api } from "/web/desk-api.js";

const pairingRequest = (action, payload = {}) => api("/api/pairing/" + action, {
  method: "POST", headers: { "X-LearnNote-Workspace": "pairing" },
  body: JSON.stringify(payload), cache: "no-store", redirect: "error",
});

export function installExtensionPairing({ dialog, pane, nav, state }) {
  const panel = document.createElement("section");
  panel.className = "update-card";
  panel.id = "browserPairing";
  panel.setAttribute("aria-labelledby", "browserPairingTitle");
  panel.innerHTML = `
    <h4 id="browserPairingTitle">配对浏览器扩展</h4>
    <p>在这台电脑的 LearnNote 扩展侧栏输入一次性配对码。配对后，扩展可以发送当前页资料、读取自己创建的任务和使用已配置的模型。</p>
    <div class="settings-inline-actions">
      <button type="button" class="primary" id="generatePairingCode">生成配对码</button>
      <button type="button" id="managePairings">已配对的浏览器</button>
    </div>
    <div id="pendingPairing" hidden>
      <h3><output id="extensionPairCode" aria-label="一次性配对码"></output></h3>
      <p>2 分钟内有效，只在你打开的 LearnNote 扩展中输入。不要发送给他人。</p>
      <div class="settings-inline-actions"><button type="button" id="cancelPairing">取消配对</button></div>
    </div>
    <p id="pairingFeedback" role="status"></p>
    <div id="pairedBrowsers"></div>`;
  pane.querySelector("#connectionReadiness").after(panel);
  const $ = (id) => panel.querySelector("#" + id);
  const feedback = $("pairingFeedback"), generate = $("generatePairingCode");
  const cancel = $("cancelPairing"), list = $("pairedBrowsers");
  const trigger = nav.querySelector('[data-settings-section="storage"]');
  let epoch = 0, codeId = "", expires = 0, timer, deadline;
  const inView = () => dialog.open && !pane.hidden && !panel.hidden;
  const clear = () => {
    clearTimeout(timer);
    clearTimeout(deadline);
    codeId = "";
    $("extensionPairCode").textContent = "";
    $("pendingPairing").hidden = true;
    generate.disabled = false;
    $("managePairings").disabled = false;
  };
  const invalidate = id => {
    if (id) pairingRequest("cancel", {id}).catch(() => {});
  };
  const stop = message => {
    epoch++;
    invalidate(codeId);
    clear();
    feedback.textContent = message;
    list.replaceChildren();
  };
  function render(clients) {
    list.replaceChildren();
    for (const item of clients) {
      const row = document.createElement("div");
      row.className = "settings-inline-actions";
      const name = document.createElement("span");
      const title = item.browser + " · " + item.id.slice(-6);
      name.textContent = title + " · 有效至 " + new Date(item.expires_at * 1000).toLocaleDateString();
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "断开";
      remove.setAttribute("aria-label", "断开 " + title);
      remove.onclick = async () => {
        if (!confirm("断开 " + title + "？此浏览器需要重新配对。已保存的任务和笔记会保留。")) return;
        const current = ++epoch;
        remove.disabled = true;
        try {
          const result = await pairingRequest("revoke", { id:item.id });
          if (current !== epoch || !inView()) return;
          render(result.clients);
          feedback.textContent = "已断开 " + title + "。";
          $("managePairings").focus();
        } catch {
          if (current === epoch) { remove.disabled = false; feedback.textContent = "无法确认是否已断开，请重新查看配对列表。"; }
        }
      };
      row.append(name, remove);
      list.append(row);
    }
  }
  async function refresh(current) {
    if (current !== epoch || !inView()) return;
    try {
      const result = await pairingRequest("clients", {id:codeId});
      if (current !== epoch || !inView()) return;
      if (!result.active) {
        const paired = result.clients.find(item => item.id === result.confirmed);
        feedback.textContent = paired ? paired.browser + " 已配对，可以回到视频继续学习。"
          : codeId ? "配对码已失效，请重新生成。"
          : result.clients.length ? "每个浏览器可单独断开。配对有效期为 90 天。" : "还没有配对的浏览器。";
        clear();
        render(result.clients);
        return;
      }
    } catch {
      if (current !== epoch || !inView()) return;
      feedback.textContent = codeId ? "正在等待本机服务恢复。" : "无法读取配对列表，请重试。";
    }
    if (codeId && Date.now() < expires) timer = setTimeout(() => refresh(current), 2000);
  }
  generate.onclick = async () => {
    if (!inView() || generate.disabled) return;
    const current = ++epoch;
    list.replaceChildren();
    generate.disabled = $("managePairings").disabled = true;
    feedback.textContent = "正在准备配对码…";
    try {
      const result = await pairingRequest("challenge");
      if (current !== epoch || !inView()) { invalidate(result.id); return; }
      codeId = result.id;
      expires = Date.now() + result.ttl_seconds * 1000;
      $("extensionPairCode").textContent = result.code;
      $("pendingPairing").hidden = false;
      feedback.textContent = "";
      cancel.focus();
      deadline = setTimeout(() => stop("配对码已失效，请重新生成。"), result.ttl_seconds * 1000);
      timer = setTimeout(() => refresh(current), 2000);
    } catch (error) {
      if (current !== epoch) return;
      clear();
      feedback.textContent = error.status === 403 ? "请在本机工作台中配对扩展。" : "无法生成配对码，请检查本机连接后重试。";
    }
  };
  cancel.onclick = () => { stop("已取消配对。"); generate.focus(); };
  $("managePairings").onclick = () => refresh(++epoch);
  function visible() {
    panel.hidden = !["127.0.0.1", "localhost"].includes(location.hostname)
      || ["server","public","cloud"].includes(state.health?.deployment_mode);
    if (!inView()) stop("");
  }
  dialog.addEventListener("close", () => stop(""));
  dialog.addEventListener("toggle", visible);
  nav.addEventListener("click", visible);
  window.addEventListener("pagehide", () => stop(""));
  return {
    open() {
      trigger.click();
      visible();
      if (inView()) (codeId ? cancel : generate).focus();
    },
  };
}
