# Rebuilding the Windows media runtime

The Windows release uses one external, replaceable FFmpeg 8.1.4 DLL set for both the CLI programs and PyAV 18.1.0. The original source archives are in `../sources` inside a downloaded package. The associated license and copyright files are in `../licenses`. See `sources.json` for the upstream locations and checksums.

## Build the shared SDK

Use a fresh Ubuntu 24.04 work directory with Python 3.12, curl, make, GCC and G++ for x86_64 MinGW-w64 (POSIX threading), binutils-mingw-w64-x86-64, nasm, pkg-config, meson and ninja-build. Run the following from a checkout of this release. For an offline build, copy the six archives into `build/windows-media/sources` first.

```sh
python3 scripts/media-runtime/windows_media.py prepare
(cd build/windows-media && bash ../../scripts/media-runtime/build-sdk.sh)
```

The script compiles zlib, OpenH264, dav1d and libxml2 and then builds FFmpeg for Windows. The upstream archives are unmodified. The build sets link flags in OpenH264's generated pkg-config file. The sources include any additional copyright notices shipped upstream. The MinGW compiler support libraries can contribute static code. Toolchain package versions and upstream notices are in the distributed licenses directory. The GCC Runtime Library Exception and Winpthreads notices accompany the package.

## Bind PyAV and build the client

Transfer the resulting `sdk`, `sources` `licenses` and `toolchain` directories to a fresh `build/windows-media` on Windows. Install CPython 3.12 and Visual Studio C++ Build Tools. In a dedicated packaging virtual environment with the pinned Windows dependencies, run the following. The bind step replaces PyAV only inside that environment.

```powershell
python -m pip install -r scripts/media-runtime/build-requirements.txt
python scripts/media-runtime/windows_media.py bind
python scripts/generate-version-file.py build/learnnote-version.txt
pyinstaller --noconfirm --clean LearnNote.spec
python scripts/media-runtime/windows_media.py stage
python scripts/media-runtime/windows_media.py audit
```

The Windows workflow also stages the documentation and extension, validates the release tree and checks the upgrade path. To use a compatible replacement build, close LearnNote, keep backups of the two executables and seven media DLLs under `_internal`, and replace that set together. Keep the major DLL versions and exported API compatible with the PyAV binding, or rebuild the binding against the new SDK. Running an update may restore the distributed set. The application puts no restriction on reverse engineering for debugging modifications to those libraries.
