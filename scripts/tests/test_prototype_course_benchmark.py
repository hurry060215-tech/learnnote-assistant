import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest


SPEC = importlib.util.spec_from_file_location("course_benchmark", Path(__file__).resolve().parents[1] / "benchmark-prototype-course.py")
BENCHMARK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BENCHMARK)


def cue(text, start=0, end=1):
    return SimpleNamespace(text=text, start=start, end=end)


class CourseAlignmentTests(unittest.TestCase):
    def test_edits_count_only_scored_characters(self):
        for actual, expected in (("读池温", (1, 1, 0)), ("读水的温度", (0, 0, 1)), ("", (0, 4, 0))):
            with self.subTest(actual=actual):
                result = BENCHMARK.score([cue("读水温度。")], [cue(actual)])
                edits = result["edits"]
                self.assertEqual(tuple(edits[k] for k in ("substitutions", "deletions", "insertions")), expected)
                self.assertEqual(result["character_error_rate"], sum(expected) / 4)

    def test_text_accuracy_is_independent_of_segment_localization(self):
        result = BENCHMARK.score([cue("A，B", 0, 5), cue("C！", 5, 10)],
                                 [cue("ab", 1, 3), cue("c", 11, 13)])
        self.assertEqual(result["character_error_rate"], 0)
        self.assertEqual(result["exactly_matched_characters"], 3)
        self.assertEqual(result["segment_midpoints_inside_cue"], 2)
        self.assertEqual([r["start_abs_error_seconds"] for r in result["cues"]], [1, 6])
