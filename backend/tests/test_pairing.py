"""Synthetic loopback clients exercise the same public API as Edge, the workspace and scripts."""
from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import extension_pairing as grants
from app import main
from app.routers.events import _paired_stream


LOCAL = "http://127.0.0.1:8765"
DESK = {"Origin": LOCAL, "Sec-Fetch-Site": "same-origin", "X-LearnNote-Workspace": "pairing"}
A = "chrome-extension://" + "a" * 32
B = "chrome-extension://" + "b" * 32
WRITES = "/api/media/preflight-current-page"
SAMPLE = {"page_url": "https://course.example.com/lesson", "probe_limit": 0, "resources": []}


def auth(token, origin=A):
    return {"Origin": origin, "X-LearnNote-Pairing": token}


class ExtensionPairingTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for name, value in (("DATA_DIR", self.folder), ("PUBLIC_DEPLOYMENT", False), ("PUBLIC_ORIGIN", ""),
                            ("LOCAL_BRIDGE_ORIGIN", "")):
            stack.enter_context(patch.object(main, name, value))
        for name in ("_heartbeats", "_pending"):
            stack.enter_context(patch.object(grants, name, {}))
        self.client = TestClient(main.app, base_url=LOCAL, client=("127.0.0.1", 45001))

    def desk(self, path, body=None):
        return self.client.post("/api/pairing/" + path, headers=DESK, json=body or {})

    def code(self):
        response = self.desk("challenge")
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        value = response.json()
        self.assertRegex(value["code"], r"^[0-9]{8}$")
        self.assertEqual(value["ttl_seconds"], 120)
        self.assertNotIn("token", value)
        return value

    def confirm(self, code, origin=A, token=""):
        return self.client.post("/api/pairing/confirm", headers=auth(token, origin), json={"code": code, "browser": "Edge"})

    def pair(self, origin=A, token=""):
        response = self.confirm(self.code()["code"], origin, token)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        return response.json()

    def test_issue_retired_and_no_unattended_grant(self):
        for headers in ({}, {"Origin": LOCAL}, {"Origin": A}, {"Origin": "http://localhost:8765"}):
            response = self.client.get("/api/pairing/issue", headers=headers)
            self.assertIn(response.status_code, (403, 410))
            self.assertNotIn("token", response.text)
        for headers in ({}, {"Origin": LOCAL}, {"Origin": A}, {**DESK, "Origin": A},
                        {**DESK, "Origin": "http://127.0.0.1:5678"}, {**DESK, "Sec-Fetch-Site": "same-site"}):
            for action in ("challenge", "clients", "revoke", "cancel"):
                response = self.client.post("/api/pairing/" + action, headers=headers, json={})
                self.assertEqual(response.status_code, 403, (headers, action, response.text))
        issued = self.code()
        for origin in (LOCAL, "chrome-extension://not-a-real-id", "moz-extension://abcdef", "null"):
            self.assertIn(self.confirm(issued["code"], origin).status_code, (401, 403))
        self.assertEqual(self.desk("clients", {"id": issued["id"]}).json(), {"clients": [], "active": True})
        self.assertEqual(self.desk("cancel", {"id": issued["id"]}).status_code, 200)
        self.assertEqual(self.confirm(issued["code"]).status_code, 409)

    def test_code_single_use_expiry_attempt_budget_and_rotation(self):
        previous, current = self.code(), self.code()
        self.desk("cancel", {"id": previous["id"]})
        self.assertTrue(self.desk("clients", {"id": current["id"]}).json()["active"])
        with patch.object(grants.time, "monotonic", return_value=grants._pending[self.folder]["until"]):
            self.assertEqual(self.confirm(current["code"]).status_code, 409)
        current = self.code()
        bad = "11111111" if current["code"] != "11111111" else "22222222"
        for i in range(5):
            failure = self.confirm(bad)
            self.assertEqual(failure.status_code, 403 if i < 4 else 429)
            self.assertNotIn(bad, failure.text)
        self.assertEqual(self.confirm(current["code"]).status_code, 409)
        code = self.code()["code"]

        def redeem():
            try:
                grants.confirm(self.folder, A, code, "Chrome", LOCAL)
                return 200
            except HTTPException as exc:
                return exc.status_code
        with ThreadPoolExecutor(4) as pool:
            results = [f.result() for f in [pool.submit(redeem) for _ in range(4)]]
        self.assertEqual(sorted(results), [200, 409, 409, 409])
        self.assertEqual(len(self.desk("clients").json()["clients"]), 1)

    def test_independent_clients_token_hash_survives_restart_and_revoke(self):
        first, second, other = self.pair(), self.pair(), self.pair(B)
        records = self.desk("clients").json()["clients"]
        self.assertEqual(len(records), 3)
        saved = (self.folder / grants.STORE).read_text(encoding="utf-8")
        self.assertNotIn("digest", json.dumps(records))
        self.assertNotIn("token", saved)
        for item in (first, second, other):
            self.assertNotIn(item["token"], saved)
            self.assertNotIn(item["token"], json.dumps(records))
        with patch.object(grants, "_pending", {}), patch.object(grants, "_heartbeats", {}):
            updated = self.pair(A, first["token"])
            self.assertEqual(updated["id"], first["id"])
            self.assertNotEqual(first["token"], updated["token"])
            self.assertIsNone(grants.authorize(self.folder, A, first["token"], LOCAL))
            self.assertIsNone(grants.authorize(self.folder, B, updated["token"], LOCAL))
            self.assertEqual(self.client.post(WRITES, headers=auth(updated["token"]), json=SAMPLE).status_code, 200)
            self.assertEqual(self.client.post(WRITES, headers=auth(other["token"], A), json=SAMPLE).status_code, 401)
            for item, source in ((updated, A), (other, B)):
                self.assertEqual(self.client.post("/api/extension/heartbeat", headers=auth(item["token"], source),
                                                  json={"extension_version":"1.2.3","protocol_version":1}).status_code, 200)
            self.desk("revoke", {"id": updated["id"]})
            self.assertEqual(self.client.post(WRITES, headers=auth(updated["token"]), json=SAMPLE).status_code, 401)
            self.assertIsNotNone(grants.authorize(self.folder, A, second["token"], LOCAL))
            self.assertTrue(self.client.get("/health").json()["extension_connected"])
            self.desk("revoke", {"id": other["id"]})
            self.assertFalse(self.client.get("/health").json()["extension_connected"])
            with patch.object(grants.time, "time", return_value=second["expires_at"]):
                self.assertIsNone(grants.authorize(self.folder, A, second["token"], LOCAL))

    def test_no_foreign_page_access_even_on_local_aliases_or_spoofed_forwarding(self):
        bad = ("http://127.0.0.1:9999", "http://localhost:8765", "https://127.0.0.1:8765",
               "https://outside.example", "null", LOCAL + "/path", LOCAL + "@elsewhere.invalid")
        for origin in bad:
            headers = {"Origin": origin, "X-Forwarded-Host": origin.split("//")[-1], "X-Forwarded-Proto": origin.split(":")[0]}
            for method, path in [("GET", "/api/preferences"), ("POST", WRITES), ("OPTIONS", WRITES)]:
                response = self.client.request(method, path, headers=headers, json=SAMPLE)
                self.assertEqual(response.status_code, 403, (origin, method))
                self.assertNotIn("access-control-allow-origin", response.headers)
        for headers in ({"Sec-Fetch-Site": "same-site"}, {"Sec-Fetch-Site": "none", "Sec-Fetch-Mode":"cors"},
                        {"Sec-Fetch-Site":"cross-site"}, {"Origin": LOCAL, "Sec-Fetch-Site":"cross-site"},
                        {"Host": "outside.example", "Origin":"http://outside.example"},
                        [("Origin", LOCAL), ("Origin", "https://outside.example")]):
            self.assertEqual(self.client.get("/api/preferences", headers=headers).status_code, 403)
        self.assertEqual(self.client.post(WRITES, headers={"Origin": LOCAL}, json=SAMPLE).status_code, 200)
        self.assertEqual(self.client.post(WRITES, json=SAMPLE).status_code, 200)

    def test_scoped_extension_cors_reads_and_writes(self):
        preflight = {"Origin": A, "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "X-LearnNote-Pairing, content-type"}
        reply = self.client.options(WRITES, headers=preflight)
        self.assertEqual(reply.status_code, 204)
        self.assertEqual(reply.headers["access-control-allow-origin"], A)
        self.assertNotIn("access-control-allow-credentials", reply.headers)
        self.assertEqual(self.client.options(WRITES, headers={**preflight, "Access-Control-Request-Headers":"authorization"}).status_code, 403)
        self.assertEqual(self.client.options("/api/pairing/challenge", headers=preflight).status_code, 403)
        self.assertEqual(self.client.post(WRITES, headers={"Origin": A}, json=SAMPLE).status_code, 401)
        unpaired = self.client.get("/health", headers={"Origin": A}).json()
        self.assertFalse(unpaired["extension_paired"])
        self.assertNotIn("data_paths", unpaired)
        self.assertNotIn("default_llm_model", unpaired)
        connection = self.pair()
        auth_headers = auth(connection["token"])
        for path in ("/api/model/connection", "/api/update/action", "/api/pairing/challenge", "/api/storage/cleanup"):
            self.assertEqual(self.client.post(path, headers=auth_headers, json={}).status_code, 403)
        chromium_read = {"Sec-Fetch-Site": "none", "Sec-Fetch-Mode": "cors", "X-LearnNote-Extension": A.removeprefix('chrome-extension://'),
                         "X-LearnNote-Pairing": connection["token"]}
        self.assertEqual(self.client.get("/api/tasks", headers=chromium_read).status_code, 403)
        metadata = self.client.get("/health", headers=chromium_read).json()
        self.assertTrue(metadata["extension_paired"])
        self.assertIn("default_llm_model", metadata)
        self.assertNotIn("data_paths", metadata)
        self.assertEqual(self.client.post(WRITES, headers=chromium_read, json=SAMPLE).status_code, 401)
        other = self.pair(B)
        grant = grants.authorize(self.folder, A, connection["token"], LOCAL)
        task = SimpleNamespace(handoff_id=grants.scoped_handoff(grant, "example-01"))
        with patch.object(main, "get_task", return_value=task), patch.object(main, "task_payload", return_value={"audit": {}}):
            path = "/api/tasks/abcd00000001"
            self.assertEqual(self.client.get(path, headers=auth_headers).status_code, 200)
            self.assertEqual(self.client.get(path, headers=auth(other["token"], B)).status_code, 403)
            task.handoff_id = ""
            self.assertEqual(self.client.get(path, headers=auth_headers).status_code, 403)

    def test_grants_and_pending_codes_do_not_cross_loopback_ports(self):
        peer = TestClient(main.app, base_url="http://127.0.0.1:8766", client=("127.0.0.1", 45001))
        pending = self.code()
        response = peer.post("/api/pairing/confirm", headers={"Origin": A}, json={"code": pending["code"]})
        self.assertEqual(response.status_code, 403)
        grant = self.confirm(pending["code"]).json()
        self.assertEqual(peer.post(WRITES, headers=auth(grant["token"]), json=SAMPLE).status_code, 401)
        state = self.client.get("/health", headers=auth(grant["token"])).json()
        self.assertEqual(state["paired_browser"], grant["id"][-6:])
        self.assertEqual(state["extension_pairing"], {"method": "workspace_code", "digits": 8, "ttl_seconds": 120})
        self.assertEqual(self.client.get("/health").json()["extension_pairing"], state["extension_pairing"])
        self.assertEqual(self.client.get("/").headers["x-frame-options"], "SAMEORIGIN")

    def test_undici_native_calls_keep_compatibility_without_widening_browser_writes(self):
        headers = {"Sec-Fetch-Mode": "cors"}
        self.assertEqual(self.client.post(WRITES, headers=headers, json=SAMPLE).status_code, 200)
        for site in ("same-origin", "same-site", "cross-site", "none"):
            self.assertEqual(self.client.post(WRITES, headers={**headers, "Sec-Fetch-Site": site}, json=SAMPLE).status_code, 403)
        self.assertEqual(self.client.post("/api/pairing/challenge", headers=headers, json={}).status_code, 403)

    def test_revocation_stops_existing_event_stream(self):
        async def observe():
            key = self.pair()
            async def source():
                yield "before"
                self.desk("revoke", {"id": key["id"]})
                yield "after"
            check = lambda: grants.authorize(self.folder, A, key["token"], LOCAL)
            return [frame async for frame in _paired_stream(source(), check)]
        self.assertEqual(asyncio.run(observe()), ["before"])

    def test_bad_data_never_yields_a_new_credential_or_replaces_previous_records(self):
        code = self.code()["code"]
        invalid = self.client.post("/api/pairing/confirm", headers={"Origin": A}, json={"code": [code]})
        self.assertEqual(invalid.status_code, 400)
        self.assertNotIn(code, invalid.text)
        large = self.client.post("/api/pairing/confirm", headers={"Origin": A}, json={"code":"0"*2048})
        self.assertEqual(large.status_code, 413)
        (self.folder / grants.STORE).write_text("{", encoding="utf-8")
        self.assertEqual(self.confirm(code).status_code, 503)
        self.assertEqual((self.folder / grants.STORE).read_text(encoding="utf-8"), "{")

    def test_only_explicitly_configured_local_bridge_can_pair_a_non_loopback_peer(self):
        remote = TestClient(main.app, base_url=LOCAL, client=("192.0.2.5", 45001))
        self.assertEqual(remote.post("/api/pairing/challenge", headers=DESK, json={}).status_code, 403)
        with patch.object(main, "LOCAL_BRIDGE_ORIGIN", LOCAL):
            self.assertEqual(remote.post("/api/pairing/challenge", headers=DESK, json={}).status_code, 200)
            self.assertEqual(remote.post("/api/pairing/challenge", headers={**DESK, "Host":"127.0.0.1:8766"}, json={}).status_code, 403)
        with patch.object(main, "PUBLIC_DEPLOYMENT", True):
            self.assertEqual(self.desk("challenge").status_code, 403)
            self.assertEqual(self.client.get("/health", headers={"Origin": A}).status_code, 403)
            self.assertNotIn("data_paths", self.client.get("/health").json())


if __name__ == "__main__":
    unittest.main()
