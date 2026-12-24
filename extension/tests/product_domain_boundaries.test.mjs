import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import vm from "node:vm";
import { installExtensionScriptLoader } from "./helpers/script-loader.mjs";
import { cookiePort, domainSnapshot, fixturePageUrl } from "./helpers/product-domain-scenarios.mjs";

const context = vm.createContext({ URL, URLSearchParams, TextEncoder, TextDecoder, Uint8Array, ArrayBuffer, atob, Date });
installExtensionScriptLoader(context);
context.importScripts("capture-classification.js", "source-identity.js", "request-context.js", "cookie-context.js", "backend-transport.js", "content-media-hints.js");
for (const name of ["LearnNoteSourceIdentity", "LearnNoteRequestContext", "LearnNoteCookieContext", "LearnNoteBackendTransport", "LearnNoteContentMediaHints"]) assert.ok(Object.isFrozen(context[name]), name);
assert.equal(context.chrome, undefined);
assert.equal(context.fetch, undefined);
assert.equal(context.document, undefined);
let cookieReads = 0;
const cookieAdapter = context.LearnNoteCookieContext.createCookieContext({ getCookies() { cookieReads++; return cookiePort(); } });
let pageUrl = fixturePageUrl;
const hints = context.LearnNoteContentMediaHints.createMediaHints({ getPageUrl: () => pageUrl });
assert.equal(cookieReads, 0, "constructing a domain must not start capture or read cookies");
const actual = await domainSnapshot({ identity: context.LearnNoteSourceIdentity, request: context.LearnNoteRequestContext, cookies: { ...context.LearnNoteCookieContext, ...cookieAdapter }, hints });
const expected = JSON.parse(await readFile(new URL("./fixtures/product-domain-snapshot-v1.json", import.meta.url), "utf8"));
assert.equal(expected.baseline, "b590e55169cebd4ca34a7312b16fef1aa3ecec01");
assert.deepEqual(JSON.parse(JSON.stringify(actual)), expected.snapshot);
pageUrl = "https://new.example.test/other/player";
assert.equal(hints.absoluteUrl("../media.mp4"), "https://new.example.test/media.mp4", "navigation reads the current injected URL rather than a stale factory snapshot");
assert.equal(context.LearnNoteCaptureClassification.isSubtitleEndpointUrl("/captions", pageUrl), true);
assert.equal(context.LearnNoteCaptureClassification.isClearlyNonMediaAssetUrl("/cover.png", pageUrl), true);
assert.equal(context.LearnNoteCaptureClassification.inferManifestUrl("/master.m3u8/segment.ts", pageUrl), "https://new.example.test/master.m3u8");
assert.equal(context.LearnNoteRequestContext.requestBodyFromRaw([{ bytes: new Uint8Array(65537).buffer }]), null);
assert.equal(context.LearnNoteRequestContext.requestBodyFromFormData({ field: "x".repeat(65537) }), null);
assert.deepEqual(JSON.parse(JSON.stringify(context.LearnNoteRequestContext.safePersistedRequestBody({ method: "POST", kind: "video", request_body: { type: "bytes", content: "fixture" } }))), { type: "dropped", reason: "too_large_or_binary" });
assert.deepEqual(JSON.parse(JSON.stringify(await context.LearnNoteCookieContext.createCookieContext({ getCookies: () => ({ getAll: async () => { throw Error("denied"); } }) }).cookiesForUrls([fixturePageUrl]))), []);

const requests = [], waits = [], writes = [];
let now = 1000, hasFetch = true, pairing = {}, responseCode = 200;
const transport = context.LearnNoteBackendTransport.createBackendTransport({
  getStorage: () => ({ local: {
    async get(key) { return Array.isArray(key) ? {backendUrl:"https://remote.example.test"} : pairing; },
    async setAccessLevel(value) { assert.equal(value.accessLevel, "TRUSTED_CONTEXTS"); },
    async set(value) { writes.push(value); }
  } }),
  fetch: async (url, options) => {
    requests.push({ url, options });
    return { ok: responseCode < 400, status: responseCode, json: async () => responseCode < 400 ? { ok: true, extension_connected: true, protocol_version: 1 } : { detail: { message: "fixture rejection" } } };
  },
  hasFetch: () => hasFetch,
  getExtensionVersion: () => "0.0.0-fixture",
  now: () => now,
  setTimeout: (resolve, delay) => { waits.push(delay); resolve(); return 0; },
  clearTimeout() {}, createAbortController: () => null,
  defaultBackendUrl: "http://127.0.0.1:8765", protocolVersion: 1
});
assert.equal(requests.length, 0, "transport construction must not pair or send a heartbeat");
assert.equal(await transport.storedBackendUrl(), "http://127.0.0.1:8765");
const api = "http://127.0.0.1:8765/api/tasks";
const unpaired = await transport.postJsonWithRetry(api, {fixture:true}, "fallback");
assert.equal(unpaired.status,401);
assert.equal(requests.length,0, "An unpaired extension sends no task data");
pairing = { [transport.grantKey(api)]: {token:"synthetic-token",expiresAt:100000} };
const result = await transport.postJsonWithRetry(api, { fixture: true }, "fallback");
assert.equal(result.ok, true);
assert.equal(writes.length, 0);
assert.equal(requests.length, 1);
assert.equal(requests[0].options.headers["X-LearnNote-Pairing"], "synthetic-token");
assert.equal(requests[0].options.body, '{"fixture":true}');
assert.equal(requests[0].options.redirect,"error");
for (const origin of ["http://localhost:8765", "http://127.0.0.1:8989"]) {
  assert.equal((await transport.pairingHeaders(origin))["X-LearnNote-Pairing"],undefined);
}
assert.throws(() => transport.grantKey("http://example.com/"), /Invalid local origin/);
now = 100000;
assert.equal((await transport.pairingHeaders(api))["X-LearnNote-Pairing"],undefined);
assert.equal(requests.length,1, "Expired credentials cannot be renewed without a user code");
now = 1000; responseCode = 503;
let permissionChecks = 0;
const before = requests.length;
const blocked = await transport.postJsonWithRetry("http://127.0.0.1:8765/api/tasks", {}, "fallback", 2, () => ++permissionChecks === 2 ? { ok: false, code: "site_permission_required" } : null);
assert.equal(blocked.code, "site_permission_required");
assert.equal(requests.length, before + 1, "revocation before retry prevents a second POST");
assert.equal(permissionChecks, 2);
assert.equal(waits.at(-1), 250);
responseCode = 422;
const failed = await transport.postJsonWithRetry("http://127.0.0.1:8765/api/tasks", {}, "fallback");
assert.equal(failed.error, "fixture rejection");
assert.equal(failed.status, 422);
responseCode = 401;
const deniedStart = requests.length;
const denied = await transport.postJsonWithRetry("http://127.0.0.1:8765/api/tasks", {}, "fallback");
assert.equal(denied.status, 401);
assert.deepEqual(requests.slice(deniedStart).map(request => new URL(request.url).pathname),
  ["/api/tasks"], "A denied request cannot request another credential");
const revokeStart = requests.length;
const revoked = await transport.postJsonWithRetry("http://127.0.0.1:8765/api/tasks", {}, "fallback", 1,
  () => ({ ok: false, code: "site_permission_required" }));
assert.equal(revoked.code, "site_permission_required");
assert.equal(requests.length, revokeStart);
hasFetch = false;
const prior = requests.length;
assert.equal(await transport.sendBackendHeartbeat("http://127.0.0.1:8765"), false);
assert.equal(requests.length, prior);
console.log("Product-domain baseline snapshot, pure inputs, adapter failure and permission/retry boundaries pass");
