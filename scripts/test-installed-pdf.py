"""Exercise the exact packaged PDF workers without opening a GUI or user data."""
from pathlib import Path
import argparse
import json
import re
import subprocess
import sys
import tempfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
from app.media_process import owned_media_process
from app.pdf_limits import wait_for_pdf_worker


def red_page():
    content = b"1 0 0 rg 0 0 100 100 re f"
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Contents 4 0 R >>',
               b'<< /Length %d >>\nstream\n' % len(content) + content + b'\nendstream']
    data = bytearray(b'%PDF-1.4\n')
    offsets = []
    for index, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += b'%d 0 obj\n' % index + obj + b'\nendobj\n'
    xref = len(data)
    data += b'xref\n0 5\n0000000000 65535 f \n'
    for offset in offsets:
        data += b'%010d 00000 n \n' % offset
    data += b'trailer\n<< /Size 5 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % xref
    return bytes(data)


def installed_parser_version(executable: Path) -> str:
    # Retained installer checks may run from a newer checkout. Read the exact
    # pin carried by the installation whose worker we are about to execute.
    parent = executable.resolve().parent
    if parent.name == "MacOS" and parent.parent.name == "Contents" and parent.parent.parent.suffix == ".app":
        assets = parent.parent / "Resources"
    else:
        assets = parent / "_internal"
    requirements = assets / "backend/requirements.txt"
    pins = re.findall(r"(?m)^pypdf==([0-9]+\.[0-9]+\.[0-9]+)$", requirements.read_text(encoding="utf-8"))
    if len(pins) != 1:
        raise ValueError("Expected one exact pypdf pin in the packaged requirements")
    return pins[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--executable', required=True)
    args = parser.parse_args()
    parser_version = installed_parser_version(Path(args.executable))
    with tempfile.TemporaryDirectory(prefix='learnnote-installed-pdf-') as directory:
        source, result = Path(directory) / 'input.pdf', Path(directory) / 'result.json'

        def run(content, *options):
            source.write_bytes(content)
            result.unlink(missing_ok=True)
            with owned_media_process([args.executable, '--pdf-worker', str(source), str(result), *options],
                                     memory_limit_bytes=1024**3, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
                wait_for_pdf_worker(child, timeout=30, memory_bytes=1024**3)
                if child.returncode:
                    raise RuntimeError('Installed PDF worker failed')
            return json.loads(result.read_bytes())

        response = run(red_page(), '500', '5000000')
        assert response['parser_version'] == parser_version, response
        assert response['result'][2]['page_count'] == 1, response
        bad = b'%PDF-1.4\n startxref\n 28\n%%EOF\n xref\n 1 0\n aaa'
        assert run(bad, '500', '5000000') == {'error': 'pdf_file_invalid'}
        assert run(b'not a PDF', '--raster', '1', '[]') == {'error': 'pdf_file_invalid'}
        page = run(red_page(), '--raster', '1', '[]')['result']
        assert page['renderer'] == '5.16.0', page
        assert page['sizes'] == {'1': [160, 160]}, page
        pixels = zlib.decompress((Path(directory) / '1.rgbz').read_bytes())
        assert pixels == bytes((255, 0, 0)) * (160 * 160), 'Incorrect packaged RGB raster'
    print(f'PASS installed PDF worker: pypdf {parser_version}, PDFium, valid RGB page, truncated xref, bounded process')


if __name__ == '__main__':
    main()
