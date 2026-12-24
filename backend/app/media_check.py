"""Exercise the packaged decoders in a temporary directory without a server or model."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import wave


def check_media_runtime() -> int:
    from .runtime import bundled_media_tool, hidden_subprocess_kwargs
    import av
    import cv2
    from faster_whisper.audio import decode_audio

    ffmpeg = bundled_media_tool("ffmpeg")
    ffprobe = bundled_media_tool("ffprobe")
    if not ffmpeg or not ffprobe or sys.platform != "win32" or av.ffmpeg_version_info != "8.1.4":
        return 1
    if not {"libopenh264", "libdav1d"}.issubset(av.codecs_available):
        return 2
    # OCR uses OpenCV image processing, not its separate FFmpeg VideoIO plugin.
    if not callable(cv2.cvtColor):
        return 3
    with tempfile.TemporaryDirectory(prefix="learnnote-decoder-") as name:
        folder = Path(name)
        audio, video = folder / "silence.wav", folder / "one-second.mp4"
        with wave.open(str(audio), "wb") as writer:
            writer.setparams((1, 2, 16000, 0, "NONE", ""))
            writer.writeframes(bytes(32000))
        if len(decode_audio(str(audio))) != 16000:
            return 4
        options = dict(timeout=30, capture_output=True, check=True, **hidden_subprocess_kwargs())
        subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                        "color=black:size=160x96:rate=10", "-t", "1", "-an",
                        "-c:v", "libopenh264", "-b:v", "400k", str(video)], **options)
        info = subprocess.run([ffprobe, "-v", "error", "-show_entries", "stream=codec_name",
                               "-of", "csv=p=0", str(video)], **options)
        if info.stdout.strip() != b"h264":
            return 5
        with av.open(str(video)) as container:
            frames = list(container.decode(video=0))
            if len(frames) != 10 or frames[-1].width != 160:
                return 6
        # A list entry for webm_dash_manifest is not proof of DASH support.
        # Remux the sample, then read every frame through both actual demuxers.
        for fmt, extension in (("dash", "mpd"), ("hls", "m3u8")):
            manifest = folder / ("sample." + extension)
            subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", str(video), "-c", "copy",
                            "-f", fmt, manifest.name], cwd=folder, **options)
            probe = subprocess.run([ffprobe, "-v", "error", "-allowed_extensions", "ts,m4s,mp4",
                                    "-count_frames", "-select_streams", "v:0", "-show_entries",
                                    "stream=codec_name,nb_read_frames", "-of", "json", manifest.as_posix()], cwd=folder, **options)
            stream, = json.loads(probe.stdout)["streams"]
            if stream.get("codec_name") != "h264" or stream.get("nb_read_frames") != "10":
                return 7
    return 0
