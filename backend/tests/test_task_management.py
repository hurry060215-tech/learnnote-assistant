from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import APP_VERSION, UX_PROTOCOL_VERSION
from app.main import app
from app.models import ActiveVideoInfo, BrowserSubtitleCue, CurrentPageTaskRequest, MediaIntegrity
from app.processor import process_current_page_task, process_page_text_task
from app.storage import _directory_size, create_task, get_task, update_task


class TaskManagementApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.paths = {
            "DATA_DIR": root,
            "TASK_DIR": root / "tasks",
            "UPLOAD_DIR": root / "uploads",
            "TEMP_DIR": root / "temp",
            "MODEL_CACHE_DIR": root / "model-cache",
            "STATIC_DIR": root / "static",
        }
        for path in self.paths.values():
            path.mkdir(parents=True, exist_ok=True)
        self.patches = [patch(f"app.storage.{name}", value) for name, value in self.paths.items()]
        self.patches.append(patch("app.storage.ensure_dirs", lambda: None))
        for item in self.patches:
            item.start()
        self.client = TestClient(app)

    def tearDown(self) -> None:
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_health_and_heartbeat_report_compatible_versions(self) -> None:
        from app import extension_pairing
        client = TestClient(app, base_url="http://127.0.0.1:8765", client=("127.0.0.1", 44111))
        origin = "chrome-extension://" + "b" * 32
        folder = self.paths["DATA_DIR"]
        code = extension_pairing.challenge(folder, "http://127.0.0.1:8765")["code"]
        grant = extension_pairing.confirm(folder, origin, code, "Chrome", "http://127.0.0.1:8765")
        with patch("app.main.DATA_DIR", folder):
            heartbeat = client.post(
                "/api/extension/heartbeat", headers={"Origin": origin, "X-LearnNote-Pairing": grant["token"]},
                json={"extension_version": APP_VERSION, "protocol_version": UX_PROTOCOL_VERSION},
            )
            self.assertEqual(heartbeat.status_code, 200)
            self.assertTrue(heartbeat.json()["extension_compatible"])
            payload = client.get("/health").json()
        self.assertEqual(payload["app_version"], APP_VERSION)
        self.assertEqual(payload["protocol_version"], UX_PROTOCOL_VERSION)
        self.assertEqual(payload["extension_version"], APP_VERSION)
        self.assertTrue(payload["extension_compatible"])
        self.assertEqual(payload["assistant_capabilities"]["media_adapter_contract_version"], 1)
        self.assertEqual({item["id"] for item in payload["media_adapters"]}, {"bilibili", "youtube", "chaoxing", "web"})

    def test_subtitle_only_skips_media_pipeline_and_creates_grounded_note(self) -> None:
        task = create_task("current_page", "字幕速记课", "https://www.bilibili.com/video/BV1TEST123", mode="subtitle_only")
        cues = [BrowserSubtitleCue(start=index * 10, end=index * 10 + 8, text=f"第 {index + 1} 个知识点") for index in range(12)]
        request = CurrentPageTaskRequest(
            mode="subtitle_only",
            page_url="https://www.bilibili.com/video/BV1TEST123",
            title="字幕速记课",
            active_video=ActiveVideoInfo(src="https://cdn.example.com/video.mp4", duration=120, paused=False),
            browser_subtitles=cues,
        )
        with patch("app.processor.summarize_with_diagnostics", return_value=("# 字幕速记课\n\n## 要点\n\n知识点的综合总结。", "text-llm", "", [])):
            process_current_page_task(task.id, request)
        record = get_task(task.id)
        self.assertEqual(record.status, "success")
        self.assertEqual(record.mode, "subtitle_only")
        self.assertFalse(record.media_path)
        self.assertFalse(record.audio_path)
        self.assertFalse(record.visual_windows)
        self.assertTrue(record.transcript_path)
        self.assertTrue(record.note_path)
        self.assertEqual(record.summary_diagnostics["source_kind"], "subtitle_only")
        self.assertTrue(record.summary_diagnostics["media_pipeline_skipped"])
        self.assertTrue(record.evidence_coverage.can_summarize)
        self.assertIn("证据来源：浏览器平台字幕", Path(record.note_path).read_text(encoding="utf-8"))

    def test_subtitle_only_rejects_partial_browser_cues(self) -> None:
        task = create_task("current_page", "不完整字幕", "https://example.com/video", mode="subtitle_only")
        request = CurrentPageTaskRequest(
            mode="subtitle_only",
            page_url="https://example.com/video",
            title="不完整字幕",
            active_video=ActiveVideoInfo(src="https://cdn.example.com/video.mp4", duration=120, paused=False),
            browser_subtitles=[BrowserSubtitleCue(start=0, end=3, text="只有一小段")],
        )
        process_current_page_task(task.id, request)
        record = get_task(task.id)
        self.assertEqual(record.status, "failed")
        self.assertEqual(record.error_code, "subtitle_incomplete")
        self.assertFalse(record.media_path)

    def test_cancel_retry_delete_and_storage_summary(self) -> None:
        active = create_task("local", "Active task")
        update_task(active.id, status="running", phase="transcribing")
        cancelled = self.client.post(f"/api/tasks/{active.id}/cancel")
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(get_task(active.id).status, "cancelling")
        process_page_text_task(
            active.id,
            CurrentPageTaskRequest(mode="page_text", page_url="https://example.com", page_text="sample"),
        )
        self.assertEqual(get_task(active.id).status, "cancelled")

    def test_task_checkpoint_defaults_are_backward_compatible(self) -> None:
        task = create_task("local", "Checkpoint task")
        self.assertEqual(task.checkpoint, "")
        self.assertEqual(task.checkpoint_updated_at, "")
        update_task(task.id, checkpoint="media_ready", checkpoint_updated_at="2026-08-21T00:00:00+00:00")
        restored = get_task(task.id)
        self.assertEqual(restored.checkpoint, "media_ready")
        self.assertEqual(restored.checkpoint_updated_at, "2026-08-21T00:00:00+00:00")
        payload = self.client.get(f"/api/tasks/{task.id}").json()["task"]
        self.assertEqual(payload["recovery"]["checkpoint"], "media_ready")

        no_media = create_task("current_page", "Needs recapture", page_url="https://example.com/video")
        update_task(no_media.id, status="failed", phase="failed", error_code="no_media_found")
        retry = self.client.post(f"/api/tasks/{no_media.id}/retry")
        self.assertEqual(retry.status_code, 409)
        self.assertEqual(retry.json()["detail"]["code"], "recapture_required")

        finished = create_task("local", "Finished task")
        update_task(finished.id, status="success", phase="completed", progress=100)
        artifact = self.paths["TASK_DIR"] / finished.id / "note.md"
        artifact.write_text("# note", encoding="utf-8")
        summary = self.client.get("/api/storage")
        self.assertEqual(summary.status_code, 200)
        self.assertGreaterEqual(summary.json()["task_count"], 3)
        self.assertGreater(summary.json()["categories"]["tasks"], 0)

        deleted = self.client.delete(f"/api/tasks/{finished.id}")
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse((self.paths["TASK_DIR"] / finished.id).exists())

    def test_resume_reuses_existing_task_and_media_checkpoint(self) -> None:
        source = create_task("local", "Recoverable lesson")
        media = self.paths["TASK_DIR"] / source.id / "media.mp4"
        media.write_bytes(b"recoverable-media")
        update_task(
            source.id,
            status="failed",
            phase="failed",
            progress=100,
            media_path=str(media),
            checkpoint="media_ready",
            error_code="processing_failed",
            error_detail="interrupted",
        )
        note = media.parent / "draft.md"
        note.write_text("# 已经完成的字幕草稿", encoding="utf-8")
        update_task(source.id, note_path=str(note), summary_source="transcript-draft")
        with patch("app.main.validate_local_upload_file", return_value=MediaIntegrity(status="ready", sha256="recover")), patch("app.main.process_local_video_task") as process:
            resumed = self.client.post(f"/api/tasks/{source.id}/resume", json={})
        self.assertEqual(resumed.status_code, 200, resumed.text)
        self.assertTrue(resumed.json()["resumed"])
        self.assertEqual(resumed.json()["task"]["note_path"], str(note))
        self.assertEqual(resumed.json()["task"]["summary_source"], "transcript-draft")
        self.assertEqual(resumed.json()["task_id"], source.id)
        self.assertEqual(resumed.json()["task"]["status"], "queued")
        self.assertEqual(resumed.json()["task"]["checkpoint"], "media_ready")
        process.assert_called_once()

    def test_directory_size_tolerates_disappearing_directory(self) -> None:
        artifact = self.paths["TASK_DIR"] / "stable.bin"
        artifact.write_bytes(b"12345")
        self.assertEqual(_directory_size(self.paths["TASK_DIR"]), 5)

        with patch("app.storage.os.scandir", side_effect=FileNotFoundError("removed during scan")):
            self.assertEqual(_directory_size(self.paths["TASK_DIR"]), 0)

    def test_delete_all_tasks_requires_confirmation_and_rejects_active_work(self) -> None:
        finished = create_task("local", "Finished")
        update_task(finished.id, status="success", phase="completed", progress=100)
        active = create_task("local", "Active")
        update_task(active.id, status="running", phase="transcribing")

        missing_confirmation = self.client.delete("/api/tasks")
        self.assertEqual(missing_confirmation.status_code, 400)

        blocked = self.client.delete("/api/tasks?confirm=delete_all_tasks")
        self.assertEqual(blocked.status_code, 409)
        self.assertIsNotNone(get_task(finished.id))
        self.assertIsNotNone(get_task(active.id))

    def test_delete_all_tasks_removes_terminal_records_and_artifacts(self) -> None:
        records = []
        for index, status in enumerate(("success", "failed", "cancelled")):
            record = create_task("local", f"Finished {index}")
            update_task(record.id, status=status, phase="completed" if status == "success" else status)
            artifact = self.paths["TASK_DIR"] / record.id / "artifact.bin"
            artifact.write_bytes(b"12345")
            records.append(record)

        deleted = self.client.delete("/api/tasks?confirm=delete_all_tasks")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json()["deleted_count"], 3)
        self.assertGreaterEqual(deleted.json()["reclaimed_bytes"], 15)
        for record in records:
            self.assertFalse((self.paths["TASK_DIR"] / record.id).exists())


if __name__ == "__main__":
    unittest.main()
