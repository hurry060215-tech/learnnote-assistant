"""Use canonical document passages without opening a model connection."""

import unittest
from unittest.mock import patch

from app.qa_evidence import local_task_answer
from app.routers.library import api_material_ask
from app.skill_cards import skill_card


class MaterialPassageTests(unittest.TestCase):
    def ask(self, texts, question, skill="note.qa", exclude=()):
        anchors = [
            {"text": text, "evidence_id": f"e{number}", "locator": f"第 {number} 段",
             "metadata": {"review_required": number in exclude}, "source_type": "markdown"}
            for number, text in enumerate(texts, 1)
        ]
        with patch("app.routers.library.material_anchors", return_value=anchors) as read, \
                patch("openai.OpenAI") as remote:
            result = api_material_ask("selected", {"question": question, "skill_id": skill})
        read.assert_called_once_with("selected", 1000)
        remote.assert_not_called()
        self.assertEqual([i["evidence_id"] for i in result["citations"]], result["evidence_ids"])
        return result

    def test_late_hits_are_visible_and_the_browser_can_find_the_exact_original_span(self):
        for tail in ("", "说明文字。" * 500):
            with self.subTest(tail_length=len(tail)):
                text = "🌳İ" + "一般资料。" * 550 + "Topology 位于原段落中。" + tail
                result = self.ask([text], "What is topology?")
                self.assertEqual(result["evidence_ids"], ["e1"])
                citation, = result["citations"]
                piece = citation["excerpt"]
                self.assertIn("Topology", piece)
                self.assertIn(piece, result["answer"])
                self.assertLessEqual(len(piece), 1200)
                start = citation["excerpt_start"] * 2
                utf16 = text.encode("utf-16-le")
                self.assertEqual(utf16[start:start + len(piece.encode("utf-16-le"))], piece.encode("utf-16-le"))

    def test_selection_prioritizes_the_full_original_over_partial_matches(self):
        target = "梯度下降用于寻找函数的局部低点。"
        result = self.ask(["梯度沿着曲线的下降方向。", "其他介绍。" * 600 + target], target)
        self.assertEqual(result["evidence_ids"][0], "e2")
        self.assertIn(target, result["answer"])

    def test_local_video_excerpts_keep_a_late_term_and_do_not_rewrite_the_source(self):
        text = "背景与例子，" * 95 + "拓扑排序适用于有向无环图。"
        citation = {"text": text, "start": 60.0, "source": "transcript"}
        answer, citations = local_task_answer("拓扑排序是什么？", [citation])
        self.assertIn("拓扑排序适用于有向无环图。", answer)
        self.assertEqual(citations[0]["text"], text)
        self.assertEqual(citations[0]["start"], 60.0)

    def test_scan_requires_ocr_and_recognized_text_is_not_presented_as_verified(self):
        item = {"evidence_id": "scan-1", "text": "全年气温由现场观测员进行记录。", "locator": "page 1",
                "metadata": {"ocr_performed": True, "ocr_verified": False}}
        with patch("app.routers.library.material_anchors", return_value=[]), \
                patch("app.routers.library.get_material", return_value={"status":"ocr_required"}):
            response = api_material_ask("scan", {"question": "气温"})
        self.assertIn("开始本地 OCR", response["answer"])
        self.assertEqual(response["citations"], [])
        with patch("app.routers.library.material_anchors", return_value=[item]):
            result = api_material_ask("scan", {"question": "气温", "skill_id": "study.quiz"})
        self.assertEqual(result["mode"], "local_source_extract")
        self.assertIn("请对照原始 PDF", result["answer"])
        self.assertNotIn("## 参考答案", result["answer"])

    def test_question_words_alone_do_not_count_as_matches(self):
        for question, text in [
            ("什么是拓扑排序？", "下面介绍什么是天气观测。"),
            ("What is entropy?", "What is the recommended reading?"),
        ]:
            with self.subTest(question=question):
                response = self.ask([text], question)
                self.assertIn("没有找到相关原文", response["answer"])
                self.assertEqual(response["citations"], [])

    def test_catalog_and_shortcut_instructions_do_not_bias_sampling_toward_first_sections(self):
        texts = [("内容和例子。" if i < 8 else "") + f"第{i}次实验记录到室内最高气温为 {20 + i}°C。" for i in range(18)]
        for skill, prompt, count in [
            ("note.summary", skill_card("note.summary")["example"], 6),
            ("note.summary", "总结这份内容的核心观点，并给出对应出处", 6),
            ("study.quiz", skill_card("study.quiz")["example"], 3),
            ("study.quiz", "根据原文给出三道自测问题，并附上参考答案和出处", 3),
        ]:
            with self.subTest(skill=skill, prompt=prompt):
                result = self.ask(texts, prompt, skill)
                self.assertEqual(len(result["evidence_ids"]), count)
                self.assertEqual(result["evidence_ids"][0], "e1")
                self.assertEqual(result["evidence_ids"][-1], "e18")

    def test_focused_summary_and_quiz_stay_on_topic(self):
        texts = ["记录清晨的室内温度为 12°C，随后开始测量。" for _ in range(11)]
        texts.insert(7, "树荫下的路面温度为 34°C，比无遮阴的路面低。")
        for skill, prompt in [("note.summary", "总结树荫下的路面温度"), ("study.quiz", "关于树荫下的路面温度出题")]:
            with self.subTest(skill=skill):
                result = self.ask(texts, prompt, skill)
                self.assertEqual(result["evidence_ids"][0], "e8")
                self.assertIn("34°C", result["answer"])

    def test_requested_topic_must_appear_in_the_question_sentence(self):
        text = "房间温度为 19°C，随后移到外部测量。树荫下的气温为 22°C，本次测量时间为下午。"
        prompt = self.ask([text], "关于树荫下的气温出题", "study.quiz")
        self.assertIn("树荫下的气温为 ____°C", prompt["answer"])
        self.assertNotIn("房间", prompt["answer"])
        missing = self.ask([text], "关于拓扑排序出题", "study.quiz")
        self.assertEqual(missing["citations"], [])
        self.assertNotIn("## 参考答案", missing["answer"])

    def test_signed_decimals_thousands_and_repeats_never_leave_answer_fragments(self):
        for value in ("42", "1,240", "-12.5", "−5.25", "+18.75"):
            with self.subTest(value=value):
                text = f"测量值为 {value}°C，重复测量仍为 {value}°C，编号为 142 和 420。"
                answer = self.ask([text], "出题", "study.quiz")
                prompt, solution = answer["answer"].split("## 参考答案")
                self.assertIn("测量值为 ____°C，重复测量仍为 ____°C，编号为 142 和 420。", prompt)
                self.assertIn(text, solution)
                self.assertEqual(answer["citations"], [{"label": "第 1 段", "evidence_id": "e1"}])

    def test_practice_falls_back_to_another_eligible_anchor(self):
        texts = [f"地点 {i} 测定的全天最高温度为 {i + 10}°C，记录在表中。" for i in range(9)]
        result = self.ask(texts, "出题", "study.quiz", exclude=(1, 5, 9))
        self.assertEqual(len(result["citations"]), 3)
        self.assertFalse({"e1", "e5", "e9"} & set(result["evidence_ids"]))
