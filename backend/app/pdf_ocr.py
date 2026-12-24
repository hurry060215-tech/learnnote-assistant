"""Optional, bounded local OCR for scanned PDF pages."""
from __future__ import annotations

import importlib.util
import json
import math
import tempfile
from pathlib import Path
from typing import Any
from .ocr_runtime import create_ocr_engine
from .pdf_process import run_pdf_worker
from .pdf_raster import OCR_MAX_PAGES, OCR_PAGE_LIMIT, read_pixels, selected_pages


OCR_SCHEMA_VERSION = 1
OCR_ENGINE = "rapidocr-onnxruntime-1.4.4"


def ocr_available() -> bool:
    return all(importlib.util.find_spec(name) for name in
               ("pypdfium2", "pypdfium2_raw", "rapidocr_onnxruntime", "numpy"))


def _confidence(value):
    if value is None:
        return None
    score = float(value)
    if not math.isfinite(score) or not 0 <= score <= 1:
        raise ValueError("material_ocr_invalid_result")
    return round(score, 4)


def summarize_ocr(pages: list, page_count: int, *, engine: str = "", failed_pages=()) -> dict[str, Any]:
    """Normalize cache and batch results; missing pages are explicit, including holes."""
    total = int(page_count)
    if not 1 <= total <= OCR_MAX_PAGES or not isinstance(pages, list) or len(pages) > total:
        raise ValueError("material_ocr_invalid_result")
    normalized = {}
    for page in pages:
        if not isinstance(page, dict):
            raise ValueError("material_ocr_invalid_result")
        number = int(page.get("page") or 0)
        if not 1 <= number <= total or number in normalized:
            raise ValueError("material_ocr_invalid_result")
        lines = []
        raw_lines = page.get("lines") or []
        if not isinstance(raw_lines, list) or len(raw_lines) > 300:
            raise ValueError("material_ocr_invalid_result")
        for line in raw_lines:
            if not isinstance(line, dict):
                raise ValueError("material_ocr_invalid_result")
            text = str(line.get("text") or "").strip()
            if not text:
                continue
            score = _confidence(line.get("confidence"))
            lines.append({**line, "text": text[:2000], "confidence": score,
                          "verification": "unreviewed", "uncertain": score is None or score < 0.85})
        scores = [line["confidence"] for line in lines if line["confidence"] is not None]
        confidence = round(sum(scores) / len(scores), 4) if scores else _confidence(page.get("confidence"))
        normalized[number] = {"page": number, "text": str(page.get("text") or "\n".join(line["text"] for line in lines)).strip(),
                              "lines": lines, "confidence": confidence, "verification": "unreviewed"}
    missing = [number for number in range(1, total + 1) if number not in normalized]
    ranges = []
    for number in missing:
        if ranges and ranges[-1][1] == number - 1:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    failed = sorted({int(number) for number in failed_pages if int(number) in missing})
    pages = [normalized[number] for number in sorted(normalized)]
    return {"schema_version": OCR_SCHEMA_VERSION, "status": "partial" if missing else "ready", "engine": str(engine),
            "pages": pages, "page_count": total, "processed_page_count": len(pages),
            "processed_page_range": [pages[0]["page"], pages[-1]["page"]] if pages else [],
            "missing_pages": missing, "missing_page_ranges": ranges,
            "missing_page_range": [missing[0], missing[-1]] if missing else [], "failed_pages": failed,
            "verification": "unreviewed", "batch_page_limit": OCR_PAGE_LIMIT,
            "warning": (f"已完成 {len(pages)} / {total} 页 OCR；其余页面可继续识别。" if missing else f"已完成 {total} 页 OCR。")
                       + (f"本次有 {len(failed)} 页未成功，可重试。" if failed else "")
                       + " OCR 结果未核验；置信度不等于准确率，请对照原始 PDF。"}


def _unavailable() -> dict[str, Any]:
    return {"schema_version": OCR_SCHEMA_VERSION, "status": "unavailable", "engine": OCR_ENGINE,
            "pages": [], "warning": "扫描件识别需要本机安装 PDFium 和 RapidOCR 组件。原始 PDF 仍可查看。"}


def ocr_pdf(path: Path, *, page_limit: int = OCR_PAGE_LIMIT, completed_pages=(), engine=None) -> dict[str, Any]:
    if not Path(path).is_file():
        raise ValueError("pdf_source_missing")
    if engine is None:
        if not ocr_available():
            return _unavailable()
        engine = create_ocr_engine()
    if not importlib.util.find_spec("numpy") or not importlib.util.find_spec("pypdfium2"):
        return _unavailable()

    completed = sorted({int(n) for n in completed_pages if 1 <= int(n) <= OCR_MAX_PAGES})
    limit = min(OCR_PAGE_LIMIT, max(1, int(page_limit)))
    pages, failed = [], []
    with tempfile.TemporaryDirectory(prefix="learnnote-pdf-ocr-") as directory:
        root = Path(directory)
        try:
            response = run_pdf_worker(Path(path), root, ["--raster", str(limit), json.dumps(completed)])
        except ValueError as error:
            if str(error) == "pdf_renderer_unavailable":
                return _unavailable()
            raise
        if not isinstance(response, dict) or not isinstance(response.get("sizes"), dict):
            raise ValueError("material_ocr_invalid_result")
        total_pages = response.get("page_count")
        for number in selected_pages(total_pages, limit, completed):
            try:
                pixels = read_pixels(root, number, response["sizes"][str(number)])
                raw, _ = engine(pixels)
                lines = []
                for bbox, text, confidence in (raw or [])[:300]:
                    value = str(text or "").strip()
                    if value:
                        lines.append({"text": value[:2000], "confidence": _confidence(confidence),
                                      "bbox": [[float(x), float(y)] for x, y in bbox]})
                pages.append({"page": number, "lines": lines, "text": "\n".join(line["text"] for line in lines)})
            except Exception:
                # A failed page remains missing. Keep completed pages and let a
                # later explicit request retry without exposing runtime details.
                failed.append(number)
    return summarize_ocr(pages, total_pages, engine=OCR_ENGINE, failed_pages=failed)


__all__ = ["OCR_ENGINE", "OCR_SCHEMA_VERSION", "OCR_PAGE_LIMIT", "ocr_available", "ocr_pdf", "summarize_ocr"]
