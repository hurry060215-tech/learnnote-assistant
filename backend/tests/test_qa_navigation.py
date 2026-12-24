"""Offline product answers and whole-document requests using synthetic lessons."""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import assistant_skills as skills, main, qa_evidence as qa
from app.library import _document_sections
from app.material_qa import document_response
from app.models import TaskOptions, TaskQuestionRequest, TaskRecord
from app.review_prose import REVIEW_MARKERS


def sample_lesson():
    parts = ["# 英语短语笔记", "## 日常交流表达"]
    terms = ["look up", "used to", "call off", "find out", "work out",
             "run into", "take after", "pick up", "check in", "look forward to"]
    for index, term in enumerate(terms, 1):
        meaning = "过去有的习惯，现在没有了。现在不成立。" if index == 2 else f"练习 {index} 的含义。"
        parts.extend([f"### {index}. {term}", "#### 解释", meaning, "#### 例句", f"练习 {index} 的例句。"])
    return "\n\n".join(parts)


class OfflineProductHelp(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        tmp = stack.enter_context(tempfile.TemporaryDirectory())
        stack.enter_context(patch.object(skills, "DATA_DIR", Path(tmp)))
        self.configure = stack.enter_context(patch("app.model_connections.resolve_model_options"))
        self.client = TestClient(main.app, base_url="http://127.0.0.1")
        self.addCleanup(self.client.close)

    def local_help(self, question):
        info = self.client.post("/api/assistant/route", json={
            "question": question, "skill": "auto", "has_source": True, "previous_skill": "general.chat",
        }).json()
        self.assertEqual(info["skill"]["id"], "product.help", info)
        self.assertFalse(info["reads_notes"])
        # Older clients may already have chosen general chat. Even then the
        # product answer must not configure or contact a model.
        result = self.client.post("/api/assistant/execute", json={
            "skill": "general.chat", "question": question, "conversation_id": "fixture",
        }).json()
        self.assertEqual(result["skill"]["id"], "product.help")
        self.assertEqual(result["source"], "local")
        self.assertFalse(result["execution"]["automatic_actions"])
        self.configure.assert_not_called()
        return result

    def test_review_notice_is_not_a_diagnosis_of_the_original_video(self):
        for question in ("【待核对：未找到支持来源 为什么你生成的很多都是这样的", "这个笔记中为什么显示待核对？",
                         "什么叫仅定位到来源？", "旧稿里写着推断：需回源核对"):
            with self.subTest(question=question):
                answer = self.local_help(question)["answer"]
                self.assertIn("直接支持", answer)
                self.assertIn("出处", answer)
                self.assertNotIn("VIP", answer)
                self.assertNotIn("没用扩展", answer)
                self.assertNotIn("下载失败", answer)

    def test_offline_extension_help_never_invents_store_or_other_browsers(self):
        for question in ("那你教我怎么弄扩展", "配对码在哪里", "怎样使用插件", "支持 Firefox 吗？", "怎么装火狐扩展"):
            with self.subTest(question=question):
                result = self.local_help(question)
                answer = result["answer"]
                for term in ("Chrome", "Edge", "manifest.json", "开发者模式", "chrome://extensions", "edge://extensions",
                             "设置 → 存储与连接 → 生成配对码", "8 位", "2 分钟"):
                    self.assertIn(term, answer)
                self.assertNotIn("Firefox", answer)
                self.assertNotIn("商店", answer)
                self.assertEqual(result["actions"][0]["id"], "settings_storage")
        for question in ("下一步呢", "再详细一点"):
            followup = skills.execute_global("product.help", question, conversation_id="fixture")
            self.assertIn("配对码", followup["answer"])
        self.configure.assert_not_called()

    def test_generation_and_setup_are_local_and_source_questions_stay_scoped(self):
        self.assertIn("AI 模型", self.local_help("笔记生成为什么这么慢？")["answer"])
        self.assertIn("step-3.7-flash", self.local_help("怎么接入 Step Plan")["answer"])
        for question, expected in (
            ("帮我扩展一下这个概念", "note.qa"), ("如何扩展词汇量？", "general.chat"),
            ("这篇资料中浏览器扩展的原理是什么？", "note.qa"),
            ("列出当前笔记的目录", "note.outline"), ("笔记生成目录", "note.outline"),
            ("你看我现在的这个文档呀", "note.qa"), ("你现在看看我正在看的文档", "note.qa"),
            ("请解释文档中关于 used to 的内容", "note.qa"),
        ):
            with self.subTest(question=question):
                self.assertEqual(skills.resolve_skill(question, "auto", True)["skill"]["id"], expected)
        self.assertTrue(skills.resolve_skill("请看看这份文档", "auto", False)["needs_source"])


class SourceNavigation(unittest.TestCase):
    def setUp(self):
        self.markdown = sample_lesson()
        self.notes = qa.note_evidence_chunks(self.markdown, source_id="synthetic")
        self.items = [{"source_type": "markdown", "title": "英语短语笔记", "text": text,
                       "locator": locator, "evidence_id": f"paragraph-{i}"}
                      for i, (locator, text) in enumerate(_document_sections(self.markdown, ".md"), 1)]

    def rank(self, question):
        return qa.rank_citations_for_question(self.notes, qa.question_terms(question), sanitize_citations=list)

    def test_incidental_now_does_not_displace_overview(self):
        question = "你看我现在的这个文档呀"
        self.assertFalse(qa.is_follow_up_question(question))
        self.assertFalse(qa.is_follow_up_question("请看这份文档"))
        before = deepcopy((self.notes, self.items))
        chosen = self.rank(question)
        answer, citations = qa.local_task_answer(question, chosen)
        document = document_response(self.items, question, "note.qa", lambda _: False)
        for displayed in (answer, qa.qa_evidence_prompt(chosen), document["answer"]):
            for term in ("1. look up", "2. used to", "10. look forward to", "目录节选"):
                self.assertIn(term, displayed)
            self.assertNotIn("__source_", displayed)
        self.assertEqual(len(citations), 6)
        self.assertTrue(all(item["source_id"] == "synthetic" for item in citations))
        self.assertEqual((self.notes, self.items), before)
        self.assertEqual(document["evidence_ids"][0], "paragraph-5")
        self.assertEqual(document["evidence_ids"][-1], self.items[-1]["evidence_id"])

    def test_timecodes_and_generic_subsections_leave_room_for_the_explanation(self):
        text = ("# Course\n## Overview\nOpening paragraph.\n## Topics\n"
                "### 1. warm front\n\n[00:53]\n#### 结论\n暖空气接近冷空气。\n"
                "#### 解释\n这里比较两团空气的移动方向。\n"
                "#### 材料示例\nWarm front. Warm front. Warm front.\n"
                "#### 使用条件\nWarm front 还需比较湿度。\n"
                "### 2. cold front\n#### 解释\n冷空气推动。")
        notes = qa.note_evidence_chunks(text, source_id="synthetic")
        self.assertFalse(any(row["text"] == "[00:53]" for row in notes))
        selection = qa.rank_citations_for_question(notes, qa.question_terms("warm front 是什么意思？"),
                                                   sanitize_citations=list)
        answer = qa.local_task_answer("warm front 是什么意思？", selection)[0]
        self.assertIn("暖空气接近冷空气", answer)
        self.assertIn("1. warm front > 解释", answer)
        overview = qa.rank_citations_for_question(notes, set(), sanitize_citations=list)
        self.assertEqual(overview[0]["section_outline"].count("1. warm front"), 1)

    def test_subject_is_retained_for_repeated_explanations_and_exact_english_phrase(self):
        question = "这份资料里的 used to 是什么意思？"
        chosen = self.rank(question)
        answer = qa.local_task_answer(question, chosen)[0]
        material = document_response(self.items, question, "note.qa", lambda _: False)
        for shown in (answer, qa.qa_evidence_prompt(chosen), material["answer"]):
            self.assertIn("2. used to > 解释", shown)
            self.assertIn("过去有的习惯", shown)
            self.assertNotIn("6. run into", shown)
            self.assertNotIn("目录节选", shown)
        self.assertEqual(material["evidence_ids"], ["paragraph-10", "paragraph-12"])

    def test_actual_prompt_uses_current_scope_and_keeps_transcript_only_requests_strict(self):
        task = TaskRecord(id="synthetic", title="短语", source_type="local", created_at="", updated_at="")
        transcript = {"segments": [{"start": i * 180, "end": i * 180 + 3,
                                    "text": f"字幕练习 {i}"} for i in range(8)]}
        opts = TaskOptions(llm_base_url="https://example.invalid/v1", llm_api_key="fixture")
        with (patch.object(main, "read_note", return_value=self.markdown),
              patch.object(main, "read_transcript", return_value=transcript),
              patch.object(main, "read_visual_index", return_value={}),
              patch.object(main, "_recent_qa_history") as history,
              patch("app.assistant_stream.qa_completion", return_value="回答 [E1]") as complete):
            main._answer_task_question(task, TaskQuestionRequest(
                skill_id="note.qa", question="你看我现在的这个文档呀", options=opts))
            history.assert_not_called()
            prompt = complete.call_args.kwargs["messages"][-1]["content"]
            for fragment in ("目录节选", "10. look forward to", "字幕练习 0", "字幕练习 7"):
                self.assertIn(fragment, prompt)
            strict = main._answer_task_question(task, TaskQuestionRequest(
                skill_id="note.qa", question="只根据字幕讲讲 used to", options=opts))
            self.assertTrue(all(c["source"] == "transcript" for c in strict["citations"]))
            self.assertNotIn("日常交流表达", complete.call_args.kwargs["messages"][-1]["content"])

    def test_old_labels_leave_qa_but_not_quotes_code_or_uploaded_materials(self):
        marker = REVIEW_MARKERS["located_only"]
        note = f"## 主题\n\n{marker}正文。\n\n> {marker}引用。\n\n~~~md\n### 示例\n{marker}代码。\n~~~\n\n结尾。"
        chunks = qa.note_evidence_chunks(note)
        self.assertEqual(chunks[0]["text"], "正文。")
        self.assertIn(marker, chunks[1]["text"])
        self.assertIn(marker, chunks[2]["text"])
        self.assertEqual(chunks[-1]["label"], "主题")
        self.assertEqual(len(qa.note_evidence_chunks(self.markdown, limit=0)), 0)
        self.assertEqual(qa.note_evidence_chunks(self.markdown, limit=3)[-1]["text"], "练习 10 的例句。")
        stored = [{"source":"note", "text":marker + "历史正文。"},
                  {"source":"transcript", "text":marker + "原话。"},
                  {"source":"note", "source_kind":"material", "text":marker + "文档原文。"}]
        before = deepcopy(stored)
        projected = qa.sanitize_citations(stored, is_trusted=lambda _:True)
        self.assertEqual(stored, before)
        self.assertEqual(projected[0]["text"], "历史正文。")
        self.assertEqual(projected[1:], before[1:])
