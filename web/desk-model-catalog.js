import { api } from "/web/desk-api.js";

export function installModelCatalog(state) {
  const $ = id => document.getElementById(id);
  let details = [], epoch = 0;
  const cacheKey = "learnnote.model.catalog";
  const endpoint = () => $("baseUrl").value.trim().replace(/\/+$/, "");
  const scope = () => $("provider").value + "|" + endpoint();
  const savedHere = () => Boolean(state.model.use_saved_connection && endpoint() === state.model.base_url);
  let previousEndpoint = endpoint(), clearedOnEdit = false;
  function readCache() {
    try {
      const cache = JSON.parse(localStorage.getItem(cacheKey) || "{}");
      return cache && typeof cache === "object" && !Array.isArray(cache) ? cache : {};
    } catch { return {}; }
  }
  const stepPreset = () => state.health?.model_provider_presets?.find(preset =>
    preset.key === "step-plan" && preset.base_url === endpoint());
  const incomplete = () => ["", "step"].includes($("model").value.trim().toLowerCase());
  function describe() {
    const item = details.find(row => row.id === $("model").value);
    $("modelChoice").value = item?.id || "";
    const step = stepPreset(), fix = $("useStepModel");
    fix.hidden = !step || !incomplete();
    if (!fix.hidden) fix.textContent = `改用 ${step.model}`;
    const info = $("modelCapabilityInfo");
    if (!fix.hidden) info.textContent = "需要具体型号。";
    else if (item) info.textContent = item.capability_label || "视觉能力待测试";
    else info.textContent = step ? "使用手填的模型 ID。" : "尚未读取该型号的能力。可同步列表或手填模型 ID。";
    if (step) info.textContent += (item && fix.hidden ? "。" : "") + "测试会使用套餐额度。";
  }
  function choose(model) {
    $("model").value = model;
    $("model").dispatchEvent(new Event("input", {bubbles: true}));
  }
  $("useStepModel").onclick = () => {
    const step = stepPreset();
    if (!step || !incomplete()) return;
    choose(step.model);
    $("model").focus();
  };
  function validModel() {
    const step = stepPreset();
    if (step ? !incomplete() : $("model").value.trim()) return true;
    $("settingsStatus").textContent = step
      ? `请填写完整的 Step Plan 模型 ID，例如 ${step.model}。`
      : "请先选择或填写模型 ID。";
    return false;
  }
  function render(rows, cached = false) {
    const step = stepPreset();
    rows = rows.filter(row => typeof row?.id === "string" && row.id.trim());
    details = !rows.length && step ? [{id:step.model, capability_label:"官方型号 · 套餐内可用性待测试"}] : rows;
    const select = $("modelChoice");
    select.replaceChildren(Object.assign(document.createElement("option"), {value:"",textContent:"同步列表，或直接填写模型 ID"}), ...details.map(row => Object.assign(document.createElement("option"), {value:row.id,textContent:row.id})));
    $("availableModels").replaceChildren(...details.map(row => Object.assign(document.createElement("option"), {value:row.id,label:row.capability_label || ""})));
    describe();
    if (cached && rows.length) $("modelCapabilityInfo").textContent += " · 上次读取的列表，可同步刷新";
  }
  function reset() {
    epoch++;
    previousEndpoint = endpoint();
    const cached = readCache()[scope()];
    render(Array.isArray(cached?.models) && Date.now() - cached.at < 86400000 ? cached.models : [], true);
  }
  function remember(key, rows) {
    const cache = readCache(); cache[key] = {at:Date.now(),models:rows};
    try { localStorage.setItem(cacheKey,JSON.stringify(Object.fromEntries(Object.entries(cache).filter(([,v])=>Number.isFinite(v?.at)).sort((a,b)=>b[1].at-a[1].at).slice(0,12)))); } catch {}
  }
  function payload(mode) {
    const key = $("apiKey").value.trim();
    return {provider:$("provider").value, base_url:endpoint(), model:$("model").value.trim() || "auto",
      api_key:key, use_saved_connection:savedHere() && !key, mode};
  }
  function edited() {
    epoch++;
    $("settingsStatus").textContent = "";
  }
  function resetSelection() {
    clearedOnEdit = false;
    reset();
  }
  $("provider").addEventListener("change", resetSelection);
  $("baseUrl").addEventListener("input", () => {
    // A manually typed secret belongs to the exact endpoint, including the
    // API path. Clearing the field does not alter a saved system credential.
    if (endpoint() === previousEndpoint) return;
    if ($("apiKey").value) {
      $("apiKey").value = "";
      clearedOnEdit = true;
    }
    reset();
    const reuse = state.modelConnectionReady && savedHere();
    $("apiKey").placeholder = reuse ? "已保存，留空继续使用" : "填写该服务的 API Key";
    $("settingsStatus").textContent = clearedOnEdit
      ? "服务地址已变更，已清空刚才输入的 Key。" + (reuse ? "留空可使用此地址已保存的连接。" : "请核对地址后重新填写。")
      : "";
  });
  $("apiKey").addEventListener("input", () => {
    clearedOnEdit = false;
    edited();
    // A capability test with another key does not establish this account's access.
    if (details.some(row => row.capability_label)) render(details.map(row => ({id: row.id})));
  });
  $("model").addEventListener("input", () => { edited(); describe(); });
  $("modelChoice").onchange = () => { if ($("modelChoice").value) choose($("modelChoice").value); };
  $("testModel").onclick = async () => {
    if (!validModel()) return;
    const status = $("settingsStatus"), model = $("model").value.trim();
    const id = ++epoch, key = scope(), button = $("testModel");
    const current = () => id === epoch && key === scope() && model === $("model").value.trim();
    button.disabled = true; status.textContent = "正在测试文字连接…";
    try {
      const result = await api("/api/model/setup/check",{method:"POST",body:JSON.stringify(payload("chat"))});
      if (current()) status.textContent = result.message || (result.ok ? "文字连接成功。" : "文字连接失败。");
    } catch (error) { if (current()) status.textContent = error.message; }
    finally { button.disabled = false; }
  };
  $("discoverModelList").onclick = async () => {
    const button = $("discoverModelList"), id = ++epoch, key = scope();
    button.disabled = true; $("settingsStatus").textContent = "正在向当前服务读取可用模型…";
    try {
      const result = await api("/api/model/setup/check", {method:"POST",body:JSON.stringify(payload("models"))});
      if (id !== epoch || key !== scope()) return;
      if (!result.ok) throw new Error(result.message || "模型列表读取失败");
      const rows = result.model_details || (result.models || []).map(id => ({id})); render(rows);
      remember(key, rows);
      $("settingsStatus").textContent = rows.length ? `${result.message} 可选择型号或继续使用手填的模型 ID。`
        : "服务没有返回模型 ID。请手动填写完整型号，再测试文字连接。";
    } catch(error) {
      if(id === epoch) $("settingsStatus").textContent = error.message.includes("手动填写") ? error.message
        : `${error.message} 已保留手填的模型 ID。`;
    }
    finally { button.disabled = false; }
  };
  $("testVisionModel").onclick = async () => {
    if (!validModel()) return;
    const button = $("testVisionModel"), selected = payload("vision"), key = scope(), id = ++epoch;
    button.disabled = true; $("settingsStatus").textContent = "正在测试图片输入与识别…";
    try {
      const result = await api("/api/model/setup/check",{method:"POST",body:JSON.stringify(selected)});
      if(id !== epoch || key !== scope() || selected.model !== $("model").value.trim()) return;
      $("settingsStatus").textContent = result.message;
      if(result.ok) { details = details.filter(item=>item.id !== selected.model); details.push({id:selected.model,vision:true,capability_source:"image_test",capability_label:"图片识别已实测"}); render(details); remember(key, details); }
    } catch(error) { if(id === epoch) $("settingsStatus").textContent = error.message; }
    finally { button.disabled = false; }
  };
  $("settings").addEventListener("click", resetSelection);
  $("settingsDialog").addEventListener("close", () => {
    if ($("settingsDialog").open) return;
    epoch++;
  });
  reset();
}
