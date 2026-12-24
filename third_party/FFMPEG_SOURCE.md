# Windows media sources and licensing

LearnNote 0.2.26 for Windows uses FFmpeg 8.1.4. Both command-line programs and
the PyAV 18.1.0 binding load the same seven shared libraries. The Windows
configuration disables GPL, version-3-only and nonfree features. It uses
OpenH264 2.7.0 for H.264 encoding, dav1d 1.5.5 for AV1 decoding, zlib 1.3.2 for compression and libxml2 2.15.4 for DASH.
The OpenH264 library is built from upstream source. This package does not use
Cisco's separately distributed binary installer.

## Files supplied in the Windows package

- `_internal/ffmpeg.exe` and `_internal/ffprobe.exe` use the adjacent
  avcodec, avformat, avutil, avdevice, avfilter, swscale and swresample DLLs.
- `third_party/media/runtime.json` lists SHA-256 digests of those nine binaries.
- `third_party/media/sources/` contains the exact source archives for all six
  components, including PyAV, and `third_party/media/licenses/` contains
  license and attribution files extracted from the same archives.
- `third_party/media/build/` holds the acquisition, verification, build and
  replacement instructions. The same [scripts and checksums](https://github.com/hurry060215-tech/learnnote-assistant/tree/v0.2.26/scripts/media-runtime)
  are available in the release source. Run `ffmpeg.exe -version` and
  `ffmpeg.exe -L` to inspect the actual configuration and license notice.

The Windows shared FFmpeg libraries are licensed under the GNU Lesser General
Public License, version 2.1 or later. Users can modify and replace them with
ABI-compatible versions and debug those modifications. The application license
does not limit those rights. The upstream [FFmpeg license guidance](https://ffmpeg.org/legal.html)
and the full license in the package describe the applicable terms.

## Earlier releases

The 7.1 reference that previously appeared in this document did not describe
the Windows media binaries in LearnNote 0.2.23–0.2.25. Those packages used the
GPL-enabled Gyan 9.0.2 essentials executable from imageio-ffmpeg 0.8.1, a
separate set of FFmpeg DLLs from PyAV 18.1.0 and an OpenCV VideoIO plugin.
The historical GPL text is retained at `third_party/licenses/GPL-3.0.txt`.

- [FFmpeg n9.0.2 source](https://github.com/FFmpeg/FFmpeg/tree/n9.0.2)
- [Gyan 9.0.2 release](https://github.com/GyanD/codexffmpeg/releases/tag/9.0.2)
- [imageio-ffmpeg 0.8.1](https://pypi.org/project/imageio-ffmpeg/0.8.1/)
- [PyAV 18.1.0](https://github.com/PyAV-Org/PyAV/tree/v18.1.0)
- [FFmpeg n8.1.2 source for the PyAV build](https://github.com/FFmpeg/FFmpeg/tree/n8.1.2)

These references identify earlier components. They do not establish a complete
reconstruction of every third-party build input for older releases. The
corresponding-source bundle in the new release applies to its own binaries.
Use the current release for redistribution and review earlier distribution
separately. Independently installed system tools and source environments may
use a different configuration.
