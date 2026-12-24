from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import re
import socket
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BACKEND_PORT = 8765
SAMPLES_PORT = 8777
DEBUG_PORT = 9223


def project_python() -> str:
    venv_python = ROOT / ".venv" / "Scripts" / "python.exe"
    if venv_python.exists():
        return str(venv_python)
    return sys.executable


def request_json(method: str, url: str, payload: dict | None = None, timeout: float = 20) -> dict:
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode("utf-8")
        return json.loads(raw) if raw else {}


def wait_for_json(url: str, timeout_seconds: float = 45) -> dict:
    deadline = time.time() + timeout_seconds
    last_error: Exception | None = None
    while time.time() < deadline:
        try:
            return request_json("GET", url, timeout=3)
        except Exception as exc:  # noqa: BLE001 - startup diagnostics below
            last_error = exc
            time.sleep(0.5)
    raise RuntimeError(f"Timed out waiting for {url}: {last_error}")


def start_process(command: list[str], *, cwd: Path, log_path: Path, env: dict[str, str] | None = None) -> subprocess.Popen:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = log_path.open("w", encoding="utf-8")
    return subprocess.Popen(command, cwd=str(cwd), stdout=log, stderr=subprocess.STDOUT, text=True, env=env)


def stop_process(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=8)


def browser_path(kind: str) -> Path | None:
    explicit = os.getenv("LEARNNOTE_E2E_BROWSER")
    if explicit and Path(explicit).exists():
        return Path(explicit)
    chrome = [
        Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
        Path("C:/Program Files (x86)/Google/Chrome/Application/chrome.exe"),
    ]
    edge = [
        Path("C:/Program Files/Microsoft/Edge/Application/msedge.exe"),
        Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
    ]
    paths = edge if kind == "edge" else chrome
    return next((path for path in paths if path.exists()), None)


def port_is_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.4):
            return True
    except OSError:
        return False


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class CdpWebSocket:
    def __init__(self, websocket_url: str) -> None:
        parsed = urllib.parse.urlparse(websocket_url)
        self.host = parsed.hostname or "127.0.0.1"
        self.port = int(parsed.port or 80)
        self.path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        self.sock = socket.create_connection((self.host, self.port), timeout=10)
        self.next_id = 1
        self._handshake()

    def _handshake(self) -> None:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {self.path} HTTP/1.1\r\n"
            f"Host: {self.host}:{self.port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
        self.sock.sendall(request)
        response = b""
        while b"\r\n\r\n" not in response:
            chunk = self.sock.recv(4096)
            if not chunk:
                break
            response += chunk
        if b" 101 " not in response.split(b"\r\n", 1)[0]:
            raise RuntimeError(f"CDP websocket handshake failed: {response[:200]!r}")

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass

    def _send_text(self, text: str) -> None:
        payload = text.encode("utf-8")
        header = bytearray([0x81])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        mask = os.urandom(4)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        self.sock.sendall(bytes(header) + mask + masked)

    def _recv_exact(self, length: int) -> bytes:
        data = b""
        while len(data) < length:
            chunk = self.sock.recv(length - len(data))
            if not chunk:
                raise RuntimeError("CDP websocket closed")
            data += chunk
        return data

    def _recv_message(self) -> dict:
        fragments: list[bytes] = []
        while True:
            first, second = self._recv_exact(2)
            fin = bool(first & 0x80)
            opcode = first & 0x0F
            masked = bool(second & 0x80)
            length = second & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._recv_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else b""
            payload = self._recv_exact(length) if length else b""
            if masked:
                payload = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
            if opcode == 0x8:
                raise RuntimeError("CDP websocket closed by peer")
            if opcode in {0x1, 0x0}:
                fragments.append(payload)
                if fin:
                    return json.loads(b"".join(fragments).decode("utf-8"))

    def call(self, method: str, params: dict | None = None, timeout: float = 20) -> dict:
        message_id = self.next_id
        self.next_id += 1
        self._send_text(json.dumps({"id": message_id, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            self.sock.settimeout(max(0.5, deadline - time.time()))
            try:
                message = self._recv_message()
            except socket.timeout as exc:
                raise RuntimeError(f"Timed out waiting for CDP {method}") from exc
            if message.get("id") != message_id:
                continue
            if "error" in message:
                raise RuntimeError(f"CDP {method} failed: {message['error']}")
            return message.get("result", {})
        raise RuntimeError(f"Timed out waiting for CDP {method}")


def debug_json(debug_port: int, path: str, *, method: str = "GET", timeout: float = 10) -> dict | list:
    request = urllib.request.Request(f"http://127.0.0.1:{debug_port}{path}", method=method)
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_for_debug(debug_port: int) -> dict:
    return wait_for_json(f"http://127.0.0.1:{debug_port}/json/version", timeout_seconds=45)


def wait_for_service_worker(debug_port: int, timeout_seconds: float = 30) -> dict:
    deadline = time.time() + timeout_seconds
    seen: list[str] = []
    while time.time() < deadline:
        targets = debug_json(debug_port, "/json/list")
        for target in targets:
            url = target.get("url", "")
            if target.get("type") == "service_worker" and url.startswith("chrome-extension://"):
                seen_label = url
                probe: CdpWebSocket | None = None
                try:
                    probe = CdpWebSocket(target["webSocketDebuggerUrl"])
                    probe.call("Runtime.enable", timeout=5)
                    result = probe.call("Runtime.evaluate", {
                        "expression": "chrome.runtime.getManifest()",
                        "returnByValue": True,
                    }, timeout=5)
                    manifest = result.get("result", {}).get("value", {})
                    name = str(manifest.get("name", "")) if isinstance(manifest, dict) else ""
                    seen_label = f"{url} name={name}"
                    side_panel = manifest.get("side_panel", {}) if isinstance(manifest, dict) else {}
                    if (
                        name.startswith("LearnNote")
                        and manifest.get("manifest_version") == 3
                        and side_panel.get("default_path") == "sidepanel.html"
                    ):
                        return target
                except Exception as exc:
                    seen_label = f"{url} probe_error={exc}"
                finally:
                    if seen_label not in seen:
                        seen.append(seen_label)
                    if probe:
                        probe.close()
        time.sleep(0.5)
    raise RuntimeError(f"Timed out waiting for LearnNote extension service worker target. Saw: {seen}")


def eval_service_worker(cdp: CdpWebSocket, expression: str, timeout: float = 90) -> dict:
    wrapped = f"(async () => JSON.stringify(await ({expression})()))()"
    result = cdp.call("Runtime.evaluate", {
        "expression": wrapped,
        "awaitPromise": True,
        "returnByValue": True,
    }, timeout=timeout)
    if result.get("exceptionDetails"):
        raise RuntimeError(f"CDP evaluation failed: {result['exceptionDetails']}")
    value = result.get("result", {}).get("value")
    if value is None:
        raise RuntimeError(f"CDP evaluation returned no value: {result}")
    return json.loads(value)


def wait_for_page_target(
    debug_port: int, target_url: str, timeout_seconds: float = 15, *, exclude_target_ids: set[str] | None = None
) -> dict:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        for target in debug_json(debug_port, "/json/list"):
            if (target.get("type") == "page" and target.get("url") == target_url
                    and target.get("id") not in (exclude_target_ids or set())):
                return target
        time.sleep(0.25)
    raise RuntimeError(f"Timed out waiting for browser target: {target_url}")


def eval_page(cdp: CdpWebSocket, expression: str, timeout: float = 30) -> dict:
    wrapped = f"JSON.stringify(({expression}))"
    result = cdp.call("Runtime.evaluate", {
        "expression": wrapped,
        "awaitPromise": True,
        "returnByValue": True,
    }, timeout=timeout)
    if result.get("exceptionDetails"):
        raise RuntimeError(f"Page CDP evaluation failed: {result['exceptionDetails']}")
    value = result.get("result", {}).get("value")
    if value is None:
        raise RuntimeError(f"Page CDP evaluation returned no value: {result}")
    return json.loads(value)


def open_extension_tabs(cdp: CdpWebSocket, urls: list[str]) -> dict[str, int]:
    expression = f"""
async () => {{
  const urls = {json.dumps(urls)};
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  const opened = {{}};
  for (const url of urls) {{
    const tab = await chrome.tabs.create({{ url: "about:blank", active: true }});
    const armed = await globalThis.__learnnoteE2E.armCaptureForTab(tab.id);
    if (!armed) throw new Error("failed to arm on-demand capture for tab " + tab.id);
    opened[url] = tab.id;
    await chrome.tabs.update(tab.id, {{ url, active: true }});
    await sleep(500);
  }}
  return {{ opened }};
}}
"""
    result = eval_service_worker(cdp, expression)
    opened = result.get("opened") or {}
    if len(opened) != len(urls):
        raise RuntimeError(f"Extension tab open mismatch: {result}")
    return {url: int(tab_id) for url, tab_id in opened.items()}


def collect_extension_context(cdp: CdpWebSocket, page_url: str, tab_id: int, wait_ms: int = 1200) -> dict:
    expression = f"""
async () => {{
  const targetUrl = {json.dumps(page_url)};
  const tabId = {int(tab_id)};
  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
  let tab = null;
  for (let i = 0; i < 40; i++) {{
    try {{
      tab = await chrome.tabs.get(tabId);
    }} catch (error) {{
      tab = null;
    }}
    if (tab && tab.status === "complete") break;
    await sleep(250);
  }}
  if (!tab) {{
    const tabs = await chrome.tabs.query({{}});
    throw new Error("tab not found: " + targetUrl + " tabId=" + tabId + " open=" + tabs.map(item => item.id + ":" + (item.url || item.pendingUrl || "")).join(","));
  }}
  await chrome.tabs.update(tab.id, {{ active: true }});
  let response = {{}};
  let page = {{}};
  let resources = [];
  let captureLog = {{}};
  const deadline = Date.now() + Math.max({int(wait_ms)}, 1600) + 4200;
  while (Date.now() < deadline) {{
    await sleep(Math.min(Math.max({int(wait_ms)}, 400), 1000));
    response = await globalThis.__learnnoteE2E.collectContextForTab(tab.id);
    page = response.page || {{}};
    resources = response.resources || [];
    captureLog = response.capture_log || {{}};
    if (resources.length || page.active_video || Number(captureLog.restored || captureLog.total || 0)) break;
  }}
  const cookies = await chrome.cookies.getAll({{ url: targetUrl }}).catch(() => []);
  const cookieDomains = Array.from(new Set(cookies.map(item => item.domain).filter(Boolean))).sort();
  return {{
    tab: {{ id: tab.id, url: tab.url, title: tab.title, status: tab.status }},
    page: {{
      title: page.title,
      page_url: page.page_url,
      active_video: page.active_video,
      drm_detected: page.drm_detected,
      browser_subtitle_count: (page.browser_subtitles || []).length,
    }},
    resources: resources.slice(0, 30),
    captured_count: Number(captureLog.restored || captureLog.total || 0),
    cookie_count: cookies.length,
    cookie_domain_count: cookieDomains.length,
    cookie_domains: cookieDomains.slice(0, 12),
  }};
}}
"""
    return eval_service_worker(cdp, expression)


def assert_resource(context: dict, label: str, predicate) -> dict:
    for resource in context.get("resources", []):
        if predicate(resource):
            return resource
    summary = [
        {
            "url": item.get("url"),
            "kind": item.get("kind"),
            "source": item.get("source"),
            "method": item.get("method"),
            "request_type": item.get("request_type"),
        }
        for item in context.get("resources", [])[:10]
    ]
    raise AssertionError(f"{label} resource not found. Top resources: {summary}")


def preflight(backend: str, page_url: str, resource: dict, label: str) -> dict:
    result = request_json("POST", f"{backend}/api/media/preflight", {
        "page_url": page_url,
        "resource": resource,
        "cookies": [],
    })["preflight"]
    if not result.get("downloadable"):
        raise AssertionError(f"{label} preflight failed: {result}")
    print(f"PASS browser preflight {label}: {result.get('kind') or resource.get('kind')} / {result.get('strategy')}")
    return result


def wait_for_task_media(backend: str, task_id: str, timeout_seconds: float = 70) -> dict:
    deadline = time.time() + timeout_seconds
    latest: dict = {}
    while time.time() < deadline:
        latest = request_json("GET", f"{backend}/api/tasks/{task_id}")
        task = latest.get("task", latest)
        if task.get("status") in {"success", "failed"}:
            if task.get("status") == "success" and task.get("media_path"):
                return task
            raise AssertionError(f"extension-started task failed: {task}")
        time.sleep(0.8)
    raise AssertionError(f"Timed out waiting for extension-started task {task_id}: {latest}")


def start_extension_download_only_task(cdp: CdpWebSocket, backend: str, tab_id: int, resource: dict) -> dict:
    expression = f"""
async () => {{
  const payload = await globalThis.__learnnoteE2E.startCurrentPageTaskForTab(
    {int(tab_id)},
    {json.dumps(backend)},
    [{json.dumps(resource)}],
    "download_only",
    {{
      visual_understanding: false,
      frame_interval: 20,
      grid_columns: 3,
      grid_rows: 3,
      transcriber: "faster-whisper",
      whisper_model: "small",
      note_style: "study",
      note_template: "standard",
      summary_depth: "brief"
    }}
  );
  return payload;
}}
"""
    payload = eval_service_worker(cdp, expression)
    if payload.get("error") or not payload.get("task_id"):
        raise AssertionError(f"extension background did not create download-only task: {payload}")
    return wait_for_task_media(backend, payload["task_id"])


def pair_isolated_extension(cdp: CdpWebSocket, debug_port: int, backend: str) -> None:
    """Drive both real UIs. Never store or print the disposable code or bearer."""
    opened = eval_service_worker(cdp, f"""
async () => {{
  await chrome.storage.local.set({{ backendUrl: {json.dumps(backend)} }});
  const unpaired = await heartbeatInstalledClient();
  const url = chrome.runtime.getURL("sidepanel.html");
  const tab = await chrome.tabs.create({{url, active:false}});
  return {{id:tab.id, url, unpaired}};
}}
""")
    if opened["unpaired"] or request_json("GET", backend + "/health").get("extension_connected"):
        raise AssertionError("An unpaired browser must not publish a heartbeat")
    panel = CdpWebSocket(wait_for_page_target(debug_port, opened["url"])["webSocketDebuggerUrl"])
    desk = None

    def wait_for_result(browser, expression, label):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            result = eval_page(browser, expression)
            if result:
                return result
            time.sleep(0.15)
        raise AssertionError("Timed out waiting for " + label)

    try:
        panel.call("Runtime.enable")
        wait_for_result(panel, """document.querySelector('#pairingCard')?.hidden === false
          && document.querySelector('#sendButton').disabled""", "unpaired side panel")
        eval_page(panel, """(() => { document.querySelector("#openClientButton").click(); return true; })()""")
        destination = backend + "/#settings?tab=extension"
        desk = CdpWebSocket(wait_for_page_target(debug_port, destination)["webSocketDebuggerUrl"])
        desk.call("Runtime.enable")
        wait_for_result(desk, """Boolean(document.querySelector('#settingsDialog')?.open &&
          document.querySelector('#generatePairingCode')?.getClientRects().length)""", "workbench pairing controls")
        eval_page(desk, """(() => { document.querySelector("#generatePairingCode").click(); return true; })()""")
        code = wait_for_result(desk, """document.querySelector('#extensionPairCode').textContent""", "one-time pairing code")
        if not re.fullmatch(r"[0-9]{8}", code):
            raise AssertionError("Missing or malformed pairing code")
        panel.call("Page.bringToFront")
        eval_page(panel, """(() => { document.querySelector("#pairingCode").focus(); return true; })()""")
        panel.call("Input.insertText", {"text": code})
        eval_page(panel, """(() => { document.querySelector("#confirmPairing").click(); return true; })()""")
        wait_for_result(panel, """document.querySelector('#connectionCard').dataset.state === 'connected'
            && document.querySelector('#pairingCard').hidden && !document.querySelector('#pairingCode').value""",
                        "paired side panel")
        wait_for_result(desk, """!document.querySelector('#extensionPairCode').textContent
            && !!document.querySelector('#pairedBrowsers button')""", "independent workspace grant")
        print("PASS explicit pairing: fresh profile denied before approval, workspace code redeemed and cleared")
    finally:
        if desk:
            desk.close()
        panel.close()
        eval_service_worker(cdp, f"""async () => {{
          const tabs = await chrome.tabs.query({{url: {json.dumps(backend + '/*')}}});
          await chrome.tabs.remove([{int(opened["id"])}, ...tabs.map(tab => tab.id)]);
          return true;
        }}""")


def submit_sidepanel_task(panel_cdp: CdpWebSocket, backend: str, *, previous_id: str = "", expected_range: dict | None = None) -> dict:
    clicked = eval_page(panel_cdp, """(() => {
  const button = document.querySelector("#sendButton");
  if (!button || button.disabled) return {clicked: false};
  button.click();
  return {clicked: true};
})()""")
    if not clicked.get("clicked"):
        raise AssertionError("Side Panel send action is unavailable after selecting the source")
    deadline = time.monotonic() + 30
    state: dict = {}
    while time.monotonic() < deadline:
        state = eval_page(panel_cdp, """(() => {
  const progress = document.querySelector("#handoffProgress");
  const status = document.querySelector("#handoffStatus");
  return {
    taskId: typeof currentTaskId === "string" ? currentTaskId : "",
    progress: Number(progress?.getAttribute("aria-valuenow") || 0),
    message: status?.textContent || "",
    state: progress?.dataset?.state || status?.dataset?.state || "",
    buttonDisabled: Boolean(document.querySelector("#sendButton")?.disabled),
  };
})()""")
        if state.get("state") == "error":
            raise AssertionError(f"Side Panel send failed: {state}")
        if state.get("taskId") and state.get("state") == "success" and state.get("progress") == 100:
            if state["taskId"] == previous_id:
                raise AssertionError("The new clip reused the previous task")
            task = request_json("GET", f"{backend}/api/tasks/{state['taskId']}").get("task", {})
            if task.get("id") != state["taskId"] or (task.get("learning_range") or {}) != (expected_range or {}):
                raise AssertionError("Side Panel task or selected range was not persisted by the client")
            return state
        time.sleep(0.25)
    raise AssertionError(f"Side Panel did not confirm a successful handoff within 30 seconds: {state}")


def click_sidepanel_summary(
    cdp: CdpWebSocket,
    debug_port: int,
    backend: str,
    source_tab_id: int,
) -> dict:
    opened = eval_service_worker(cdp, f"""
async () => {{
  await chrome.tabs.update({int(source_tab_id)}, {{ active: true }});
  const url = chrome.runtime.getURL("sidepanel.html");
  const panel = await chrome.tabs.create({{ url, active: false }});
  return {{ id: panel.id, url }};
}}
""")
    panel_url = str(opened.get("url") or "")
    target = wait_for_page_target(debug_port, panel_url)
    panel_cdp = CdpWebSocket(target["webSocketDebuggerUrl"])
    try:
        panel_cdp.call("Runtime.enable")
        deadline = time.time() + 15
        ready: dict = {}
        while time.time() < deadline:
            ready = eval_page(panel_cdp, """(() => {
  // The isolated smoke backend intentionally has no model credential. Select
  // the explicit subtitle-only path so this check verifies extension handoff,
  // not an unrelated remote-model configuration.
  const quick = document.querySelector('[data-processing-mode="quick"]');
  if (quick && quick.getAttribute('aria-checked') !== 'true') quick.click();
  const button = document.querySelector("#sendButton");
  const status = document.querySelector("#connectionCard");
  return { ready: Boolean(button && !button.disabled), connection: status?.dataset?.state || "" };
})()""")
            if ready.get("ready") and ready.get("connection") == "connected":
                break
            time.sleep(0.25)
        if not ready.get("ready") or ready.get("connection") != "connected":
            raise AssertionError(f"Side Panel did not become ready: {ready}")

        whole = submit_sidepanel_task(panel_cdp, backend)
        # Reuse the same panel, video and local service. Mix decimal seconds with a clock to verify numeric transport.
        selected = eval_page(panel_cdp, """(() => {
  document.querySelector("#learningRangeOptions").open = true;
  for (const [field, value] of [["Start", "1.25"], ["End", "00:05.75"]]) {
    const input = document.querySelector("#learningRange" + field);
    input.value = value;
    input.dispatchEvent(new Event("input", {bubbles: true}));
  }
  return {mode: document.querySelector("#learningRangeMode").value};
})()""")
        if selected.get("mode") != "custom":
            raise AssertionError(f"Editing the clip did not select a custom range: {selected}")
        clip = submit_sidepanel_task(panel_cdp, backend, previous_id=whole["taskId"], expected_range={"start": 1.25, "end": 5.75})
        print("PASS Side Panel second send: independent clip, persisted range 1.25-5.75s")
        return clip
    finally:
        panel_cdp.close()


def prepare_seek_video(cdp: CdpWebSocket, seconds: float, *, captions: bool = False, replace: bool = False) -> None:
    # Fixture setup only. The positive seek below must come from a real cue click.
    eval_service_worker(cdp, f"""
async () => {{
  let video = document.querySelector("video");
  if (!video) throw new Error("synthetic seek video missing");
  video.pause();
  video.removeAttribute("autoplay");
  if ({json.dumps(replace)}) {{
    const replacement = video.cloneNode(true);
    video.replaceWith(replacement);
    video = replacement;
    video.load();
  }}
  const deadline = Date.now() + 10000;
  while (video.readyState < 2 && Date.now() < deadline) await new Promise(resolve => setTimeout(resolve, 50));
  if (video.readyState < 2 || video.duration < 7) throw new Error("synthetic seek video did not load");
  video.currentTime = {json.dumps(seconds)};
  while (video.seeking && Date.now() < deadline) await new Promise(resolve => setTimeout(resolve, 50));
  if (video.seeking) throw new Error("synthetic seek setup did not settle");
  if ({json.dumps(captions)}) {{
    const track = video.addTextTrack("subtitles", "Synthetic seek smoke", "en");
    track.mode = "hidden";
    for (const [start, end, text] of [[0, 2, "Synthetic opening"], [3, 5, "Synthetic seek target"], [6, 7, "Synthetic ending"]]) {{
      track.addCue(new VTTCue(start, end, text));
    }}
  }}
  const state = {{ video, plays: 0, seeks: 0 }};
  video.addEventListener("play", () => state.plays++);
  video.addEventListener("seeking", () => state.seeks++);
  globalThis.__learnnoteSeekVideo = state;
  return {{ ready: true }};
}}
""")


def read_seek_video(cdp: CdpWebSocket) -> dict:
    return eval_page(cdp, """(() => {
  const state = globalThis.__learnnoteSeekVideo;
  const video = document.querySelector("video");
  return { currentTime: video.currentTime, paused: video.paused, seeking: video.seeking,
    currentSrc: video.currentSrc, pageUrl: location.href, plays: state.plays, seeks: state.seeks,
    sameElement: video === state.video };
})()""")


def assert_seek_video(state: dict, seconds: float, label: str) -> None:
    if (not isinstance(state.get("currentTime"), (int, float))
            or not math.isfinite(state["currentTime"]) or abs(state["currentTime"] - seconds) > 0.05
            or state.get("paused") is not True or state.get("seeking") is not False
            or state.get("plays") != 0 or state.get("sameElement") is not True):
        raise AssertionError(f"{label}: unexpected synthetic playback state: {state}")


def assert_seek_unchanged(before: dict, after: dict, label: str) -> None:
    assert_seek_video(after, before["currentTime"], label)
    if any(after.get(key) != before.get(key) for key in ("currentSrc", "pageUrl", "plays", "seeks", "sameElement")):
        raise AssertionError(f"{label}: synthetic playback changed during rejected seek")


def assert_seek_binding(message: dict, tab_id: int, page_url: str, media_url: str) -> None:
    parsed = urllib.parse.urlsplit(page_url)
    query = urllib.parse.urlencode([(key, value) for key, value in urllib.parse.parse_qsl(parsed.query) if key != "seek-smoke"])
    canonical_page_url = urllib.parse.urlunsplit(parsed._replace(query=query))
    identity = message.get("sourceIdentity") or {}
    active = identity.get("active_video") or {}
    if (message.get("type") != "seek-current-video" or message.get("seconds") != 3
            or message.get("targetTabId") != tab_id or identity.get("tab_id") != tab_id
            or identity.get("page_url") != page_url or identity.get("canonical_page_url") != canonical_page_url
            or active.get("frame_id") != 0
            or active.get("frame_url") != page_url or active.get("current_src") != media_url
            or not isinstance(active.get("seek_token"), str) or not active["seek_token"]):
        # Never include the observed message or opaque token in diagnostics.
        raise AssertionError("real timestamp click did not bind the expected tab/frame/source")


def replay_rejected_seek(panel_cdp: CdpWebSocket, message: dict, code: str, watched: dict[str, CdpWebSocket]) -> None:
    before = {label: read_seek_video(page) for label, page in watched.items()}
    result = eval_service_worker(panel_cdp, f"""
async () => {{
  const result = await chrome.runtime.sendMessage({json.dumps(message)});
  await new Promise(resolve => setTimeout(resolve, 200));
  return {{ ok: result?.ok, code: result?.code }};
}}
""")
    if result.get("ok") is not False or result.get("code") != code:
        raise AssertionError(f"seek rejection expected {code}, received {result}")
    for label, page in watched.items():
        assert_seek_unchanged(before[label], read_seek_video(page), label)


def check_sidepanel_seek(cdp: CdpWebSocket, debug_port: int, samples: str) -> None:
    """Real extension listeners and DOM cue; stale-message replay only for negatives."""
    page_url = f"{samples}/mp4.html?seek-smoke=1&p=1"
    owned_tabs: list[int] = []
    connections: list[CdpWebSocket] = []
    try:
        source_id = open_extension_tabs(cdp, [page_url])[page_url]
        owned_tabs.append(source_id)
        source_target = wait_for_page_target(debug_port, page_url)
        source = CdpWebSocket(source_target["webSocketDebuggerUrl"])
        connections.append(source)
        prepare_seek_video(source, 0, captions=True)

        twin_id = open_extension_tabs(cdp, [page_url])[page_url]
        owned_tabs.append(twin_id)
        twin_target = wait_for_page_target(debug_port, page_url, exclude_target_ids={source_target["id"]})
        twin = CdpWebSocket(twin_target["webSocketDebuggerUrl"])
        connections.append(twin)
        prepare_seek_video(twin, 1)
        source_before, twin_before = read_seek_video(source), read_seek_video(twin)
        assert_seek_video(source_before, 0, "source setup")
        assert_seek_video(twin_before, 1, "identical twin setup")
        if source_before["pageUrl"] != twin_before["pageUrl"] or source_before["currentSrc"] != twin_before["currentSrc"]:
            raise AssertionError("seek twin must have identical page and media URLs")

        opened = eval_service_worker(cdp, f"""
async () => {{
  // Observe without answering, returning true, or replacing any browser API.
  const requests = [];
  const listener = message => {{
    if (message?.type === "seek-current-video") requests.push(JSON.parse(JSON.stringify(message)));
  }};
  globalThis.__learnnoteSeekObserver = {{ requests, listener }};
  chrome.runtime.onMessage.addListener(listener);
  await chrome.tabs.update({source_id}, {{ active: true }});
  const url = chrome.runtime.getURL("sidepanel.html?seek-smoke=1");
  const panel = await chrome.tabs.create({{ url, active: false }});
  return {{ id: panel.id, url }};
}}
""")
        owned_tabs.append(int(opened["id"]))
        panel_target = wait_for_page_target(debug_port, opened["url"])
        panel = CdpWebSocket(panel_target["webSocketDebuggerUrl"])
        connections.append(panel)
        # Open the real preview and require a laid-out timestamp button. No
        # production state, context, rendering, or sendMessage API is replaced.
        clicked = eval_service_worker(panel, """
async () => {
  const deadline = Date.now() + 15000;
  while (Date.now() < deadline) {
    const preview = document.querySelector("#sourcePreviewCard");
    const button = document.querySelector('#sourcePreviewContent [data-seek-time="3"]');
    if (preview && !preview.hidden && button && !button.disabled) {
      preview.open = true;
      button.closest("details").open = true;
      button.scrollIntoView({ block: "center" });
      const rect = button.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        button.click();
        return { clicked: true };
      }
    }
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  return { clicked: false };
}
""")
        if not clicked.get("clicked"):
            raise AssertionError("real Side Panel timestamp was not rendered/clickable")
        deadline = time.time() + 10
        state = read_seek_video(source)
        while (abs(state["currentTime"] - 3) > 0.05 or state["seeking"]) and time.time() < deadline:
            time.sleep(0.1)
            state = read_seek_video(source)
        time.sleep(0.2)
        state = read_seek_video(source)
        assert_seek_video(state, 3, "real timestamp click")
        if state["pageUrl"] != page_url or state["currentSrc"] != source_before["currentSrc"]:
            raise AssertionError("real timestamp click changed the source page or media")
        if state["seeks"] < 1:
            raise AssertionError("real timestamp click did not emit a media seeking event")
        assert_seek_unchanged(twin_before, read_seek_video(twin), "identical twin after real click")
        observed = eval_service_worker(cdp, "async () => ({ requests: globalThis.__learnnoteSeekObserver.requests })")
        if len(observed["requests"]) != 1:
            raise AssertionError("expected exactly one observed real timestamp request")
        message = observed["requests"][0]  # Memory only: never serialize to logs/artifacts.
        assert_seek_binding(message, source_id, page_url, f"{samples}/media/sample.mp4")
        print(f"PASS real Side Panel timestamp -> paused video: tab={source_id} frame=0 seconds=3 source_bound=true twin_unchanged=true")

        watched = {"original": source, "identical twin": twin}
        for invalid in (-1, None, "3"):
            replay_rejected_seek(panel, {**message, "seconds": invalid}, "invalid_seek_time", watched)
        part_url = page_url.replace("p=1", "p=2")
        for url in (part_url, page_url):
            eval_page(source, f"(() => {{ history.replaceState(null, '', {json.dumps(url)}); return {{ changed: true }}; }})()")
            eval_service_worker(cdp, f"""
async () => {{
  const deadline = Date.now() + 5000;
  while ((await chrome.tabs.get({source_id})).url !== {json.dumps(url)}) {{
    if (Date.now() > deadline) throw new Error("synthetic part URL did not update");
    await new Promise(resolve => setTimeout(resolve, 50));
  }}
  return {{ ready: true }};
}}
""")
            if url == part_url:
                replay_rejected_seek(panel, message, "stale_source_identity", watched)
        prepare_seek_video(source, 0, replace=True)
        replacement = read_seek_video(source)
        if replacement["pageUrl"] != page_url or replacement["currentSrc"] != source_before["currentSrc"]:
            raise AssertionError("replacement must preserve the same page and media URLs")
        replay_rejected_seek(panel, message, "stale_source_identity", watched)
        twin_state = eval_service_worker(cdp, f"""
async () => {{
  await chrome.tabs.remove({source_id});
  await chrome.tabs.update({twin_id}, {{ active: true }});
  const twin = await chrome.tabs.get({twin_id});
  return {{ active: twin.active, url: twin.url }};
}}
""")
        owned_tabs.remove(source_id)
        # This is the original regression: only the identical-URL twin survives.
        if not twin_state["active"] or twin_state["url"] != page_url:
            raise AssertionError("closed-tab rejection requires the identical twin to be active")
        replay_rejected_seek(panel, message, "source_tab_unavailable", {"identical twin": twin})
        assert_seek_unchanged(twin_before, read_seek_video(twin), "identical twin after all rejected seeks")
        print("PASS real seek rejection: invalid time, changed part, same-URL replacement, closed original; identical twin unchanged")
    finally:
        primary_failure = sys.exc_info()[1]
        cleanup_errors = []
        for index, connection in enumerate(connections):
            try:
                connection.close()
            except Exception:  # Attempt every owned connection and retain the primary failure.
                cleanup_errors.append(f"connection {index}")
        try:
            cleanup = eval_service_worker(cdp, f"""
async () => {{
  const failures = [];
  const observer = globalThis.__learnnoteSeekObserver;
  try {{ if (observer) chrome.runtime.onMessage.removeListener(observer.listener); }}
  catch {{ failures.push("observer"); }}
  delete globalThis.__learnnoteSeekObserver;
  for (const id of {json.dumps(owned_tabs)}) {{
    try {{ await chrome.tabs.remove(id); }} catch {{ failures.push("owned tab " + id); }}
  }}
  return {{ cleaned: failures.length === 0 }};
}}
""")
            if not cleanup.get("cleaned"):
                cleanup_errors.append("observer/owned tabs")
        except Exception:
            cleanup_errors.append("observer/owned tabs transport")
        if cleanup_errors:
            detail = ", ".join(cleanup_errors)  # No messages, URLs or opaque tokens.
            if primary_failure is None:
                raise RuntimeError(f"Seek smoke cleanup failed: {detail}")
            print(f"Seek smoke cleanup also failed ({detail}); retaining the primary failure")


def run_browser_checks(cdp: CdpWebSocket, debug_port: int, backend: str, samples: str) -> None:
    mp4_page = f"{samples}/mp4.html"
    hls_page = f"{samples}/hls.html"
    post_page = f"{samples}/post-api.html"
    generic_page = f"{samples}/generic-player.html"
    blob_page = f"{samples}/blob-iframe.html"
    chaoxing_page = f"{samples}/chaoxing-mock.html"
    tab_ids = open_extension_tabs(cdp, [mp4_page, hls_page, post_page, generic_page, blob_page, chaoxing_page])

    mp4_context = collect_extension_context(cdp, mp4_page, tab_ids[mp4_page])
    mp4 = assert_resource(mp4_context, "mp4", lambda item: "/media/sample.mp4" in item.get("url", "") and item.get("kind") == "video")
    preflight(backend, mp4_page, mp4, "mp4")
    print(f"PASS extension collect mp4: resources={len(mp4_context['resources'])} captured={mp4_context['captured_count']}")
    sidepanel = click_sidepanel_summary(cdp, debug_port, backend, tab_ids[mp4_page])
    print(f"PASS Side Panel click -> client task: {sidepanel['taskId']} progress={sidepanel['progress']}")
    mp4_task = start_extension_download_only_task(cdp, backend, tab_ids[mp4_page], mp4)
    print(f"PASS extension start download_only mp4: {mp4_task.get('id')} -> {mp4_task.get('media_path')}")

    check_sidepanel_seek(cdp, debug_port, samples)

    hls_context = collect_extension_context(cdp, hls_page, tab_ids[hls_page])
    hls = assert_resource(hls_context, "hls", lambda item: "/hls/master.m3u8" in item.get("url", "") and item.get("kind") == "hls")
    preflight(backend, hls_page, hls, "hls")
    print(f"PASS extension collect hls: resources={len(hls_context['resources'])} captured={hls_context['captured_count']}")

    post_context = collect_extension_context(cdp, post_page, tab_ids[post_page], wait_ms=1800)
    post = assert_resource(post_context, "post-play-api", lambda item: "/api/play" in item.get("url", "") and item.get("method") == "POST")
    if not post.get("request_body", {}).get("content"):
        raise AssertionError(f"POST play API request body was not captured: {post}")
    preflight(backend, post_page, post, "post-play-api")
    print(f"PASS extension collect post-play-api: body={post.get('request_body', {}).get('type') or 'captured'} captured={post_context['captured_count']}")

    generic_context = collect_extension_context(cdp, generic_page, tab_ids[generic_page], wait_ms=1800)
    generic_api = next(
        (
            item for item in generic_context.get("resources", [])
            if "/api/lesson/resolve" in item.get("url", "")
        ),
        None,
    )
    generic_decoded = next(
        (
            item for item in generic_context.get("resources", [])
            if (
                ("/hls/master.m3u8" in item.get("url", "") or "/media/sample.mp4" in item.get("url", ""))
                and item.get("source") in {"pageHookGlobal", "scriptHint"}
            )
        ),
        None,
    )
    generic = generic_decoded or generic_api
    if generic is None:
        assert_resource(generic_context, "generic-player-api", lambda item: False)
    generic_body = (generic_api or generic).get("request_body", {}).get("content", "")
    if generic_api is None and generic.get("source") != "pageHookGlobal":
        raise AssertionError(f"Generic player API did not expose the endpoint or decoded response media: {generic_context}")
    if generic_body and ("generic-lesson-001" not in generic_body or "streamUrl" not in generic_body):
        raise AssertionError(f"Generic player API request body was malformed: {generic_api or generic}")
    preflight(backend, generic_page, generic, "generic-player-api")
    print(
        "PASS extension collect generic-player-api: "
        f"endpoint={'yes' if generic_api else 'no'} "
        f"body={(generic_api or generic).get('request_body', {}).get('type') or 'response-media'} "
        f"captured={generic_context['captured_count']}"
    )

    blob_context = collect_extension_context(cdp, blob_page, tab_ids[blob_page], wait_ms=2000)
    frame = assert_resource(blob_context, "blob iframe", lambda item: "/player/blob-source.html" in item.get("url", "") or "/player/blob-source.html" in item.get("frame_url", ""))
    frame_url = frame.get("frame_url") if "/player/blob-source.html" in frame.get("frame_url", "") else frame.get("url", "")
    fallback_frame = {
        **frame,
        "url": frame_url,
        "kind": "unknown",
        "source": "frame-context",
        "request_type": "page-scan-fallback",
        "page_url": blob_page,
        "frame_url": frame_url,
        "request_headers": {"Referer": blob_page},
    }
    report = request_json("POST", f"{backend}/api/media/preflight-current-page", {
        "page_url": blob_page,
        "resources": [fallback_frame],
        "cookies": [],
        "probe_limit": 3,
    })["report"]
    if not (report.get("candidate_count", 0) or report.get("page_scan", {}).get("attempted")):
        raise AssertionError(f"blob iframe fallback did not scan page/frame context: {report}")
    print(f"PASS extension collect blob-iframe: candidates={report.get('candidate_count')} ready={report.get('ready')}")

    chaoxing_context = collect_extension_context(cdp, chaoxing_page, tab_ids[chaoxing_page], wait_ms=2200)
    chaoxing = assert_resource(
        chaoxing_context,
        "chaoxing-mock",
        lambda item: "/ananas/status/play" in item.get("url", "") and item.get("method") == "POST",
    )
    body = chaoxing.get("request_body", {}).get("content", "")
    if "objectid=local-object-001" not in body or "dtoken=local-dtoken-001" not in body:
        raise AssertionError(f"Chaoxing mock request body did not include objectid/dtoken: {chaoxing}")
    if not chaoxing.get("frame_url") or "/chaoxing/player.html" not in chaoxing.get("frame_url", ""):
        raise AssertionError(f"Chaoxing mock did not preserve iframe context: {chaoxing}")
    if chaoxing_context.get("cookie_count", 0) < 1:
        raise AssertionError(f"Chaoxing mock cookie was not visible to extension context: {chaoxing_context}")
    cookie_summary = eval_service_worker(cdp, f"""
async () => {{
  return await globalThis.__learnnoteE2E.inspectCookieContextForTab({int(tab_ids[chaoxing_page])}, [{json.dumps(chaoxing)}]);
}}
""")
    if cookie_summary.get("count", 0) < 1 or cookie_summary.get("domain_count", 0) < 1:
        raise AssertionError(f"Chaoxing mock cookie diagnostic did not find login context: {cookie_summary}")
    preflight(backend, chaoxing_page, chaoxing, "chaoxing-mock")
    print(
        "PASS extension collect chaoxing-mock: "
        f"cookies={chaoxing_context.get('cookie_count')} "
        f"diagnostic_cookies={cookie_summary.get('count')} "
        f"body={chaoxing.get('request_body', {}).get('type') or 'captured'} "
        f"frame={chaoxing.get('frame_url')}"
    )

def main() -> None:
    parser = argparse.ArgumentParser(description="Run real Chrome/Edge LearnNote extension smoke checks against local sample pages.")
    parser.add_argument("--backend-port", type=int, default=BACKEND_PORT)
    parser.add_argument("--samples-port", type=int, default=SAMPLES_PORT)
    parser.add_argument("--debug-port", type=int, default=0, help="Chrome remote debugging port. Use 0 to pick a free port.")
    parser.add_argument("--browser", choices=["chrome", "edge"], default="edge")
    parser.add_argument("--keep-browser", action="store_true", help="Leave the temporary browser open after checks.")
    args = parser.parse_args()
    backend_port_explicit = "--backend-port" in sys.argv and args.backend_port != BACKEND_PORT
    samples_port_explicit = "--samples-port" in sys.argv and args.samples_port != SAMPLES_PORT

    browser = browser_path(args.browser)
    if not browser:
        raise RuntimeError(f"{args.browser} executable not found. Set LEARNNOTE_E2E_BROWSER to a Chrome/Edge executable.")
    if args.backend_port <= 0:
        args.backend_port = free_port()
    elif port_is_open(args.backend_port):
        if backend_port_explicit:
            raise RuntimeError(f"Backend port {args.backend_port} is already in use. Pass --backend-port 0 or choose another port.")
        replacement = free_port()
        print(f"INFO backend port {args.backend_port} is busy; using {replacement} for this smoke run.")
        args.backend_port = replacement
    if args.samples_port <= 0:
        args.samples_port = free_port()
    elif port_is_open(args.samples_port):
        if samples_port_explicit:
            raise RuntimeError(f"Samples port {args.samples_port} is already in use. Pass --samples-port 0 or choose another port.")
        replacement = free_port()
        print(f"INFO samples port {args.samples_port} is busy; using {replacement} for this smoke run.")
        args.samples_port = replacement
    if args.debug_port <= 0:
        args.debug_port = free_port()
    elif port_is_open(args.debug_port):
        raise RuntimeError(f"Debug port {args.debug_port} is already in use. Pass -DebugPort 0 or choose another port.")

    python = project_python()
    data_root = Path(os.getenv("LEARNNOTE_DATA_DIR", str(ROOT / "data"))).expanduser().resolve()
    log_dir = data_root / "test-runs" / "e2e-logs"
    backend = f"http://127.0.0.1:{args.backend_port}"
    samples = f"http://127.0.0.1:{args.samples_port}"
    service_root = data_root / "test-runs"
    service_root.mkdir(parents=True, exist_ok=True)
    service_dir = Path(tempfile.mkdtemp(prefix="extension-service-", dir=service_root))
    (service_dir / "config").mkdir()
    (service_dir / "config" / "update-preferences.json").write_text(
        json.dumps({"auto_check": False, "auto_download": False}), encoding="utf-8")
    service_env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("LEARNNOTE_", "OPENAI_", "ANTHROPIC_", "LLM_"))}
    service_env.update(LEARNNOTE_DATA_DIR=str(service_dir), LEARNNOTE_BACKEND_ORIGIN=backend)
    profile_root = data_root / "browser-profiles" / "e2e"
    profile_root.mkdir(parents=True, exist_ok=True)
    profile_dir = Path(tempfile.mkdtemp(prefix="learnnote-extension-e2e-", dir=str(profile_root)))
    backend_process: subprocess.Popen | None = None
    samples_process: subprocess.Popen | None = None
    browser_process: subprocess.Popen | None = None
    cdp: CdpWebSocket | None = None
    browser_log = log_dir / f"{args.browser}-extension-browser.log"

    try:
        backend_process = start_process(
            [python, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(args.backend_port), "--no-proxy-headers"],
            env=service_env,
            cwd=ROOT / "backend",
            log_path=log_dir / "extension-backend.log",
        )
        samples_process = start_process(
            [python, str(ROOT / "scripts" / "serve-samples.py"), "--port", str(args.samples_port)],
            cwd=ROOT,
            log_path=log_dir / "extension-samples.log",
        )
        health = wait_for_json(f"{backend}/health")
        if not health.get("ffmpeg"):
            raise RuntimeError(f"Backend health missing ffmpeg: {health}")
        urllib.request.urlopen(f"{samples}/", timeout=10).read()
        print(f"PASS extension smoke prerequisites: backend={backend} samples={samples}")

        extension_path = (ROOT / "extension").resolve()
        extension_arg = str(extension_path).replace("\\", "/")
        browser_process = start_process([
            str(browser),
            f"--user-data-dir={profile_dir}",
            f"--remote-debugging-port={args.debug_port}",
            "--disable-component-extensions-with-background-pages",
            f"--disable-extensions-except={extension_arg}",
            f"--load-extension={extension_arg}",
            "--no-first-run",
            "--disable-first-run-ui",
            "--enable-logging=stderr",
            "--v=0",
            "--new-window",
            f"{samples}/mp4.html",
        ], cwd=ROOT, log_path=browser_log)
        wait_for_debug(args.debug_port)
        try:
            service_worker = wait_for_service_worker(args.debug_port)
        except RuntimeError as exc:
            browser_output = browser_log.read_text(encoding="utf-8", errors="replace") if browser_log.exists() else ""
            if re.search(r"--(?:load-extension|disable-extensions-except).*?(?:not allowed|removed|unrecognized)", browser_output, re.I | re.S):
                raise RuntimeError(
                    "This Chrome branded build rejected the unpacked-extension command-line flags. "
                    "Use Chrome for Testing by setting LEARNNOTE_E2E_BROWSER to its chrome.exe path, "
                    "or run the Edge smoke. This is a test-launch limitation, not an extension test result. "
                    "See https://developer.chrome.com/blog/extension-news-june-2025."
                ) from exc
            raise
        cdp = CdpWebSocket(service_worker["webSocketDebuggerUrl"])
        cdp.call("Runtime.enable")
        print(f"PASS extension service worker: {service_worker.get('url')}")

        pair_isolated_extension(cdp, args.debug_port, backend)
        heartbeat_setup = eval_service_worker(cdp, f"""
async () => {{
  await chrome.storage.local.set({{ backendUrl: {json.dumps(backend)} }});
  return {{ heartbeat: await heartbeatInstalledClient() }};
}}
""")
        if not heartbeat_setup.get("heartbeat"):
            raise RuntimeError(f"Extension could not reach the isolated test backend: {heartbeat_setup}")

        heartbeat_deadline = time.time() + 10
        heartbeat_health = {}
        while time.time() < heartbeat_deadline:
            heartbeat_health = request_json("GET", f"{backend}/health", timeout=3)
            if heartbeat_health.get("extension_connected"):
                break
            time.sleep(0.25)
        if not heartbeat_health.get("extension_connected"):
            raise RuntimeError(f"Background extension heartbeat did not reach the backend: {heartbeat_health}")
        if (
            not heartbeat_health.get("protocol_version")
            or heartbeat_health.get("extension_protocol_version") != heartbeat_health.get("protocol_version")
            or heartbeat_health.get("extension_compatible") is False
        ):
            raise RuntimeError(f"Extension/client protocol mismatch: {heartbeat_health}")
        print(
            "PASS paired background heartbeat after closing Side Panel: "
            f"extension={heartbeat_health.get('extension_version')} "
            f"protocol={heartbeat_health.get('extension_protocol_version')}"
        )

        run_browser_checks(cdp, args.debug_port, backend, samples)
        print(f"PASS real browser extension smoke: browser={browser} profile={profile_dir}")
    finally:
        if cdp:
            cdp.close()
        if not args.keep_browser:
            stop_process(browser_process)
            shutil.rmtree(profile_dir, ignore_errors=True)
        stop_process(samples_process)
        stop_process(backend_process)


if __name__ == "__main__":
    main()
