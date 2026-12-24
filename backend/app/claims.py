"""Conservative claim-to-evidence projection for generated notes."""
from __future__ import annotations

import hashlib
from heapq import nsmallest
import re
import unicodedata
from typing import Any

from .models import TranscriptResult, VisualWindow
from .text_cleanup import canonicalize_unicode_text, redact_sensitive_url_values
from .markdown_structure import structural_lines
from .claim_context import nearby_locations, sentences
from .review_prose import REVIEW_MARKERS as _REVIEW_MARKERS


CLAIM_SCHEMA_VERSION = 7
_TIMESTAMP = r"\d{1,3}:\d{2}(?::\d{2})?"
_RANGE_RE = re.compile(rf"(?P<start>{_TIMESTAMP})\s*(?:-|–|—|~|～)\s*(?P<end>{_TIMESTAMP})")
_POINT_RE = re.compile(rf"(?<![\d:])(?P<point>{_TIMESTAMP})(?![\d:])")
_INFERENCE_RE = re.compile(r"可能|推测|推断|意味着|提示|似乎|倾向于|may\b|might\b|suggest(?:s|ed)?\b|likely\b|inference\b", re.I)
_VISUAL_RE = re.compile(r"画面|截图|图表|表格|代码|公式|演示|界面|板书|frame|visual|screen|chart|table|code|formula", re.I)
_TOKEN_RE = re.compile(r"[A-Za-z0-9_\u4e00-\u9fff]{2,}")


def _seconds(value: str) -> float:
    parts = [int(part) for part in value.split(":")]
    if len(parts) == 2:
        return float(parts[0] * 60 + parts[1])
    return float(parts[0] * 3600 + parts[1] * 60 + parts[2])


def _ranges(text: str) -> list[tuple[float, float]]:
    found = [(_seconds(match.group("start")), _seconds(match.group("end"))) for match in _RANGE_RE.finditer(text)]
    for match in _POINT_RE.finditer(text):
        point = _seconds(match.group("point"))
        if not any(start <= point <= end for start, end in found):
            found.append((point, point))
    return found


def _tokens(text: str) -> set[str]:
    words = {value.casefold() for value in re.findall(r'[A-Za-z0-9_]{2,}', text)}
    for span in re.findall(r'[\u4e00-\u9fff]+', text):
        words.update(span[index:index + 2] for index in range(len(span) - 1))
    return words - {"本节", "内容", "视频", "课程", "这个", "我们", "他们", "一个", "可以", "然后", "the", "and", "that", "this", "with"}


def _overlap(left_start: float, left_end: float, right_start: float, right_end: float) -> bool:
    return max(left_start, right_start) <= min(left_end, right_end)


def _quotation_text(text: str, *, claim: bool = False) -> str:
    # Citations belong to the note, never to original evidence. Strip only
    # edge citations separated from prose; preserve ratios/labels inside it.
    if claim:
        citation = rf"\[{_TIMESTAMP}(?:\s*[-–—~～]\s*{_TIMESTAMP})?\]"
        text = re.sub(rf"^\s*{citation}\s+", "", text)
        text = re.sub(rf"\s+{citation}(?=[。.!！?？]?\s*$)", "", text)
    # Keep case, word boundaries, underscores, quotes and brackets: removing
    # them can change an identifier, entity or the meaning of reported speech.
    # Compare canonical Unicode spellings without changing saved text/spans.
    # Compatibility normalization would collapse meaningful units and exponents.
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip().rstrip("。.!！").strip()


def _explicit_times(text: str):
    # Only bracketed edge citations can constrain a quotation. A ratio or clock
    # time in the sentence itself is part of the quotation.
    value = text.strip().rstrip("。.!！").strip()
    for token in dict.fromkeys([value.split(None, 1)[0], value.rsplit(None, 1)[-1]] if value else []):
        if token.startswith("[") and token.endswith("]") and re.fullmatch(_TIMESTAMP, token[1:-1]):
            stamp = token[1:-1]
            if any(int(v) >= 60 for v in stamp.split(":")[1:]):
                yield None
            else:
                yield (_seconds(stamp), _seconds(stamp))
    for match in _RANGE_RE.finditer(value):
        if ((match.start() == 1 and value.startswith("[")) or (match.end() == len(value)-1 and value.endswith("]"))):
            left, right = match["start"], match["end"]
            if _seconds(right) < _seconds(left) or any(int(v) >= 60 for t in (left, right) for v in t.split(":")[1:]):
                yield None
            else:
                yield (_seconds(left), _seconds(right))


def _covers_citation(item, span):
    if not span or item["kind"] == "document":
        return False
    start, end = item["start"], item["end"]
    lo, hi = span
    if lo == hi:
        return start <= lo < end or start == end == lo
    return start < hi and lo < end


def _match_claims(evidence: list[dict], spans: list[tuple[str, int, int]]):
    if not spans:
        return
    if not evidence:
        for text, start, end in spans:
            yield text, start, end, _ranges(text), (), []
        return
    # Short sources can accompany many paragraphs. Bound temporary query vocabulary
    # while still amortizing an evidence scan over many claims on a long transcript.
    batch_size = max(1, len(evidence) // 4)
    for offset in range(0, len(spans), batch_size):
        yield from _match_claim_batch(evidence, spans[offset:offset + batch_size])


def _match_claim_batch(evidence, spans):
    # Retain only terms and full quotations the note actually asks about.
    queries = [(span, _tokens(span[0]), _quotation_text(span[0], claim=True)) for span in spans]
    quotations = {quote: [] for _, _, quote in queries if len(quote) >= 4}
    postings = {token: [] for _, words, _ in queries for token in words}
    timed = []
    for index, item in enumerate(evidence):
        matching = quotations.get(_quotation_text(item["text"]))
        if matching is not None:
            matching.append(item)
        for token in _tokens(item["text"]):
            positions = postings.get(token)
            if positions is not None:
                positions.append(index)
        if item["kind"] != "document":
            timed.append((index, item["start"], item["end"]))

    for (text, span_start, span_end), words, quote in queries:
        # A literal match requires the complete normalized source, including conditions and attribution.
        matched = quotations.get(quote, ())
        denominator = max(1, len(words))
        shared = {}
        for word in words:
            for index in postings[word]:
                shared[index] = shared.get(index, 0) + 1
        scores = {index: count / denominator for index, count in shared.items()
                  if count >= 2 and count / denominator >= .18 and len(evidence[index]["text"]) >= 8}
        ranges = _ranges(text)
        if ranges:
            for index, start, end in timed:
                if any(_overlap(lo, hi, start, end) for lo, hi in ranges):
                    scores[index] = 2 + shared.get(index, 0) / denominator
        # Equal scores retain input evidence order, independent of set/dict iteration order.
        ranked = nsmallest(8, scores, key=lambda index: (-scores[index], index))
        candidates = [evidence[index]["evidence_id"] for index in ranked]
        if ranges and matched:
            stamps = list(_explicit_times(text))
            if stamps:
                # A different occurrence elsewhere cannot verify the time the
                # learner was given. Keep genuine matches as review locations.
                quoted = matched
                matched = [item for item in quoted if any(_covers_citation(item, stamp) for stamp in stamps)]
                if not all(any(_covers_citation(item, stamp) for item in matched) for stamp in stamps):
                    matched = ()
                    candidates = list(dict.fromkeys([*(item["evidence_id"] for item in quoted[:4]), *candidates]))[:8]
        yield text, span_start, span_end, ranges, matched, candidates




def _claim_id(task_id: str, occurrence: int, text: str) -> str:
    digest = hashlib.sha256(f"{task_id}|{text}|{occurrence}".encode("utf-8")).hexdigest()[:20]
    return f"claim-{digest}"


def _claim_spans(markdown: str) -> list[tuple[str, int, int]]:
    """Locate prose claims without treating code or YAML as course facts."""
    result = []
    lines = str(markdown or "").splitlines(keepends=True)
    frontmatter_end = -1
    if lines and lines[0].strip() == "---":
        frontmatter_end = next((i for i in range(1, min(len(lines), 80)) if lines[i].strip() == "---"), -1)
    offset = 0
    metadata_level = 0
    for line_index, (line, is_prose) in enumerate(structural_lines(lines)):
        heading = re.match(r"^(#{1,6})\s+(.+?)\s*$", line) if is_prose else None
        if heading:
            if metadata_level and len(heading.group(1)) <= metadata_level:
                metadata_level = 0
            if heading.group(2).strip().casefold() in {"来源", "来源信息", "证据来源", "依据与覆盖",
                                                     "source", "sources", "source information", "evidence coverage"}:
                metadata_level = len(heading.group(1))
        if is_prose and not metadata_level and line_index > frontmatter_end:
            # Replacing markers with spaces keeps offsets in the published note.
            value = line
            for marker in _REVIEW_MARKERS.values():
                value = value.replace(marker, " " * len(marker))
            metadata_line = re.match(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?(?:来源|source)[:：]\s*https?://", value, re.I)
            study_action = re.match(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?(?:回看目标|复习动作)[:：]", value)
            if not metadata_line and not study_action and not value.lstrip().startswith(("#", ">", "|", "http://", "https://")):
                for first, last in sentences(value):
                    raw = value[first:last]
                    prefix = re.match(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?", raw).end()
                    start = first + prefix
                    end = first + len(raw.rstrip())
                    text = value[start:end]
                    if len(text) >= 4 and not text.endswith(("?", "？")) and not re.fullmatch(rf"[\[\]`\s]*{_TIMESTAMP}(?:\s*[-–—~～]\s*{_TIMESTAMP})?[\[\]`\s。.!?！？]*", text):
                        canonicalize_unicode_text(text, reject_mojibake=True)
                        result.append((text, offset + start, offset + end))
        offset += len(line)
    return result


def mark_claims_for_review(markdown: str, claim_map: dict[str, Any]) -> str:
    """Legacy opt-in rendering for existing callers. Never use for publication."""
    text = str(markdown or "")
    pieces: list[str] = []
    cursor = 0
    marker_width = max(map(len, _REVIEW_MARKERS.values()))
    for claim in claim_map.get("claims", []):
        marker = _REVIEW_MARKERS.get(claim.get("verification"))
        span = claim.get("source_span") or {}
        start, end = span.get("start"), span.get("end")
        if not marker or not isinstance(start, int) or not isinstance(end, int):
            continue
        if start < cursor or end < start or end > len(text) or text[start:end] != claim.get("text"):
            raise ValueError("claim_source_span_mismatch")
        prefix = text[max(0, start - marker_width):start]
        if any(prefix.endswith(existing) for existing in _REVIEW_MARKERS.values()):
            continue
        pieces.extend((text[cursor:start], marker))
        cursor = start
    pieces.append(text[cursor:])
    return "".join(pieces)


def build_claim_evidence_map(
    task_id: str,
    title: str,
    markdown: str,
    transcript: TranscriptResult,
    visual_windows: list[VisualWindow] | list[dict[str, Any]] | None = None,
    document_evidence: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    transcript_items = [
        {
            "evidence_id": f"task-{task_id}-transcript-{index:05d}",
            "kind": "transcript",
            "source_type": "video",
            **({"source": "screen-ocr", "verification": "unreviewed"} if transcript.source == "screen-ocr" else {}),
            "locator": f"{float(segment.start):.1f}-{float(segment.end):.1f}s",
            "start": float(segment.start),
            "end": float(segment.end),
            "text": str(segment.text or "").strip(),
        }
        for index, segment in enumerate(transcript.segments)
        if str(segment.text or "").strip()
    ]
    visual_items = []
    for index, item in enumerate(visual_windows or []):
        value = item.model_dump(mode="json") if isinstance(item, VisualWindow) else dict(item)
        start, end = float(value.get("start") or 0), float(value.get("end") or value.get("start") or 0)
        visual_items.append({
            "evidence_id": f"task-{task_id}-visual-{str(value.get('id') or index)[:40]}",
            "kind": "visual",
            "source_type": "video",
            "locator": f"{start:.1f}-{end:.1f}s",
            "start": start,
            "end": end,
            "text": str(value.get("summary") or value.get("visual_summary") or value.get("transcript_excerpt") or "").strip(),
            "window_id": str(value.get("id") or ""),
            "grid_url": str(value.get("grid_url") or ""),
        })
    document_items = []
    seen_document_ids: set[str] = set()
    for index, item in enumerate(document_evidence or []):
        value = item.model_dump(mode="json") if hasattr(item, "model_dump") else dict(item)
        evidence_id = str(value.get("evidence_id") or f"task-{task_id}-document-{index:05d}")[:128]
        text_value = canonicalize_unicode_text(str(value.get("text") or ""), reject_mojibake=True).strip()
        if not text_value or evidence_id in seen_document_ids:
            continue
        seen_document_ids.add(evidence_id)
        metadata = value.get("metadata") if isinstance(value.get("metadata"), dict) else {}
        document_items.append({
            "evidence_id": evidence_id,
            "kind": "document",
            "source_type": str(value.get("source_type") or "document")[:40],
            "locator": str(value.get("locator") or value.get("label") or f"document section {index + 1}")[:300],
            "start": -1.0,
            "end": -1.0,
            "text": text_value,
            "source_uri": redact_sensitive_url_values(str(value.get("source_uri") or ""))[:1000],
            "material_id": str(value.get("material_id") or metadata.get("material_id") or "")[:128],
        })
    evidence = transcript_items + visual_items + document_items
    claims = []
    occurrences: dict[str, int] = {}
    spans = _claim_spans(markdown)
    context = nearby_locations(markdown, spans, transcript_items, _ranges)
    matches = _match_claims(evidence, spans)
    for index, (text, span_start, span_end, ranges, matched, candidate_ids) in enumerate(matches):
        occurrences[text] = occurrences.get(text, 0) + 1
        basis = None
        if not matched and not ranges and not candidate_ids and span_start in context:
            basis, nearby = context[span_start]
            if nearby:
                candidate_ids = list(nearby)
        inference = bool(_INFERENCE_RE.search(text))
        visual_intent = bool(_VISUAL_RE.search(text))
        if inference and not matched:
            claim_type = "inference"
        elif visual_intent and any(item["kind"] == "visual" for item in matched):
            claim_type = "visual"
        elif any(item["kind"] == "transcript" for item in matched):
            claim_type = "transcript"
        elif any(item["kind"] == "document" for item in matched):
            claim_type = "document"
        else:
            claim_type = "unsupported"
        if inference and not matched:
            verification = "inference"
        elif matched:
            verification = "direct"
        elif candidate_ids:
            verification = "located_only"
        else:
            verification = "pending_review"
        claims.append({
            "claim_id": _claim_id(task_id, occurrences[text], text),
            "source_span": {"start": span_start, "end": span_end, "unit": "unicode_codepoints"},
            "index": index,
            "text": text,
            "claim_type": claim_type,
            "evidence_ids": [item["evidence_id"] for item in matched[:8]],
            "candidate_evidence_ids": candidate_ids,
            "source_ranges": ranges,
            **({"location_basis": basis} if basis and candidate_ids else {}),
            "verification": verification,
            "review_required": claim_type in {"inference", "unsupported"},
        })
    counts = {
        kind: sum(claim["claim_type"] == kind for claim in claims)
        for kind in ("transcript", "visual", "document", "inference", "unsupported")
    }
    evidence_revision = hashlib.sha256("\n".join(
        f"{item['evidence_id']}|{item['kind']}|{item['source_type']}|{item['locator']}|{item.get('source_uri', '')}|{item['text']}" + ("|screen-ocr|unreviewed" if item.get("source") == "screen-ocr" else "")
        for item in evidence
    ).encode("utf-8")).hexdigest()
    return {
        "schema_version": CLAIM_SCHEMA_VERSION,
        "task_id": str(task_id),
        "title": str(title or "学习笔记"),
        "source_revision": hashlib.sha256(str(markdown or "").encode("utf-8")).hexdigest(),
        "source_revision_kind": "normalized_note_utf8_sha256",
        "evidence_revision": evidence_revision,
        "claims": claims,
        "evidence": evidence,
        "counts": counts,
        "quality": {
            "claim_count": len(claims),
            "supported_count": counts["transcript"] + counts["visual"] + counts["document"],
            "unsupported_count": counts["unsupported"],
            "inference_count": counts["inference"],
            "coverage_ratio": (counts["transcript"] + counts["visual"] + counts["document"]) / len(claims) if claims else 0.0,
            "direct_count": sum(item.get("verification") == "direct" for item in claims),
            "located_only_count": sum(item.get("verification") == "located_only" for item in claims),
            "pending_review_count": sum(item.get("verification") == "pending_review" for item in claims),
            "contract": "links are navigable evidence, not factual truth verification",
        },
    }


def safe_claim_projection(value: dict) -> dict:
    """Prior matching contracts stay navigable but require a current rebuild."""
    if not isinstance(value, dict) or not value:
        return value
    schema_version = value.get("schema_version")
    if type(schema_version) is int and schema_version == CLAIM_SCHEMA_VERSION:
        return value
    # Earlier versions accepted comma/semicolon fragments after discarding
    # potentially meaningful punctuation and word boundaries. Keep navigation
    # but never carry their direct verdicts into the stricter contract. Unknown
    # future schemas are also not evidence this reader knows how to validate.
    claims = [{**c, "candidate_evidence_ids": list(dict.fromkeys(
                   [*c.get("candidate_evidence_ids", []), *c.get("evidence_ids", [])])), "evidence_ids": [],
               "claim_type": "inference" if c.get("claim_type") == "inference" else "unsupported",
               "verification": "inference" if c.get("claim_type") == "inference" else "pending_review",
               "review_required": True} for c in value.get("claims", [])]
    inference_count = sum(c["claim_type"] == "inference" for c in claims)
    return {**value, "requires_rebuild": True, "claims": claims,
            "counts": {"transcript": 0, "visual": 0, "document": 0,
                       "inference": inference_count, "unsupported": len(claims) - inference_count},
            "quality": {**value.get("quality", {}), "claim_count": len(claims), "supported_count": 0,
                        "unsupported_count": len(claims) - inference_count, "inference_count": inference_count,
                        "direct_count": 0, "located_only_count": 0, "pending_review_count": len(claims) - inference_count,
                        "coverage_ratio": 0.0}}


__all__ = ["CLAIM_SCHEMA_VERSION", "build_claim_evidence_map", "mark_claims_for_review", "safe_claim_projection"]
