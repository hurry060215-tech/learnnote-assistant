"""Legacy presentation hints are not part of generated or indexed prose.

Keep quoted examples, code, links, front matter and literal user content intact.
Only apply this projection to the generated task note, never to a transcript,
uploaded document, or standalone personal annotation.
"""
from __future__ import annotations

import re
from .markdown_structure import structural_lines

REVIEW_MARKERS = {
    "located_only": "**【待核对：仅定位到来源】** ",
    "pending_review": "**【待核对：未找到支持来源】** ",
    "inference": "**【推断：需回源核对】** ",
}
_MARKER = re.compile("|".join(re.escape(marker) for marker in REVIEW_MARKERS.values()))


def clean_review_prose(markdown: str, *, cuts: list | None = None) -> str:
    if not markdown or not any(marker in markdown for marker in REVIEW_MARKERS.values()):
        return markdown
    from .export_inline import export_protected_spans

    lines = markdown.splitlines(keepends=True)
    front = -1
    if lines and lines[0].strip() == "---":
        front = next((i for i in range(1, min(len(lines), 80)) if lines[i].strip() == "---"), -1)
    out = []
    end = 0
    for index, (line, prose) in enumerate(structural_lines(lines)):
        line_start, end = end, end + len(line)
        if (not prose or index <= front or line.lstrip().startswith(("#", ">", "|"))
                or not _MARKER.search(line)):
            out.append(line)
            continue
        protected = iter(export_protected_spans(line))
        span = next(protected, None)
        offset = 0
        for match in _MARKER.finditer(line):
            start = match.start()
            while span and span[1] <= start:
                span = next(protected, None)
            if span and span[0] <= start:
                continue
            slash = start
            while slash and line[slash - 1] == "\\":
                slash -= 1
            if (start - slash) % 2:
                continue
            out.append(line[offset:start])
            offset = match.end()
            if cuts is not None:
                cuts.append([line_start + start, line_start + offset])
        out.append(line[offset:])
    return "".join(out)


def review_notice(claim_map: dict) -> str:
    count = sum(bool(c.get("review_required")) for c in claim_map.get("claims", []))
    return f"{count} 条内容待回源核对，可在来源核对中查看" if count else ""
