"""Real video exports in reading mode, with the legacy detailed API intact."""
from contextlib import ExitStack
from io import BytesIO
import json
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from fastapi import FastAPI
from fastapi.testclient import TestClient
from lxml import etree
from pypdf import PdfReader

from app.claims import build_claim_evidence_map
from app.document_exports import build_structured_export
from app.models import TaskRecord, TranscriptResult, TranscriptSegment
from app.review_prose import REVIEW_MARKERS
from app.routers import knowledge_study as routes


def read_result(kind, response):
    if kind == "markdown":
        return response.text, response.text
    if kind in {"preview", "html"}:
        markup = response.json()["html"] if kind == "preview" else response.content
        tree = etree.HTML(markup)
        return "".join(tree.find("body").itertext()), "\n".join(tree.xpath("//a/@href"))
    if kind == "docx":
        with ZipFile(BytesIO(response.content)) as package:
            body = etree.fromstring(package.read("word/document.xml"))
            relationships = etree.fromstring(package.read("word/_rels/document.xml.rels"))
        return "".join(body.itertext()), "\n".join(item.get("Target") for item in relationships)
    pages = PdfReader(BytesIO(response.content)).pages
    targets = [item.get_object().get("/A", {}).get("/URI", "")
               for page in pages for item in page.get("/Annots", [])]
    return "".join(page.extract_text() for page in pages), "\n".join(targets)


class VideoExportModes(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.task = TaskRecord(
            id="clip-qa", title="测温练习", source_type="local", summary_source="text-llm",
            page_url="https://example.org/lesson?v=clip&token=DO_NOT_SEND", created_at="", updated_at="",
        )
        self.note = ("# 测温练习\n\n## 比较记录\n\n" + REVIEW_MARKERS["located_only"]
                     + "路面相差八度。 [00:12]\n\n" + REVIEW_MARKERS["pending_review"]
                     + "两次测量不能代表全天。\n\n" + REVIEW_MARKERS["inference"]
                     + "这个差异可能与风速有关。")
        transcript = TranscriptResult(segments=[TranscriptSegment(start=12, end=18, text="路面相差八度。")])
        self.claims = build_claim_evidence_map(self.task.id, self.task.title, self.note, transcript)
        self.assertGreaterEqual(len(self.claims["claims"]), 3)
        self.example_id = self.claims["claims"][0]["claim_id"]
        stack.enter_context(patch.object(routes, "get_task", return_value=self.task))
        stack.enter_context(patch.object(routes, "read_task_note", return_value=self.note))
        stack.enter_context(patch.object(routes, "read_task_transcript", return_value=transcript.model_dump(mode="json")))
        self.mapping = stack.enter_context(patch.object(routes, "read_json", return_value=self.claims))
        self.folder = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(routes, "DATA_DIR", self.folder))
        app = FastAPI()
        app.include_router(routes.task_study_router)
        app.include_router(routes.study_router)
        self.client = stack.enter_context(TestClient(app))

    def export(self, kind, **options):
        response = self.client.post(f"/api/tasks/{self.task.id}/exports/{kind}", json={
            "options": options, "annotations": "PERSONALREMARK",
        })
        self.assertEqual(response.status_code, 200)
        return response

    def test_desktop_default_removes_ids_and_repeated_notices_keeps_prose_and_real_links(self):
        for kind in ("preview", "markdown", "html", "docx", "pdf"):
            with self.subTest(kind=kind):
                response = self.export(kind, include_claim_details=False)
                text, urls = read_result(kind, response)
                compact = "".join(text.split())
                for expected in ("路面相差八度。", "两次测量不能代表全天。", "这个差异可能与风速有关。",
                                 "00:12", "PERSONALREMARK", "尚未逐条人工核对"):
                    self.assertIn(expected, compact)
                self.assertEqual(compact.count("来源核对提示"), 1)
                for absent in ("claim-", "task-clip-qa-", "逐条证据引用", "仅定位到来源", "待核对", "需回源核对", "DO_NOT_SEND"):
                    self.assertNotIn(absent, compact + urls)
                self.assertIn("https://example.org/lesson?v=clip&t=12", urls)
                if kind == "markdown":
                    self.assertIn("[打开原始来源](https://example.org/lesson?v=clip)", text)
                else:
                    self.assertIn("https://example.org/lesson?v=clip", urls.splitlines())
        self.mapping.assert_not_called()

    def test_explicit_details_and_omitted_legacy_flag_keep_links_and_unverified_status(self):
        for options in ({}, {"include_claim_details": True}):
            with self.subTest(options=options):
                word = self.export("markdown", **options).text
                self.assertIn(f"[{self.example_id}](#", word)
                self.assertIn("逐条证据引用", word)
                self.assertIn("未找到支持来源", word)
                self.assertIn("需回源核对", word)
                page = etree.HTML(self.export("html", **options).content)
                for link in page.xpath('//a[starts-with(@href, "#")]'):
                    self.assertEqual(len(page.xpath('//*[@id=$id]', id=link.get("href")[1:])), 1)
        self.assertNotIn(self.example_id, self.export("markdown", include_claim_details="false").text)

    def test_changed_revision_does_not_get_a_stale_map_and_exclusions_hold(self):
        for missing in ({}, {**self.claims, "source_revision": "stale"}):
            self.mapping.return_value = missing
            preview = self.export("preview", include_claim_details=True).json()
            self.assertIn("claim_citations_require_current_map", preview["warnings"])
            self.assertNotIn(self.example_id, preview["html"])
        output = self.export("markdown", include_claim_details=False, include_annotations=False,
                             include_timestamps=False, include_source_link=False).text
        for unwanted in ("PERSONALREMARK", "00:12", "example.org", self.example_id):
            self.assertNotIn(unwanted, output)

    def test_assistant_export_uses_the_same_clean_copy_without_editing_the_selected_note(self):
        from app import assistant_note_tools
        with (patch.object(assistant_note_tools, "selected_edition", return_value={"text": self.note}) as selected,
              patch("app.storage.get_task", return_value=self.task)):
            for kind in ("markdown", "html", "docx", "pdf"):
                with self.subTest(kind=kind):
                    result = assistant_note_tools.export_note({"kind": "task", "id": self.task.id}, {"format": kind})
                    if kind == "markdown":
                        text = result.content.decode()
                    else:
                        text, _ = read_result(kind, result)
                    self.assertNotIn("仅定位到来源", text)
                    self.assertNotIn("逐条证据引用", text)
                    self.assertIn("来源核对提示", text)
                    self.assertIn("00:12", text)
            self.assertEqual(selected.call_count, 8)  # Verify the same edition before and after every render.

    def test_print_presets_cannot_turn_on_detail_exports(self):
        stored = self.folder / "export-presets.json"
        stored.write_text(json.dumps({"old": {"font_size": 15, "include_claim_details": True}}))
        path = "/api/study/export-presets"
        first = self.client.get(path).json()["presets"][0]
        self.assertNotIn("include_claim_details", first["options"])
        self.assertEqual(first["options"]["font_size"], 15)
        for method, suffix in [("put", "/copy"), ("post", "")]:
            self.assertEqual(getattr(self.client, method)(path + suffix, json={
                "name": "new", "options": {"include_claim_details": True, "font_size": 13},
            }).status_code, 200)
            self.assertNotIn("include_claim_details", stored.read_text())

    def test_legacy_prose_cleanup_preserves_literals_and_personal_annotations(self):
        marker = REVIEW_MARKERS["pending_review"]
        source = self.note + f"\n\n> {marker}引用内容\n\n`{marker}代码示例`"
        note = build_structured_export(self.task, source, annotations=marker + "原始批注",
                                       options={"include_claim_details": False})["markdown"]
        self.assertNotIn(marker + "两次测量", note)
        for suffix in ("引用内容", "代码示例", "原始批注"):
            self.assertIn(marker + suffix, note)
        text = build_structured_export(self.task.model_copy(update={"summary_source":"subtitle-extract"}),
                                       marker + "原始字幕", options={"include_claim_details":False})["markdown"]
        self.assertIn(marker + "原始字幕", text)
        self.assertNotIn("来源核对提示", text)
