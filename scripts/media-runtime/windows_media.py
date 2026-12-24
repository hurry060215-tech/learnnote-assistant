"""Prepare a replaceable FFmpeg SDK, bind PyAV to it and verify the staged tree.

All paths default to build/windows-media inside this checkout. Source downloads
are pinned and never run as part of desktop startup or media processing.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCES = json.loads((HERE / "sources.json").read_text(encoding="utf8"))
RUNTIME = {"ffmpeg.exe", "ffprobe.exe", "avcodec-62.dll", "avdevice-62.dll",
           "avfilter-11.dll", "avformat-62.dll", "avutil-60.dll", "swresample-6.dll", "swscale-9.dll"}
BUILD_FILES = ["sources.json", "windows_media.py", "build-sdk.sh", "build-requirements.txt", "README.md"]
LICENSES = {
    "ffmpeg-8.1.4/COPYING.LGPLv2.1": "FFmpeg-LGPL-2.1.txt",
    "av-18.1.0/LICENSE.txt": "PyAV-BSD-3-Clause.txt",
    "av-18.1.0/AUTHORS.rst": "PyAV-AUTHORS.rst",
    "openh264-2.7.0/LICENSE": "OpenH264-LICENSE.txt",
    "openh264-2.7.0/CONTRIBUTORS": "OpenH264-CONTRIBUTORS.txt",
    "dav1d-1.5.5/COPYING": "dav1d-COPYING.txt",
    "zlib-1.3.2/LICENSE": "zlib-LICENSE.txt",
    "libxml2-2.15.4/Copyright": "libxml2-Copyright.txt",
}


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def verify(path: Path, expected: str) -> None:
    if path.is_symlink() or not path.is_file() or digest(path) != expected:
        raise ValueError(f"Missing or incorrect file: {path.name}")


def unpack(work: Path, name: str) -> Path:
    archive = work / "sources" / name
    verify(archive, SOURCES[name]["sha256"])
    folder = work / name.split(".tar.")[0]
    if folder.exists():
        raise FileExistsError(f"Use a new SDK build directory: {folder}")
    with tarfile.open(archive) as payload:
        for member in payload:
            if (not member.isfile() and not member.isdir()) or not (work / member.name).resolve().is_relative_to(folder):
                raise ValueError(f"Invalid member in {name}")
        payload.extractall(work, filter="data")
    return folder


def prepare(work: Path) -> None:
    store = work / "sources"
    store.mkdir(parents=True, exist_ok=True)
    for name, info in SOURCES.items():
        target = store / name
        if not target.exists():
            partial = store / (name + ".partial")
            if partial.is_symlink():
                raise ValueError("Unsafe source staging path")
            subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error", "--retry", "3",
                            "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "20",
                            "--max-time", "300", "--output", str(partial), info["url"]], check=True)
            if partial.is_file() and not partial.is_symlink():
                print(f"{name} received {partial.stat().st_size} bytes with SHA-256 {digest(partial)}")
            verify(partial, info["sha256"])
            partial.replace(target)
        unpack(work, name)
    # Ship the actual license files directly from the verified source archives.
    licenses = work / "licenses"
    licenses.mkdir(exist_ok=True)
    for member, filename in LICENSES.items():
        shutil.copyfile(work / member, licenses / filename)


def bind(work: Path) -> None:
    """Build from the pinned PyAV sdist, never copy a second FFmpeg wheel."""
    sdk = work / "sdk"
    if sys.platform != "win32" or sys.prefix == sys.base_prefix:
        raise SystemExit("Use a dedicated Windows packaging virtual environment.")
    av = unpack(work, "av-18.1.0.tar.gz")
    subprocess.run([sys.executable, "setup.py", f"--ffmpeg-dir={sdk}", "build_ext", "--parallel", "3",
                    "bdist_wheel"], cwd=av, check=True)
    wheel, = (av / "dist").glob("av-18.1.0-*-win_amd64.whl")
    subprocess.run([sys.executable, "-m", "pip", "install", "--no-index", "--no-deps",
                    "--force-reinstall", str(wheel)], check=True)
    with os.add_dll_directory(str(sdk / "bin")):
        import av as bindings
        from faster_whisper.audio import decode_audio
        if (bindings.ffmpeg_version_info != "8.1.4" or not callable(decode_audio)
                or "libdav1d" not in bindings.codecs_available or "libopenh264" not in bindings.codecs_available):
            raise ValueError("PyAV is not using the reviewed FFmpeg configuration")


def stage(work: Path, root: Path) -> None:
    private = root / "_internal"
    folder = root / "third_party" / "media"
    for sub in ("sources", "licenses", "build"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    for name, info in SOURCES.items():
        source = work / "sources" / name
        verify(source, info["sha256"])
        shutil.copyfile(source, folder / "sources" / name)
    for name in LICENSES.values():
        shutil.copyfile(work / "licenses" / name, folder / "licenses" / name)
    if (work / "toolchain").is_dir():
        shutil.copytree(work / "toolchain", folder / "licenses/toolchain", dirs_exist_ok=True)
    for name in BUILD_FILES:
        shutil.copyfile(HERE / name, folder / "build" / name)
    inventory = {}
    for name in sorted(RUNTIME):
        expected = digest(work / "sdk" / "bin" / name)
        verify(private / name, expected)
        inventory[name] = expected
    (folder / "runtime.json").write_text(json.dumps(inventory, indent=2) + "\n", encoding="utf8")


def audit(root: Path) -> None:
    folder = root / "third_party" / "media"
    private = root / "_internal"
    for name in BUILD_FILES:
        verify(folder / "build" / name, digest(HERE / name))
    for name, info in SOURCES.items():
        source = folder / "sources" / name
        verify(source, info["sha256"])
        with tarfile.open(source) as archive:
            for member, filename in LICENSES.items():
                if member.startswith(name.split(".tar.")[0] + "/"):
                    with archive.extractfile(member) as upstream:
                        verify(folder / "licenses" / filename, hashlib.file_digest(upstream, "sha256").hexdigest())
    hashes = json.loads((folder / "runtime.json").read_text(encoding="utf8"))
    if set(hashes) != RUNTIME:
        raise ValueError("Incomplete shared media runtime")
    for name, value in hashes.items():
        verify(private / name, value)
    for path in private.rglob("*"):
        relative = path.relative_to(private)
        names = {part.casefold() for part in relative.parts}
        name = path.name.casefold()
        if (names & {"av.libs", "imageio_ffmpeg", "psutil", "fitz", "pymupdf"} or
                name.startswith(("opencv_videoio_ffmpeg", "_psutil_", "_imagingmath", "imageio_ffmpeg-")) or
                (path.is_file() and re.match(r"^(?:ffmpeg|ffprobe|av(?:util|codec|filter|device|format)|sw(?:resample|scale))[-.].*\.(?:dll|exe)$", name)
                 and relative.as_posix() not in RUNTIME)):
            raise ValueError("Unexpected duplicate or retired dependency: " + relative.as_posix())
    for name in ("ffmpeg", "ffprobe"):
        version = subprocess.check_output([str(private / (name + ".exe")), "-version"], timeout=15, text=True)
        if not version.startswith(name + " version 8.1.4 ") or "--enable-shared" not in version:
            raise ValueError("Unexpected FFmpeg binary or version")
        if any(flag in version for flag in ("--enable-gpl", "--enable-nonfree", "--enable-version3")):
            raise ValueError("Unexpected FFmpeg license configuration")
        if not all(flag in version for flag in ("--enable-libopenh264", "--enable-libdav1d", "--enable-zlib", "--enable-libxml2")):
            raise ValueError("Missing required decoders or encoders")
    demuxers = subprocess.check_output([str(private / "ffmpeg.exe"), "-hide_banner", "-demuxers"],
                                        timeout=15, text=True)
    if not all(re.search(rf"(?m)^\s*D\s+{name}\s+", demuxers) for name in ("dash", "hls")):
        raise ValueError("HLS or DASH input support is missing")
    subprocess.run([str(root / "LearnNote.exe"), "--check-media-runtime"], check=True, timeout=90)
    print("One shared FFmpeg 8.1.4 runtime, sources, license files, AV1, H.264, ASR and OCR imports verified.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "bind", "stage", "audit"])
    parser.add_argument("--work", type=Path, default=ROOT / "build/windows-media")
    parser.add_argument("--root", type=Path, default=ROOT / "dist/LearnNote")
    args = parser.parse_args()
    work, root = args.work.resolve(), args.root.resolve()
    if args.action == "prepare":
        prepare(work)
    elif args.action == "bind":
        bind(work)
    elif args.action == "stage":
        stage(work, root)
    else:
        audit(root)


if __name__ == "__main__":
    main()
