"""Bounded, read-only navigation context for selected notes and standalone materials."""
from __future__ import annotations

import re
from itertools import islice

from .markdown_structure import structural_lines
from .review_prose import clean_review_prose

_HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+)")
_REQUEST_PREFIX = re.compile(
    r"^(?:麻烦你|请帮我|帮我|给我|我是说|我说的是|能不能|能否|可以|看看|看一看|看下|看一下|看|读一下|"
    r"现在|读读|介绍一下|介绍|讲讲|说说|你|您|请|先|再|那)"
)
_DOCUMENT = re.compile(
    r"(?:我?(?:现在|正在|刚刚|刚才)?(?:打开|看|读|选中|上传)?的?)"
    r"(?:这(?:一)?(?:份|个|篇|本|节|门)|当前|整篇|整份|本|该)的?"
    r"(?:文档|资料|文件|笔记|文章|内容|课程|课|视频|材料|全文)"
    r"(?:讲了什么|说了什么|写了什么|的概览|的主要内容|的重点|整体|全文|是说什么|是什么)?"
    r"[呀吧啊嘛呢吗呗下]*"
)


def whole_document_request(question: str) -> bool:
    """Recognize an entire request, not incidental words in a targeted question."""
    text = re.sub(r"[，,。！？?!、\s]+", "", str(question or "")).casefold()
    for _ in range(8):
        prefix = _REQUEST_PREFIX.match(text)
        if not prefix:
            break
        text = text[prefix.end():]
    if re.fullmatch(r"我(?:正在|刚刚|刚才|现在)?(?:打开|选中|上传|读|看)的(?:文档|资料|笔记|文件|文章|视频)[呀嘛啊呢吧]*", text):
        return True
    return bool(_DOCUMENT.fullmatch(text) or re.fullmatch(
        r"(?:showme|lookat|read|summarize|whatisin|overviewof)?(?:this|thecurrent)(?:document|note|file)", text))


def topic_phrases(question: str) -> list[str]:
    """Keep short multiword terms together, e.g. 'used to' versus 'run into'."""
    phrases = []
    run = []
    for token in re.findall(r"[a-z0-9_]+|[^a-z0-9_\s]+", question.lower()) + ["."]:
        if token.isascii() and token[0].isalnum() and token not in {
            "what", "does", "did", "mean", "means", "how", "why", "which", "explain", "please", "this", "that",
        }:
            run.append(token)
        else:
            if 2 <= len(run) <= 5:
                phrases.append(" ".join(run))
            run = []
    return phrases[:8]


def clip_text(value: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "..."


def _update_path(stack: list[tuple[int, str]], heading: re.Match) -> str:
    depth, text = len(heading[1]), heading[2]
    while stack and stack[-1][0] >= depth:
        stack.pop()
    stack.append((depth, clip_text(text, 96)))
    # The course title is supplied separately. Reserve room for nearer headings
    # rather than dropping the subject of a repeated "Explanation" subheading.
    path = [label for level, label in stack if level > 1] or [stack[0][1]]
    return " > ".join(clip_text(label, 100 // len(path) - 4) for label in path)


def note_passages(markdown: str):
    stack = []
    block = []
    path = ""
    for line, prose in structural_lines(clean_review_prose(markdown).splitlines()):
        heading = _HEADING.match(line) if prose else None
        if heading or (prose and not line.strip()):
            if block:
                yield path, clip_text(" ".join(block), 900)
                block.clear()
            if heading:
                path = _update_path(stack, heading)
        else:
            block.append(line)
    if block:
        yield path, clip_text(" ".join(block), 900)


def note_chunks(clean_note: str, limit: int, source_id: str) -> list[dict]:
    if limit < 1:
        return []

    def passages():
        return ((heading, text) for heading, text in note_passages(clean_note)
                if len(text) >= 2 and not re.fullmatch(r"(?:\[\d{1,3}:\d{2}(?::\d{2})?\]|-{3,}|\*{3,})", text))

    stream = passages()
    selected = list(islice(stream, limit))
    remaining = sum(1 for _ in stream)
    if remaining:
        # Keep the same bound, but include later chapters even in very long notes.
        positions = set(spread(range(limit + remaining), limit))
        selected = [item for index, item in enumerate(passages()) if index in positions]
    return [
        {"source": "note", "source_kind": "task" if source_id else "", "source_id": source_id,
         "label": heading or f"笔记片段 {i}", "text": text, "target_tab": "note"}
        for i, (heading, text) in enumerate(selected, 1)
    ]


def material_context(items: list[dict]) -> list[dict]:
    """Project Markdown heading paths without altering locators or original text."""
    if not any(item.get("source_type") == "markdown" and "#" in str(item.get("text") or "") for item in items):
        return items
    stack, projected = [], []
    path = ""
    # A fence may span several stored paragraphs. Feed them to one scanner.
    lines = [str(item.get("text") or "").splitlines() for item in items]
    scan = structural_lines(line for block in lines for line in block)
    for item, block in zip(items, lines):
        for _ in block:
            line, prose = next(scan)
            heading = _HEADING.match(line) if prose else None
            if heading:
                path = _update_path(stack, heading)
        projected.append({**item, "heading_path": path} if path else item)
    return projected


def spread(rows, limit: int) -> list:
    if limit <= 0:
        return []
    if len(rows) <= limit:
        return list(rows)
    if limit == 1:
        return rows[:1]
    return [rows[round(i * (len(rows) - 1) / (limit - 1))] for i in range(limit)]


def overview_labels(labels) -> str:
    """Use only real section names. No generated bullets are treated as evidence."""
    topics = {}
    for label in labels:
        if not label or label.startswith("笔记片段 "):
            continue
        # List numbered topics once. Citations retain the whole path.
        topic = next((s for s in label.split(" > ") if re.match(r"^\d{1,4}[.)、]\s*\S", s)), "")
        if topic:
            topics[topic] = None
            continue
        path, _, last = label.rpartition(" > ")
        if path and last in {"解释", "含义", "定义", "用法", "例句", "示例", "结论", "小结", "注意事项", "例子"}:
            label = path
        topics[label] = None
    if len(topics) < 2:
        return ""
    selected = spread(list(topics), 18)
    # Avoid repeating the same chapter title before every topic.
    prefix, sep, _ = selected[0].partition(" > ")
    if sep and all(label.startswith(prefix + sep) for label in selected):
        return clip_text(prefix + " · " + "、".join(label.partition(sep)[2] for label in selected), 600)
    return clip_text("、".join(selected), 600)


def overview_citations(citations: list[dict], limit: int) -> list[dict]:
    notes = [item for item in citations if item.get("source") == "note"]
    windows = [item for item in citations if item.get("source") == "transcript" and item.get("granularity") == "window"]
    if not notes:
        return spread(windows or citations, limit)
    note_limit = max(1, limit - 2) if windows else limit
    selected = spread(notes, note_limit)
    if not selected:
        return []
    outline = overview_labels(item.get("label") for item in notes)
    if outline:
        selected = [{**selected[0], "section_outline": outline}, *selected[1:]]
    return selected + spread(windows, limit - len(selected))


def clean_note_citation(item):
    """Keep old note quotations readable without rewriting history or personal data."""
    if (isinstance(item, dict) and item.get("source") == "note"
            and item.get("source_kind") in (None, "", "task") and isinstance(item.get("text"), str)):
        cleaned = clean_review_prose(item["text"])
        if cleaned != item["text"]:
            return {**item, "text": cleaned}
    return item
