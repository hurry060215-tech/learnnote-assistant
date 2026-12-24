"""Verify distribution help, legal files and the scoped upgrade inventory on disposable trees."""
import importlib.util
import json
from pathlib import Path
import re
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("release_docs", ROOT / "scripts/prepare-release-docs.py")
docs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(docs)


class ReleaseDocsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.target = self.tmp / "out/LearnNote"
        self.include = self.tmp / "build/learnnote-retired.iss"

    def stage(self, version):
        self.target.mkdir(parents=True)
        (self.target / "LearnNote.exe").write_bytes(b"fixture")
        notes = self.target / "_internal/web/release-notes.json"
        notes.parent.mkdir(parents=True)
        notes.write_text(json.dumps({"current": version}), encoding="utf-8")

    def test_pdf_probe_reads_the_worker_own_windows_or_macos_resources(self):
        with patch.object(sys, "path", list(sys.path)):
            probe = runpy.run_path(str(ROOT / "scripts/test-installed-pdf.py"))["installed_parser_version"]
        for exe, assets in (("LearnNote.exe", "_internal"),
                            ("LearnNote.app/Contents/MacOS/LearnNote", "LearnNote.app/Contents/Resources")):
            with self.subTest(layout=exe):
                binary = self.target / exe
                binary.parent.mkdir(parents=True, exist_ok=True)
                binary.touch()
                pin = self.target / assets / "backend/requirements.txt"
                pin.parent.mkdir(parents=True)
                with self.assertRaises(FileNotFoundError):
                    probe(binary)
                pin.write_text("pypdf==7.2.0\r\npypdfium2==5.16.0\r\n", encoding="utf-8", newline="")
                self.assertEqual(probe(binary), "7.2.0")
                for content in ("pypdf>=7.2.0", "pypdf==7.2.0\npypdf==7.4.2"):
                    pin.write_text(content, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        probe(binary)

    def test_pdf_parser_pin_matches_release_docs_and_windows_lock(self):
        pin, = re.findall(r"(?m)^pypdf==(\d+\.\d+\.\d+)$",
                          (ROOT / "backend/requirements.txt").read_text(encoding="utf-8"))
        self.assertIn(f"pypdf=={pin}", (ROOT / "backend/requirements.windows-py312.lock.txt")
                      .read_text(encoding="utf-8").splitlines())
        for name in ("THIRD_PARTY_NOTICES.md", "docs/PDF_OCR.md"):
            self.assertIn(f"pypdf {pin}", (ROOT / name).read_text(encoding="utf-8"))

    def test_both_platforms_have_current_links_and_byte_identical_local_notices(self):
        for platform in ("windows", "macos"):
            target = self.tmp / platform / "staging tree"
            extra = target / "third_party/media/codec-source.txt"
            extra.parent.mkdir(parents=True)
            extra.write_text("independently staged", encoding="utf-8")
            with patch.object(docs, "_versions", return_value=("0.2.99", "0.2.98")):
                docs.prepare(target, platform=platform)
            self.assertEqual(extra.read_text(encoding="utf-8"), "independently staged")
            source = (target / "README.md").read_text(encoding="utf-8")
            self.assertTrue(source.startswith("# LearnNote 0.2.99\n"))
            self.assertIn("LearnNote.app" if platform == "macos" else "LearnNote.exe", source.splitlines()[2])
            self.assertIn("/releases/download/v0.2.99/LearnNote-Setup-x64.exe", source)
            self.assertIn("/releases/download/v0.2.99/LearnNote-Browser-Extension-v0.2.98.zip", source)
            self.assertIn("/archive/refs/tags/v0.2.99.zip", source)
            self.assertIn("/blob/v0.2.99/CONTRIBUTING.md", source)
            for name in (*docs.LEGAL, *docs.GUIDES[1:]):
                self.assertEqual((target / name).read_bytes(), (ROOT / name).read_bytes(), name)
            for original in (ROOT / "third_party").rglob("*"):
                if original.is_file():
                    self.assertEqual((target / original.relative_to(ROOT)).read_bytes(), original.read_bytes())
            for name in docs.GUIDES:
                source = (target / name).read_text(encoding="utf-8")
                for url in re.findall(r'(?:\]\(|src(?:set)?=")([^")]+)', source):
                    parts = urlsplit(url)
                    if not parts.scheme and parts.path:
                        self.assertTrue(((target / name).parent / parts.path).exists(), f"{name}: {url}")
            self.assertFalse((target / "extension/store-assets").exists())
            self.assertFalse((target / "extension/STORE_LISTING.md").exists())

    def test_conflicting_notice_does_not_overwrite_build_specific_content(self):
        file = self.target / "third_party/FFMPEG_SOURCE.md"
        file.parent.mkdir(parents=True)
        file.write_bytes(b"source information supplied by this particular build")
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            docs.prepare(self.target)
        self.assertEqual(file.read_bytes(), b"source information supplied by this particular build")

    def test_refuses_live_profiles_and_links(self):
        (self.target / "data").mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "staged"):
            docs.prepare(self.target)
        outside = self.tmp / "other.txt"
        outside.write_bytes(b"private")
        linked = self.tmp / "linked"
        linked.mkdir()
        (linked / "LICENSE").hardlink_to(outside)
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            docs.prepare(linked)
        self.assertEqual(outside.read_bytes(), b"private")

    def test_upgrades_only_include_checked_paths_absent_from_the_new_tree(self):
        self.stage("0.2.26")
        same = "_internal/imageio_ffmpeg/binaries/ffmpeg-win-x86_64-v9.0.2.exe"
        (self.target / same).parent.mkdir(parents=True)
        (self.target / same).write_bytes(b"incoming version")
        with patch.object(docs, "_versions", return_value=("0.2.26", "0.2.26")):
            docs.prepare(self.target, installer_include=self.include)
        code = self.include.read_text(encoding="ascii")
        inventory = json.loads((ROOT / "scripts/retired-install-files.json").read_text(encoding="utf-8"))
        for version, release in inventory["releases"].items():
            self.assertEqual(release["executable"] in code, tuple(map(int, version.split("."))) < (0, 2, 26))
        calls = re.findall(r"RetireKnownFile\('([^']+)', '([a-f0-9]{64})'\);", code)
        expected = {(name.replace("/", "\\"), digest)
                    for name, hashes in inventory["files"].items() if name != same for digest in hashes}
        self.assertEqual(set(calls), expected)
        self.assertIn(r"_internal\web\release-notes.json", code)
        for path, _ in calls:
            self.assertNotIn("..", path)
            self.assertNotIn("*", path)
            self.assertTrue(path.startswith(("_internal\\", "extension\\")))
        self.assertFalse([v for v in ("STORE_LISTING.md", "PERMISSION_JUSTIFICATION.md")
                          if (self.target / "extension" / v).exists()])

    def test_empty_retirements_are_bounded_and_keep_the_incoming_tree(self):
        self.stage("0.2.27")
        retained = self.target / "_internal/markdown_it_py-4.3.0.dist-info"
        retained.mkdir(parents=True)
        (retained / "METADATA").write_text("new version", encoding="ascii")
        docs._installer_include(self.target, self.include, "0.2.27")
        code = self.include.read_text(encoding="ascii")
        inventory = json.loads((ROOT / "scripts/retired-install-files.json").read_text(encoding="utf-8"))
        self.assertIn(inventory["releases"]["0.2.26"]["executable"], code)
        self.assertNotIn(r"RetireKnownFile('_internal\markdown_it_py-4.3.0.dist-info\METADATA'", code)
        self.assertIn(r"RetireKnownFile('_internal\api-ms-win-crt-multibyte-l1-1-0.dll'", code)
        folders = re.findall(r"RetireEmptyDirectory\('([^']+)'\);", code)
        self.assertEqual(len(folders), len(set(folders)))
        self.assertIn(r"_internal\av.libs", folders)
        self.assertIn(r"extension\store-assets", folders)
        self.assertNotIn(r"_internal\markdown_it_py-4.3.0.dist-info", folders)
        self.assertIn(r"_internal\httpx2-2.16.2.dist-info", folders)
        self.assertIn(r"_internal\httpx2-2.16.2.dist-info\licenses", folders)
        self.assertLess(code.rindex("RetireKnownFile("), code.index("RetireEmptyDirectory("))
        for index, folder in enumerate(folders):
            with self.subTest(folder=folder):
                self.assertTrue(folder.startswith(("_internal\\", "extension\\store-assets")))
                self.assertNotIn(r"_internal\cv2", folder)
                self.assertNotIn("*", folder)
                self.assertNotIn("..", folder)
                self.assertFalse(any(folder.startswith(parent + "\\") for parent in folders[:index]))
                self.assertFalse((self.target / folder.replace("\\", "/")).exists())

    def test_retirement_metadata_is_not_a_wildcard_for_other_installed_files(self):
        for path in ("_internal/httpx2-2.18.1.dist-info/METADATA",
                     "_internal/httpx2-2.16.2.dist-info/private.txt",
                     "_internal/httpx2-2.16.2.dist-info/licenses/README",
                     "_internal/api-ms-win-crt-other.dll", "data/my-note.md"):
            self.assertIsNone(docs.RETIRED_PATH.fullmatch(path), path)

    def test_same_version_and_downgrade_are_ineligible(self):
        self.stage("0.2.24")
        docs._installer_include(self.target, self.include, "0.2.24")
        code = self.include.read_text(encoding="ascii")
        versions = json.loads((ROOT / "scripts/retired-install-files.json").read_text(encoding="utf-8"))["releases"]
        self.assertIn(versions["0.2.23"]["executable"], code)
        self.assertNotIn(versions["0.2.24"]["executable"], code)
        self.assertNotIn(versions["0.2.25"]["executable"], code)
        self.assertNotIn(versions["0.2.26"]["executable"], code)

    def test_installer_has_a_single_staged_tree_and_no_recursive_deletion(self):
        source = (ROOT / "scripts/learnnote-installer.iss").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r'(?m)^Source: "([^"]+)"', source), [r"..\dist\LearnNote\*"])
        self.assertIn(r'Excludes: "\data\*"', source)
        self.assertNotIn(r'Excludes: "data\*"', source)
        for forbidden in ("[InstallDelete]", "filesandordirs", "DelTree("):
            self.assertNotIn(forbidden, source)
        for guard in ("GetSHA256OfFile", "GetFileAttributesW", "$400", "if CurStep = ssInstall",
                      "KnownEarlierRelease", "if (CurStep = ssDone) and VerifiedUpgrade", "not MatchesKnownFile"):
            self.assertIn(guard, source)
        self.assertEqual(source.count("DeleteFile("), 1)
        self.assertEqual(source.count("RemoveDir("), 1)
        self.assertIn("if PlainLocalPath(Path, True) then", source)


if __name__ == "__main__":
    unittest.main()
