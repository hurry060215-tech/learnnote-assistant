"""Real bounded PDFium jobs with local, synthetic inputs only."""
from contextlib import contextmanager
from importlib.metadata import distribution
from importlib.util import find_spec
from io import BytesIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from app import pdf_ocr, pdf_process
from app.pdf_raster import read_pixels


def scanned_page():
    stream = BytesIO()
    canvas = Canvas(stream, pagesize=(600, 120))
    image = Image.new("RGB", (600, 120), "white")
    ImageDraw.Draw(image).text((40, 20), "LEARNING RATE", font=ImageFont.load_default(size=55), fill="black")
    canvas.drawImage(ImageReader(image), 0, 0, 600, 120)
    canvas.showPage()
    canvas.save()
    return stream.getvalue()


class PdfRendererContracts(unittest.TestCase):
    def test_text_and_scanned_pages_are_distinguished_before_ocr(self):
        stream = BytesIO()
        canvas = Canvas(stream)
        canvas.drawString(100, 400, "Reference text")
        canvas.showPage()
        canvas.save()
        text, _, typed = pdf_process.extract_pdf_isolated(stream.getvalue(), 500, 10000)
        self.assertIn("Reference text", text)
        self.assertFalse(typed["ocr_required"])
        text, _, scanned = pdf_process.extract_pdf_isolated(scanned_page(), 500, 10000)
        self.assertIn("[第 1 页]", text)
        self.assertTrue(scanned["ocr_required"])

    def test_missing_optional_components_do_not_start_engine_or_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "scan.pdf"
            source.write_bytes(scanned_page())
            with (patch("app.pdf_ocr.ocr_available", return_value=False),
                  patch("app.pdf_ocr.create_ocr_engine") as engine, patch("app.pdf_ocr.run_pdf_worker") as worker):
                result = pdf_ocr.ocr_pdf(source)
                self.assertEqual(result["status"], "unavailable")
                self.assertIn("PDFium", result["warning"])
                self.assertNotIn(str(source), result["warning"])
                engine.assert_not_called()
                worker.assert_not_called()


@unittest.skipUnless(find_spec("numpy") and find_spec("pypdfium2"), "Optional PDF renderer is unavailable")
class PdfRasterTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.source = Path(root.name) / "private-local-fixture.pdf"
        self.source.write_bytes(scanned_page())

    def test_rgb_and_maximum_dimension_across_consecutive_jobs(self):
        canvas = Canvas(str(self.source), pagesize=(4800, 100))
        canvas.setFillColorRGB(1, 0, 0)
        canvas.rect(0, 0, 2400, 100, stroke=0, fill=1)
        canvas.setFillColorRGB(0, 0, 1)
        canvas.rect(2400, 0, 2400, 100, stroke=0, fill=1)
        canvas.showPage()
        canvas.save()
        received = []
        def observe(pixels):
            received.append((pixels.shape, pixels[1, 1].tolist(), pixels[1, -2].tolist()))
            return None, None

        original = self.source.read_bytes()
        for _ in range(2):
            result = pdf_ocr.ocr_pdf(self.source, engine=observe)
            self.assertEqual(result["status"], "ready")
        self.assertEqual(received, [((50, 2400, 3), [255, 0, 0], [0, 0, 255])] * 2)
        self.assertEqual(self.source.read_bytes(), original)
        self.source.unlink()  # No open source handles on Windows.

    @unittest.skipUnless(pdf_ocr.ocr_available(), "Optional OCR runtime is unavailable")
    def test_real_local_ocr_recognizes_scanned_page(self):
        result = pdf_ocr.ocr_pdf(self.source)
        self.assertEqual(result["status"], "ready")
        self.assertIn("LEARNINGRATE", result["pages"][0]["text"].replace(" ", "").upper())
        self.assertEqual(result["verification"], "unreviewed")

    def test_timeout_crash_and_bad_pdf_reap_worker_and_clean_staging(self):
        real = pdf_process.owned_media_process
        children, folders = [], []
        @contextmanager
        def tracked(command, **kwargs):
            self.assertNotIn(str(self.source), command)
            folders.append(Path(command[-5]).parent)
            with real(command, **kwargs) as child:
                children.append(child)
                yield child

        with patch.object(pdf_process, "owned_media_process", tracked):
            for code in ("import time; time.sleep(30)", "raise SystemExit(7)"):
                with (self.subTest(code=code),
                      patch.object(pdf_process, "PDF_TIMEOUT_SECONDS", 0.3),
                      patch.object(pdf_process, "_worker_command", side_effect=lambda a: [sys.executable, "-c", code, *a])):
                    with self.assertRaisesRegex(ValueError, "^pdf_file_invalid$"):
                        pdf_ocr.ocr_pdf(self.source, engine=lambda pixels: (None, None))
            original = self.source.read_bytes()
            self.source.write_bytes(b"invalid private content")
            with self.assertRaisesRegex(ValueError, "^pdf_file_invalid$"):
                pdf_ocr.ocr_pdf(self.source, engine=lambda pixels: (None, None))
            self.source.write_bytes(original)
            self.assertEqual(pdf_ocr.ocr_pdf(self.source, engine=lambda pixels: (None, None))["status"], "ready")
        self.assertEqual(len(children), 4)
        self.assertTrue(all(process.poll() is not None for process in children))
        self.assertTrue(all(not folder.exists() for folder in folders))

    def test_malformed_or_oversize_rasters_never_reach_recognition(self):
        folder = self.source.parent
        for data, shape in [(b"raw", [2401, 1]), (b"raw", [1, -1]), (b"raw", [True, 1]),
                            (b"raw1", [1, 1]), (b"raw" * 2048, [1, 1])]:
            with self.subTest(shape=shape):
                (folder / "1.rgbz").write_bytes(zlib.compress(data))
                with self.assertRaisesRegex(ValueError, "invalid_result"):
                    read_pixels(folder, 1, shape)

    def test_license_bundle_matches_installed_wheel_including_dependency_licenses(self):
        pkg = distribution("pypdfium2")
        self.assertEqual(pkg.version, "5.16.0")
        folder = Path(__file__).resolve().parents[2] / "third_party/licenses/pypdfium2"
        notices = {file.as_posix().split(".dist-info/licenses/")[1]: file.locate()
                   for file in pkg.files if ".dist-info/licenses/" in file.as_posix()}
        self.assertEqual(len(notices), 37)
        def lines(path):
            return [line.rstrip() for line in path.read_bytes().rstrip().splitlines()]
        for name, expected in notices.items():
            with self.subTest(name=name):
                self.assertEqual(lines(folder / name), lines(expected))
