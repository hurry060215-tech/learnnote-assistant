"""Check offline update preferences with real files, never an external release request."""

from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import update_service as updates
from app.routers import system


class UpdatePreferenceRecoveryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.enterContext(patch.object(updates, "DATA_DIR", self.root))
        (self.root / "config").mkdir()
        self.request = self.enterContext(patch.object(updates.requests, "get", side_effect=AssertionError("network")))

    def test_malformed_preferences_do_not_enable_automatic_network_or_downloads(self):
        path = self.root / "config/update-preferences.json"
        for invalid in ("[]", "{", "null", '{"auto_check":"false","auto_download":"true","last_checked_at":"bad"}'):
            with self.subTest(invalid=invalid):
                path.write_text(invalid, encoding="utf8")
                prefs = updates.status()["preferences"]
                self.assertEqual(prefs, {"auto_check": False, "auto_download": False, "last_checked_at": 0})
                self.assertEqual(path.read_text(encoding="utf8"), invalid)
                self.request.assert_not_called()

    def test_unreadable_release_cache_never_prevents_opening_offline(self):
        updates.save_preferences({"auto_check": False})
        path = self.root / "config/release-cache.json"
        for payload in ([1], {"release": [], "checked_at": 0}, {"release": None, "checked_at": 0},
                        {"release": {"tag_name": "v9.0.0", "html_url": updates.RELEASE_PAGE}, "checked_at": "NaN"}):
            with self.subTest(payload=payload):
                path.write_text(json.dumps(payload), encoding="utf8")
                self.assertIsNone(updates.status()["latest"])
                self.request.assert_not_called()

    def test_finishing_a_check_preserves_a_user_preference_changed_while_waiting(self):
        updates.save_preferences({"auto_check": True, "auto_download": True})

        def pending(*, force):
            self.assertTrue(force)
            updates.save_preferences({"auto_check": False, "auto_download": False})
            return {"checked_at": 1234, "version": "9.9.9", "client": {}, "extension": {"available": False}}

        with patch.object(updates, "fetch_latest_release", side_effect=pending):
            result = updates.status(force=True)
        expected = {"auto_check": False, "auto_download": False, "last_checked_at": 1234}
        self.assertEqual(result["preferences"], expected)
        self.assertEqual(updates.get_preferences(), expected)

    def test_partial_checkbox_write_preserves_other_values_and_the_check_time(self):
        updates.save_preferences({"auto_check": False, "auto_download": True, "last_checked_at": 4822})
        app = FastAPI()
        app.include_router(system.system_router)
        with TestClient(app, base_url="http://127.0.0.1") as client:
            response = client.put("/api/update/preferences", json={"auto_download": False})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["preferences"], {"auto_check": False, "auto_download": False, "last_checked_at": 4822})

    def test_unwritable_connection_metadata_does_not_break_the_update_page(self):
        updates.save_preferences({"auto_check": False})
        with patch.object(updates, "fetch_latest_release", side_effect=OSError("fixture storage unavailable")):
            result = updates.status(force=True)
        self.assertFalse(result["ok"])
        self.assertIn("保存", result["error"])
        self.assertFalse(result["preferences"]["auto_check"])
