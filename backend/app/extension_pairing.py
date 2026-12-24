"""Explicit browser grants for one local library. Never persist bearer tokens or short codes."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
import time
from pathlib import Path

from fastapi import HTTPException

CODE_SECONDS = 120
CODE_ATTEMPTS = 5
GRANT_SECONDS = 90 * 86400
MAX_GRANTS = 24
STORE = "extension-pairings.json"
CAPABILITY = {"method": "workspace_code", "digits": 8, "ttl_seconds": CODE_SECONDS}
EXTENSION_ORIGIN = re.compile(r"chrome-extension://[a-p]{32}")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
_ID = re.compile(r"[0-9a-f]{24}")
_LOCK = threading.RLock()
# A new code replaces only the pending approval. Existing grants are independent.
_pending: dict[Path, dict] = {}
_recent: dict[Path, tuple[str, str, float]] = {}
_heartbeats: dict[tuple[Path, str], tuple[float, str, int, float]] = {}


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def _unavailable() -> HTTPException:
    return HTTPException(503, detail={"code": "pairing_store_unavailable", "message": "无法读取或保存浏览器配对，请检查资料目录。"})


def _read(folder: Path) -> list[dict]:
    path = folder / STORE
    try:
        if path.is_symlink():
            raise _unavailable()
        if not path.exists():
            return []
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved["schema_version"] != 1 or not isinstance(saved["clients"], list) or len(saved["clients"]) > MAX_GRANTS:
            raise _unavailable()
        active = []
        for row in saved["clients"]:
            if not (isinstance(row["endpoint"], str) and _ID.fullmatch(row["id"]) and EXTENSION_ORIGIN.fullmatch(row["origin"])
                    and row["browser"] in ("Chrome", "Edge") and re.fullmatch(r"[0-9a-f]{64}", row["digest"])
                    and 0 < row["created_at"] < row["expires_at"] <= row["created_at"] + GRANT_SECONDS):
                raise _unavailable()
            if row["expires_at"] > time.time():
                active.append(row)
        return active
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise _unavailable() from exc


def _write(folder: Path, clients: list[dict]) -> None:
    # One application process owns the local library. Write and replace under
    # the same lock used by pairing, revocation and credential validation.
    temporary = None
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=folder, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({"schema_version": 1, "clients": clients}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, folder / STORE)
    except OSError as exc:
        raise _unavailable() from exc
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _public(row: dict) -> dict:
    return {key: row[key] for key in ("id", "browser", "origin", "created_at", "expires_at")}


def _find(rows: list[dict], origin: str, token: str, endpoint: str) -> dict | None:
    if not _TOKEN.fullmatch(token) or not EXTENSION_ORIGIN.fullmatch(origin):
        return None
    fingerprint = _digest(token)
    return next((row for row in rows if row["origin"] == origin and row["endpoint"] == endpoint
                 and hmac.compare_digest(row["digest"], fingerprint)), None)


def authorize(folder: Path, origin: str, token: str, endpoint: str) -> dict | None:
    if not token:
        return None
    with _LOCK:
        row = _find(_read(folder), origin, token, endpoint)
        return _public(row) if row else None


def challenge(folder: Path, endpoint: str) -> dict:
    with _LOCK:
        _read(folder)  # Decline if prior grants cannot be read safely.
        value = f"{secrets.randbelow(10**8):08d}"
        identifier = secrets.token_hex(12)
        _pending[folder] = {"id": identifier, "code": value, "until": time.monotonic() + CODE_SECONDS,
                            "tries": CODE_ATTEMPTS, "endpoint": endpoint}
        return {"code": value, "id": identifier, "ttl_seconds": CODE_SECONDS}


def cancel(folder: Path, identifier: str) -> dict:
    with _LOCK:
        if _pending.get(folder, {}).get("id") == identifier:
            _pending.pop(folder)
        return {"ok": True}


def confirm(folder: Path, origin: str, code: str, browser: str, endpoint: str, previous: str = "") -> dict:
    with _LOCK:
        pending = _pending.get(folder)
        if not pending or pending["until"] <= time.monotonic():
            _pending.pop(folder, None)
            raise HTTPException(409, detail={"code": "pairing_expired", "message": "配对码已失效，请在工作台重新生成。"})
        if pending["endpoint"] != endpoint or not EXTENSION_ORIGIN.fullmatch(origin):
            raise HTTPException(403, "Browser extension required")
        if not re.fullmatch(r"[0-9]{8}", code) or not hmac.compare_digest(code, pending["code"]):
            pending["tries"] -= 1
            if pending["tries"] <= 0:
                _pending.pop(folder)
                raise HTTPException(429, detail={"code": "pairing_attempts", "message": "请在工作台生成新的配对码。"})
            raise HTTPException(403, detail={"code": "pairing_invalid", "message": "配对码不正确，请核对后重试。"})
        _pending.pop(folder)
        rows = _read(folder)
        existing = _find(rows, origin, previous, endpoint)
        if existing:
            rows.remove(existing)
        if len(rows) >= MAX_GRANTS:
            raise HTTPException(409, detail={"code": "pairing_limit", "message": "请先在工作台断开不再使用的浏览器。"})
        now = int(time.time())
        token = secrets.token_urlsafe(32)
        grant = {"id": existing["id"] if existing else secrets.token_hex(12), "origin": origin,
                 "browser": "Edge" if browser == "Edge" else "Chrome", "digest": _digest(token), "endpoint": endpoint,
                 "created_at": now, "expires_at": now + GRANT_SECONDS}
        _write(folder, [*rows, grant])
        _recent[folder] = (pending["id"], grant["id"], pending["until"])
        return {"id": grant["id"], "token": token, "expires_at": grant["expires_at"]}


def clients(folder: Path, identifier: str = "") -> dict:
    with _LOCK:
        rows = _read(folder)
        pending = _pending.get(folder)
        active = bool(pending and pending["id"] == identifier and pending["until"] > time.monotonic())
        result = {"clients": [_public(row) for row in rows], "active": active}
        last = _recent.get(folder)
        if last and last[0] == identifier and last[2] > time.monotonic():
            result["confirmed"] = last[1]
        return result


def revoke(folder: Path, identifier: str) -> dict:
    with _LOCK:
        rows = _read(folder)
        remaining = [row for row in rows if row["id"] != identifier]
        if len(remaining) != len(rows):
            _write(folder, remaining)
            _heartbeats.pop((folder, identifier), None)
        return {"ok": True, "clients": [_public(row) for row in remaining]}


def heartbeat(folder: Path, grant: dict, version: str, protocol: int) -> None:
    with _LOCK:
        _heartbeats[(folder, grant["id"])] = (time.monotonic(), version, protocol, grant["expires_at"])


def last_heartbeat(folder: Path, ttl: int) -> tuple[float, str, int]:
    with _LOCK:
        for key, (stamp, _, _, expiry) in tuple(_heartbeats.items()):
            if expiry <= time.time() or time.monotonic() - stamp > ttl:
                _heartbeats.pop(key)
        return max((item[:3] for key, item in _heartbeats.items() if key[0] == folder), default=(0.0, "", 0))


def scoped_handoff(grant: dict, handoff_id: str) -> str:
    """A grant can reopen its own handed-off tasks, without exposing its bearer."""
    return "lnp-" + grant["id"] + "-" + _digest(handoff_id or secrets.token_hex(16))


def owns(grant: dict, task) -> bool:
    return bool(task.handoff_id and task.handoff_id.startswith("lnp-" + grant["id"] + "-"))
