"""Browser boundary for the local workbench and its optional paired MV3 clients."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response

from . import APP_VERSION, UX_PROTOCOL_VERSION, extension_pairing as pairing

LOOPBACK = {"127.0.0.1", "::1", "localhost"}
EXTENSION_ROUTES = {
    "GET": {"/health", "/api/preferences", "/api/study/community/settings"},
    "POST": {"/api/pairing/confirm", "/api/extension/heartbeat", "/api/desktop/focus",
             "/api/media/preflight", "/api/media/preflight-current-page", "/api/tasks/from-current-page"},
    "PUT": {"/api/study/community/settings"},
}
_TASK_ROUTES = {
    "GET": re.compile(r"/api/tasks/([a-f0-9]{12})(?:/note|/transcript|/partial-note|/events/stream)?"),
    "POST": re.compile(r"/api/tasks/([a-f0-9]{12})(?:/qa|/community-context/(?:preview|save))"),
}
_CORS_HEADERS = {"content-type", "x-learnnote-pairing", "x-learnnote-extension", "cache-control", "pragma"}
_NO_CACHE = {"Cache-Control": "no-store"}


def _origin(value: str) -> tuple[str, str, int] | None:
    if not re.fullmatch(r"https?://(?:[a-zA-Z0-9_.-]+|\[::1\])(?::[0-9]{1,5})?", value):
        return None
    try:
        parsed = urlsplit(value)
        if parsed.hostname and parsed.port != 0:
            return parsed.scheme, parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        pass
    return None


def target_origin(request: Request):
    return _origin(f"{request.scope['scheme']}://{request.headers.get('host', '')}")


def matches(request: Request, origin: str, public: bool, published_origin: str) -> bool:
    # The configured external origin is a static deployment decision, never a
    # client-supplied Forwarded / X-Forwarded-* value or an extra CORS origin.
    target = target_origin(request)
    supplied = _origin(origin)
    if not supplied or not target:
        return False
    if public and published_origin:
        return supplied == _origin(published_origin) or (target[1] in LOOPBACK and supplied == target)
    return supplied == target and (public or target[1] in LOOPBACK)


def local_request(request: Request, bridge_origin: str) -> bool:
    target = target_origin(request)
    # The local Compose service publishes its listener only on 127.0.0.1.
    # Inside the container the peer and listener ports differ from the host.
    return bool(target and target[1] in LOOPBACK and
                ((request.client and request.client.host in LOOPBACK)
                 or (bridge_origin and target == _origin(bridge_origin))))


def deny(status: int = 403, code: str = "origin_forbidden") -> Response:
    message = "请在本机工作台配对浏览器扩展。" if status == 401 else "请在当前工作台中操作。"
    return JSONResponse({"detail": {"code": code, "message": message}}, status_code=status, headers=_NO_CACHE)


def _allow(response: Response, origin: str) -> Response:
    response.headers["Access-Control-Allow-Origin"] = origin
    response.headers["Cache-Control"] = "no-store"
    response.headers.append("Vary", "Origin")
    return response


def public_health() -> dict:
    return {"ok": True, "service": "learnnote", "app_version": APP_VERSION, "backend_version": APP_VERSION,
            "protocol_version": UX_PROTOCOL_VERSION}


async def enforce(request: Request, call_next, *, public: bool, bridge_origin: str, data: Path,
                  same_origin, model_status, read_task) -> Response:
    headers = request.headers
    path, method = request.scope["path"], request.method
    if any(len(headers.getlist(k)) > 1 for k in ("origin", "host", "x-learnnote-extension", "x-learnnote-pairing", "sec-fetch-site")):
        return deny()
    origin = headers.get("origin", "")
    if "origin" in headers and not origin:
        return deny()
    site = headers.get("sec-fetch-site", "")
    marker = headers.get("x-learnnote-extension", "")
    token = headers.get("x-learnnote-pairing", "")
    api = path == "/health" or path.startswith("/api/")
    endpoint = request.state.workbench = request.scope["scheme"] + "://" + headers.get("host", "").lower()
    # Chromium sends the extension Origin on POST. Privileged extension GETs
    # carry no Origin but have Sec-Fetch-Site: none, unlike a workspace fetch.
    extension = origin.startswith("chrome-extension://") or marker or token
    if extension:
        if public:
            return deny()
        expected = f"chrome-extension://{marker}" if marker else origin
        if (not pairing.EXTENSION_ORIGIN.fullmatch(expected) or (origin and origin != expected)
                or (not origin and method != "GET")):
            return deny(401, "pairing_required")
        if not local_request(request, bridge_origin):
            return deny()
        action = headers.get("access-control-request-method", "") if method == "OPTIONS" else method
        task = _TASK_ROUTES[action].fullmatch(path) if action in _TASK_ROUTES else None
        if path not in EXTENSION_ROUTES.get(action, ()) and not task:
            return deny()
        if method == "OPTIONS":
            requested = {k.strip().lower() for k in headers.get("access-control-request-headers", "").split(",") if k.strip()}
            if not requested.issubset(_CORS_HEADERS):
                return deny()
            return _allow(Response(status_code=204, headers={
                "Access-Control-Allow-Methods": action,
                "Access-Control-Allow-Headers": ", ".join(sorted(requested)),
            }), expected)
        if path == "/api/pairing/confirm":
            return _allow(await call_next(request), expected)
        try:
            grant = await asyncio.to_thread(pairing.authorize, data, expected, token, endpoint)
        except HTTPException:
            return _allow(deny(503, "pairing_store_unavailable"), expected)
        if path == "/health":
            payload = {**public_health(), "extension_paired": bool(grant), "extension_pairing": pairing.CAPABILITY}
            if grant:
                payload["paired_browser"] = grant["id"][-6:]
                payload.update(await asyncio.to_thread(model_status))
            return _allow(JSONResponse(payload), expected)
        if not grant:
            return _allow(deny(401, "pairing_required"), expected)
        if task:
            try:
                record = await asyncio.to_thread(read_task, task.group(1))
            except (FileNotFoundError, ValueError):
                return deny()
            if not pairing.owns(grant, record):
                return deny()
        request.state.extension_grant = grant
        if path.endswith("/events/stream"):
            request.state.check_extension = lambda: pairing.authorize(data, expected, token, endpoint)
        return _allow(await call_next(request), expected)

    if origin and not same_origin(request, origin):
        return deny()
    if (origin or site) and not public:
        target = target_origin(request)
        if not target or target[1] not in LOOPBACK:
            return deny()
    if api:
        direct = site == "none" and headers.get("sec-fetch-mode") == "navigate" and method == "GET"
        if site and site != "same-origin" and not direct:
            return deny()
        # Undici sends Sec-Fetch-Mode alone. It does not establish a browser origin.
        if method in {"POST", "PUT", "PATCH", "DELETE"} and not origin and (site or "referer" in headers):
            return deny()
        if path == "/api/extension/heartbeat" or path == "/api/pairing/confirm":
            return deny(401, "pairing_required")
        if path.startswith("/api/pairing/") and path != "/api/pairing/issue":
            if (public or not local_request(request, bridge_origin) or not origin
                    or headers.get("x-learnnote-workspace") != "pairing"):
                return deny()
    response = await call_next(request)
    if path in ("/", "/web/index.html"):
        response.headers["X-Frame-Options"] = "SAMEORIGIN"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
    if path.startswith("/api/pairing/") or path == "/health":
        response.headers["Cache-Control"] = "no-store"
    return response
