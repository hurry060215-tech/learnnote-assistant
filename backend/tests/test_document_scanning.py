"""Preserve literal markers and measurement offsets in imported notes."""
import unittest

from app.markdown_structure import _starts_list_item, structural_lines
from app.study_quiz import _numbers


class DocumentScanningTests(unittest.TestCase):
    def test_markers_require_a_separator_and_keep_unicode_decimal_lists(self):
        for text in ("- item", "*\titem", "+  ", "4) step", "０１２.\u3000资料", "١٠. item", "001. 3"):
            with self.subTest(text=text):
                self.assertTrue(_starts_list_item(text))
        for text in ("", "7.", "3", "2.5°C", "12)word", "². note", "一、", "# heading", "-2 °C"):
            with self.subTest(text=text):
                self.assertFalse(_starts_list_item(text))

    def test_nested_lists_and_literal_code_keep_their_original_lines(self):
        lines = ["1. A", "    2) B", "", "end", "    3. code", "```", "- literal", "```", "+ item"]
        result = list(structural_lines(lines))
        self.assertEqual([line for line, _ in result], lines)
        self.assertEqual([prose for _, prose in result], [True, True, True, True, False, False, False, False, True])

    def test_measurements_tolerate_spaces_without_moving_or_trimming_the_number(self):
        cases = (("42", "°C", "celsius"), ("三十", "摄氏度", "celsius"),
                 ("2.5", "km", "km"), ("18", "percent", "percent"), ("5", "minutes", "minutes"))
        for token, unit, kind in cases:
            for gap in ("", "  ", "\t", "\u00a0", "\u3000"):
                text = f"读数 {token}{gap}{unit}。"
                with self.subTest(token=token, gap=gap):
                    values = list(_numbers(text))
                    self.assertEqual(len(values), 1)
                    _, match, actual_kind = values[0]
                    self.assertEqual(text[match.start():match.end()], token)
                    self.assertEqual(actual_kind, kind)
        self.assertIsNone(list(_numbers("编号 42   "))[0][2])
