"""The explicit browser grant must fit the updater-safe extension bundle."""
import importlib.util
import json
from pathlib import Path
import re
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1]
ROOT = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("browser_pairing_architecture", SCRIPTS / "check-architecture.py")
architecture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(architecture)


class BrowserPairingContracts(unittest.TestCase):
    def test_only_the_explicit_pairing_function_has_a_separate_panel_budget(self):
        source = (ROOT / "extension/sidepanel.js").read_text(encoding="utf-8")
        count = architecture.panel_pairing_lines(source)
        self.assertGreater(count, 0)
        self.assertLessEqual(count, architecture.PAIRING_CONTROLLER_LIMIT)
        self.assertEqual(architecture.MODULE_SIZE_LIMITS["extension/sidepanel.js"], 1523)
        self.assertLessEqual(len(source.splitlines()) - count, 1523)
        self.assertEqual(architecture.panel_pairing_lines(source + "\nconst other = 42;\n"), count)
        self.assertEqual(architecture.panel_pairing_lines(source + "\nfunction createPanelPairing() {}\n"), 0)
        self.assertEqual(architecture.panel_pairing_lines("/* function createPanelPairing(){ } */"), 0)
        self.assertEqual(architecture.panel_pairing_lines(
            "function createPanelPairing() {\n const text='}'; // }\n if(text){ return {text}; }\n}\n"), 4)
        self.assertGreater(architecture.panel_pairing_lines(source.replace(
            "function createPanelPairing() {", "function createPanelPairing() {"+ "\n" * 200)),
            architecture.PAIRING_CONTROLLER_LIMIT)

    def test_manifest_and_permissions_match_the_store_explanation(self):
        manifest = json.loads((ROOT / "extension/manifest.json").read_text(encoding="utf-8"))
        rationale = (ROOT / "extension/PERMISSION_JUSTIFICATION.md").read_text(encoding="utf-8")
        self.assertEqual(set(manifest["host_permissions"]), {"http://127.0.0.1/*", "http://localhost/*"})
        self.assertEqual(set(manifest["optional_host_permissions"]), {"https://*/*", "http://*/*"})
        self.assertNotIn("<all_urls>", rationale)
        self.assertFalse(manifest.get("content_scripts"))
        for permission in manifest["permissions"] + manifest["host_permissions"] + manifest["optional_host_permissions"]:
            self.assertIn("`" + permission + "`", rationale)
        for document in ("extension/STORE_LISTING.md", "extension/PERMISSION_JUSTIFICATION.md", "docs/BROWSER_PAIRING.md"):
            path = ROOT / document
            for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
                if not target.startswith("https://"):
                    self.assertTrue((path.parent / target.split("#")[0]).is_file(), (document, target))

    def test_local_and_public_launchers_do_not_trust_unsolicited_forwarding_headers(self):
        for launcher in ("Dockerfile", "start-backend.ps1", "scripts/start-macos.sh", "scripts/start-public-preview.ps1"):
            text = (ROOT / launcher).read_text(encoding="utf-8")
            self.assertIn("--no-proxy-headers", text)
            self.assertNotIn("--forwarded-allow-ips", text)
        self.assertIn("proxy_headers=False", (ROOT / "desktop/main.py").read_text(encoding="utf-8"))
        public = (ROOT / "compose.yaml").read_text(encoding="utf-8")
        loopback = (ROOT / "compose.local.yaml").read_text(encoding="utf-8")
        self.assertIn("LEARNNOTE_PUBLIC_ORIGIN:", public)
        self.assertNotIn("LEARNNOTE_LOCAL_BRIDGE_ORIGIN:", public)
        self.assertIn('LEARNNOTE_LOCAL_BRIDGE_ORIGIN: "http://127.0.0.1:${LEARNNOTE_PORT:-8876}"', loopback)
