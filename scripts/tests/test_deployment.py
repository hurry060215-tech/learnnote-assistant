from __future__ import annotations

import subprocess
import sys
import os
import json
import re
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread


ROOT = Path(__file__).resolve().parents[2]


class DeploymentContractTests(unittest.TestCase):
    def test_image_probe_checks_the_configured_service_even_with_python_optimization(self) -> None:
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        healthcheck = dockerfile.split("HEALTHCHECK ", 1)[1].splitlines()[1].strip()
        executable, flag, code = json.loads(healthcheck.removeprefix("CMD "))
        self.assertEqual((executable, flag), ("python", "-c"))
        seen = []
        response = {"ok": True, "service": "learnnote"}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps(response).encode("utf-8"))

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            worker = Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                env = {**os.environ, "PORT": str(server.server_port), "NO_PROXY": "127.0.0.1", "PYTHONOPTIMIZE": "1"}
                for ok, service, expected in ((True, "learnnote", 0), (False, "learnnote", 1), (True, "other", 1)):
                    response.update(ok=ok, service=service)
                    result = subprocess.run([sys.executable, flag, code], env=env, capture_output=True, timeout=10)
                    self.assertEqual(result.returncode, expected, result.stderr)
            finally:
                server.shutdown()
                worker.join()
        self.assertEqual(seen, ["/health"] * 3)

    def test_compose_uses_the_checked_image_probe(self) -> None:
        for name in ("compose.yaml", "compose.local.yaml"):
            with self.subTest(name=name):
                compose = (ROOT / name).read_text(encoding="utf-8")
                self.assertIn("healthcheck:", compose)
                self.assertNotRegex(compose, r"(?m)^\s+(test|disable):")

    def test_container_runs_as_non_root_with_persistent_data_and_healthcheck(self) -> None:
        dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        compose = (ROOT / "compose.yaml").read_text(encoding="utf-8")

        self.assertIn("USER learnnote", dockerfile)
        self.assertIn('VOLUME ["/app/data"]', dockerfile)
        self.assertIn("HEALTHCHECK", dockerfile)
        self.assertIn("LEARNNOTE_DEPLOYMENT_MODE=server", dockerfile)
        self.assertIn("learnnote-data:/app/data", compose)
        self.assertIn("LEARNNOTE_PUBLIC_PASSWORD", compose)
        self.assertIn("restart: unless-stopped", compose)

    def test_local_container_is_loopback_only_and_reuses_or_accepts_a_data_path(self) -> None:
        compose = (ROOT / "compose.local.yaml").read_text(encoding="utf-8")
        launcher = (ROOT / "scripts" / "start-docker-local.ps1").read_text(encoding="utf-8")

        self.assertIn('127.0.0.1:${LEARNNOTE_PORT:-8876}:8765', compose)
        self.assertIn("LEARNNOTE_DEPLOYMENT_MODE: local", compose)
        self.assertIn("${LEARNNOTE_DATA_PATH:?", compose)
        self.assertNotIn("LEARNNOTE_PUBLIC_PASSWORD", compose)
        self.assertIn('D:\\LearnNote\\docker-data', launcher)
        self.assertIn('$DataPath = $env:LEARNNOTE_DATA_PATH', launcher)
        self.assertIn("Test-Path -LiteralPath $legacyDataPath", launcher)
        self.assertNotIn("$resolvedDataPath.StartsWith", launcher)

    def test_public_mode_refuses_short_or_missing_password(self) -> None:
        code = "import app.config"
        env = {
            **os.environ,
            "PYTHONPATH": str(ROOT / "backend"),
            "LEARNNOTE_DEPLOYMENT_MODE": "server",
            "LEARNNOTE_PUBLIC_PASSWORD": "short",
        }
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
        )

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("at least 12 characters", result.stderr)

    def test_container_workflow_publishes_ghcr_image(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "container.yml").read_text(encoding="utf-8")

        self.assertIn("packages: write", workflow)
        self.assertIn("docker/build-push-action", workflow)
        self.assertIn("ghcr.io/${{ github.repository }}", workflow)
        self.assertIn('tags: ["v*"]', workflow)
        self.assertIn("type=semver,pattern={{version}}", workflow)

    def test_public_release_versions_stay_aligned(self) -> None:
        manifest_version = json.loads((ROOT / "extension" / "manifest.json").read_text(encoding="utf-8"))["version"]
        backend_source = (ROOT / "backend" / "app" / "__init__.py").read_text(encoding="utf-8")
        installer_source = (ROOT / "scripts" / "learnnote-installer.iss").read_text(encoding="utf-8")
        site_source = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
        compose_source = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        local_compose_source = (ROOT / "compose.local.yaml").read_text(encoding="utf-8")
        release_notes = json.loads((ROOT / "web" / "release-notes.json").read_text(encoding="utf-8"))
        backend_version = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', backend_source)
        installer_version = re.search(r'#define MyAppVersion\s+"([^"]+)"', installer_source)

        self.assertIsNotNone(backend_version)
        self.assertIsNotNone(installer_version)
        self.assertEqual(release_notes["component_versions"]["extension"], manifest_version)
        client_version = backend_version.group(1)
        self.assertEqual(release_notes["component_versions"]["client"], client_version)
        self.assertEqual(client_version, installer_version.group(1))
        self.assertIn("https://github.com/hurry060215-tech/learnnote-assistant", site_source)
        # The public site keeps the last published downloads while source versions advance.
        published = re.search(r'/releases/tag/(v[0-9]+\.[0-9]+\.[0-9]+)"', site_source)
        self.assertIsNotNone(published)
        public_tag = published.group(1)
        self.assertIn(f"/releases/download/{public_tag}/LearnNote-Setup-x64.exe", site_source)
        self.assertRegex(site_source, rf"/releases/download/{re.escape(public_tag)}/LearnNote-Browser-Extension-v[0-9.]+\.zip")
        self.assertIn(f"/archive/refs/tags/{public_tag}.zip", site_source)
        self.assertIn(f"${{LEARNNOTE_IMAGE_TAG:-{client_version}}}", compose_source)
        self.assertIn(f"${{LEARNNOTE_IMAGE_TAG:-{client_version}}}", local_compose_source)
        self.assertEqual(client_version, release_notes["current"])
        self.assertIn(client_version, {item["version"] for item in release_notes["releases"]})

    def test_real_extension_smoke_tracks_the_current_sidepanel_contract(self) -> None:
        sidepanel = (ROOT / "extension" / "sidepanel.html").read_text(encoding="utf-8")
        smoke = (ROOT / "scripts" / "e2e-extension-smoke.py").read_text(encoding="utf-8")
        self.assertIn("armCaptureForTab", smoke)
        self.assertIn('url: "about:blank"', smoke)

        self.assertIn('id="sendButton"', sidepanel)
        self.assertIn('id="connectionCard"', sidepanel)
        self.assertIn('querySelector("#sendButton")', smoke)
        self.assertIn('querySelector("#connectionCard")', smoke)
        self.assertNotIn('querySelector("#summarizeButton")', smoke)
        self.assertNotIn('querySelector("#backendStatus")', smoke)

    def test_release_workflow_smoke_tests_installer_and_supports_signing(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "desktop-release.yml").read_text(encoding="utf-8")
        smoke = (ROOT / "scripts" / "test-release-installer.ps1").read_text(encoding="utf-8")

        self.assertIn("test-release-installer.ps1", workflow)
        self.assertIn("WINDOWS_SIGNING_CERT_BASE64", workflow)
        self.assertIn("signtool sign /fd SHA256", workflow)
        self.assertIn("dist/LearnNote/LearnNote.exe", workflow)
        self.assertIn("signtool verify", workflow)
        self.assertIn("test-upgrade-installer.ps1", workflow)
        self.assertIn("scripts/prepare-release-docs.py dist/LearnNote", workflow)
        self.assertIn("--installer-include build/learnnote-retired.iss", workflow)
        self.assertLess(workflow.index("scripts/prepare-release-docs.py"), workflow.index("scripts/audit-release-tree.py"))
        self.assertIn('./scripts/publish-release.ps1 -Tag "$env:RELEASE_TAG"', workflow)
        publisher = (ROOT / "scripts/publish-release.ps1").read_text(encoding="utf-8")
        self.assertIn("--draft --verify-tag", publisher)
        self.assertIn("--draft=false", publisher)
        self.assertLess(publisher.index("Remote asset mismatch"), publisher.index("--draft=false"))
        self.assertIn("--verify-tag", publisher)
        self.assertNotIn("softprops/action-gh-release", workflow)
        self.assertIn("LearnNote.exe", smoke)
        self.assertIn("unins000.exe", smoke)
        self.assertIn("user-data-must-survive.txt", smoke)
        self.assertIn("_internal\\web\\release-notes.json", smoke)
        self.assertIn("Installed extension does not match the declared component version", smoke)
        self.assertIn("D:\\LearnNoteReleaseSmoke", smoke)

    def test_macos_preview_workflow_has_unsigned_safe_fallback_and_optional_notarization(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "macos-release.yml").read_text(encoding="utf-8")
        spec = (ROOT / "LearnNote.macos.spec").read_text(encoding="utf-8")
        self.assertIn("runs-on: macos-latest", workflow)
        self.assertIn("LearnNote.macos.spec", workflow)
        self.assertIn("LearnNote-macOS-unsigned.zip", workflow)
        self.assertIn("xcrun notarytool submit", workflow)
        self.assertIn("codesign --verify", workflow)
        self.assertIn("APPLE_CERTIFICATE_BASE64", workflow)
        self.assertIn('name="LearnNote.app"', spec)
        self.assertIn("optional_package in", spec)

    def test_container_workflow_builds_documented_amd64_and_arm64_images(self) -> None:
        workflow = (ROOT / ".github" / "workflows" / "container.yml").read_text(encoding="utf-8")
        self.assertIn("platforms: linux/amd64,linux/arm64", workflow)


if __name__ == "__main__":
    unittest.main()
