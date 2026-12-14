"""Production connection, SDK request and task QA paths with an in-memory provider."""
import json
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import httpx2
import openai
from fastapi.testclient import TestClient

from app import assistant_skills, main, model_capabilities, model_connections, summarizer, token_usage
from app.models import TaskOptions, TaskQuestionRequest, TaskRecord, TranscriptResult, TranscriptSegment
from app.step_plan import BASE_URL, DEFAULT_MODEL


class StepPlanTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.directory = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        for module in (assistant_skills, model_connections, model_capabilities, token_usage):
            self.stack.enter_context(patch.object(module, "DATA_DIR", self.directory))
        self.stack.enter_context(patch.object(model_connections, "connection_storage", return_value="session"))
        self.stack.enter_context(patch.dict(model_connections._selected_sessions, clear=True))
        self.client = TestClient(main.app, base_url="http://127.0.0.1:8765")
        self.addCleanup(self.client.close)
        self.headers = {"Origin": "http://127.0.0.1:8765"}
        self.draft = {"base_url": BASE_URL, "provider": "step-plan", "model": DEFAULT_MODEL,
                      "api_key": "fixture-subscription-key"}
        self.requests = []
        self.status = 200
        self.answer = "OK"
        self.finish_reason = "stop"
        real_client = openai.OpenAI

        def isolated_client(**options):
            http = httpx2.Client(transport=httpx2.MockTransport(self.provider), trust_env=False)
            self.stack.callback(http.close)
            return real_client(**options, http_client=http)

        self.stack.enter_context(patch.object(openai, "OpenAI", isolated_client))

    def provider(self, request):
        self.assertEqual(request.url.host, "api.stepfun.com")
        self.assertIn(request.url.path, ("/step_plan/v1/models", "/step_plan/v1/chat/completions"))
        self.assertEqual(request.headers["authorization"], "Bearer fixture-subscription-key")
        body = json.loads(request.content) if request.content else {}
        self.requests.append((request.url.path, body))
        if self.status != 200:
            return httpx2.Response(self.status, json={"error": {"message": "private-provider-diagnostic", "code": "fixture"}})
        if request.url.path.endswith("/models"):
            return httpx2.Response(200, json={"data": [{"id": DEFAULT_MODEL}]})
        return httpx2.Response(200, json={"id": "fixture", "model": DEFAULT_MODEL, "created": 1,
            "object": "chat.completion", "choices": [{"index": 0, "finish_reason": self.finish_reason,
            "message": {"role": "assistant", "content": self.answer, "reasoning_content": "private-provider-reasoning"}}]})

    def probe(self, mode="chat", **overrides):
        return self.client.post("/api/model/setup/check", json={**self.draft, "mode": mode, **overrides})

    def save(self, **overrides):
        return self.client.put("/api/model/connection", headers=self.headers, json={**self.draft, **overrides})

    def test_preset_manual_selection_and_saved_connection_reach_the_subscription_path(self):
        preset = next(p for p in self.client.get("/api/model/providers").json()["providers"] if p["key"] == "step-plan")
        self.assertEqual((preset["base_url"], preset["model"]), (BASE_URL, DEFAULT_MODEL))
        catalog = self.probe("models", provider="custom", base_url=BASE_URL + "/").json()
        self.assertEqual(catalog["models"], [DEFAULT_MODEL])
        self.assertEqual(catalog["model_details"][0]["capability_source"], "official_catalog")
        saved = self.save(provider="custom")
        self.assertTrue(saved.json()["configured"])
        self.assertNotIn(self.draft["api_key"], saved.text)
        self.assertNotIn(self.draft["api_key"], (self.directory / "model-connection.json").read_text(encoding="utf-8"))
        self.assertEqual(self.client.get("/api/model/connection").json()["model"]["base_url"], BASE_URL)
        checked = self.probe(provider="custom", api_key="", use_saved_connection=True).json()
        self.assertTrue(checked["ok"])
        self.assertEqual(checked["provider_name"], "step-plan")
        self.assertEqual(self.requests[-1][1]["reasoning_effort"], "low")
        self.assertGreater(self.requests[-1][1]["max_tokens"], 4)
        self.answer = "The sample is at 20 degrees. [E1]"
        task = TaskRecord(id="a123456789bc", title="Synthetic temperature", source_type="local", created_at="", updated_at="")
        evidence = {"source": "transcript", "text": "The sample is at 20 degrees.", "label": "00:01"}
        with patch.object(main, "_task_qa_context", return_value=("synthetic context", [evidence])):
            result = main._answer_task_question(task, TaskQuestionRequest(question="What is the sample temperature?"))
        self.assertEqual((result["source"], result["provider"], result["model"]), ("llm", "step-plan", DEFAULT_MODEL))
        self.assertEqual(result["answer"], self.answer)
        path, body = self.requests[-1]
        self.assertEqual(path, "/step_plan/v1/chat/completions")
        self.assertEqual(body["model"], DEFAULT_MODEL)
        self.assertNotIn("private-provider", str(result))
        other = TaskOptions(llm_base_url="https://api.stepfun.com/v1", use_saved_connection=True)
        self.assertEqual(model_connections.connected_api_key(other), "")

    def test_text_note_uses_saved_model_and_publishes_only_final_content(self):
        self.assertTrue(self.save().json()["configured"])
        statement = "路面在树荫下比阳光下温度低。"
        transcript = TranscriptResult(source="browser-subtitle", full_text=statement,
                                      segments=[TranscriptSegment(start=0, end=8, text=statement)])
        self.answer = "# 街区温度\n\n## 路面观测\n\n" + statement
        note, source, _warning = summarizer.summarize_with_diagnostics(
            "街区温度", transcript, [], TaskOptions(content_mode="text"))
        self.assertEqual(source, "text-llm")
        self.assertIn(statement, note)
        self.assertNotIn("private-provider", note)
        self.assertEqual(self.requests[-1][0], "/step_plan/v1/chat/completions")
        self.assertEqual(self.requests[-1][1]["model"], DEFAULT_MODEL)

    def test_wrong_model_or_plan_address_fails_before_sending_or_saving(self):
        for provider in ("step-plan", "custom"):
            with self.subTest(provider=provider):
                for response in (self.probe(provider=provider, model=" step "), self.save(provider=provider, model="step")):
                    self.assertEqual(response.status_code, 422)
                    self.assertIn(DEFAULT_MODEL, response.json()["detail"]["message"])
            for endpoint in ("https://api.stepfun.com/v1", BASE_URL + "/chat/completions", "https://api.stepfun.com:8443/step_plan/v1"):
                self.assertEqual(self.probe(provider=provider, base_url=endpoint).status_code, 422)
        self.assertEqual(self.save(base_url="https://api.openai.com/v1").status_code, 422)
        self.assertEqual(self.probe(base_url="https://api.openai.com/v1").status_code, 422)
        self.assertEqual(self.requests, [])
        self.assertFalse((self.directory / "model-connection.json").exists())

    def test_list_failure_keeps_manual_use_and_provider_output_private(self):
        self.status = 405
        result = self.probe("models").json()
        self.assertFalse(result["ok"])
        self.assertEqual(result["code"], "model_list_unavailable")
        self.assertIn("手动", result["message"])
        for status, code in ((401,"invalid_api_key"), (403,"step_plan_access_denied"),
                             (402,"step_plan_quota"), (404,"model_not_found"), (429,"quota_or_rate_limit")):
            with self.subTest(status=status):
                self.status = status
                result = self.probe().json()
                self.assertFalse(result["ok"])
                self.assertEqual(result["code"], code)
                self.assertNotIn("private-provider", str(result))
                self.assertNotIn(self.draft["api_key"], str(result))
        self.status = 200
        self.answer = None
        result = self.probe().json()
        self.assertEqual(result["code"], "empty_model_response")
        self.assertNotIn("private-provider", str(result))

    def test_image_check_requires_a_correct_answer_and_records_only_that_model(self):
        self.answer = "blue red"
        self.assertFalse(self.probe("vision").json()["ok"])
        self.assertFalse(model_capabilities.image_probe_verified(BASE_URL, DEFAULT_MODEL))
        self.answer = "red blue"
        self.assertTrue(self.probe("vision").json()["ok"])
        self.assertTrue(model_capabilities.image_probe_verified(BASE_URL, DEFAULT_MODEL))
        self.assertFalse(model_capabilities.image_probe_verified("https://api.stepfun.com/v1", DEFAULT_MODEL))
        self.assertFalse(main.llm_model_supports_vision(BASE_URL, "step-3.5-flash"))

    def test_empty_or_truncated_replies_are_not_completed_answers(self):
        self.assertTrue(self.save().json()["configured"])
        task = TaskRecord(id="abc123def456", title="Synthetic note", source_type="local", created_at="", updated_at="")
        citation = {"source": "transcript", "text": "路面温度是 42°C。", "label": "00:01"}
        for reason, content, expected in (("stop", None, "empty_model_response"),
                                          ("length", "partial-provider-output", "answer_incomplete")):
            with self.subTest(reason=reason):
                self.finish_reason, self.answer = reason, content
                before = len(self.requests)
                self.assertEqual(self.probe().json()["code"], expected)
                result = assistant_skills.execute_global("general.chat", "说一句话", conversation_id="test-topic")
                self.assertEqual(result["execution"]["state"], "failed")
                with patch.object(main, "_task_qa_context", return_value=("fixture transcript", [citation])):
                    qa = main._answer_task_question(task, TaskQuestionRequest(question="温度是多少？"))
                self.assertEqual(qa["source"], "local-extractive")
                self.assertIn("路面温度是 42", qa["answer"])
                self.assertNotEqual(qa["warning"], "missing_api_key")
                self.assertNotIn("private-provider", str((result, qa)))
                self.assertNotIn("partial-provider-output", str((result, qa)))
                self.assertEqual(len(self.requests) - before, 3)
