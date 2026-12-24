"""Task search revisions, independent of progress and execution ownership.

The receipt describes owned artifact identities, not semantic verification. Files
are published atomically by the task pipeline; every call revalidates ownership
and stats, including replacement at the same pathname. No process cache is used.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from .task_paths import TaskArtifactUnavailable, artifact_name, resolve_task_artifact


INDEX_TEXT_LIMIT = 1_000_000
PROJECTION_VERSION = 2


def task_index_revision(record, root: Path, source: str) -> tuple[str, dict[str, Path | None]]:
    artifacts = {}
    identities = {}
    version = 1
    for field in ("note_path", "transcript_path"):
        value = getattr(record, field)
        if field == "note_path" and artifact_name(value) == "draft.partial.md":
            artifacts[field] = None
            identities[field] = "unpublished"
            continue
        try:
            path = resolve_task_artifact(root, record.id, value, field=field)
            node = path.stat() if path else None
            # Old catalogs kept review labels in generated notes and cut long
            # JSON before parsing. Revisit affected receipts on save, not startup.
            if path and (path.name == "note.md" or field == "transcript_path" and node.st_size > INDEX_TEXT_LIMIT):
                version = PROJECTION_VERSION
            artifacts[field] = path
            identities[field] = (str(path), node.st_dev, node.st_ino, node.st_size,
                                 node.st_mtime_ns, node.st_ctime_ns) if node else None
        except TaskArtifactUnavailable as exc:
            artifacts[field] = None
            identities[field] = ("unavailable", exc.reason)
    payload = [version, record.id, record.title, source, record.checkpoint,
               bool(record.summary_diagnostics.get("review_required")), identities]
    signature = hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()
    return signature, artifacts
