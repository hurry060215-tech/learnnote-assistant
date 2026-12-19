"""Use canonical document passages without opening a model connection."""

import unittest
from unittest.mock import patch

from app.material_qa import _terms
from app.qa_evidence import local_task_answer
from app.routers.library import api_material_ask
from app.skill_cards import skill_card


class MaterialPassageTests(unittest.TestCase):
    def test_question_counts_leave_topic_numbers_and_place_names_intact(self):
        for count in ("三道", "10道", "两道", "１２道"):
            with self.subTest(count=count):
                self.assertEqual(_terms(f"根据原文给出{count}自测问题", True), [])
        self.assertIn("2026", _terms("总结 2026 年的记录", True))
        self.assertIn("五道口", _terms("总结五道口", True))
        self.assertIn("0102030405060708", _terms("关于 0102030405060708 出题", True))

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
                self.assertEqual(citation["matched_text"], "Topology")
                self.assertIn(piece, result["answer"])
                self.assertLessEqual(len(piece), 1200)
                start = citation["excerpt_start"] * 2
                utf16 = text.encode("utf-16-le")
                self.assertEqual(utf16[start:start + len(piece.encode("utf-16-le"))], piece.encode("utf-16-le"))

    def test_nested_highlights_use_utf16_for_the_original_and_excerpt(self):
        term = "🌿光合作用"
        original = "🌳草地的观察。" * 265 + term + "需要阳光。" * 240
        answer = self.ask([original], term)
        citation, = answer["citations"]
        full = original.encode("utf-16-le")
        piece = citation["excerpt"].encode("utf-16-le")
        offset = 2 * citation["excerpt_start"]
        self.assertEqual(full[offset:offset + len(piece)], piece)
        start = 2 * citation["match_start"]
        self.assertEqual(term, citation["matched_text"])
        self.assertEqual(piece[start:start + len(term.encode("utf-16-le"))], term.encode("utf-16-le"))
        summary = self.ask([original], skill_card("note.summary")["example"], "note.summary")
        self.assertNotIn("matched_text", summary["citations"][0])
        self.assertNotIn("match_start", summary["citations"][0])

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

    def test_earlier_prompt_does_not_reveal_later_measurement_and_vice_versa(self):
        rows = [
            "路面读数是四十二摄氏度，树荫下是三十四摄氏度。",
            "The lab temperature was 34.0 °C before the ice dropped it to 8 degrees Celsius.",
            "第二处观测到 42.0℃，风速未测量，不能推断变化。",
        ]
        answer = self.ask(rows, "出题", "study.quiz")
        prompts, solutions = answer["answer"].split("## 参考答案")
        self.assertIn("路面读数是____摄氏度，树荫下是三十四摄氏度。", prompts)
        self.assertIn("34.0 °C before the ice dropped it to ____ degrees Celsius", prompts)
        self.assertNotIn("42", prompts)
        self.assertEqual(answer["evidence_ids"], ["e1", "e2"])
        self.assertIn(rows[0], solutions)
        self.assertIn(rows[1], solutions)
        self.assertNotIn(rows[2], solutions)

    def test_concepts_are_not_given_away_by_other_prompts(self):
        rows = [
            "惯性是物体保持静止或匀速直线运动状态的性质。",
            "质量是衡量物体惯性大小的物理量。",
            "速度是描述物体运动快慢与方向的物理量。",
        ]
        answer = self.ask(rows, "出题", "study.quiz")
        prompts, _ = answer["answer"].split("## 参考答案")
        self.assertNotIn("惯性", prompts)
        self.assertNotIn("速度", prompts)
        self.assertEqual(answer["evidence_ids"], ["e1", "e3"])

    def test_numbers_are_compared_literally_without_converting_units(self):
        for text, expected in [
            ("实验场地的长度为一千米，复测时记录为 1,000 m。", "实验场地的长度为____米，复测时记录为 ____ m。"),
            ("该路段的长度为三十千米，复测时记录为 30 km。", "该路段的长度为____千米，复测时记录为 ____ km。"),
            ("第一个箱子的净重为三十千克，复测为 30 kg。", "第一个箱子的净重为____千克，复测为 ____ kg。"),
            ("观测时气温为三十摄氏度，第二处温度也是 30.0°C。", "观测时气温为____摄氏度，第二处温度也是 ____°C。"),
            ("The track measures 1,240 metres, confirmed as 1240 m.", "The track measures ____ metres, confirmed as ____ m."),
            ("同一路段长 ２．５ 公里，重新测量后为 2.50 km。", "同一路段长 ____ 公里，重新测量后为 ____ km。"),
        ]:
            with self.subTest(text=text):
                result = self.ask([text], "出题", "study.quiz")
                prompts, answers = result["answer"].split("## 参考答案")
                self.assertIn(expected, prompts)
                self.assertIn(text, answers)

    def test_ambiguous_values_tables_code_and_unparsed_words_preserve_extracts(self):
        for text in [
            "室内温度为 30°C，桌子的净重为 30 千克。",
            "| 地点 | 温度 | 湿度 |\n|---|---|---|\n| 测量点 A | 42°C | 31% |",
            "测量点 A\t实验区域西侧\t42°C\t相对湿度 31%",
            "```text\nThe air temperature was 38°C on Tuesday.\n```",
            "The sample remained in place for one hundred twenty seconds.",
            "该项的人工记录有疑问，样品的重量共一百一千克。",
            "上次记录是一百一米，含义需重新核对。",
        ]:
            with self.subTest(text=text):
                answer = self.ask([text], "出题", "study.quiz")
                self.assertEqual(answer["mode"], "local_source_extract")
                self.assertIn(text, answer["answer"])
                self.assertNotIn("## 参考答案", answer["answer"])

    def test_practice_falls_back_to_another_eligible_anchor(self):
        texts = [f"地点 {i} 测定的全天最高温度为 {i + 10}°C，记录在表中。" for i in range(9)]
        result = self.ask(texts, "出题", "study.quiz", exclude=(1, 5, 9))
        self.assertEqual(len(result["citations"]), 3)
        self.assertFalse({"e1", "e5", "e9"} & set(result["evidence_ids"]))
