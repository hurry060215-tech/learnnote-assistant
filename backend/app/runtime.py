from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


def bundled_media_tool(name: str) -> str | None:
    root = getattr(sys, "_MEIPASS", None)
    if sys.platform == "win32" and root and name in {"ffmpeg", "ffprobe"}:
        binary = Path(root) / (name + ".exe")
        if binary.is_file():
            return str(binary)
    return None


def h264_encoder(ffmpeg: str) -> list[str]:
    if ffmpeg and ffmpeg == bundled_media_tool("ffmpeg"):
        return ["-c:v", "libopenh264", "-b:v", "4M"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]


def ffmpeg_bin() -> str | None:
    env_path = os.getenv("FFMPEG_BIN_PATH")
    if env_path:
        return env_path
    found = bundled_media_tool("ffmpeg") or shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def ffprobe_bin() -> str | None:
    env_path = os.getenv("FFPROBE_BIN_PATH")
    if env_path:
        return env_path
    return bundled_media_tool("ffprobe") or shutil.which("ffprobe")


def hidden_subprocess_kwargs() -> dict:
    """Prevent command windows from flashing when launched by the desktop GUI."""
    if sys.platform != "win32":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    return {
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
        "startupinfo": startupinfo,
    }


def text_subprocess_kwargs() -> dict:
    """Decode CLI output deterministically, including UTF-8 media paths on Windows."""
    return {
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        **hidden_subprocess_kwargs(),
    }
