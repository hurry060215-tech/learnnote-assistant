from __future__ import annotations

import io
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from app.main import api_export_sanitized_bundle
from app.models import TaskRecord


class SanitizedBundleTests(unittest.TestCase):
    def test_bundle_excludes_media_urls_and_diagnostics(self) -> None:
        task = TaskRecord(
            id="abc123def456", source_type="current_page", mode="video", title="共享课程",
            page_url="https://private.example/course?token=secret", status="success", phase="completed",
            created_at="2026-08-21T00:00:00+00:00", updated_at="2026-08-21T00:00:00+00:00",
        )
        with patch("app.main.get_task", return_value=task), \
             patch("app.main.read_note", return_value="# 重点\n本地证据"), \
             patch("app.main.read_transcript", return_value={"segments": []}), \
             patch("app.main.read_visual_index", return_value={"windows": []}), \
             patch("app.main.read_task_qa_history", return_value=[]):
            response = api_export_sanitized_bundle(task.id)
        with ZipFile(io.BytesIO(response.body)) as archive:
            names = set(archive.namelist())
            manifest = json.loads(archive.read("manifest.json"))
            self.assertIn("note.md", names)
            self.assertNotIn("task.json", names)
            self.assertNotIn("diagnostics.md", names)
            self.assertFalse(manifest["privacy"]["signed_urls"])
            self.assertNotIn("private.example", archive.read("manifest.json").decode())

    def test_all_study_members_drop_private_metadata_and_signed_query_values(self):
        from app.task_archives import StudyArchive, build_sanitized_archive
        url = "https://media.example/lesson.mp4?X-Amz-Signature=PRIVATE-SIGNATURE"
        private_path = "C:/Users/PRIVATE-ACCOUNT/LearnNote/frames/image.jpg"
        task = TaskRecord(id="abc123def456", source_type="local", title=f"Lesson {url}",
                          created_at="", updated_at="", page_url=url)
        segment = {"start": 2, "end": 3, "text": f"Example {url}"}
        data = StudyArchive(task=task, note=f"# Lesson\r\n\r\n[Source]({url}#t=12&signature=PRIVATE-SIGNATURE).\r\n",
                            transcript={"segments": [segment], "provenance": {"observations": private_path}},
                            visual_index={"page_url": url, "frames": [{"timestamp": 2, "path": private_path}],
                                          "windows": [{"id": "W001", "grid_path": private_path, "grid_url": url, "segments": [segment]}],
                                          "performance": {"private": "PRIVATE-DIAGNOSTICS"}},
                            qa_history=[{"question": "What?", "answer": url, "citations": [{"text": "Cue", "grid_url": url}]}],
                            claim_map={"claims": [{"text": f"Evidence {url}", "internal_path": private_path}]})
        with ZipFile(io.BytesIO(build_sanitized_archive(data))) as archive:
            for filename in archive.namelist():
                with self.subTest(member=filename):
                    content = archive.read(filename)
                    for marker in (b"PRIVATE-SIGNATURE", b"PRIVATE-ACCOUNT", b"PRIVATE-DIAGNOSTICS"):
                        self.assertNotIn(marker, content)
            frames = json.loads(archive.read("visual_index.json"))
            self.assertEqual(frames["frames"], [{"timestamp": 2}])
            self.assertNotIn("page_url", frames)
            self.assertIn(b"[Source](https://media.example/lesson.mp4).\r\n", archive.read("note.md"))
            self.assertEqual(frames["windows"][0]["id"], "W001")
            self.assertEqual(frames["windows"][0]["segments"][0]["start"], 2)
            self.assertEqual(json.loads(archive.read("qa_history.json"))["items"][0]["citations"], [{"text": "Cue"}])


if __name__ == "__main__":
    unittest.main()
