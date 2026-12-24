"""Literal in-library search only returns current, independently owned sources."""
from contextlib import closing, ExitStack
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.library import index_task
from app.main import app
from app.models import TaskRecord
from app.passage_search import PAGE_SIZE


class PassageSearchTests(unittest.TestCase):
    path = "/api/library/passages/search"

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.db = root / "library.sqlite3"
        for target, value in [
            ("app.routers.library.DATA_DIR", root), ("app.library.DATA_DIR", root),
            ("app.knowledge.DATA_DIR", root), ("app.library.TASK_DIR", root / "tasks"),
            ("app.library.TEMP_DIR", root / "temp"), ("app.routers.library.TEMP_DIR", root / "temp"),
        ]:
            stack.enter_context(patch(target, value))
        self.remote = stack.enter_context(patch("openai.OpenAI", side_effect=AssertionError("local search called a model")))
        self.client = TestClient(app)
        stack.callback(self.client.close)

    def material(self, text, title="同名.md"):
        r = self.client.post("/api/library/materials/import", files={"file": (title, text.encode(), "text/markdown")})
        self.assertEqual(r.status_code, 200, r.text[:200])
        return r.json()["material"]

    def task(self):
        folder = self.root / "tasks" / "sample-88"
        folder.mkdir(parents=True)
        note, transcript = folder / "note.md", folder / "transcript.json"
        note.write_text("只在生成笔记里出现", encoding="utf-8")
        transcript.write_text(json.dumps({"segments": [
            {"start": 1.0, "end": 4.25, "text": "第一段内容"},
            {"start": 65.125, "end": 66.875, "text": "同一主题的字幕"},
        ]}, ensure_ascii=False), encoding="utf-8")
        task = TaskRecord(id=folder.name, title="同名", source_type="local", mode="local",
                          note_path=str(note), transcript_path=str(transcript), status="success",
                          created_at="2026-12-01T00:00:00Z", updated_at="2026-12-01T00:00:00Z")
        self.assertTrue(index_task(task, task_root=folder))
        return task

    def query(self, text, **kwargs):
        result = self.client.post(self.path, json={"query": text, **kwargs})
        self.assertEqual(result.status_code, 200, result.text[:240])
        return result.json()

    def test_indexed_document_and_timed_subtitle_share_no_title_or_url_identity(self):
        a = self.material("同一主题的资料")
        b = self.material("同一主题的第二份资料")
        task = self.task()
        rows = self.query("同一主题")["results"]
        self.assertEqual({r["source_id"] for r in rows}, {a["material_id"], b["material_id"], task.id})
        self.assertEqual(len(self.query("同一主题", scope="material")["results"]), 2)
        video, = self.query("同一主题", scope="task")["results"]
        self.assertEqual((video["cue_index"], video["start"], video["end"]), (1, 65.125, 66.875))
        self.assertEqual(video["evidence_id"], "task-sample-88-transcript-00001")
        self.assertEqual(video["revision"], hashlib.sha256("同一主题的字幕".encode()).hexdigest())
        self.assertFalse(self.query("只在生成笔记里")["results"])
        self.assertFalse(self.query("同名")["results"])
        for row in rows:
            self.assertFalse({"text", "source_uri", "filename", "metadata", "path"} & row.keys())
        self.remote.assert_not_called()

    def test_literal_punctuation_and_utf16_offsets_at_the_end_of_a_long_paragraph(self):
        original = "🌿你好" * 1200 + "İ🌳A%_B '含引号' <button> 内文" + "这是一段结尾" * 48
        self.material(original)
        self.material("其他资料中还有 axxb 以及一个 100% 的数值")
        row, = self.query(" a%_b ")["results"]
        self.assertEqual(row["matched_text"], "A%_B")
        self.assertTrue(row["prefix_omitted"] and row["suffix_omitted"])
        quote = row["excerpt"].encode("utf-16-le")
        self.assertLessEqual(len(row["excerpt"]), 150)
        start = row["excerpt_start"] * 2
        self.assertEqual(original.encode("utf-16-le")[start:start + len(quote)], quote)
        start = row["match_start"] * 2
        self.assertEqual(quote[start:start + 8].decode("utf-16-le"), "A%_B")
        self.assertEqual(len(self.query("_")["results"]), 1)
        self.assertEqual(len(self.query("<button>")["results"]), 1)
        self.assertFalse(self.query("' OR 1=1 --")["results"])

    def test_paging_stays_bounded_after_a_new_import(self):
        count = PAGE_SIZE * 2 + 1
        self.material("\n\n".join(f"章节 {n} 匹配" for n in range(count)))
        result = self.query("匹配")
        self.assertEqual(len(result["results"]), PAGE_SIZE)
        self.material("新加入的匹配结果")
        rows = []
        for _ in range(3):
            rows.extend(result["results"])
            if result["next_before"] is None:
                break
            result = self.query("匹配", before=result["next_before"])
        self.assertIsNone(result["next_before"])
        self.assertEqual(len(set(r["evidence_id"] for r in rows)), count)
        self.assertEqual(len(rows), count)
        self.assertNotIn("新加入的匹配结果", [r["excerpt"] for r in rows])

    def test_missing_corrupt_and_unregistered_evidence_cannot_be_misattributed(self):
        doc = self.material("同一主题的资料")
        self.task()
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("UPDATE library_materials SET evidence_ids_json='[]' WHERE material_id=?", (doc["material_id"],))
            db.execute("UPDATE source_evidence SET metadata_json='invalid' WHERE task_id != ''")
            db.commit()
        self.assertFalse(self.query("同一主题")["results"])
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("DELETE FROM library_tasks")
            db.execute("UPDATE source_evidence SET metadata_json=? WHERE task_id!=''",
                       (json.dumps(dict(kind="transcript", start=1, end=2)),))
            db.commit()
        self.assertFalse(self.query("同一主题")["results"])

    def test_empty_fresh_and_corrupt_libraries_and_nonliteral_request_are_safe(self):
        self.assertEqual(self.query("test"), {"results": [], "next_before": None})
        self.assertFalse(self.db.exists())
        for case in ({"query": ""}, {"query": "  "}, {"query":"a"*161}, {"query":"\u0000"},
                     {"query": "x", "before": -1}, {"query": "x", "before": True},
                     {"query": "x", "scope": "unknown"}, {"query": "x", "model": "never"}):
            with self.subTest(case=case):
                self.assertEqual(self.client.post(self.path, json=case).status_code, 422)
        self.db.write_bytes(b"corrupt fixture")
        self.assertEqual(self.client.post(self.path, json={"query": "x"}).status_code, 409)
        self.assertEqual(self.db.read_bytes(), b"corrupt fixture")
