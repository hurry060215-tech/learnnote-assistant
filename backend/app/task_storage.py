"""Explicit, generation-bound cleanup of reproducible files in one completed task."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import hmac
import json
from pathlib import Path
import wave

from . import APP_VERSION, config, storage
from .models import TaskRecord, TranscriptResult
from .queue_journal import read_queue_job
from .task_control_state import task_generation
from .task_media_guard import require_current_media_provenance, same_native_path, validate_current_media_file
from .task_paths import _check_node, native_path_under, validate_task_directory, validate_task_id

_MAX_TEXT = 8 * 1024 * 1024
_CACHE = "transcript_cache.json"
_FILES = {"audio": "audio.wav", "transcript_cache": "transcript_cache_payload.json"}
_UNAVAILABLE = "无法确认当前视频、字幕或临时文件的归属。已保留全部文件。"


class CleanupUnavailable(ValueError):
    """A cleanup refusal. Diagnostic arguments must stay on the server."""


class _Unfinished(CleanupUnavailable):
    pass


class _NotEligible(CleanupUnavailable):
    pass


class _WorkerBusy(CleanupUnavailable):
    pass


class _IncompleteTranscript(CleanupUnavailable):
    pass


def _stamp(path: Path):
    node = _check_node(path, file=True)
    if node.st_nlink != 1 or not node.st_size:
        raise CleanupUnavailable(_UNAVAILABLE)
    return node.st_dev, node.st_ino, node.st_size, node.st_mtime_ns, node.st_ctime_ns


def _eligible(task: TaskRecord) -> None:
    if (task.status != "success" or task.phase != "completed" or task.cancel_requested
            or task.awaiting_confirmation):
        raise _Unfinished()
    if task.source_task_id or task.mode not in {"video", "local"}:
        raise _NotEligible()
    row = read_queue_job(storage.TASK_DIR.parent, task.id)
    if row and (row.get("state") != "done" or row.get("callback_finished", 1) != 1
                or row.get("generation") and row["generation"] != task_generation(task)):
        raise _WorkerBusy()


@dataclass
class _Plan:
    root: Path
    task: TaskRecord
    files: dict = field(default_factory=dict)
    cache: dict = field(default_factory=dict)
    items: list = field(default_factory=list)

    def capture(self, path: Path, *, limit: int = 0):
        stamp = _stamp(path)
        if limit and stamp[2] > limit:
            raise CleanupUnavailable(_UNAVAILABLE)
        with path.open("rb") as stream:
            if limit:
                data = stream.read(limit + 1)
                if len(data) != stamp[2]:
                    raise CleanupUnavailable(_UNAVAILABLE)
                digest = hashlib.sha256(data).hexdigest()
            else:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
        self.files[path] = (stamp, digest)
        return data if limit else digest

    def add(self, kind):
        self.items.append({"kind": kind, "bytes": self.files[self.root / _FILES[kind]][0][2]})

    def token(self):
        values = [(str(path), identity) for path, identity in self.files.items()]
        state = [APP_VERSION, config.DEPLOYMENT_MODE, self.task.id, task_generation(self.task), values, self.items]
        return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()

    def recheck(self):
        validate_task_directory(self.root)
        current = storage.get_task(self.task.id)
        _eligible(current)
        if current != self.task:
            raise CleanupUnavailable(_UNAVAILABLE)
        for path, (stamp, _) in self.files.items():
            if _stamp(path) != stamp:
                raise CleanupUnavailable(_UNAVAILABLE)


def _plan(task_id: str) -> _Plan:
    validate_task_id(task_id)
    task = storage.get_task(task_id)
    _eligible(task)
    root = storage.TASK_DIR / task.id
    require_current_media_provenance(task, root)
    media, saved = root / "media.mp4", root / "transcript.json"
    if (not same_native_path(task.media_path, media) or not same_native_path(task.transcript_path, saved)
            or task.media_integrity.status != "ready" or task.media_integrity.provisional):
        raise CleanupUnavailable(_UNAVAILABLE)
    plan = _Plan(root, task)
    plan.capture(root / "task.json")
    raw = plan.capture(saved, limit=_MAX_TEXT)
    transcript = TranscriptResult.model_validate_json(raw)
    if not transcript.segments or not transcript.full_text.strip():
        raise _IncompleteTranscript()
    media_digest = plan.capture(validate_current_media_file(task, task.media_path, root))
    if task.source_media_path and not same_native_path(task.source_media_path, media):
        # Never open an arbitrary external file named in an old task record.
        source = native_path_under(root.parent.parent, task.source_media_path)
        if source.parent not in {root / "downloads", root.parent.parent / "uploads"}:
            raise CleanupUnavailable(_UNAVAILABLE)
        if plan.capture(validate_current_media_file(task, str(source), root)) != task.media_integrity.sha256:
            raise CleanupUnavailable(_UNAVAILABLE)

    if (root / _CACHE).exists():
        cache = json.loads(plan.capture(root / _CACHE, limit=4096))
        if (not isinstance(cache, dict) or type(cache.get("schema_version")) is not int
                or cache["schema_version"] not in (1, 2) or cache.get("transcriber") != "faster-whisper"
                or cache.get("whisper_model") != task.options.whisper_model
                or cache.get("media_sha256") != media_digest
                or cache.get("transcript_sha256") != hashlib.sha256(raw).hexdigest()
                or transcript.source != "faster-whisper"):
            raise CleanupUnavailable(_UNAVAILABLE)
        plan.cache = cache
        duplicate = root / _FILES["transcript_cache"]
        if duplicate.exists():
            if plan.capture(duplicate, limit=_MAX_TEXT) != raw:
                raise CleanupUnavailable(_UNAVAILABLE)
            plan.add("transcript_cache")
    elif media_digest != task.media_integrity.sha256:
        raise CleanupUnavailable(_UNAVAILABLE)

    audio = root / _FILES["audio"]
    if task.audio_path:
        if not same_native_path(task.audio_path, audio) or not task.media_integrity.has_audio:
            raise CleanupUnavailable(_UNAVAILABLE)
        plan.capture(audio)
        with wave.open(str(audio), "rb") as stream:
            if (stream.getparams()[:3] != (1, 2, 16000) or stream.getnframes() <= 0
                    or stream.getnframes() * 2 > plan.files[audio][0][2]):
                raise CleanupUnavailable(_UNAVAILABLE)
        plan.add("audio")
    # A derived file must never double as an original or a retained artifact.
    for item in plan.items:
        candidate = root / _FILES[item["kind"]]
        if any(same_native_path(value, candidate) for value in (
                task.source_media_path, task.note_path, task.subtitle_path,
                task.summary_diagnostics_path, task.visual_index_path, task.media_integrity_path,
                task.evidence_coverage_path, task.resource_inventory_path, task.resource_usage_path)):
            raise CleanupUnavailable(_UNAVAILABLE)
    plan.recheck()
    return plan


def preview(task_id: str) -> dict:
    try:
        plan = _plan(task_id)
        if plan.items:
            return {"can_apply": True, "preview_token": plan.token(), "items": plan.items,
                    "reclaimable_bytes": sum(item["bytes"] for item in plan.items),
                    "message": "仅移除列出的临时文件。原下载、视频、字幕、笔记和个人补充都会保留。"}
        message = "没有可以释放的临时文件。"
    except _Unfinished:
        message = "请在任务成功完成后再检查临时文件。"
    except _NotEligible:
        message = "这份笔记没有可单独释放的临时音频。"
    except _WorkerBusy:
        message = "任务仍在收尾或已重新开始。请稍后重新检查。"
    except _IncompleteTranscript:
        message = "字幕还不完整，已保留临时文件。"
    except (OSError, ValueError, TypeError, wave.Error, EOFError, RecursionError):
        message = _UNAVAILABLE
    return {"can_apply": False, "preview_token": "", "items": [], "reclaimable_bytes": 0, "message": message}


def reclaim(task_id: str, preview_token: str) -> dict:
    # Do not hold the task lock during large media reads. Revalidate identities
    # inside the same transaction that protects retry and cancellation.
    plan = _plan(task_id)
    if not plan.items or not hmac.compare_digest(preview_token, plan.token()):
        raise CleanupUnavailable("文件或任务已变化。请重新预览。")
    removed = []
    with storage.task_state_transaction():
        plan.recheck()
        for item in plan.items:
            kind = item["kind"]
            path = plan.root / _FILES[kind]
            cleared_audio = False
            try:
                if kind == "transcript_cache":
                    # First make reuse independent of the duplicate. An interruption
                    # can leave an extra copy, never a missing cache payload.
                    if plan.cache["schema_version"] == 1:
                        storage.write_json(task_id, _CACHE, {**plan.cache, "schema_version": 2})
                else:
                    storage.update_task(task_id, audio_path="")
                    cleared_audio = True
                if _stamp(path) != plan.files[path][0]:
                    raise CleanupUnavailable(_UNAVAILABLE)
                path.unlink()
            except (OSError, ValueError):
                if cleared_audio:
                    storage.update_task(task_id, audio_path=plan.task.audio_path)
                if not removed:
                    raise
                break
            removed.append(item)
    return {"items": removed, "reclaimed_bytes": sum(item["bytes"] for item in removed),
            "message": ("已释放临时空间。原视频、字幕和笔记仍可使用。" if removed == plan.items else
                        "只释放了部分空间。请关闭正在使用音频的程序后重新检查。")}
