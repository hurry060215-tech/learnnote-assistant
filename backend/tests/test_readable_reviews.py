"""Reading projections and local ASR differences never confer verification."""
import hashlib
from unittest import TestCase
from unittest.mock import MagicMock

from app.claims import build_claim_evidence_map
from app.models import TranscriptResult, TranscriptSegment
from app.review_prose import clean_review_prose, REVIEW_MARKERS
from app.summarizer import _validated_generated_note, note_grounding_issues


def captions(*lines):
    return TranscriptResult(source="faster-whisper", full_text="\n".join(lines), segments=[
        TranscriptSegment(start=i * 10, end=i * 10 + 9, text=line) for i, line in enumerate(lines)
    ])


class ReadableReviewTests(TestCase):
    def test_legacy_projection_is_idempotent_and_does_not_strip_examples(self):
        for label in REVIEW_MARKERS.values():
            with self.subTest(marker=label):
                preserved = f"---\ntitle: {label}title\n---\n# {label}标题\n> {label}引文\n    {label}代码\n"
                preserved += f"\n```text\n{label}代码\n```\n\n`{label}原样` [{label}链接](https://example.com/) \\{label}原样\n"
                line = f"- {label}问“会下雨吗？{label}”时再确认。{label}后续解释。\r\n"
                projected = clean_review_prose(preserved + line)
                self.assertEqual(projected, preserved + "- 问“会下雨吗？”时再确认。后续解释。\r\n")
                self.assertEqual(clean_review_prose(projected), projected)

    def test_boundaries_keep_nested_quotes_decimals_contractions_and_exact_codepoint_spans(self):
        rows = [
            "She asked \"How did the teachers' project go?\" before class.",
            "推荐详读《真的有效吗？》后再决定。",
            '老师问“你读过这本书吗？”时，可以回答（如 Have you read it? What did you think?）。',
            'She asked "Why is it 1.5?" before checking the task.',
            "🌿 Here's an example (e.g. 'How do we measure this?') to compare.",
            '嵌套说法（如“浓度大于 3.4 吗？”）需要回看条件。',
        ]
        note = "# 测量\r\n\r\n" + " ".join(rows) + "\r\n这是独立问题吗？"
        mapping = build_claim_evidence_map("demo", "", note, captions(*rows))
        self.assertEqual([item["text"] for item in mapping["claims"]], rows)
        for item in mapping["claims"]:
            start, end = (item["source_span"][k] for k in ("start", "end"))
            self.assertEqual(note[start:end], item["text"])
        self.assertEqual(mapping["source_revision"], hashlib.sha256(note.encode()).hexdigest())

    def test_unbalanced_quote_does_not_swallow_later_claims(self):
        result = build_claim_evidence_map("t", "", '原稿有未闭合“这里。还有另一件事。', captions())
        self.assertEqual(len(result["claims"]), 2)

    def test_chapter_and_paragraph_context_only_locate_originals(self):
        t = captions("In this lesson we study rain gauges.", "Record the measured amount.", "Clouds are moving.")
        note = ("### 1. rain gauges\n#### 用法\n这个词指一种气象设备。\n"
                "### 后续话题\n新的观点无法从原文定位。\n"
                "### [00:12] 操作\n先读数再记下来。\n"
                "## 结尾\n[00:21] 风速是每小时八十公里。另一个未经证实的判断。")
        c = build_claim_evidence_map("t", "", note, t)["claims"]
        self.assertEqual(c[0]["location_basis"], "section_phrase")
        self.assertEqual(c[0]["candidate_evidence_ids"], ["task-t-transcript-00000"])
        self.assertFalse(c[1]["candidate_evidence_ids"])
        self.assertEqual(c[2]["location_basis"], "section_time")
        self.assertEqual(c[2]["candidate_evidence_ids"], ["task-t-transcript-00001"])
        self.assertEqual(c[-1]["location_basis"], "paragraph_time")
        self.assertTrue(all(item["review_required"] and not item["evidence_ids"] for item in c))
        self.assertEqual(c[3]["verification"], "located_only")

    def test_anchored_asr_difference_skips_a_second_call_and_remains_reviewable(self):
        source = captions("They are ready to work along the wooded trail again.")
        candidate = "They are ready to **walk** along the wooded trail again."
        client = MagicMock()
        result = _validated_generated_note(client, "synthetic", {}, candidate, source, [], "", [])
        self.assertEqual(result, candidate)
        client.chat.completions.create.assert_not_called()
        claim, = build_claim_evidence_map("t", "", candidate, source)["claims"]
        self.assertTrue(claim["review_required"])
        self.assertEqual(claim["verification"], "located_only")
        self.assertIn("work along", source.full_text)
        for engine in ("openai-compatible-asr", "groq-asr"):
            source.source = engine
            self.assertEqual(note_grounding_issues(candidate, source, []), [])
        source.segments = [TranscriptSegment(start=0, end=2, text="They are ready to work"),
                           TranscriptSegment(start=2, end=5, text="along the wooded trail again.")]
        self.assertEqual(note_grounding_issues(candidate, source, []), [])
        source.segments[1].start = 4
        self.assertTrue(note_grounding_issues(candidate, source, []))

    def test_small_changes_of_fact_are_not_spoken_variants(self):
        for original, proposed in (("twenty", "seventy"), ("million", "billion"), ("increased", "decreased"),
                                   ("include", "exclude"), ("permitted", "prohibited"), ("closed", "opened"),
                                   ("absent", "present"), ("failed", "passed"), ("coffee", "coffin")):
            with self.subTest(original=original):
                source = captions(f"The value is {original} degrees at this location today.")
                self.assertTrue(note_grounding_issues(source.full_text.replace(original, proposed), source, []))

    def test_times_must_match_the_occurrence_and_cannot_create_support(self):
        spoken = "The river is ten meters deep."
        transcript = captions(spoken, "A different detail about fish.", "The river is slow.")
        for stamp in ("00:23", "59:50", "00:13-00:17", "00:23 – 00:29", "00:72"):
            claim, = build_claim_evidence_map("t", "", f"[{stamp}] {spoken}", transcript)["claims"]
            self.assertEqual(claim["verification"], "located_only", stamp)
            self.assertFalse(claim["evidence_ids"])
            self.assertEqual(claim["candidate_evidence_ids"][0], "task-t-transcript-00000")
        direct, = build_claim_evidence_map("t", "", f"[00:02] {spoken}", transcript)["claims"]
        self.assertEqual(direct["verification"], "direct")

    def test_subject_can_skip_a_generic_subheading_and_a_time_survives_a_blank_line(self):
        source = captions("Use rain gauges in the valley.", "Read it once a day.")
        note = "### 1. **Rain gauges**（雨量计）\n#### How to use it\n这是一份不同语言的解释。\n\n[00:12]\n\n接下来介绍具体操作。"
        one, two = build_claim_evidence_map("t", "", note, source)["claims"]
        self.assertEqual(one["candidate_evidence_ids"], ["task-t-transcript-00000"])
        self.assertEqual(two["candidate_evidence_ids"], ["task-t-transcript-00001"])

    def test_names_identifiers_polarity_numbers_and_unrelated_context_are_still_guarded(self):
        source = captions("We can always measure the optical shift at noon.")
        for note in ["We can always measure the OpenLab shift at noon.",
                     "We can always measure the optical drift at noon.\n\nUnrelated drift.",
                     "We can always measure the optical shift at 900 kg.",
                     "We can always measure the optical FOO_API at noon."]:
            with self.subTest(note=note):
                self.assertTrue(note_grounding_issues(note, source, []))
        opposite = captions("The calibration test always gives a positive result at noon.")
        self.assertTrue(note_grounding_issues(opposite.full_text.replace("positive", "negative"), opposite, []))
        source.source = "browser-subtitle"
        self.assertTrue(note_grounding_issues(source.full_text.replace("shift", "drift"), source, []))

    def test_spoken_negation_and_numeric_changes_survive_ordinary_word_filtering(self):
        for old, new in (("The sensor does not show red in summer.", "The sensor does show red in summer."),
                         ("You can open the lid before starting.", "You can't open the lid before starting.")):
            self.assertIn("spoken_negation_changed", note_grounding_issues(new, captions(old), []))
        for before, after in (("3 examples", "30 examples"), ("10 percent", "11 percent"), ("trial 6", "trial 7")):
            self.assertIn("unsupported_quantity:spoken_count", note_grounding_issues(after, captions(before), []))
        self.assertFalse(note_grounding_issues("The student can't access the shared folder.",
                                              captions("The student cannot access the shared folder."), []))
