"""Reuse owned local ASR output only for the same media and ASR settings."""
from __future__ import annotations

import hashlib
import json

from .models import TranscriptResult
from .storage import task_dir, write_json
from .task_paths import native_task_artifact
from .text_cleanup import correct_transcript_terms, TextDecodingError


def media_cache_integrity(integrity, media_path):
    """Key the cached text to the normalized file that recovery will reopen."""
    if not getattr(integrity, "sha256", ""):
        return integrity
    with media_path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    return integrity.model_copy(update={"sha256": digest})


def _identity(integrity, options, version: int = 1) -> dict:
    return {
        "schema_version": version,
        "media_sha256": str(getattr(integrity, "sha256", "") or ""),
        "transcriber": options.transcriber,
        "whisper_model": options.whisper_model,
    }


def _owned_bytes(task_id, name):
    root = task_dir(task_id)
    return native_task_artifact(root, task_id, str(root / name)).read_bytes()


def save_local_transcript(task_id: str, transcript: TranscriptResult, integrity, options) -> None:
    if not getattr(integrity, "sha256", "") or transcript.source != "faster-whisper" or not transcript.segments:
        return
    try:
        transcript = correct_transcript_terms(transcript)
    except TextDecodingError:
        return
    # A completed local transcript can serve as its own cache. Both layouts
    # bind to exact bytes and fixed filenames. Never follow a path in metadata.
    try:
        raw = _owned_bytes(task_id, "transcript.json")
        shared = TranscriptResult.model_validate_json(raw) == transcript
    except (OSError, ValueError):
        shared = False
    if not shared:
        # Legacy callers may seed a cache before the canonical file is present.
        path = write_json(task_id, "transcript_cache_payload.json", transcript.model_dump(mode="json"))
        raw = path.read_bytes()
    identity = _identity(integrity, options, 2 if shared else 1)
    identity["transcript_sha256"] = hashlib.sha256(raw).hexdigest()
    write_json(task_id, "transcript_cache.json", identity)


def load_local_transcript(task_id: str, integrity, options) -> TranscriptResult | None:
    if not getattr(integrity, "sha256", "") or options.transcriber != "faster-whisper":
        return None
    try:
        metadata = json.loads(_owned_bytes(task_id, "transcript_cache.json"))
        version = metadata.get("schema_version") if isinstance(metadata, dict) else None
        if type(version) is not int or version not in (1, 2):
            return None
        if any(metadata.get(k) != v for k, v in _identity(integrity, options, version).items()):
            return None
        raw = _owned_bytes(task_id, "transcript.json" if version == 2 else "transcript_cache_payload.json")
        if hashlib.sha256(raw).hexdigest() != metadata.get("transcript_sha256"):
            return None
        transcript = TranscriptResult.model_validate_json(raw)
        if transcript.source == "faster-whisper" and transcript.segments and transcript.full_text.strip():
            return correct_transcript_terms(transcript)
    except (OSError, ValueError, TypeError):
        pass
    return None
