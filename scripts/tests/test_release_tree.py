from __future__ import annotations

import ast
import importlib.util
import re
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "audit-release-tree.py"
SPEC = importlib.util.spec_from_file_location("audit_release_tree", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Cannot load {MODULE_PATH}")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ReleaseTreeAuditTests(unittest.TestCase):
    def populate_extension(self, root: Path) -> None:
        extension = root / "extension"
        extension.mkdir()
        for name in MODULE.REQUIRED_EXTENSION_FILES:
            (extension / name).write_text(name, encoding="utf-8")
        icons = extension / "icons"
        icons.mkdir()
        for name in MODULE.REQUIRED_EXTENSION_ICONS:
            (icons / name).write_bytes(b"png")

    def populate_legal_files(self, root: Path) -> None:
        shutil.copytree(ROOT / MODULE.PDFIUM_LICENSES, root / MODULE.PDFIUM_LICENSES)
        for name in MODULE.REQUIRED_ROOT_FILES:
            (root / name).write_text(name, encoding="utf-8")

    def populate_bundled_files(self, root: Path) -> None:
        for relative in MODULE.REQUIRED_BUNDLED_FILES:
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("{}", encoding="utf-8")

    def test_installed_payload_matches_even_nested_data_and_rejects_user_content(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve() / "fresh"
            root.mkdir()
            portable = root.parent / "portable.zip"
            nested = root / "_internal/cv2/data/__init__.py"
            nested.parent.mkdir(parents=True)
            with zipfile.ZipFile(portable, "w") as archive:
                archive.writestr("LearnNote.exe", b"stub")
                archive.writestr(nested.relative_to(root).as_posix(), b"cv2")
            (root / "LearnNote.exe").write_bytes(b"stub")
            (root / "unins000.exe").write_bytes(b"uninstaller")
            with self.assertRaisesRegex(ValueError, "Missing installed file.*cv2/data"):
                MODULE.verify_installed_payload(root, portable)
            nested.write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "content differs"):
                MODULE.verify_installed_payload(root, portable)
            nested.write_bytes(b"cv2")
            self.assertEqual(MODULE.verify_installed_payload(root, portable), 2)
            (root / "extra.dll").write_bytes(b"extra")
            with self.assertRaisesRegex(ValueError, "Unexpected installed file"):
                MODULE.verify_installed_payload(root, portable)
            (root / "data").mkdir()
            with self.assertRaisesRegex(ValueError, "user profile"):
                MODULE.verify_installed_payload(root, portable)

    def test_clean_runtime_tree_passes(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self.populate_extension(root)
            self.populate_legal_files(root)
            self.populate_bundled_files(root)
            (root / "LearnNote.exe").write_bytes(b"exe")
            self.assertTrue(MODULE.audit_release_tree(root)["passed"])

    def test_extension_allowlist_matches_actual_package_files(self):
        source = (ROOT / "scripts/package-extension.ps1").read_text(encoding="utf-8")
        for text in (source, source.replace("\n", "\r\n")):
            block = re.search(r"\$files = @\((.*?)\)", text, re.S)
            self.assertIsNotNone(block)
            packaged = set(re.findall(r'"([^"\r\n]+)"', block.group(1)))
            self.assertEqual(packaged, MODULE.REQUIRED_EXTENSION_FILES)
            self.assertTrue(all((ROOT / "extension" / name).is_file() for name in packaged))

    def test_missing_community_modules_and_unknown_extension_files_fail(self):
        names = ("community-source.js", "background-community.js", "content-community.js", "sidepanel-community.js")
        for name in names:
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                self.populate_extension(root)
                self.populate_legal_files(root)
                self.populate_bundled_files(root)
                (root / "extension" / name).unlink()
                result = MODULE.audit_release_tree(root)
                self.assertFalse(result["passed"])
                self.assertEqual([name], result["missing_extension"])
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self.populate_extension(root)
            self.populate_legal_files(root)
            self.populate_bundled_files(root)
            (root / "extension/unexpected.js").write_text("", encoding="utf-8")
            result = MODULE.audit_release_tree(root)
            self.assertFalse(result["passed"])
            self.assertEqual(["unexpected.js"], result["unexpected_extension"])

    def test_test_and_cache_files_fail(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self.populate_extension(root)
            self.populate_legal_files(root)
            self.populate_bundled_files(root)
            tests = root / "_internal" / "backend" / "tests"
            tests.mkdir(parents=True)
            (tests / "test_api.py").write_text("", encoding="utf-8")
            result = MODULE.audit_release_tree(root)
            self.assertFalse(result["passed"])
            self.assertEqual(1, len(result["forbidden"]))

    def test_missing_release_notes_or_claim_timeline_fail(self):
        for relative in (Path("_internal/web/release-notes.json"), Path("_internal/web/claim-timeline.js")):
            with self.subTest(required_file=relative), tempfile.TemporaryDirectory() as temp_dir:
                self.assertIn(relative, MODULE.REQUIRED_BUNDLED_FILES)
                root = Path(temp_dir)
                self.populate_extension(root)
                self.populate_legal_files(root)
                self.populate_bundled_files(root)
                (root / relative).unlink()
                result = MODULE.audit_release_tree(root)
                self.assertFalse(result["passed"])
                self.assertEqual([relative.as_posix()], result["missing_bundled"])

    def test_missing_reader_encoding_module_fails(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self.populate_extension(root)
            self.populate_legal_files(root)
            self.populate_bundled_files(root)
            (root / "_internal/web/desk-material-encoding.js").unlink()
            result = MODULE.audit_release_tree(root)
            self.assertFalse(result["passed"])
            self.assertEqual(["_internal/web/desk-material-encoding.js"], result["missing_bundled"])

    def test_missing_study_quiz_module_fails(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self.populate_extension(root)
            self.populate_legal_files(root)
            self.populate_bundled_files(root)
            (root / "_internal/web/study-quiz.js").unlink()
            result = MODULE.audit_release_tree(root)
            self.assertFalse(result["passed"])
            self.assertEqual(["_internal/web/study-quiz.js"], result["missing_bundled"])


    def test_missing_batch_import_modules_fail(self):
        for filename in ("desk-material-batch.js", "material-batch.js"):
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                self.populate_extension(root)
                self.populate_legal_files(root)
                self.populate_bundled_files(root)
                relative = Path("_internal/web") / filename
                (root / relative).unlink()
                result = MODULE.audit_release_tree(root)
                self.assertFalse(result["passed"])
                self.assertEqual([relative.as_posix()], result["missing_bundled"])

    def test_missing_personal_anchor_module_fails(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self.populate_extension(root)
            self.populate_legal_files(root)
            self.populate_bundled_files(root)
            (root / "_internal/web/personal-anchors.js").unlink()
            result = MODULE.audit_release_tree(root)
            self.assertFalse(result["passed"])
            self.assertEqual(["_internal/web/personal-anchors.js"], result["missing_bundled"])

    def test_missing_course_graph_modules_fail(self):
        for filename in ("course-concepts.js", "course-graph-snapshot.js", "task-diagnostic-export.js", "task-diagnostic-export.css"):
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                self.populate_extension(root)
                self.populate_legal_files(root)
                self.populate_bundled_files(root)
                relative = Path("_internal/web") / filename
                (root / relative).unlink()
                result = MODULE.audit_release_tree(root)
                self.assertFalse(result["passed"])
                self.assertEqual([relative.as_posix()], result["missing_bundled"])

    def test_missing_progressive_reader_modules_fail(self):
        for filename in ("desk-events.js", "reader-progress.js"):
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                self.populate_extension(root)
                self.populate_legal_files(root)
                self.populate_bundled_files(root)
                relative = Path("_internal/web") / filename
                (root / relative).unlink()
                result = MODULE.audit_release_tree(root)
                self.assertFalse(result["passed"])
                self.assertEqual([relative.as_posix()], result["missing_bundled"])

    def test_pdfium_runtime_and_notices_are_required_and_legacy_renderer_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self.populate_extension(root)
            self.populate_legal_files(root)
            self.populate_bundled_files(root)
            for name in ("pypdfium2_raw/pdfium.dll", "pypdfium2_raw/version.json", "pypdfium2/version.json"):
                file = root / "_internal" / name
                with self.subTest(missing=name):
                    file.unlink()
                    self.assertFalse(MODULE.audit_release_tree(root)["passed"])
                    file.write_bytes(b"{}")
            target = root / MODULE.PDFIUM_LICENSES / "BUILD_LICENSES/pdfium.txt"
            notice = target.read_bytes()
            target.write_text("incomplete")
            self.assertFalse(MODULE.audit_release_tree(root)["passed"])
            target.unlink()
            self.assertFalse(MODULE.audit_release_tree(root)["passed"])
            target.write_bytes(notice)
            self.assertTrue(MODULE.audit_release_tree(root)["passed"])
            for name in ("pymupdf/mupdfcpp64.dll", "fitz/__init__.py", "libmupdf.so", "PyMuPDF-2.1.dist-info/METADATA"):
                file = root / "_internal" / name
                with self.subTest(legacy=name):
                    file.parent.mkdir(exist_ok=True)
                    file.write_bytes(b"legacy")
                    self.assertFalse(MODULE.audit_release_tree(root)["passed"])
                    file.unlink()

    def test_missing_material_ocr_module_fails(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            self.populate_extension(root)
            self.populate_legal_files(root)
            self.populate_bundled_files(root)
            (root / "_internal/web/material-ocr.js").unlink()
            result = MODULE.audit_release_tree(root)
            self.assertFalse(result["passed"])
            self.assertEqual(["_internal/web/material-ocr.js"], result["missing_bundled"])

    def test_classic_modules_remain_excluded_from_release(self):
        for name in ("classic-workbench.css", "classic-workbench-overrides.css", "classic-interactions.css", "classic-study.css", "task-list.js", "platform-signals.js", "visual-window-evidence.js", "visual-study.js"):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp_dir:
                root = Path(temp_dir)
                self.populate_extension(root)
                self.populate_legal_files(root)
                self.populate_bundled_files(root)
                (root / "_internal/web" / name).write_text(".fixture {}", encoding="utf-8")
                result = MODULE.audit_release_tree(root)
                self.assertFalse(result["passed"])
                self.assertEqual([str(Path("_internal/web") / name)], result["legacy_ui"])

    def test_both_desktop_specs_exclude_classic_task_modules(self):
        classic_files = {"classic.html", "app.js", "task-format.js", "task-display.js", "task-list.js", "visual-study.js"}
        for filename in ("LearnNote.spec", "LearnNote.macos.spec"):
            tree = ast.parse((ROOT / filename).read_text(encoding="utf-8"))
            web_tree = next(node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Tree" and ast.literal_eval(node.args[0]) == "web")
            excluded = ast.literal_eval(next(keyword.value for keyword in web_tree.keywords if keyword.arg == "excludes"))
            with self.subTest(filename=filename):
                self.assertTrue(classic_files.issubset(excluded))


if __name__ == "__main__":
    unittest.main()
