"""Saved diagnostics, the task manifest and live metrics agree after publication."""
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from app import pipeline_progress as progress, storage
from app.diagnostic_report import build_report
from app.models import TaskOptions, TranscriptResult, TranscriptSegment
from app.processor import process_saved_transcript_task
from app.summary_diagnostics import build_summary_diagnostics
from app.summary_outcome import safe_summary_diagnostics


class AttemptStatusTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        for module in ("storage", "observability", "summary_diagnostics"):
            self.stack.enter_context(patch(f"app.{module}.TASK_DIR", self.root / "tasks"))
        self.stack.enter_context(patch.object(storage, "index_task"))
        self.stack.enter_context(patch.object(storage, "record_status"))
        self.options = TaskOptions(content_mode="text", llm_base_url="http://127.0.0.1:1/v1",
                                   llm_model="fixture", use_saved_connection=False)
        task = storage.create_task("local", "Synthetic", options=self.options)
        self.key = task.id
        self.folder = storage.task_dir(self.key)
        transcript = TranscriptResult(source="fixture", full_text="Original source.",
            segments=[TranscriptSegment(start=0, end=10, text="Original source.")])
        path = storage.write_json(self.key, "transcript.json", transcript.model_dump(mode="json"))
        storage.update_task(self.key, status="running", transcript_path=str(path))

    def read(self, name):
        return json.loads((self.folder / name).read_text(encoding="utf-8"))

    def test_stored_text_summary_and_all_metrics_converge_on_success(self):
        with patch("app.processor.summarize_with_diagnostics",
                   return_value=("# Synthetic\n\nOriginal source.", "text-llm", "", [])):
            process_saved_transcript_task(self.key, self.options)
        self.assertEqual(storage.get_task(self.key).status, "success")
        metrics = self.read("pipeline_metrics.json")
        self.assertEqual(metrics["attempts"][-1]["status"], "completed")
        self.assertIn("summary", metrics["stages"])
        self.assertIn("verify", metrics["stages"])
        for diagnostics in (self.read("task.json")["summary_diagnostics"], self.read("summary_diagnostics.json")):
            self.assertEqual(diagnostics["vision_call_status"], "not_enabled")
            self.assertTrue(diagnostics["used_text_llm"])
            self.assertEqual(diagnostics["pipeline_metrics"], safe_summary_diagnostics(metrics))
            self.assertNotIn("artifact", diagnostics["pipeline_metrics"]["draft"])

    def test_disabled_vision_is_not_a_fallback_even_when_a_text_model_is_configured(self):
        data = build_summary_diagnostics(self.key, "Synthetic", "",
            self.options.model_copy(update={"llm_api_key": "synthetic-token"}), [], [], "text-llm", "")
        self.assertEqual(data["vision_call_status"], "not_enabled")
        self.assertNotIn("synthetic-token", json.dumps(data))

    def test_failed_summary_and_its_diagnostics_keep_the_last_completed_stage(self):
        with patch("app.processor.summarize_with_diagnostics", return_value=(
                "No generated text", "local-template", "provider failed", [])):
            process_saved_transcript_task(self.key, self.options)
        self.assertEqual(storage.get_task(self.key).status, "failed")
        metrics = self.read("pipeline_metrics.json")
        self.assertEqual(metrics["attempts"][-1]["status"], "failed")
        self.assertEqual(metrics["stages"]["summary"]["status"], "failed")
        self.assertEqual(self.read("summary_diagnostics.json")["pipeline_metrics"], safe_summary_diagnostics(metrics))

    def test_failure_before_summary_then_cancellation_and_retry_do_not_lose_history(self):
        first = progress.start_pipeline_attempt(self.key)
        storage.update_task(self.key, status="failed", phase="failed")
        progress.finish_pipeline_attempt(self.key, expected_attempt_id=first)
        self.assertEqual(self.read("pipeline_metrics.json")["attempts"][-1]["status"], "failed")
        storage.update_task(self.key, status="running", phase="transcribing", retry_count=1)
        second = progress.start_pipeline_attempt(self.key)
        storage.mark_task_cancelled(self.key)
        progress.finish_pipeline_attempt(self.key, expected_attempt_id=second)
        storage.update_task(self.key, status="running", phase="transcribing", retry_count=2)
        third = progress.start_pipeline_attempt(self.key)
        fourth = progress.start_pipeline_attempt(self.key)
        progress.finish_pipeline_attempt(self.key, expected_attempt_id=third)
        attempts = self.read("pipeline_metrics.json")["attempts"]
        self.assertEqual([a["attempt_id"] for a in attempts], [first, second, third, fourth])
        self.assertEqual([a["status"] for a in attempts], ["failed", "cancelled", "interrupted", "running"])
        self.assertNotIn("finished_at_unix_ms", attempts[2])

    def test_legacy_terminal_read_is_a_projection_and_does_not_modify_any_old_file(self):
        old = {"schema_version": 2, "current_attempt_id": "last", "attempts": [
            {"attempt_id": "first", "status": "failed"},
            {"attempt_id": "previous", "status": "running"},
            {"attempt_id": "last", "status": "running"}]}
        manifest = self.read("task.json")
        manifest.update(status="success", phase="completed", summary_diagnostics={
            "pipeline_metrics": old, "vision_call_status": "text_llm_fallback",
            "visual_understanding": False, "summary_source": "text-llm"})
        storage.write_json(self.key, "pipeline_metrics.json", old)
        storage.write_json(self.key, "task.json", manifest)
        before = {path.name: path.read_bytes() for path in self.folder.glob("*.json")}
        loaded = storage.get_task(self.key)
        self.assertEqual(loaded.summary_diagnostics["vision_call_status"], "not_enabled")
        attempts = loaded.summary_diagnostics["pipeline_metrics"]["attempts"]
        self.assertEqual([a["status"] for a in attempts], ["failed", "interrupted", "completed"])
        self.assertNotIn("finished_at_unix_ms", attempts[-1])
        report = build_report(loaded)
        self.assertEqual([row["status"] for row in report["timings"]["attempts"]],
                         ["failed", "interrupted", "completed"])
        self.assertEqual(before, {path.name: path.read_bytes() for path in self.folder.glob("*.json")})


if __name__ == "__main__":
    unittest.main()
