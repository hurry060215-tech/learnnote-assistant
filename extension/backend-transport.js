// Local backend transport adapter; all storage, network, clock and timer effects are supplied explicitly.
(function (root) {
function createBackendTransport({ getStorage, fetch, hasFetch, getExtensionId, getExtensionVersion, now, setTimeout, clearTimeout, createAbortController, defaultBackendUrl: DEFAULT_BACKEND_URL, protocolVersion: EXTENSION_PROTOCOL_VERSION }) {
  async function storedBackendUrl() {
    try {
      const stored = await getStorage().local.get(["backendUrl"]);
      const value = String(stored?.backendUrl || "").trim();
      if (/^http:\/\/(?:127\.0\.0\.1|localhost)(?::\d+)?$/i.test(value)) return value;
    } catch {
      // Use the stable desktop default when extension storage is unavailable.
    }
    return DEFAULT_BACKEND_URL;
  }

  function grantKey(url) {
    const target = new URL(url);
    if (target.protocol !== "http:" || !["127.0.0.1", "localhost"].includes(target.hostname)
        || target.username || target.password) throw new Error("Invalid local origin");
    return "workbenchGrant:" + target.origin;
  }

  async function pairingHeaders(url, headers = {}) {
    const key = grantKey(url);
    try {
      const local = getStorage().local;
      await local.setAccessLevel?.({ accessLevel: "TRUSTED_CONTEXTS" });
      const cached = (await local.get({ [key]: null }))[key];
      if (cached?.token && cached.expiresAt > now())
        return { ...headers, "X-LearnNote-Pairing": cached.token };
    } catch { /* Never send user data when the pairing store is unavailable. */ }
    return headers;
  }

  async function sendPaired(url, send) {
    const headers = await pairingHeaders(url, { "Content-Type": "application/json" });
    if (!headers["X-LearnNote-Pairing"]) {
      return { ok: false, status: 401, json: async () => ({ detail: { code: "pairing_required", message: "请在本机工作台配对浏览器扩展。" } }) };
    }
    if (getExtensionId?.()) headers["X-LearnNote-Extension"] = getExtensionId();
    return send(headers);
  }

  async function sendBackendHeartbeat(backendUrl) {
    if (!hasFetch()) return false;
    const extensionVersion = String(getExtensionVersion() || "");
    const controller = createAbortController();
    const timer = controller ? setTimeout(() => controller.abort(), 3000) : 0;
    try {
      const url = backendUrl + "/api/extension/heartbeat";
      const response = await sendPaired(url, headers => fetch(url, {
        method: "POST", headers, redirect: "error", credentials: "omit",
        ...(controller ? { signal: controller.signal } : {}),
        body: JSON.stringify({
          extension_version: extensionVersion,
          protocol_version: EXTENSION_PROTOCOL_VERSION,
          source: "background"
        })
      }));
      if (!response?.ok) return false;
      const payload = await response.json();
      return payload?.ok === true && payload.extension_connected === true && payload.protocol_version === EXTENSION_PROTOCOL_VERSION;
    } catch {
      return false;
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  function backendErrorMessage(payload, fallback) {
    const detail = payload?.detail;
    if (typeof detail === "string" && detail.trim()) return detail.trim();
    if (detail?.message) return String(detail.message);
    if (payload?.message) return String(payload.message);
    if (payload?.error) return String(payload.error);
    return fallback;
  }

  async function backendJsonResponse(res, fallback) {
    const payload = await res.json().catch(() => ({}));
    if (res.ok === false) {
      return {
        ...payload,
        ok: false,
        error: backendErrorMessage(payload, fallback || `HTTP ${res.status}`),
        status: res.status
      };
    }
    return payload;
  }

  async function postJsonWithRetry(url, body, fallback, attempts = 2, beforeSend = null) {
    let lastError = null;
    for (let attempt = 0; attempt < attempts; attempt += 1) {
      try {
        let blocked;
        const response = await sendPaired(url, async headers => {
          blocked = await beforeSend?.();
          return blocked || fetch(url, { method: "POST", headers, redirect: "error", credentials: "omit", body: JSON.stringify(body) });
        });
        if (blocked) return blocked;
        if (response.ok !== false || response.status < 500 || attempt === attempts - 1) {
          return await backendJsonResponse(response, fallback);
        }
      } catch (error) {
        lastError = error;
        if (attempt === attempts - 1) break;
      }
      await new Promise(resolve => setTimeout(resolve, 250 * (attempt + 1)));
    }
    return { ok: false, error: lastError?.message || fallback };
  }

  return Object.freeze({ storedBackendUrl, grantKey, pairingHeaders, sendPaired, sendBackendHeartbeat, backendErrorMessage, backendJsonResponse, postJsonWithRetry });
}

root.LearnNoteBackendTransport = Object.freeze({ createBackendTransport });
})(globalThis);
