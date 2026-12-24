# Third-Party Notices

LearnNote is licensed under the Apache License, Version 2.0. It uses
third-party software under separate licenses. Those licenses apply to the
respective components and are not replaced by the LearnNote license.

This document covers the principal direct runtime components and release tools
declared by this repository. Python and JavaScript package installations can
include additional direct and transitive dependencies. The authoritative
copyright notices and license texts are the ones distributed by each upstream
project and installed package.

## Media acquisition and processing

| Component | Use in LearnNote | Upstream | License |
| --- | --- | --- | --- |
| FFmpeg 8.1.4 | Shared media libraries, FFmpeg and FFprobe for Windows | <https://ffmpeg.org/> | LGPL-2.1-or-later for this configuration |
| PyAV 18.1.0 | Local audio and frame decoding, linked to the same libraries on Windows | <https://github.com/PyAV-Org/PyAV> | BSD-3-Clause for the Python binding |
| OpenH264 2.7.0 | H.264 encoding from source | <https://github.com/cisco/openh264> | BSD-2-Clause |
| dav1d 1.5.5 | AV1 decoding | <https://code.videolan.org/videolan/dav1d> | BSD-2-Clause and additional file notices in the upstream archive |
| libxml2 2.15.4 | XML parser for DASH playlists | <https://gitlab.gnome.org/GNOME/libxml2> | MIT-style. See the source archive for individual file notices. |
| zlib 1.3.2 | Lossless data compression | <https://www.zlib.net/> | Zlib |
| imageio-ffmpeg | Fallback for source environments | <https://github.com/imageio/imageio-ffmpeg> | BSD-2-Clause for the Python wrapper. Prebuilt executables have separate licenses and are excluded from the Windows package. |
| yt-dlp | Resolves and downloads media that the user is authorized to access | <https://github.com/yt-dlp/yt-dlp> | The Unlicense for the source/Python distribution used by LearnNote |
| Pillow | Image decoding, resizing, frame grids, and exports | <https://python-pillow.github.io/> | MIT-CMU (HPND-style) |

The MinGW-w64 toolchain includes [Winpthreads](third_party/licenses/toolchain/winpthreads-COPYING.txt) and GCC runtime components. The [GCC Runtime Library Exception](third_party/licenses/toolchain/GCC-Runtime-Library-Exception-3.1.txt) accompanies the [GPLv3 text](third_party/licenses/GPL-3.0.txt).

The [media distribution record](third_party/FFMPEG_SOURCE.md) identifies
the deployed files, the bundled source archives, upstream license texts and
instructions for rebuilding or replacing the libraries. Windows packages omit
the separate OpenCV VideoIO FFmpeg plugin. Source environments and independently
installed tools have their own license terms. Only process material you are
authorized to use.

The upstream yt-dlp project documents different licensing for some of its
standalone release artifacts, including GPL-covered PyInstaller executables.
LearnNote declares the Python distribution in `backend/requirements.txt`;
redistributors must re-audit notices before substituting a standalone yt-dlp
binary or adding optional yt-dlp components.

## Transcription and model clients

| Component | Use in LearnNote | Upstream | License |
| --- | --- | --- | --- |
| faster-whisper | Optional local speech-to-text engine | <https://github.com/SYSTRAN/faster-whisper> | MIT |
| CTranslate2 | Inference runtime used by faster-whisper | <https://github.com/OpenNMT/CTranslate2> | MIT |
| OpenAI Python | OpenAI-compatible API client for transcription and note generation | <https://github.com/openai/openai-python> | Apache License 2.0 |
| filelock | Model-cache file locking for local ASR and optional semantic retrieval | <https://github.com/tox-dev/filelock> | MIT |

Models are separate works from these libraries. Whisper-compatible model
weights and remote model services can have their own licenses, acceptable-use
terms, privacy policies, retention rules, and geographic restrictions. A model
being selectable in LearnNote does not mean that LearnNote redistributes or
licenses that model.

## Historical PDF renderer

Windows versions 0.2.23 through 0.2.25 included PyMuPDF 2.1, which is offered
under [AGPL or a commercial license](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright).
Current builds exclude PyMuPDF and its fitz compatibility name. Review the terms
of earlier packages separately before redistributing them.

## Optional local OCR

| Component | Use | Upstream | Declared license |
| --- | --- | --- | --- |
| pypdfium2 5.16.0 | Bindings in the isolated PDF renderer | [Release and licensing](https://pypi.org/project/pypdfium2/5.16.0/) | Apache-2.0 OR BSD-3-Clause |
| PDFium 161.0.8216.0 | Render scanned pages for local OCR | [PDFium](https://pdfium.googlesource.com/pdfium/) | [BSD-style license from this wheel](third_party/licenses/pypdfium2/BUILD_LICENSES/pdfium.txt) and the bundled dependency notices |
| RapidOCR ONNX Runtime 1.4.4 | Local frame text recognition and bundled OCR model files | <https://github.com/RapidAI/RapidOCR> | Apache-2.0 (distribution metadata) |
| ONNX Runtime | CPU inference for the OCR lane | <https://github.com/microsoft/onnxruntime> | MIT |
| OpenCV Python | Local OCR image preprocessing | <https://github.com/opencv/opencv-python> | Apache 2.0; bundled dependencies retain their own notices |

The pypdfium2 Python files identify copyright 2026 geisserml
<geisserml@gmail.com>. See the [wrapper licenses](third_party/licenses/pypdfium2/LICENSES/)
and the [PDFium and component notices](third_party/licenses/pypdfium2/BUILD_LICENSES/).
Both directories reproduce the wheel's full notice inventory, including
notices for build variants and platforms. Inclusion of a notice alone does
not indicate that all those variants were compiled into this application.
The [PDF OCR notes](https://github.com/hurry060215-tech/learnnote-assistant/blob/main/docs/PDF_OCR.md) record the source and package checks.

The optional OCR environment is declared in `backend/requirements.ocr.txt` and
tested on Python 3.12. Distribution notices and model files must accompany
redistribution; source installs may omit this lane. OCR is disabled by default
and never uploads frames by itself.

## Optional benchmark observer

`scripts/requirements.benchmark.txt` pins psutil 7.2.2 for opt-in synthetic
process-tree measurements. The Windows build explicitly excludes psutil and
checks the staged tree for native extensions. Some earlier packages included
psutil even though it was not a declared runtime dependency. [Official release](https://pypi.org/project/psutil/7.2.2/),
[upstream source and BSD-3-Clause license](https://github.com/giampaolo/psutil).

## Application runtime components

| Component | Use in LearnNote | Upstream | License |
| --- | --- | --- | --- |
| FastAPI | Local HTTP API | <https://github.com/fastapi/fastapi> | MIT |
| Uvicorn | Local ASGI server | <https://github.com/Kludex/uvicorn> | BSD 3-Clause |
| Pydantic | Request, settings, and task data validation | <https://github.com/pydantic/pydantic> | MIT |
| Requests | HTTP client | <https://github.com/psf/requests> | Apache License 2.0 |
| certifi | CA certificate bundle used by Python HTTPS clients | <https://github.com/certifi/python-certifi> | MPL 2.0 |
| charset-normalizer | Strict local text-encoding detection for imported subtitles and documents | <https://github.com/jawah/charset_normalizer> | MIT |
| python-multipart | Local video upload parsing | <https://github.com/Kludex/python-multipart> | Apache License 2.0 |
| PyWebView | Windows desktop application shell | <https://github.com/r0x0r/pywebview> | BSD 3-Clause |
| python-docx | Editable Word `.docx` note export | <https://github.com/python-openxml/python-docx> | MIT |
| ReportLab | Print-ready local PDF note export | <https://www.reportlab.com/opensource/> | BSD 3-Clause |
| pypdf 7.4.2 | Local text extraction from text-based PDF learning materials | [Release](https://pypi.org/project/pypdf/7.4.2/) | [BSD 3-Clause](third_party/licenses/pypdf-LICENSE.txt) |
| markdown-it-py | CommonMark inline link parsing for local document exports | <https://github.com/executablebooks/markdown-it-py> | MIT; includes the upstream markdown-it MIT notice |
| mdurl | Markdown parser URL utilities | <https://github.com/executablebooks/mdurl> | MIT; includes the upstream Node URL notice |
| FSRS | Local spaced-repetition scheduling and review state | <https://github.com/open-spaced-repetition/py-fsrs> | MIT |

PyWebView can use the Microsoft Edge WebView2 Runtime on Windows. WebView2 is
provided under Microsoft's terms and is not licensed by this repository.

## Development and release tooling

| Component | Use in LearnNote | Upstream | License |
| --- | --- | --- | --- |
| Playwright | Website visual acceptance tests | <https://github.com/microsoft/playwright> | Apache License 2.0 |
| setuptools | Python packaging support in the locked Windows build environment | <https://github.com/pypa/setuptools> | MIT |

The Windows build and installer can also use PyInstaller, Inno Setup, and
platform tooling. Their licenses and any notices included with a generated
artifact continue to apply. Container base images and operating-system
packages likewise retain their own licenses.

## No endorsement

Names and trademarks are used only to identify compatible components and
services. Their owners do not sponsor or endorse LearnNote.

## Updating this file

When adding, removing, or changing a runtime dependency or bundled binary:

1. verify the license from the upstream source or installed package metadata;
2. update this file and any release-time license bundle;
3. check whether the new license imposes source, notice, attribution, patent,
   or redistribution obligations;
4. document whether user content or credentials leave the local machine.

This file is an attribution aid, not legal advice.

## BiliNote implementation reference

The caption-first flow and Bilibili player API sequence were implemented with reference to JefferyHcool/BiliNote (MIT). See third_party/licenses/BiliNote-LICENSE.txt and docs/PRODUCT_REFERENCE_REVIEW.md. No login or commercial cloud service code is included.

## Bundled PDF emoji font

Noto Emoji, copyright 2013 Google LLC, is bundled unmodified under the SIL
Open Font License 1.1. Source, pinned revision and SHA-256 are recorded in
`backend/app/fonts/noto-emoji/README.md`; the full license is adjacent in
`OFL.txt`. PDF exports embed a local monochrome subset and retain Unicode
text; no user content or credentials leave the machine and no font is
fetched during export. Upstream: <https://github.com/google/fonts/tree/main/ofl/notoemoji>.
