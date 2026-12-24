"""Preview/download must agree with the edition selected in the workbench."""

import io
import tempfile
import unittest
import zipfile
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree

from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.main import app
from app.models import TaskRecord
from app.routers import notes


def read_document(kind, content):
    if kind == "docx":
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            return "".join(ElementTree.fromstring(archive.read("word/document.xml")).itertext())
    if kind == "pdf":
        return "".join(page.extract_text() for page in PdfReader(io.BytesIO(content)).pages)
    return content.decode("utf-8")


class CurrentExportEditionTests(unittest.TestCase):
    """Exercise the real routes with original files and a separate saved edition."""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        base = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        tasks = base / "tasks"
        folder = tasks / "local-export"
        folder.mkdir(parents=True)
        self.original = "# One lesson\n\nORIGINALNOTE25\n"
        self.revised = "# One lesson\n\nREVISEDNOTICE25\n"
        note = folder / "note.md"
        note.write_text(self.original, encoding="utf-8")
        task = TaskRecord(id=folder.name, title="One lesson", source_type="local", mode="local",
                          note_path=str(note), status="success", created_at="2026-12-01T00:00:00Z",
                          updated_at="2026-12-01T00:00:00Z")
        (folder / "task.json").write_text(task.model_dump_json(), encoding="utf-8")
        for target, value in (
            ("app.storage.TASK_DIR", tasks),
            ("app.library.TASK_DIR", tasks),
            ("app.library.DATA_DIR", base),
            ("app.library.TEMP_DIR", base / "temp"),
            ("app.knowledge.DATA_DIR", base),
            ("app.routers.notes.DATA_DIR", base),
            ("app.personal_notes.DATA_DIR", base),
            ("app.study.DATA_DIR", base),
        ):
            stack.enter_context(patch(target, value))
        self.client = TestClient(app)
        stack.callback(self.client.close)
        imported = self.client.post("/api/library/materials/import",
                                    files={"file": ("lesson.md", self.original.encode(), "text/markdown")})
        self.assertEqual(imported.status_code, 200, imported.text[:100])
        material = imported.json()["material"]["material_id"]
        self.sources = [
            ("task", task.id, f"/api/tasks/{task.id}/exports"),
            ("material", material, f"/api/library/materials/{material}/exports"),
        ]

    def save(self, kind, key, text):
        api = f"/api/tasks/editions/{kind}/{key}"
        revision = self.client.get(api).json()["revision"]
        result = self.client.put(api, json={"text": text, "revision": revision})
        self.assertEqual(result.status_code, 200, result.text[:100])
        return result.json()["revision"]

    def test_legacy_edition_bytes_are_stable_when_the_reader_requests_a_projection(self):
        kind, key, _ = self.sources[0]
        task = notes.get_task(key).model_copy(update={"summary_source": "text-llm"})
        source = Path(task.note_path)
        marker = "**【待核对：仅定位到来源】** "
        text = f"# Test\n\n{marker}问“为什么？”时再对照原话。\n"
        source.write_text(text, encoding="utf-8")
        route = f"/api/tasks/editions/{kind}/{key}"
        headers = {"X-LearnNote-View": "reading"}
        with patch.object(notes, "get_task", return_value=task):
            for edited in (False, True):
                if edited:
                    self.save(kind, key, text + "\nPersonal revision.\n")
                original = self.client.get(route)
                self.assertEqual(original.status_code, 200)
                saved = original.json()
                self.assertEqual(saved["edited"], edited)
                self.assertIn(marker, saved["text"])
                self.assertNotIn("reading_text", saved)
                self.assertNotIn("review_cuts", saved)
                self.assertEqual(notes.get_edition(kind, key), saved)
                self.assertEqual(self.client.get(route, headers={"X-LearnNote-View": "other"}).content, original.content)
                response = self.client.get(route, headers=headers)
                self.assertIn("X-LearnNote-View", response.headers["vary"])
                self.assertIn("no-store", response.headers["cache-control"])
                reading = response.json()
                self.assertEqual(reading.pop("reading_text"), saved["text"].replace(marker, ""))
                self.assertEqual(reading.pop("review_cuts"), [[8, 8 + len(marker)]])
                self.assertEqual(reading, saved)
                self.assertEqual(self.client.get(route).content, original.content)
        self.assertEqual(source.read_text(encoding="utf-8"), text)
        material = f"/api/tasks/editions/material/{self.sources[1][1]}"
        self.assertEqual(self.client.get(material).content, self.client.get(material, headers=headers).content)

    def test_selected_version_and_annotation_opt_out_in_each_actual_file(self):
        for kind, key, url in self.sources:
            revision = self.save(kind, key, self.revised)
            options = {"edition_revision": revision, "include_note": True, "include_annotations": True}
            payload = {"options": options, "annotations": "PERSONALMARK25"}
            for fmt in ("preview", "markdown", "html", "docx", "pdf"):
                with self.subTest(kind=kind, fmt=fmt):
                    result = self.client.post(f"{url}/{fmt}", json=payload)
                    self.assertEqual(result.status_code, 200)
                    text = result.json()["html"] if fmt == "preview" else read_document(fmt, result.content)
                    text = "".join(text.split())
                    self.assertIn("REVISEDNOTICE25", text)
                    self.assertNotIn("ORIGINALNOTE25", text)
                    self.assertIn("PERSONALMARK25", text)
            options["include_annotations"] = False
            result = self.client.post(url + "/markdown", json=payload)
            self.assertIn("REVISEDNOTICE25", result.text)
            self.assertNotIn("PERSONALMARK25", result.text)
            options.pop("edition_revision")
            for fmt in ("preview", "markdown"):
                original = self.client.post(f"{url}/{fmt}", json=payload)
                self.assertIn("ORIGINALNOTE25", original.text)
                self.assertNotIn("REVISEDNOTICE25", original.text)
            self.assertEqual(notes.get_edition(kind, key)["text"], self.revised)

    def test_stale_preview_never_exports_a_different_revision_and_bad_revision_is_rejected(self):
        for kind, key, url in self.sources:
            old = self.save(kind, key, self.revised)
            self.save(kind, key, "DIFFERENTNOTE25")
            for fmt in ("preview", "html", "markdown"):
                for requested, status in ((old, 409), ("malformed", 422), ([], 422)):
                    with self.subTest(kind=kind, fmt=fmt, expected=status):
                        result = self.client.post(f"{url}/{fmt}", json={"options": {"edition_revision": requested}})
                        self.assertEqual(result.status_code, status)
                        self.assertNotIn("DIFFERENTNOTE25", result.text)
            without_note = self.client.post(url + "/markdown", json={
                "options": {"edition_revision": old, "include_note": False}, "annotations": "ONLYANNOTATION25",
            })
            self.assertEqual(without_note.status_code, 200)
            self.assertIn("ONLYANNOTATION25", without_note.text)
            self.assertNotIn("DIFFERENTNOTE25", without_note.text)
            self.assertNotIn("ORIGINALNOTE25", without_note.text)
