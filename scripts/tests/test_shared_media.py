"""A Windows release carries precisely the SDK and its matching source set."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory
import tarfile

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("windows_media", ROOT / "scripts/media-runtime/windows_media.py")
media = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(media)


class SharedMediaTests(unittest.TestCase):
    def test_sources_for_every_component_are_pinned_and_have_an_upstream_notice(self):
        self.assertEqual(len(media.SOURCES), 6)
        for filename, record in media.SOURCES.items():
            self.assertTrue(record["url"].startswith("https://"))
            self.assertRegex(record["sha256"], "^[a-f0-9]{64}$")
            self.assertTrue(any(name.startswith(filename.split(".tar.")[0] + "/") for name in media.LICENSES))
        self.assertEqual(len(media.RUNTIME), 9)
        self.assertEqual(sorted(n for n in media.RUNTIME if n.endswith(".exe")), ["ffmpeg.exe", "ffprobe.exe"])

    def test_shared_build_has_network_demuxers_and_cpu_video_support(self):
        script = (media.HERE / "build-sdk.sh").read_text(encoding="utf8")
        for setting in ("--enable-shared", "--disable-gpl", "--disable-nonfree", "--disable-autodetect",
                        "--enable-libxml2", "--enable-schannel", "--enable-libopenh264", "--enable-libdav1d"):
            self.assertIn(setting, script)
        self.assertNotRegex(script, r"--enable-(?:gpl|nonfree|version3)\b")
        self.assertTrue(all((media.HERE / f).is_file() for f in media.BUILD_FILES))

    def test_archive_content_is_verified_before_extraction(self):
        name = next(iter(media.SOURCES))
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "sources").mkdir()
            with tarfile.open(root / "sources" / name, mode="w:xz") as archive:
                archive.addfile(tarfile.TarInfo(name.split(".tar.")[0] + "/empty"))
            with self.assertRaises(ValueError):
                media.unpack(root, name)
            self.assertFalse((root / name.split(".tar.")[0]).exists())

    def test_duplicate_runtime_and_misreported_build_cannot_pass_audit(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "binary"
            path.write_bytes(b"first")
            wanted = media.digest(path)
            media.verify(path, wanted)
            path.write_bytes(b"other")
            with self.assertRaises(ValueError):
                media.verify(path, wanted)
            with self.assertRaises(ValueError):
                media.audit(Path(directory))
