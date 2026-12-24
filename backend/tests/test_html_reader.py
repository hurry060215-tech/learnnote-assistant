"""Presentation and data boundaries of shareable offline notes."""
from types import SimpleNamespace
import unittest

from lxml import etree

from app.document_exports import build_html_export
from app.review_presentation import LOCATION_MARKER


class HtmlReaderTests(unittest.TestCase):
    task = SimpleNamespace(
        id="offline-reader", title="Air & surface",
        page_url="https://example.org/lesson?v=air&token=DO_NOT_SHARE",
    )

    def test_local_type_and_print_settings_remain_bounded(self):
        settings = {"orientation": "landscape", "font_family": "SimSun", "font_size": 18,
                    "line_height": 2, "margin_top": 22, "margin_right": 13,
                    "margin_bottom": 19, "margin_left": 29}
        artifact = build_html_export(self.task, "地表温差和空气温差。", export_options=settings)
        root = etree.HTML(artifact.content)
        css = root.findtext("head/style")
        self.assertIn("size: A4 landscape", css)
        self.assertIn("margin: 22.0mm 13.0mm 19.0mm 29.0mm", css)
        self.assertIn("--size: 18.0pt", css)
        self.assertIn("--leading: 2.0", css)
        self.assertIn('"SimSun"', css)
        self.assertEqual(artifact.font_name, "SimSun")
        self.assertNotIn("@font-face", css)
        self.assertNotIn("url(", css)
        self.assertFalse(root.xpath("//link|//script|//base"))
        self.assertNotIn("DO_NOT_SHARE", artifact.content.decode())

        injected = '</style><script src="https://example.org/bad"></script>'
        hostile = build_html_export(self.task, "**标题**", export_options=dict.fromkeys(settings, injected))
        self.assertNotIn(injected, hostile.content.decode())
        self.assertFalse(etree.HTML(hostile.content).xpath("//script|//link"))
        self.assertEqual(hostile.font_name, "Microsoft YaHei")

    def test_contents_links_only_once_to_review_group_and_keeps_per_claim_navigation(self):
        note = ("## 原话\n\n" + LOCATION_MARKER + " 第一条。\n\n## 原话\n\n"
                + LOCATION_MARKER + " 第二条。\n\n[外部来源](https://example.org/clip?t=61)")
        artifact = build_html_export(self.task, note, export_options={"include_toc": True},
                                     annotations="再对比两个测点。")
        root = etree.HTML(artifact.content)
        self.assertEqual(root.findtext("head/title"), self.task.title)
        self.assertEqual(root.findtext("body/main/h1"), self.task.title)
        contents = root.xpath('//nav[@aria-label="目录"]//a/@href')
        self.assertEqual(contents[:2], ["#section-原话", "#section-原话-2"])
        self.assertEqual(len(contents), 4)  # 2 chapters, review group and personal note.
        review = root.xpath('//details[@class="source-review"]')[0]
        self.assertEqual(contents[2], "#" + review.get("id"))
        self.assertNotIn("open", review.attrib)
        self.assertEqual(len(review.xpath(".//h3")), 2)
        for link in root.xpath("//a"):
            url = link.get("href")
            if url.startswith("#"):
                self.assertEqual(len(root.xpath('//*[@id=$id]', id=url[1:])), 1)
                self.assertNotIn("target", link.attrib)
            else:
                self.assertEqual(link.get("target"), "_blank")
                self.assertIn("noreferrer", link.get("rel"))
        self.assertTrue(root.xpath('//a[@href="#section-来源核对-2"]'))
        self.assertTrue(root.xpath('//a[@href="https://example.org/clip?t=61"]'))

    def test_table_and_code_have_keyboard_access_and_preserve_original_content(self):
        note = ("| 城市 | 温度 |\n| --- | --- |\n| 重庆 | 33°C |\n\n"
                "~~~python\nif city:\n    print('<温度>')  \n~~~")
        root = etree.HTML(build_html_export(self.task, note).content)
        headers = root.xpath('//div[@role="region" and @tabindex="0"]//thead//th[@scope="col"]/text()')
        self.assertEqual(headers, ["城市", "温度"])
        self.assertEqual(root.xpath("//tbody/tr/td/text()"), ["重庆", "33°C"])
        self.assertEqual(root.xpath('//pre[@tabindex="0"]/code/text()'), ["if city:\n    print('<温度>')  "])

    def test_empty_selection_has_a_warning_and_never_includes_omitted_data(self):
        artifact = build_html_export(self.task, "Private draft", annotations="Private annotation",
                                     export_options={"include_note": False, "include_annotations": False,
                                                     "include_source_link": False})
        self.assertIn("empty_export_content", artifact.warnings)
        root = etree.HTML(artifact.content)
        self.assertFalse(root.xpath("//a|//script|//nav"))
        self.assertNotIn("Private", artifact.content.decode())
        self.assertNotIn("example.org", artifact.content.decode())
        self.assertNotIn("Cookie", root.findtext("body/main/footer"))
        self.assertNotIn("empty_export_content", build_html_export(
            self.task, "Private draft", annotations="Only annotations",
            export_options={"include_note": False}).warnings)
