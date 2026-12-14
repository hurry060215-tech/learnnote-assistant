"""Exercise saved note QA and streaming against synthetic task-owned artifacts."""
import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main, model_connections, storage
from app.models import TaskRecord


class SavedNoteQATests(unittest.TestCase):
    task_id = "abc123def456"

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        data = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        tasks = data / "tasks"
        stack.enter_context(patch.object(storage, "TASK_DIR", tasks))
        stack.enter_context(patch.object(model_connections, "DATA_DIR", data))
        stack.enter_context(patch.object(model_connections, "connection_storage", return_value="session"))
        root = tasks / self.task_id
        root.mkdir(parents=True)
        transcript = root / "transcript.json"
        segments = [{"start": i * 180, "end": i * 180 + 12,
                     "text": f"第 {i + 1} 个观测站的路面和气温需要分别记录。"} for i in range(18)]
        transcript.write_text(json.dumps({"source": "browser-subtitle", "segments": segments},
                                         ensure_ascii=False), encoding="utf-8")
        task = TaskRecord(id=self.task_id, source_type="local", title="虚构的观测课程",
                          created_at="", updated_at="", transcript_path=str(transcript))
        (root / "task.json").write_text(task.model_dump_json(), encoding="utf-8")
        self.prompts = []

        def completion(**kwargs):
            self.prompts.append(kwargs["messages"])
            return "示例回答 [E1]"

        stack.enter_context(patch("app.assistant_stream.qa_completion", side_effect=completion))
        self.client = TestClient(main.app, base_url="http://127.0.0.1")
        self.addCleanup(self.client.close)
        self.endpoint = f"/api/tasks/{self.task_id}/qa"
        self.options = {"llm_base_url": "https://fixture.invalid/v1",
                        "llm_api_key": "fictional-qa-key", "llm_model": "fixture"}

    def ask(self, question, *, stream=False, **fields):
        response = self.client.post(self.endpoint + ("/stream" if stream else ""),
                                    json={"question": question, "options": self.options, **fields})
        self.assertEqual(response.status_code, 200, response.text)
        if stream:
            self.assertIn("event: result", response.text)
        else:
            return response.json()

    def test_new_and_continued_topics_isolate_prompts_but_keep_old_history(self):
        legacy = self.ask("Legacy question on sample material.")
        self.assertNotIn("topic_id", legacy["history_item"])
        first = self.ask("Topic A measurement exercise.", conversation_id="A")
        for index in range(5):
            self.ask(f"Topic B measurement exercise {index}.", conversation_id="B")
        self.ask("继续", conversation_id="new-topic")
        self.assertEqual(len(self.prompts[-1]), 2)  # System prompt and this turn only.
        self.ask("继续", conversation_id="A", stream=True)
        previous = [turn["content"] for turn in self.prompts[-1][1:-1]]
        self.assertEqual(previous, ["Topic A measurement exercise."])
        self.ask("那为什么？")
        self.assertEqual([turn["content"] for turn in self.prompts[-1][1:-1]], ["Legacy question on sample material."])
        archive = self.client.get(self.endpoint).json()["items"]
        self.assertEqual(len(archive), 10)
        self.assertEqual(archive[1]["id"], first["history_item"]["id"])
        self.assertEqual(archive[1]["topic_id"], archive[-2]["topic_id"])
        self.assertNotEqual(archive[1]["topic_id"], archive[2]["topic_id"])

    def test_topic_validation_is_additive_and_optional(self):
        for topic in ("a" * 65, "contains whitespace"):
            with self.subTest(topic=topic):
                response = self.client.post(self.endpoint, json={"question": "继续", "conversation_id": topic})
                self.assertEqual(response.status_code, 422)
        self.assertEqual(self.prompts, [])

    def test_legacy_array_archive_remains_available_only_to_legacy_followups(self):
        storage.write_json(self.task_id, main.QA_HISTORY_FILE, [
            {"id": "existing-turn", "question": "Old saved question.", "answer": "Original answer.", "citations": []}
        ])
        self.ask("继续", conversation_id="fresh")
        self.assertEqual(len(self.prompts[-1]), 2)
        self.ask("继续")
        self.assertEqual([turn["content"] for turn in self.prompts[-1][1:-1]], ["Old saved question."])
        original = self.client.get(self.endpoint).json()["items"][0]
        self.assertEqual(original["id"], "existing-turn")
        self.assertEqual(original["answer"], "Original answer.")

    def test_quiz_and_summary_include_both_ends_of_a_long_saved_transcript(self):
        for skill in ("study.quiz", "note.summary"):
            with self.subTest(skill=skill):
                result = self.ask("梳理整堂观测课程", skill_id=skill, conversation_id="lesson")
                stamps = [row["start"] for row in result["citations"]]
                self.assertEqual(len(stamps), 6)
                self.assertEqual(stamps, sorted(set(stamps)))
                self.assertEqual(stamps[0], 0)
                self.assertEqual(stamps[-1], 3060)
                self.assertTrue(any(1200 < t < 2000 for t in stamps))
                self.assertIn("第 18 个观测站", self.prompts[-1][-1]["content"])
                self.assertTrue(all(row["source_id"] == self.task_id for row in result["citations"]))
