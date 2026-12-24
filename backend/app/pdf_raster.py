"""Bounded, worker-only PDFium rendering. The server receives packed RGB pixels."""
from __future__ import annotations

from contextlib import closing
import math
from pathlib import Path
import zlib

OCR_PAGE_LIMIT = 24
OCR_MAX_PAGES = 500
MAX_EDGE = 2400


def selected_pages(total: int, limit: int, completed) -> list[int]:
    if type(total) is not int or not 1 <= total <= OCR_MAX_PAGES:
        raise ValueError("pdf_page_limit_exceeded")
    skipped = {int(i) for i in completed}
    return [i for i in range(1, total + 1) if i not in skipped][:max(1, min(OCR_PAGE_LIMIT, int(limit)))]


def render_batch(content: bytes, directory: Path, limit: int, completed: list[int]) -> dict:
    # One document per process. PDFium may not be used concurrently by threads.
    try:
        import pypdfium2 as pdfium
    except (ImportError, OSError) as exc:
        raise ValueError("pdf_renderer_unavailable") from exc

    sizes = {}
    with pdfium.PdfDocument(content) as document:
        total = len(document)
        for number in selected_pages(total, limit, completed):
            try:
                with closing(document[number - 1]) as page:
                    width, height = page.get_size()
                    if not all(math.isfinite(x) and x > 0 for x in (width, height)):
                        continue
                    # PDFium rounds raster sizes up. Allow for a rounding error
                    # when the scaled longer edge lands exactly on the cap.
                    scale = min(1.6, math.nextafter(MAX_EDGE / max(width, height), 0))
                    with closing(page.render(scale=scale, rev_byteorder=True, draw_annots=True)) as bitmap:
                        w, h = bitmap.width, bitmap.height
                        if (not 1 <= w <= MAX_EDGE or not 1 <= h <= MAX_EDGE
                                or bitmap.mode != "RGB" or bitmap.stride != w * 3):
                            continue
                        with (directory / f"{number}.rgbz").open("xb") as stream:
                            stream.write(zlib.compress(bitmap.buffer, level=1))
                        sizes[str(number)] = [w, h]
            except Exception:
                # A bad page is left missing. Never return native errors or paths.
                continue
    return {"page_count": total, "sizes": sizes, "renderer": str(pdfium.PYPDFIUM_INFO)}


def read_pixels(directory: Path, number: int, size: list[int]):
    """Expand at most one RGB page. No filenames or image codecs come from the worker."""
    import numpy as np
    if (not isinstance(size, list) or len(size) != 2
            or not all(type(n) is int and 1 <= n <= MAX_EDGE for n in size)):
        raise ValueError("material_ocr_invalid_result")
    width, height = size
    length = width * height * 3
    decoder = zlib.decompressobj()
    with (directory / f"{number}.rgbz").open("rb") as stream:
        pixels = decoder.decompress(stream.read(length + 65536), length + 1)
        if not decoder.eof or decoder.unused_data or len(pixels) != length or stream.read(1):
            raise ValueError("material_ocr_invalid_result")
    return np.frombuffer(pixels, dtype=np.uint8).reshape(height, width, 3)
