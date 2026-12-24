"""Temporary local task files, no user profile, actual cache validation and API requests."""
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import wave

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import config, storage, task_storage
from app.models import MediaIntegrity, TaskOptions, TranscriptResult, TranscriptSegment
from app.routers.notes import notes_router
from app.transcript_cache import load_local_transcript, save_local_transcript


class TaskStorageTests(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for module in ("storage", "observability"):
            stack.enter_context(patch(f"app.{module}.TASK_DIR", self.root / "tasks"))
        stack.enter_context(patch("app.storage.index_task"))
        stack.enter_context(patch("app.storage.record_status"))
        stack.enter_context(patch.object(config, "DEPLOYMENT_MODE", "desktop"))
        stack.enter_context(patch.object(config, "PUBLIC_DEPLOYMENT", False))
        self.app = FastAPI()
        self.app.include_router(notes_router)
        self.client = stack.enter_context(TestClient(
            self.app, client=("127.0.0.1", 12345), base_url="http://127.0.0.1:8765"))
        self.options = TaskOptions(content_mode="text")
        task = storage.create_task("local", "Private lesson", options=self.options)
        self.task_id = task.id
        self.directory = storage.task_dir(task.id)
        self.endpoint = f"/api/tasks/{task.id}/storage/"
        self.media = self.directory / "media.mp4"
        self.audio = self.directory / "audio.wav"
        self.payload = self.directory / "transcript_cache_payload.json"
        self.original = self.directory / "downloads" / "original.mp4"
        self.original.parent.mkdir()
        self.original.write_bytes(b"retained downloaded original")
        self.media.write_bytes(b"normalized test media")
        self.integrity = MediaIntegrity(status="ready", duration=1, has_audio=True, has_video=True,
                                        sha256=hashlib.sha256(self.media.read_bytes()).hexdigest())
        with wave.open(str(self.audio), "wb") as stream:
            stream.setparams((1, 2, 16000, 16000, "NONE", "NONE"))
            stream.writeframes(bytes(32000))
        self.transcript = TranscriptResult(source="faster-whisper", full_text="Private sample",
            segments=[TranscriptSegment(start=0, end=1, text="Private sample")])
        # A legacy independent cache created before canonical publication.
        save_local_transcript(task.id, self.transcript, self.integrity, self.options)
        for name in ("transcript_raw.json", "transcript.json"):
            storage.write_json(task.id, name, self.transcript.model_dump(mode="json"))
        (self.directory / "note.md").write_text("# Keep this note", encoding="utf-8")
        storage.update_task(task.id, status="success", phase="completed", media_path=str(self.media),
                            note_path=str(self.directory / "note.md"), media_integrity=self.integrity,
                            audio_path=str(self.audio), transcript_path=str(self.directory / "transcript.json"))

    def snapshot(self):
        return {p.relative_to(self.directory).as_posix(): p.read_bytes()
                for p in self.directory.rglob("*") if p.is_file()}

    def preview(self):
        result = self.client.post(self.endpoint + "preview")
        self.assertEqual(result.status_code, 200)
        return result.json()

    def apply(self, preview, **fields):
        return self.client.post(self.endpoint + "reclaim", json={
            "preview_token": preview["preview_token"], "confirm": True, **fields})

    def test_read_only_preview_and_confirmed_reclaim_preserve_sources_and_retry(self):
        before = self.snapshot()
        plan = self.preview()
        self.assertTrue(plan["can_apply"], plan)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual({row["kind"] for row in plan["items"]}, {"audio", "transcript_cache"})
        self.assertNotIn("Private", json.dumps(plan))
        self.assertNotIn(self.task_id, json.dumps(plan))
        self.assertEqual(plan["reclaimable_bytes"], self.audio.stat().st_size + self.payload.stat().st_size)
        self.assertEqual(self.apply(plan, confirm=False).status_code, 409)
        self.assertEqual(self.apply(plan, confirm="true").status_code, 422)
        self.assertEqual(self.apply(plan, path="not-allowed").status_code, 422)
        self.assertEqual(self.snapshot(), before)
        result = self.apply(plan)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["reclaimed_bytes"], plan["reclaimable_bytes"])
        self.assertFalse(self.audio.exists())
        self.assertFalse(self.payload.exists())
        self.assertFalse(storage.get_task(self.task_id).audio_path)
        for name in ("downloads/original.mp4", "media.mp4", "transcript_raw.json", "transcript.json", "note.md"):
            self.assertEqual((self.directory / name).read_bytes(), before[name])
        self.assertEqual(load_local_transcript(self.task_id, self.integrity, self.options), self.transcript)
        self.assertFalse(self.preview()["can_apply"])
        self.assertEqual(self.apply(plan).status_code, 409)

    def test_preview_never_returns_internal_errors_or_local_paths(self):
        before = self.snapshot()
        for problem in (task_storage.CleanupUnavailable, OSError, ValueError):
            with self.subTest(problem=problem.__name__), patch.object(
                task_storage, "_plan", side_effect=problem(str(self.directory / "private.txt"))
            ):
                result = self.preview()
                self.assertFalse(result["can_apply"])
                self.assertEqual(result["message"], "无法确认当前视频、字幕或临时文件的归属。已保留全部文件。")
                self.assertNotIn("private.txt", json.dumps(result))
                self.assertEqual(self.snapshot(), before)

    def test_cache_requires_an_exact_duplicate_and_the_same_media_digest(self):
        for path in (self.media, self.payload, self.directory / "transcript.json"):
            with self.subTest(path=path.name):
                plan = self.preview()
                original = path.read_bytes()
                path.write_bytes(bytes(len(original)))
                self.assertFalse(self.preview()["can_apply"])
                self.assertEqual(self.apply(plan).status_code, 409)
                self.assertTrue(self.audio.exists())
                self.assertTrue(self.payload.exists())
                path.write_bytes(original)

    def test_preview_invalidated_by_renamed_files_retry_and_unchanged_size_replacements(self):
        plan = self.preview()
        target = self.media.with_suffix(".moved")
        self.media.replace(target)
        self.assertEqual(self.apply(plan).status_code, 409)
        target.replace(self.media)
        plan = self.preview()
        storage.update_task(self.task_id, retry_count=1)
        self.assertEqual(self.apply(plan).status_code, 409)
        plan = self.preview()
        replacement = self.audio.with_name("new.wav")
        replacement.write_bytes(self.audio.read_bytes())
        replacement.replace(self.audio)
        self.assertEqual(self.apply(plan).status_code, 409)
        self.assertTrue(self.audio.exists())
        self.assertTrue(self.payload.exists())

    def test_unfinished_worker_and_unowned_paths_refuse_to_plan(self):
        with patch("app.task_storage.read_queue_job", return_value={"state": "running"}):
            result = self.preview()
            self.assertFalse(result["can_apply"])
            self.assertIn("稍后重新检查", result["message"])
        with patch("app.task_storage.read_queue_job", return_value={"state": "done", "callback_finished": 0}):
            self.assertFalse(self.preview()["can_apply"])
        storage.update_task(self.task_id, status="running")
        result = self.preview()
        self.assertFalse(result["can_apply"])
        self.assertIn("任务成功完成后", result["message"])
        outside = self.root / "elsewhere"
        outside.write_bytes(self.audio.read_bytes())
        storage.update_task(self.task_id, status="success", audio_path=str(outside))
        self.assertFalse(self.preview()["can_apply"])
        storage.update_task(self.task_id, audio_path=str(self.audio))
        another = self.directory / "linked-copy"
        another.hardlink_to(self.audio)
        self.assertFalse(self.preview()["can_apply"])
        self.assertEqual(another.read_bytes(), outside.read_bytes())

    def test_workspace_only_and_no_remote_cors_or_public_server(self):
        plan = self.preview()
        with patch.object(config, "PUBLIC_DEPLOYMENT", True):
            self.assertEqual(self.client.post(self.endpoint + "preview").status_code, 403)
            self.assertEqual(self.apply(plan).status_code, 403)
        with TestClient(self.app, client=("192.0.2.1", 23456)) as other:
            self.assertEqual(other.post(self.endpoint + "preview").status_code, 403)
        result = self.client.post(self.endpoint + "preview", headers={"Origin": "http://127.0.0.1:9999"})
        self.assertEqual(result.status_code, 403)
        self.assertTrue(self.audio.exists())

    def test_same_confirmation_in_two_windows_only_one_removes_bytes(self):
        plan = self.preview()
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(self.apply, [plan, plan]))
        self.assertEqual(sorted(r.status_code for r in results), [200, 409])
        self.assertEqual(sum(r.json().get("reclaimed_bytes", 0) for r in results), plan["reclaimable_bytes"])
        self.assertEqual(load_local_transcript(self.task_id, self.integrity, self.options), self.transcript)

    def test_origin_changed_or_task_retried_between_hashing_and_commit_refuses_confirmation(self):
        for change in ("replace", "retry"):
            with self.subTest(change=change):
                plan = self.preview()
                original = task_storage._plan

                def changed(key):
                    previous = original(key)
                    if change == "replace":
                        self.media.write_bytes(b"changed after preview")
                    else:
                        storage.update_task(key, status="running", retry_count=1)
                    return previous

                with patch.object(task_storage, "_plan", side_effect=changed):
                    self.assertEqual(self.apply(plan).status_code, 409)
                self.assertTrue(self.audio.exists())
                self.assertTrue(self.payload.exists())
                self.media.write_bytes(b"normalized test media")

    def test_reserved_filename_cannot_target_a_retained_artifact(self):
        storage.update_task(self.task_id, note_path=str(self.audio))
        self.assertFalse(self.preview()["can_apply"])
        self.assertTrue(self.audio.exists())
        self.assertTrue(self.payload.exists())

    def test_locked_audio_reports_partial_reclaim_and_retains_its_reference(self):
        plan = self.preview()
        unlink = Path.unlink

        def hold(path, *args, **kwargs):
            if path == self.audio:
                raise PermissionError("in use")
            return unlink(path, *args, **kwargs)

        with patch.object(Path, "unlink", hold):
            result = self.apply(plan)
        self.assertEqual(result.status_code, 200)
        self.assertEqual([i["kind"] for i in result.json()["items"]], ["transcript_cache"])
        self.assertTrue(self.audio.exists())
        self.assertEqual(storage.get_task(self.task_id).audio_path, str(self.audio))
        self.assertEqual(load_local_transcript(self.task_id, self.integrity, self.options), self.transcript)
        remaining = self.preview()
        self.assertEqual([i["kind"] for i in remaining["items"]], ["audio"])
        self.assertEqual(self.apply(remaining).status_code, 200)


if __name__ == "__main__":
    unittest.main()
