import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import assistant_skills
from app.routers.library import api_material_ask
from app.routers.system import assistant_skill_catalog
from app.skill_cards import skill_card


class StudioSkillsTests(unittest.TestCase):
    def test_home_artwork_is_served_as_webp(self):
        from fastapi.testclient import TestClient
        from app.main import app
        client = TestClient(app, base_url="http://127.0.0.1")
        self.addCleanup(client.close)
        response = client.get("/web/reading-desk.webp")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "image/webp")
        self.assertEqual(response.content[8:12], b"WEBP")

    def test_catalog_has_a_bundled_guide_for_every_registered_handler(self):
        catalog = assistant_skill_catalog()["skills"]
        self.assertEqual(len(catalog), 8)
        for card in catalog:
            self.assertTrue(card["example"] and card["guide"] and card["description"])
            self.assertEqual(card["slug"], card["id"].replace(".", "-"))
            self.assertNotIn("guide", assistant_skills.BY_ID[card["id"]])
            self.assertTrue((Path(assistant_skills.__file__).parent / "skills" / card["slug"] / "SKILL.md").is_file())

    def test_unregistered_card_never_opens_a_file(self):
        with patch.object(Path, "read_text") as read:
            for unknown in ("../other", "note-qa", "note.qa.extra", "unknown"):
                with self.subTest(unknown=unknown), self.assertRaises(KeyError):
                    skill_card(unknown)
            read.assert_not_called()

    def test_packaged_skills_use_the_desktop_data_tree(self):
        self.addCleanup(skill_card.cache_clear)
        with tempfile.TemporaryDirectory() as bundle, patch.object(sys, "_MEIPASS", bundle, create=True):
            path = Path(bundle) / "backend/app/skills/note-qa/SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text("---\nname: note-qa\ndescription: Test\n---\n\n# Demo\n\n> Test\n\nPackaged fixture", encoding="utf-8")
            skill_card.cache_clear()
            self.assertEqual(skill_card("note.qa")["guide"], "Packaged fixture")

    def test_explicit_source_and_search_intent_outweigh_incidental_software_terms(self):
        cases = {
            "总结这份笔记中关于模型配置的说明。": "note.summary",
            "请解释这份资料里的工作台按钮设计。": "note.qa",
            "请在资料库搜索关于登录的原始记录。": "library.search",
            "如何配置 LearnNote 的模型？": "product.help",
            "怎么导出当前笔记为 Word？": "product.help",
            "这份笔记如何导出？": "product.help",
            "解释一下贝叶斯公式": "general.chat",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                planned = assistant_skills.resolve_skill(text, "auto", True)
                self.assertEqual(planned["skill"]["id"], expected)
                self.assertFalse(planned["automatic_actions"])
        self.assertTrue(assistant_skills.resolve_skill("总结这份笔记中关于设置的部分", "auto", False)["needs_source"])
        self.assertEqual(assistant_skills.resolve_skill("如何导出？", "note.qa", True)["skill"]["id"], "note.qa")

    def test_local_practice_respects_eligibility_and_returns_readable_anchor(self):
        text = "无遮阴处的路面为 42°C，树荫下为 34°C。"
        item = {"text": text, "evidence_id": "source-1", "locator": "第 2 页", "source_type": "pdf"}
        with patch("app.routers.library.material_anchors", return_value=[item]), patch("openai.OpenAI") as model:
            answer = api_material_ask("demo", {"question": "出题", "skill_id": "study.quiz"})
            self.assertEqual(answer["mode"], "local_source_practice")
            prompt, key = answer["answer"].split("## 参考答案")
            self.assertNotIn("42", prompt)
            self.assertIn(text, key)
            self.assertEqual(answer["citations"], [{"label": "第 2 页", "evidence_id": "source-1"}])
            item["metadata"] = {"review_required": True}
            fallback = api_material_ask("demo", {"question": "出题", "skill_id": "study.quiz"})
            self.assertEqual(fallback["mode"], "local_source_extract")
            self.assertNotIn("## 参考答案", fallback["answer"])
            model.assert_not_called()
