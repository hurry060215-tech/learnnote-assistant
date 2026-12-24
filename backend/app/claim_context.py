"""Sentence boundaries and candidate locations, never proof of a claim."""
from __future__ import annotations

from collections import defaultdict
import re

from .markdown_structure import structural_lines

_PAIRS = {"（": "）", "(": ")", "[": "]", "【": "】", "「": "」", "『": "』", "《": "》", "〈": "〉",
          "“": "”", "‘": "’", '"': '"', "'": "'", "`": "`"}
_END = frozenset("。！？.!?")
_LETTERS = re.compile(r"[a-z]+(?:'[a-z]+)*")


def sentences(line: str):
    """Discard tentative stops only after finding the matching closer.

    An unmatched opener keeps its normal sentence breaks. A single pass also
    handles embedded questions, contractions and Markdown bullets/decimals.
    """
    stack, breaks = [], []
    for i, char in enumerate(line):
        left = line[i-1] if i else ""
        right = line[i+1] if i+1 < len(line) else ""
        if char in {"'", "’"} and left.isascii() and left.isalpha():
            if (right.isascii() and right.isalpha()) or not stack or stack[-1][0] != char:
                continue
        if stack and char == stack[-1][0]:
            _, mark = stack.pop()
            del breaks[mark:]
        elif char in _PAIRS:
            stack.append((_PAIRS[char], len(breaks)))
        elif char in _END:
            if char == "." and left and right and (left.isalnum() or left == "_") and (right.isalnum() or right == "_"):
                continue
            breaks.append(i+1)
    first = 0
    for end in breaks:
        yield first, end
        first = end
    if first < len(line):
        yield first, len(line)


def _words(text):
    return _LETTERS.findall(text.casefold().replace("’", "'"))


def _subject(heading: str):
    label = re.sub(r"^[0-9]{1,4}[.)、]\s*", "", heading.strip()).strip("*_ ")
    label = re.split(r"[（(：:]", label, maxsplit=1)[0].strip("*_ ")
    if not 5 <= len(label) <= 80 or not re.fullmatch(r"[A-Za-z '’\-]+", label):
        return None
    words = tuple(_words(label))
    if not 2 <= len(words) <= 9 or " ".join(words) in {
        "key points", "main ideas", "for example", "key takeaways", "learning objectives",
        "in summary", "table of contents", "next steps", "review questions",
    }:
        return None
    return words


def nearby_locations(markdown, spans, transcript_items, ranges):
    """A section time or named phrase can guide replay across languages.

    A subheading such as 'Explanation' inherits the closest named ancestor.
    Stop at sibling sections. Never use document order to invent timestamps.
    """
    if not transcript_items or not spans:
        return {}
    by_span, phrases, times, headings = {}, {}, {}, {}
    offset = cursor = 0
    previous = None
    lines = markdown.splitlines(keepends=True)
    for line, prose in structural_lines(lines):
        end = offset + len(line)
        heading = re.match(r"^(#{2,6})\s+(.+?)\s*$", line) if prose else None
        if heading:
            level = len(heading[1])
            headings = {k:v for k,v in headings.items() if k < level}
            times_here = ranges(heading[2]) if "[" in heading[2] else []
            phrase = _subject(heading[2])
            if times_here:
                headings[level] = ("section_time", times_here[0][0])
            elif phrase:
                headings[level] = ("section_phrase", phrase)
        if prose and line.startswith("# "):
            headings.clear()
        if not line.strip() and prose:
            offset = end
            continue
        active = ([previous] if previous and not heading else []) + list(reversed(headings.values()))
        previous = None
        if prose and re.fullmatch(r"\s*\[\d{1,3}:\d{2}(?::\d{2})?\]\s*", line):
            previous = ("paragraph_time", ranges(line)[0][0])
        while cursor < len(spans) and spans[cursor][1] < end:
            text, start, _ = spans[cursor]
            if active:
                by_span[start] = [(kind, (phrases if kind == "section_phrase" else times).setdefault(key, []))
                                  for kind, key in active]
            if "[" in text:
                direct_time = ranges(text)
                if direct_time:
                    active = [("paragraph_time", direct_time[0][0])]
            cursor += 1
        offset = end

    # Only index phrases that a real heading requests. Each locator keeps a
    # bounded set of original cue IDs and never contributes to direct matches.
    by_prefix = defaultdict(list)
    for phrase in phrases:
        by_prefix[phrase[:2]].append(phrase)
    if by_prefix:
        for item in transcript_items:
            words = _words(item["text"])
            for i in range(len(words) - 1):
                for phrase in by_prefix.get((words[i], words[i+1]), ()):
                    hits = phrases[phrase]
                    if len(hits) < 4 and item["evidence_id"] not in hits and tuple(words[i:i+len(phrase)]) == phrase:
                        hits.append(item["evidence_id"])
    if times:
        from bisect import bisect_left, bisect_right
        points = sorted(times)
        for item in transcript_items:
            for index in range(bisect_left(points, item["start"]), bisect_right(points, item["end"])):
                hits = times[points[index]]
                if len(hits) < 4:
                    hits.append(item["evidence_id"])
    return {start: next(location for location in choices if location[1])
            for start, choices in by_span.items() if any(hits for _, hits in choices)}
