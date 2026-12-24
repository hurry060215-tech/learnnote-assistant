"""Bounded, literal answer passages from one document's existing evidence."""

from __future__ import annotations

import re
from collections.abc import Callable

from .qa_evidence import matched_excerpt
from .qa_passages import material_context, overview_labels, spread as _spread, topic_phrases, whole_document_request
from .study_quiz import document_practice

EXCERPT_LIMIT = 1200

# Separate the question from common instructions in the skill catalog. In
# particular "什么是" must not make every definition in the book a match.
_QUESTION = re.compile(
    r"请问|请解释|为什么要|为什么|什么是|是什么|什么|如何|怎么|哪些|是否|哪一段|一下|"
    r"这份|本文|这篇|这本|文档中|资料中|笔记中|的意思|指的是|的含义|关于|"
    r"\b(?:please|what|why|how|which|where|does|are|is|the|this|that|from|with)\b",
    re.I,
)
_INSTRUCTION = re.compile(
    r"总结|概括|整理|原文|自测(?:问题|题|练习)?|出题|附上|参考答案|答案|出处|要求|"
    r"根据|内容|核心观点|关键(?:的)?|给出|对应|保留|例子|条件|"
    r"\b(?:summari[sz]e|summary|quiz|questions?|answers?|excerpts?|sources?|and)\b",
    re.I,
)


# Consume each numeral run once, including a possible question counter. A
# number without a counter is part of the topic and must remain searchable.
_NUMBER_RUN = re.compile(r"[一二三四五六七八九十百零两\d]+道?")


def _question_count(match: re.Match) -> str:
    value = match.group()
    if not value.endswith("道"):
        return value
    tail = match.string[match.end():match.end() + 3].lstrip()
    # Do not strip an embedded proper name such as 五道口.
    return " " if not tail or tail.startswith(("题", "自测", "练习", "问", "选择", "填空", "判断", "测验")) else value


def _terms(question: str, broad: bool) -> list[str]:
    query = _QUESTION.sub(" ", question.lower())
    if broad:
        query = _INSTRUCTION.sub(" ", _NUMBER_RUN.sub(_question_count, query))
    words = re.findall(r"[a-z0-9_][a-z0-9_.+#-]*|[\u4e00-\u9fff]+", query)
    phrases = [word for word in words if len(word) > 1]
    # Prioritize the complete expression over partial Chinese matches. Cap the
    # cost for a long selection before scanning up to a thousand anchors.
    pairs = (word[i:i+2] for word in phrases if re.fullmatch(r"[\u4e00-\u9fff]+", word)
             for i in range(len(word) - 1))
    return list(dict.fromkeys([*phrases, *pairs]))[:64]


def _rank(items: list[dict], question: str, broad: bool) -> list[tuple[dict, str]]:
    terms = _terms(question, broad)
    if broad and not terms:
        return []
    literal = question.lower()
    phrases = topic_phrases(question)
    exact, ranked, grouped = [], [], []
    for item in items:
        text = str(item.get("text") or "").lower()
        path = item.get("heading_path", "").lower()
        title_only = bool(path and re.fullmatch(r"#{1,6}[^\n]*", text.strip()))
        if literal in text and (not title_only or literal.startswith("#")):
            exact.append((item, question))
        if exact:
            continue
        if not title_only:
            phrase = next((term for term in phrases if term in text or term in path), "")
            if phrase:
                grouped.append((item, phrase if phrase in text else ""))
        hits = [term for term in terms if term in text or term in path]
        if hits:
            best = max(hits, key=len)
            ranked.append(((len(best), len(hits), not title_only), item, best if best in text else ""))
    # A pasted selection should not bring along partial matches from other
    # sections. A complete topic also outranks incidental Chinese pairs.
    if exact or grouped:
        return exact or grouped
    ranked.sort(key=lambda hit: hit[0], reverse=True)
    if broad and any(score[0] >= 4 for score, _, _ in ranked):
        return [(item, term) for score, item, term in ranked if score[0] > 2]
    return [(item, term) for _, item, term in ranked]


def _utf16_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


def _excerpt(text: str, term: str, citation: dict) -> str:
    if len(text) <= EXCERPT_LIMIT:
        return text
    start, piece = matched_excerpt(text, term, EXCERPT_LIMIT)
    # Browser offsets count UTF-16 units. Markers are presentation only.
    citation.update(excerpt=piece, excerpt_start=_utf16_length(text[:start]))
    hit = re.search(re.escape(term), piece, re.I) if term else None
    if hit:
        citation.update(matched_text=hit.group(), match_start=_utf16_length(piece[:hit.start()]))
    return ("…" if start else "") + piece + ("…" if start + len(piece) < len(text) else "")


def document_response(items: list[dict], question: str, skill_id: str | None, eligible: Callable) -> dict:
    items = material_context(items)
    overview = whole_document_request(question)
    broad = overview or skill_id in ("note.summary", "study.quiz")
    ranked = [] if overview else _rank(items, question, broad)
    matches = ranked[:6]
    mode = "local_source_extract"
    answer = ""
    specific = bool(re.search(r"关于|围绕|针对|仅限|只看|\babout\b", question, re.I))
    candidates = [item for item, _ in ranked]
    if not ranked and broad and not specific:
        # Standalone headings remain searchable but add no prose to an overview.
        candidates = [item for item in items if not re.fullmatch(
            r"#{1,6}[^\n]*", str(item.get("text") or "").strip())] or items
        matches = [(item, "") for item in _spread(candidates, 6)]
    if skill_id == "study.quiz" and candidates:
        if not ranked:
            # Start at the beginning, middle and end. If an anchor is not
            # suitable, the remaining ones are still available as fallbacks.
            first = _spread(candidates, 3)
            chosen = {item["evidence_id"] for item in first}
            candidates = first + [item for item in candidates if item["evidence_id"] not in chosen]
        focus = {item["evidence_id"]: term for item, term in ranked} if specific else {}
        answer, practice = document_practice(candidates, eligible, focus=focus)
        if practice:
            matches = [(item, "") for item in practice]
            mode = "local_source_practice"

    citations, excerpts = [], []
    for i, (item, term) in enumerate(matches, 1):
        label = item.get("locator") or f"原文 {i}"
        label = re.sub(r"^section (\d{1,4})(?= · |$)", r"第 \1 段", label)
        label = re.sub(r"^page (\d{1,4})(?= · |$)", r"第 \1 页", label)
        path = item.get("heading_path", "")
        if path and not label.endswith(path):
            label = label.partition(" · ")[0] + " · " + path
        citation = {"evidence_id": item["evidence_id"], "label": label}
        if not answer:
            excerpt = _excerpt(str(item.get("text") or ""), term, citation)
            excerpts.append(f"{citation['label']}\n{excerpt}")
        citations.append(citation)
    if not answer:
        ocr = any((item.get("metadata") or {}).get("ocr_performed") for item, _ in matches)
        lead = "以下为本机 OCR 识别的文字，请对照原始 PDF 核对数字和公式。" if ocr else "当前资料中的相关原文（未生成推断）："
        if overview and not ocr:
            outline = overview_labels(item.get("heading_path") for item in candidates)
            lead = f"目录节选\n\n{outline}\n\n原文摘录" if outline else "原文摘录"
        answer = lead + "\n\n" + "\n\n".join(excerpts) if excerpts else "在当前资料中没有找到相关原文，请换一个更具体的关键词。"
    return {"answer": answer, "mode": mode, "evidence_ids": [c["evidence_id"] for c in citations],
            "citations": citations}
