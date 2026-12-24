from __future__ import annotations

import importlib.util
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "audit-real-site.py"


def load_module():
    spec = importlib.util.spec_from_file_location("audit_real_site", SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load {SCRIPT}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


audit_real_site = load_module()


def context(resources=None, *, cookies=0, cookie_domains=None, page=None):
    return {
        "page": page or {"title": "Course", "active_video": {}, "drm_detected": False},
        "resources": resources or [],
        "captured_count": len(resources or []),
        "cookie_count": cookies,
        "cookie_domain_count": len(cookie_domains or []),
        "cookie_domains": cookie_domains or [],
    }


def audit_from_profile(profile):
    return {
        "url": "https://example.test/course",
        "evidence": {"profile": profile},
    }


class PairingBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.root = ROOT / "build" / "isolated-audit-example"
        self.profile = self.root / "temp-profile"
        self.backend = "http://127.0.0.1:19761"
        self.debug_port = 19762
        self.process = Mock()
        self.process.poll.return_value = None
        self.args = SimpleNamespace(profile_dir="", keep_browser=False, interactive_login=False, task_probe=True, preflight=False)
        self.data = {"service":"learnnote", "data_paths":{"paths":{"data":str(self.root)}},
                     "extension_pairing":{"method":"workspace_code"}}
        self.browser_args = [f"--user-data-dir={self.profile}"]
        self.cdp = Mock()
        self.probe = Mock()
        self.probe.call.return_value = {"arguments": self.browser_args}
        self.endpoint = {"webSocketDebuggerUrl":f"ws://127.0.0.1:{self.debug_port}/devtools/browser/fixture"}
        for name, result in (("wait_for_json", self.data), ("debug_json", self.endpoint),
                             ("CdpWebSocket", self.probe), ("pair_isolated_extension", None)):
            guard = patch.object(audit_real_site.helpers, name, return_value=result)
            setattr(self, name, guard.start())
            self.addCleanup(guard.stop)

    def pair(self):
        audit_real_site.establish_audit_pairing(
            self.cdp, self.args, backend=self.backend, service=self.process, data_dir=self.root,
            browser=self.process, debug_port=self.debug_port, profile_dir=self.profile,
        )

    def test_automatic_approval_is_only_for_a_new_browser_and_the_matching_temporary_service(self):
        self.pair()
        self.wait_for_json.assert_called_once_with(self.backend + "/health")
        self.probe.call.assert_called_once_with("Browser.getBrowserCommandLine")
        self.probe.close.assert_called_once()
        self.pair_isolated_extension.assert_called_once_with(self.cdp, self.debug_port, self.backend)

    def test_do_not_authorize_a_different_backend_or_browser_or_stopped_process(self):
        self.data["data_paths"]["paths"]["data"] = str(self.root / "unrelated")
        with self.assertRaisesRegex(RuntimeError, "temporary LearnNote"):
            self.pair()
        self.assertFalse(self.debug_json.called)
        self.data["data_paths"]["paths"]["data"] = str(self.root)
        self.process.poll.return_value = 1
        with self.assertRaisesRegex(RuntimeError, "temporary LearnNote"):
            self.pair()
        self.process.poll.return_value = None
        self.browser_args[:] = ["--user-data-dir=" + str(self.profile / "other")]
        with self.assertRaisesRegex(RuntimeError, "temporary browser"):
            self.pair()
        self.endpoint["webSocketDebuggerUrl"] = "ws://outside.invalid:19762/session"
        with self.assertRaisesRegex(RuntimeError, "Unexpected browser"):
            self.pair()
        self.pair_isolated_extension.assert_not_called()

    def test_manual_profile_login_and_keep_browser_never_receive_automatic_approval(self):
        for key in ("profile_dir", "keep_browser"):
            setattr(self.args, key, str(self.profile) if key == "profile_dir" else True)
            with self.assertRaisesRegex(RuntimeError, "manual pairing"):
                self.pair()
            setattr(self.args, key, False)
        self.args.interactive_login = True
        with patch("builtins.input", return_value=""), patch("builtins.print"), \
                patch.object(audit_real_site.helpers, "eval_service_worker", return_value={"ok":False}) as check:
            with self.assertRaisesRegex(RuntimeError, "not been paired"):
                self.pair()
            check.return_value = {"ok":True}
            self.pair()
            self.assertIn("sendBackendHeartbeat", check.call_args.args[1])
        self.assertFalse(self.debug_json.called)
        self.pair_isolated_extension.assert_not_called()

    def test_no_pairing_needed_for_a_read_only_probe(self):
        self.args.task_probe = False
        self.pair()
        self.assertFalse(self.wait_for_json.called)
        self.pair_isolated_extension.assert_not_called()

    def test_busy_requested_port_never_targets_an_existing_service(self):
        self.assertEqual(audit_real_site.DEFAULT_BACKEND_PORT, 0)
        with patch("sys.argv", ["audit-real-site.py", "https://example.com/synthetic",
                                 "--backend-port", "19761", "--debug-port", "19762", "--task-probe"]), \
                patch.object(audit_real_site.helpers, "browser_path", return_value="unused"), \
                patch.object(audit_real_site.helpers, "port_is_open", side_effect=lambda port: port==19761), \
                patch.object(audit_real_site.helpers, "start_process") as start:
            with self.assertRaisesRegex(RuntimeError, "already occupied"):
                audit_real_site.main()
            start.assert_not_called()
        self.pair_isolated_extension.assert_not_called()

    def test_metadata_probe_does_not_load_machine_cookie_or_profile_configuration(self):
        response = SimpleNamespace(returncode=0, stdout="generic\t7\tSample\thttps://example.test/video", stderr="")
        with patch.object(audit_real_site.subprocess, "run", return_value=response) as run:
            result = audit_real_site.run_ytdlp_metadata_probe("https://example.test/video")
        self.assertTrue(result["ready"])
        self.assertIn("--ignore-config", run.call_args.args[0])
        self.assertIn("--no-cache-dir", run.call_args.args[0])

    def test_page_only_task_must_use_authenticated_extension_transport(self):
        with patch.object(audit_real_site.helpers, "eval_service_worker", return_value={"status":401, "error":"denied"}) as execute:
            failed = audit_real_site.start_download_task_probe(self.cdp, self.backend, 17, [], 5, minimal=True)
        self.assertFalse(failed["ready"])
        self.assertEqual(failed["error_code"], "pairing_required")
        expression = execute.call_args.args[1]
        self.assertIn("sendPaired(target, headers", expression)
        self.assertIn('redirect:"error"', expression)
        self.assertNotIn("pairing/issue", expression)
        profile = audit_real_site.signal_profile(context(), None, failed)
        self.assertEqual(profile["readiness"], "task_probe_failed")
        self.assertIn("Pair this browser", profile["next_step"])


class AuditRealSiteSignalProfileTest(unittest.TestCase):
    def test_public_audit_backend_uses_isolated_data_and_no_inherited_key(self):
        output = ROOT / "build" / "site-audit-isolation"
        environment = audit_real_site.isolated_backend_environment(
            output,
            {"LEARNNOTE_DATA_DIR": "D:/private/user-data", "LEARNNOTE_LLM_API_KEY": "sk-private-value"},
        )
        self.assertEqual(Path(environment["LEARNNOTE_DATA_DIR"]), output.resolve())
        self.assertEqual(environment["LEARNNOTE_LLM_API_KEY"], "")
        self.assertEqual(environment["LEARNNOTE_DEPLOYMENT_MODE"], "desktop")

    def test_public_audit_accepts_an_output_dir_outside_repo_data(self):
        source = SCRIPT.read_text(encoding="utf-8")
        wrapper = (ROOT / "scripts" / "audit-real-site.ps1").read_text(encoding="utf-8")
        self.assertIn('parser.add_argument("--output-dir"', source)
        self.assertIn('out_dir = Path(args.output_dir)', source)
        self.assertIn('[string]$OutputDir = ""', wrapper)
        self.assertIn('"--output-dir", $OutputDir', wrapper)

    def test_learning_platform_post_api_without_cookie_needs_auth_context(self):
        profile = audit_real_site.signal_profile(context([
            {
                "url": "https://mooc1.chaoxing.com/ananas/status/play",
                "kind": "video",
                "method": "POST",
                "frame_url": "https://mooc1.chaoxing.com/player.html",
                "request_headers": {
                    "Referer": "https://mooc1.chaoxing.com/course",
                    "Origin": "https://mooc1.chaoxing.com",
                    "X-Requested-With": "XMLHttpRequest",
                },
                "request_body": {
                    "type": "form",
                    "content": "objectid=local-object-001&dtoken=local-dtoken-001",
                },
            }
        ]))

        self.assertEqual(profile["readiness"], "needs_auth_context")
        self.assertEqual(profile["failure_reason"], "auth_required")
        self.assertTrue(profile["learning_platform"]["detected"])
        self.assertTrue(profile["learning_platform"]["ananas"])
        self.assertTrue(profile["learning_platform"]["objectid"])
        self.assertTrue(profile["learning_platform"]["dtoken"])
        self.assertIn("auth_context", profile["missing_steps"])
        self.assertTrue(profile["request_context"]["has_referer"])
        self.assertTrue(profile["request_context"]["has_origin"])
        self.assertTrue(profile["request_context"]["has_x_requested_with"])

    def test_direct_media_with_cookie_and_preflight_is_ready(self):
        profile = audit_real_site.signal_profile(
            context([
                {
                    "url": "https://cdn.example.test/video/master.m3u8",
                    "kind": "hls",
                    "method": "GET",
                    "request_headers": {"Referer": "https://example.test/course"},
                }
            ], cookies=2, cookie_domains=[".example.test"]),
            {"report": {"ready": True, "candidate_count": 1, "probed_count": 1, "downloadable_count": 1}},
        )

        self.assertEqual(profile["readiness"], "ready_to_download")
        self.assertEqual(profile["failure_reason"], "")
        self.assertEqual(profile["missing_steps"], [])
        self.assertTrue(profile["signals"]["direct_media"])
        self.assertTrue(profile["signals"]["manifest"])
        self.assertEqual(profile["auth_context"]["cookie_domain_count"], 1)

    def test_task_probe_can_prove_yt_dlp_page_fallback_ready(self):
        profile = audit_real_site.signal_profile(
            context([], page={"title": "YouTube lesson", "page_url": "https://www.youtube.com/watch?v=demo", "active_video": {}, "drm_detected": False}),
            None,
            {
                "ready": True,
                "task": {
                    "id": "task-ytdlp",
                    "status": "success",
                    "phase": "completed",
                    "mode": "download_only",
                    "source_type": "current_page",
                    "media_path": "D:/Projects/learnnote-assistant/data/tasks/task-ytdlp/media.mp4",
                },
            },
        )

        self.assertEqual(profile["readiness"], "ready_to_download")
        self.assertEqual(profile["failure_reason"], "")
        self.assertNotIn("download_preflight", profile["missing_steps"])
        self.assertTrue(profile["task_probe"]["ready"])
        self.assertEqual(profile["task_probe"]["task_id"], "task-ytdlp")

    def test_ytdlp_probe_is_recorded_separately_from_download_readiness(self):
        profile = audit_real_site.signal_profile(
            context([{"url": "https://cdn.example.test/video.mp4", "kind": "video"}]),
            None,
            {
                "ready": True,
                "task": {
                    "id": "task-generic",
                    "status": "success",
                    "phase": "completed",
                    "mode": "download_only",
                    "source_type": "current_page",
                    "media_path": "D:/Projects/learnnote-assistant/data/tasks/task-generic/media.mp4",
                    "download_attempts": [{"strategy": "direct-file", "status": "success"}],
                },
            },
            {
                "ready": True,
                "extractor": "generic",
                "id": "sample-mp4",
                "title": "Sample MP4",
                "webpage_url": "https://samplelib.com/sample-mp4.html",
            },
        )

        self.assertEqual(profile["readiness"], "ready_to_download")
        self.assertTrue(profile["ytdlp_probe"]["ready"])
        self.assertEqual(profile["ytdlp_probe"]["extractor"], "generic")
        self.assertEqual(profile["task_probe"]["download_strategies"], ["direct-file"])

    def test_task_probe_timeout_is_reported_as_task_failure(self):
        profile = audit_real_site.signal_profile(
            context([], page={"title": "YouTube lesson", "page_url": "https://www.youtube.com/watch?v=demo", "active_video": {}, "drm_detected": False}),
            None,
            {
                "ready": False,
                "task_id": "task-ytdlp-timeout",
                "status": "timeout",
                "error_code": "task_probe_timeout",
                "error_detail": "Timed out waiting for task.",
                "task": {
                    "id": "task-ytdlp-timeout",
                    "status": "running",
                    "phase": "downloading",
                    "mode": "download_only",
                    "source_type": "current_page",
                    "media_path": "",
                },
            },
        )

        self.assertEqual(profile["readiness"], "task_probe_failed")
        self.assertEqual(profile["failure_reason"], "task_probe_timeout")
        self.assertIn("download_task_probe", profile["missing_steps"])
        self.assertIn("longer", profile["next_step"])

    def test_blob_without_manifest_is_structured_failure(self):
        profile = audit_real_site.signal_profile(context(
            page={"title": "Blob player", "active_video": {"src": "blob:https://example.test/abc"}, "drm_detected": False}
        ))

        self.assertEqual(profile["readiness"], "blocked")
        self.assertEqual(profile["failure_reason"], "blob_without_manifest")
        self.assertIn("media_candidate", profile["missing_steps"])
        self.assertIn("local upload", profile["next_step"].lower())

    def test_require_ready_gate_passes_only_downloadable_profile(self):
        ready_profile = audit_real_site.signal_profile(
            context([{"url": "https://cdn.example.test/video.mp4", "kind": "video"}]),
            {"report": {"ready": True, "downloadable_count": 1}},
        )
        blocked_profile = audit_real_site.signal_profile(context(
            page={"title": "Blob player", "active_video": {"src": "blob:https://example.test/abc"}, "drm_detected": False}
        ))

        failures = audit_real_site.audit_gate_failures(
            [audit_from_profile(ready_profile), audit_from_profile(blocked_profile)],
            require_ready=True,
        )

        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["gate"], "require_ready")
        self.assertEqual(failures[0]["readiness"], "blocked")
        self.assertEqual(failures[0]["failure_reason"], "blob_without_manifest")

    def test_learning_profile_gate_reports_missing_signals(self):
        profile = audit_real_site.signal_profile(context([
            {
                "url": "https://mooc1.chaoxing.com/ananas/status/play",
                "kind": "video",
                "method": "POST",
                "request_body": {"type": "form", "content": "objectid=local-object-001"},
            }
        ]))

        failures = audit_real_site.audit_gate_failures(
            [audit_from_profile(profile)],
            learning_required_signals=["ananas", "playurl", "objectid", "dtoken", "iframe", "cookie"],
        )

        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]["gate"], "require_learning_profile")
        self.assertIn("playurl", failures[0]["missing_signals"])
        self.assertIn("dtoken", failures[0]["missing_signals"])
        self.assertIn("iframe", failures[0]["missing_signals"])
        self.assertIn("cookie", failures[0]["missing_signals"])
        self.assertNotIn("ananas", failures[0]["missing_signals"])
        self.assertNotIn("objectid", failures[0]["missing_signals"])
        self.assertTrue(any("playurl" in item for item in failures[0]["next_checks"]))
        self.assertTrue(any("cookie" in item for item in failures[0]["next_checks"]))
        self.assertEqual(profile["learning_platform"]["missing_signals"], ["playurl", "dtoken", "iframe", "cookie"])
        self.assertTrue(any("iframe" in item for item in profile["learning_platform"]["next_checks"]))

    def test_markdown_report_includes_actionable_missing_signal_guidance(self):
        profile = audit_real_site.signal_profile(context([
            {
                "url": "https://mooc1.chaoxing.com/ananas/status/play",
                "kind": "video",
                "method": "POST",
                "request_body": {"type": "form", "content": "objectid=local-object-001"},
            }
        ]))
        audit = {
            "url": "https://example.test/course?token=secret",
            "context": context(),
            "evidence": {
                "profile": profile,
                "stages": [{"label": "auth_context", "ok": False, "detail": "No cookies"}],
                "missing": ["auth_context"],
            },
        }
        failures = audit_real_site.audit_gate_failures(
            [audit],
            learning_required_signals=["ananas", "playurl", "objectid", "dtoken", "iframe", "cookie"],
        )

        report = audit_real_site.markdown_report([audit], "http://127.0.0.1:8765", failures)

        self.assertIn("Learning-platform next checks:", report)
        self.assertIn("playurl:", report)
        self.assertIn("dtoken:", report)
        self.assertIn("cookie:", report)
        self.assertIn("Next check: playurl:", report)
        self.assertNotIn("token=secret", report)

    def test_parse_learning_required_signals_rejects_unknown(self):
        self.assertEqual(
            audit_real_site.parse_learning_required_signals("ananas, cookie"),
            ["ananas", "cookie"],
        )
        with self.assertRaises(ValueError):
            audit_real_site.parse_learning_required_signals("ananas,password")


if __name__ == "__main__":
    unittest.main()
