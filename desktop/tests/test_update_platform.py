"""Offline updater capability contracts; no installers or native UI run."""
import copy
import hashlib
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from desktop import main as desktop


class UpdatePlatformTests(unittest.TestCase):
    def test_invalid_update_receipt_does_not_block_startup_or_touch_the_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config").mkdir()
            receipt = root / "config/client-update-state.json"
            for content in ("[]", "null", "false", '"not-a-receipt"', '{"phase":"ready","version":"2.0.0","path":null}'):
                with self.subTest(content=content):
                    receipt.write_text(content, encoding="utf8")
                    api = desktop.DesktopApi(root)
                    self.assertEqual(api._update_state["phase"], "idle")
                    self.assertEqual(receipt.read_text(encoding="utf8"), content)

    def test_backend_unavailable_does_not_start_an_unsolicited_release_lookup(self):
        with tempfile.TemporaryDirectory() as directory:
            api = desktop.DesktopApi(Path(directory))
            with patch.object(desktop.requests, "get", side_effect=desktop.requests.ConnectionError("unavailable")), \
                    patch.object(api, "check_update", return_value={"ok": False}) as check:
                result = api.update_status(False)
                check.assert_not_called()
                self.assertFalse(result["ok"])
                api.update_status(True)
                check.assert_called_once_with()

    def test_late_cancel_does_not_revive_a_completed_or_failed_worker(self):
        with tempfile.TemporaryDirectory() as directory:
            api = desktop.DesktopApi(Path(directory))
            api._update_thread = api._extension_update_thread = SimpleNamespace(is_alive=lambda: True)
            for phase in ("ready", "failed", "cancelled"):
                api._update_state["phase"] = api._extension_update_state["phase"] = phase
                self.assertEqual(api.cancel_update_download()["phase"], phase)
                self.assertEqual(api.cancel_extension_update_download()["phase"], phase)
            self.assertFalse(api._update_cancel.is_set())
            self.assertFalse(api._extension_update_cancel.is_set())

    def test_moved_or_changed_packages_allow_a_fresh_download_and_never_launch(self):
        for component in ("client", "extension"):
            for missing in (False, True):
                with self.subTest(component=component, missing=missing), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    api = desktop.DesktopApi(root)
                    filename = desktop.WINDOWS_INSTALLER_NAME if component == "client" else "LearnNote-Browser-Extension-v9.8.7.zip"
                    destination = "installers" if component == "client" else "extension-updates"
                    path = root / destination / "v9.8.7" / filename
                    path.parent.mkdir(parents=True)
                    checksum = hashlib.sha256(b"known package").hexdigest()
                    info = dict(phase="ready", path=str(path), version="9.8.7", sha256=checksum, bytes=13)
                    if not missing:
                        path.write_bytes(b"changed")
                    if component == "client":
                        api._remember_download(info)
                        action = api.apply_update
                    else:
                        api._extension_update_state = info
                        action = api.apply_extension_update
                    with patch.object(desktop.sys, "platform", "win32"), patch.object(desktop.sys, "frozen", True, create=True), \
                            patch.object(desktop.requests, "get") as request, patch.object(desktop.subprocess, "Popen") as launch:
                        request.return_value.json.return_value = {"tasks": []}
                        with self.assertRaisesRegex((ValueError, RuntimeError), "重新下载"):
                            action("9.8.7", str(path), checksum)
                        launch.assert_not_called()
                    current = api._update_state if component == "client" else api._extension_update_state
                    self.assertEqual(current["phase"], "failed")
                    self.assertNotIn("path", current)
                    self.assertEqual(desktop.DesktopApi(root)._update_state["phase"], "idle")
                    if not missing:
                        self.assertEqual(path.read_bytes(), b"changed")

    def test_unsupported_actions_fail_before_network_files_threads_or_processes(self):
        for platform in ("darwin", "linux"):
            with self.subTest(platform=platform), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                api = desktop.DesktopApi(root)
                before = dict(api._update_state)
                with patch.object(desktop.sys, "platform", platform), patch.object(desktop.requests, "get") as request, patch.object(desktop.threading, "Thread") as thread, patch.object(desktop.subprocess, "Popen") as process:
                    for method, args in (
                        (api.download_update, ("9.8.7", "ignored", "a" * 64)),
                        (api.start_update_download, ("9.8.7", "ignored", "a" * 64)),
                        (api.apply_update, ("9.8.7", "ignored", "a" * 64)),
                        (api.install_update, ("9.8.7", "ignored")),
                        (api._install_verified_update, ("9.8.7", "ignored")),
                    ):
                        with self.assertRaisesRegex(RuntimeError, "macOS / Linux"):
                            method(*args)
                    request.assert_not_called()
                    thread.assert_not_called()
                    process.assert_not_called()
                self.assertEqual(list(root.iterdir()), [])
                self.assertEqual(api._update_state, before)

    def test_release_information_keeps_manual_guidance_without_windows_asset(self):
        payload = {
            "tag_name": "v9.8.7", "html_url": desktop.GITHUB_RELEASE_BASE + "/tag/v9.8.7",
            "assets": [{"name": desktop.WINDOWS_INSTALLER_NAME, "digest": "sha256:" + "a" * 64,
                        "browser_download_url": desktop.GITHUB_RELEASE_BASE + "/download/v9.8.7/" + desktop.WINDOWS_INSTALLER_NAME}],
        }
        response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: payload)
        for platform in ("darwin", "linux", "win32"):
            with self.subTest(platform=platform), tempfile.TemporaryDirectory() as directory, patch.object(desktop.sys, "platform", platform), patch.object(desktop.requests, "get", return_value=response) as request:
                result = desktop.DesktopApi(Path(directory)).check_update()
                request.assert_called_once()
                self.assertEqual(result["latest_version"], "9.8.7")
                self.assertEqual(result["installable"], platform == "win32")
                self.assertEqual(result["capabilities"]["apply"], platform == "win32")
                if platform != "win32":
                    self.assertEqual(result["installer_url"], "")
                    self.assertEqual(result["installer_sha256"], "")
                    self.assertIn("保留原数据目录", result["capabilities"]["manual_update_message"])

    def test_non_windows_release_page_fallback_never_fetches_executable_checksums(self):
        response = SimpleNamespace(raise_for_status=lambda: None, url=desktop.GITHUB_RELEASE_BASE + "/tag/v9.8.7")
        with tempfile.TemporaryDirectory() as directory, patch.object(desktop.sys, "platform", "darwin"), patch.object(desktop.requests, "get", side_effect=[desktop.requests.ConnectionError("offline API"), response]) as request:
            result = desktop.DesktopApi(Path(directory)).check_update()
        self.assertTrue(result["ok"])
        self.assertEqual(request.call_count, 2)
        self.assertFalse(result["installable"])

    def test_status_restricts_old_backend_and_fallback_without_mutating_metadata(self):
        metadata = {"ok": True, "current": {}, "capabilities": {"download": True, "apply": True, "desktop_controller": True}, "latest": {"version": "9.8.7", "client": {"installable": True, "url": "windows.exe", "sha256": "a" * 64}, "extension": {"available": True, "url": "extension.zip"}}}
        original = copy.deepcopy(metadata)
        response = SimpleNamespace(raise_for_status=lambda: None, json=lambda: copy.deepcopy(metadata))
        for platform in ("linux", "darwin"):
            with self.subTest(platform=platform), tempfile.TemporaryDirectory() as directory, patch.object(desktop.sys, "platform", platform):
                api = desktop.DesktopApi(Path(directory))
                api._update_state = {"phase": "ready", "version": "9.8.7", "path": "copied-windows.exe"}
                with patch.object(desktop.requests, "get", return_value=response):
                    result = api.update_status()
                self.assertFalse(result["capabilities"]["download"])
                self.assertFalse(result["capabilities"]["apply"])
                self.assertFalse(result["latest"]["client"]["installable"])
                self.assertEqual(result["latest"]["extension"], metadata["latest"]["extension"])
                with patch.object(desktop.requests, "get", side_effect=desktop.requests.ConnectionError("offline")), patch.object(api, "check_update", return_value={"ok": True, "latest_version": "9.8.7", "installable": True, "installer_url": "windows.exe"}):
                    fallback = api.update_status(True)
                self.assertFalse(fallback["capabilities"]["apply"])
                self.assertFalse(fallback["latest"]["client"]["installable"])
        self.assertEqual(metadata, original)
