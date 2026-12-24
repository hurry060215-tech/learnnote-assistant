from __future__ import annotations

from contextlib import ExitStack

import hashlib
import ipaddress
import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from .config import DATA_DIR, TASK_DIR, TEMP_DIR, ensure_dirs
from .models import SourceEvidence, TaskRecord
from .knowledge import clear_task_evidence, ensure_evidence_schema, evidence_for_task, extract_import_text, extract_import_text_with_metadata, preserve_raw_import, remove_task_evidence
from .text_cleanup import TextDecodingError, read_canonical_text
from .text_indices import original_casefold_offset
from .review_prose import clean_review_prose
from . import assistant_operation_store as assistant_records
from .catalog_guard import CatalogUnavailable, catalog_guard, connect_catalog
from .catalog_health import catalog_status
from .task_index_revision import INDEX_TEXT_LIMIT, task_index_revision
from .knowledge import (
    insert_material_evidence_in_transaction, remove_material_evidence_in_transaction,
    replace_task_evidence_in_transaction,
)


LIBRARY_SCHEMA_VERSION = 3
MATERIAL_SCHEMA_VERSION = 1
LIBRARY_BACKUP_MAX_BYTES = 128 * 1024 * 1024
MATERIAL_IMPORT_MAX_BYTES = 32 * 1024 * 1024
MATERIAL_MAX_ANCHORS = 1000
SUPPORTED_DOCUMENT_SUFFIXES = {".pdf", ".md", ".markdown", ".html", ".htm", ".txt"}
SUPPORTED_LOCAL_VIDEO_SUFFIXES = {".mp4", ".mkv", ".webm", ".mov", ".m4v", ".avi"}
_lock = threading.RLock()


def _catalog_operation(function):
    @wraps(function)
    def guarded(*args, **kwargs):
        with _lock, catalog_guard(DATA_DIR):
            return function(*args, **kwargs)
    return guarded


def _atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _db_path() -> Path:
    return DATA_DIR / "library.sqlite3"


def _safe_url(value: str) -> str:
    try:
        parsed = urlsplit(str(value or ""))
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc or parsed.username or parsed.password:
            return ""
        hostname = (parsed.hostname or "").rstrip(".").lower()
        if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith((".localhost", ".local", ".lan", ".internal", ".home", ".corp")):
            return ""
        try:
            if not ipaddress.ip_address(hostname).is_global:
                return ""
        except ValueError:
            pass
        keep = {"v", "p", "list", "index", "courseId", "clazzid", "knowledgeId", "chapterId", "objectid"}
        query = [
            (str(key)[:40], str(item)[:200])
            for key, item in parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=100)
            if key in keep
        ]
        port = f":{parsed.port}" if parsed.port else ""
        return urlunsplit((parsed.scheme.lower(), hostname + port, parsed.path[:1000], urlencode(sorted(query)), ""))[:1200]
    except (TypeError, ValueError):
        return ""


def _read_text(value: str, limit: int = 1_000_000) -> str:
    if not value:
        return ""
    try:
        path = Path(value)
        if not path.is_file():
            return ""
        return read_canonical_text(path).text[:limit]
    except (OSError, ValueError, TextDecodingError):
        return ""


def _ensure_schema(connection: sqlite3.Connection) -> bool:
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS library_meta (
          key TEXT PRIMARY KEY,
          value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS library_tasks (
          task_id TEXT PRIMARY KEY,
          title TEXT NOT NULL,
          source TEXT NOT NULL,
          source_type TEXT NOT NULL,
          mode TEXT NOT NULL,
          status TEXT NOT NULL,
          checkpoint TEXT NOT NULL,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          note_path TEXT NOT NULL,
          media_path TEXT NOT NULL,
          fingerprint TEXT NOT NULL DEFAULT '',
          content TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS library_materials (
          material_id TEXT PRIMARY KEY,
          schema_version INTEGER NOT NULL,
          title TEXT NOT NULL,
          filename TEXT NOT NULL,
          source_type TEXT NOT NULL,
          content_type TEXT NOT NULL,
          source_uri TEXT NOT NULL,
          sha256 TEXT NOT NULL UNIQUE,
          byte_size INTEGER NOT NULL,
          status TEXT NOT NULL,
          linked_task_id TEXT NOT NULL,
          anchor_count INTEGER NOT NULL,
          evidence_ids_json TEXT NOT NULL,
          owns_evidence INTEGER NOT NULL,
          stored_path TEXT NOT NULL,
          metadata_json TEXT NOT NULL,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS library_materials_updated_idx
          ON library_materials(updated_at DESC);
        CREATE INDEX IF NOT EXISTS library_materials_task_idx
          ON library_materials(linked_task_id);
        INSERT INTO library_meta(key, value) VALUES ('schema_version', '3')
          ON CONFLICT(key) DO UPDATE SET value=excluded.value WHERE value != excluded.value;
        """
    )
    columns = {row[1] for row in connection.execute("PRAGMA table_info(library_tasks)").fetchall()}
    if "fingerprint" not in columns:
        connection.execute("ALTER TABLE library_tasks ADD COLUMN fingerprint TEXT NOT NULL DEFAULT ''")
        connection.commit()
    existed = connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='library_tasks_fts'").fetchone()
    connection.execute("SAVEPOINT task_fts_initialization")
    try:
        connection.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS library_tasks_fts USING fts5(task_id UNINDEXED, title, source, content)"
        )
        if not existed:
            connection.execute("INSERT INTO library_tasks_fts(task_id,title,source,content) SELECT task_id,title,source,content FROM library_tasks")
        connection.execute("RELEASE task_fts_initialization")
        return True
    except sqlite3.OperationalError:
        connection.execute("ROLLBACK TO task_fts_initialization")
        connection.execute("RELEASE task_fts_initialization")
        return False


def _connect(*, allow_missing: bool = False) -> tuple[sqlite3.Connection, bool]:
    ensure_dirs()
    connection = connect_catalog(_db_path(), allow_missing=allow_missing)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=30000")
        fts_available = _ensure_schema(connection)
        return connection, fts_available
    except BaseException:
        connection.close()
        raise


def task_index_text(path: Path, text: str, *, note: bool) -> str:
    """Project only published task prose, preserving original transcript files."""
    if path.name == "draft.partial.md":
        return ""
    return clean_review_prose(text) if note and path.name == "note.md" else text


def index_task(record: TaskRecord, *, task_root: Path | None = None) -> bool:
    """Publish changed content once; progress only updates the small catalog row.

    The durable receipt, task FTS and evidence commit together. A failed write
    leaves the previous receipt intact, so the next save retries publication.
    Task JSON and owned artifacts remain authoritative throughout.
    """
    try:
        with _lock:
            connection, fts_available = _connect()
            try:
                ensure_evidence_schema(connection)
                connection.execute("BEGIN IMMEDIATE")
                root = task_root or TASK_DIR / record.id
                source = _safe_url(record.page_url)
                signature, artifacts = task_index_revision(record, root, source)
                previous = connection.execute(
                    "SELECT r.signature FROM task_projection_revisions r JOIN library_tasks t USING(task_id) WHERE r.task_id=?",
                    (record.id,),
                ).fetchone()
                if previous is not None and previous[0] == signature:
                    connection.execute(
                        """UPDATE library_tasks SET source_type=?, mode=?, status=?, created_at=?, updated_at=?,
                           note_path=?, media_path=?, fingerprint=? WHERE task_id=?""",
                        (record.source_type, record.mode, record.status, record.created_at, record.updated_at,
                         record.note_path, record.media_path or record.source_media_path,
                         record.source_identity.media_sha256, record.id),
                    )
                    connection.commit()
                    return True
                note_path, transcript_path = artifacts["note_path"], artifacts["transcript_path"]
                note = task_index_text(note_path, read_canonical_text(note_path).text, note=True) if note_path else ""
                note = note[:INDEX_TEXT_LIMIT]
                transcript = read_canonical_text(transcript_path).text if transcript_path else ""
                if task_index_revision(record, root, source)[0] != signature:
                    connection.rollback()
                    return False  # Concurrent artifact publication: retry on the next task save.
                cues = transcript_evidence(record, transcript) if transcript else []
                if len(transcript) > INDEX_TEXT_LIMIT:
                    # Store the bounded, searchable speech rather than half a
                    # JSON object. Individual evidence keeps original cue ids.
                    transcript = "\n".join(item.text for item in cues)[:INDEX_TEXT_LIMIT]
                    if cues and "start" in cues[0].metadata:
                        _refresh_transcript_aliases(connection, record, cues)
                content = "\n".join(part for part in (record.title, source, note, transcript) if part)
                connection.execute(
                    """
                    INSERT INTO library_tasks(task_id, title, source, source_type, mode, status, checkpoint,
                                              created_at, updated_at, note_path, media_path, fingerprint, content)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(task_id) DO UPDATE SET
                      title=excluded.title, source=excluded.source, source_type=excluded.source_type,
                      mode=excluded.mode, status=excluded.status, checkpoint=excluded.checkpoint,
                      created_at=excluded.created_at, updated_at=excluded.updated_at,
                      note_path=excluded.note_path, media_path=excluded.media_path,
                      fingerprint=excluded.fingerprint, content=excluded.content
                    """,
                    (
                        record.id,
                        record.title,
                        source,
                        record.source_type,
                        record.mode,
                        record.status,
                        record.checkpoint,
                        record.created_at,
                        record.updated_at,
                        record.note_path,
                        record.media_path or record.source_media_path,
                        record.source_identity.media_sha256,
                        content,
                    ),
                )
                if fts_available:
                    connection.execute("DELETE FROM library_tasks_fts WHERE task_id = ?", (record.id,))
                    connection.execute(
                        "INSERT INTO library_tasks_fts(task_id, title, source, content) VALUES (?, ?, ?, ?)",
                        (record.id, record.title, source, content),
                    )
                evidence = [record_to_evidence(record, note, "note")] if note else []
                evidence.extend(cues)
                replace_task_evidence_in_transaction(connection, record.id, evidence)
                connection.execute("INSERT OR REPLACE INTO task_projection_revisions VALUES (?, ?)",
                                   (record.id, signature))
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()
        return True
    except (OSError, sqlite3.Error, ValueError):
        return False


def record_to_evidence(record: TaskRecord, text: str, kind: str):
    from .models import SourceEvidence

    return SourceEvidence(
        evidence_id=f"task-{record.id}-{kind}",
        source_type="video" if kind == "transcript" else "task",
        title=record.title,
        source_uri=_safe_url(record.page_url),
        locator="transcript" if kind == "transcript" else "note",
        text=text,
        task_id=record.id,
        metadata={"kind": kind, "checkpoint": record.checkpoint, "review_required": bool(record.summary_diagnostics.get("review_required")), "source_revision": hashlib.sha256(str(text).encode("utf-8")).hexdigest()},
    )


def transcript_evidence(record: TaskRecord, raw: str):
    from .models import SourceEvidence

    # Formatting, timing metadata and the duplicate full_text string can
    # dwarf the actual speech. Bound expansion of larger local JSON files.
    if len(raw) > 8 * 1024 * 1024:
        return [record_to_evidence(record, raw[:INDEX_TEXT_LIMIT], "transcript")]
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError, RecursionError):
        payload = {}
    segments = payload.get("segments") if isinstance(payload, dict) else []
    if len(raw) > INDEX_TEXT_LIMIT:
        if not isinstance(segments, list) or len(segments) > 50_000 or sum(
            len(str(cue.get("text") or "")) for cue in segments if isinstance(cue, dict)
        ) > INDEX_TEXT_LIMIT:
            full_text = payload.get("full_text") if isinstance(payload, dict) else ""
            text = full_text if isinstance(full_text, str) and full_text.strip() else raw
            return [record_to_evidence(record, text[:INDEX_TEXT_LIMIT], "transcript")]
    source_uri = _safe_url(record.page_url)
    items = []
    for index, segment in enumerate(segments or []):
        if not isinstance(segment, dict) or not str(segment.get("text") or "").strip():
            continue
        start = float(segment.get("start") or 0)
        end = float(segment.get("end") or start)
        items.append(SourceEvidence(
            evidence_id=f"task-{record.id}-transcript-{index:05d}",
            source_type="video",
            title=record.title,
            source_uri=source_uri,
            locator=f"{start:.1f}-{end:.1f}s",
            text=str(segment.get("text") or ""),
            task_id=record.id,
            metadata={"kind": "transcript", "start": start, "end": end, "review_required": bool(record.summary_diagnostics.get("review_required")), "source_revision": hashlib.sha256(str(segment.get("text") or "").encode("utf-8")).hexdigest()},
        ))
    return items or [record_to_evidence(record, raw[:INDEX_TEXT_LIMIT], "transcript")]


def _refresh_transcript_aliases(connection, record, cues):
    """Only replace an old, unsplit pointer on an existing video registration."""
    legacy_id = f"task-{record.id}-transcript"
    rows = connection.execute(
        """SELECT material_id, evidence_ids_json, metadata_json FROM library_materials
           WHERE linked_task_id=? AND source_type='video' AND owns_evidence=0
           AND stored_path='' AND source_uri=?""",
        (record.id, task_material_source_uri(record)),
    ).fetchall()
    for row in rows:
        try:
            ids = json.loads(row["evidence_ids_json"])
            metadata = json.loads(row["metadata_json"])
        except (ValueError, TypeError, RecursionError):
            continue
        if not isinstance(metadata, dict) or metadata.get("registration") != "existing_task":
            continue
        if ids not in ([legacy_id], [f"task-{record.id}-note", legacy_id]):
            continue
        # Match register_task_material's 500-anchor cap. Updating only these
        # derived columns preserves the original registration and user data.
        ids = ids[:-1] + [cue.evidence_id for cue in cues[:501 - len(ids)]]
        connection.execute(
            "UPDATE library_materials SET anchor_count=?, evidence_ids_json=? WHERE material_id=?",
            (len(ids), json.dumps(ids, ensure_ascii=False), row["material_id"]),
        )


def remove_task(task_id: str) -> bool:
    try:
        # Linked material registrations disappear with their task. Keep the
        # same outer operation lock for both identities before any DB lock.
        with assistant_records.locked(DATA_DIR), ExitStack() as cleanup:
            with _lock:
                connection, _ = _connect()
                try:
                    linked = connection.execute("SELECT material_id FROM library_materials WHERE linked_task_id = ?", (task_id,)).fetchall()
                finally:
                    connection.close()
            for row in linked:
                cleanup.enter_context(assistant_records.source_deletion("material", row["material_id"], DATA_DIR))
            _remove_task_index(task_id)
        return True
    except sqlite3.Error:
        return False


def _remove_task_index(task_id: str):
    evidence_ids = [
        str(item.get("evidence_id") or "")
        for item in evidence_for_task(task_id, limit=2000)
        if str(item.get("evidence_id") or "")
    ]
    with _lock:
        connection, fts_available = _connect()
        try:
            connection.execute("DELETE FROM library_tasks WHERE task_id = ?", (task_id,))
            connection.execute("DELETE FROM library_materials WHERE linked_task_id = ?", (task_id,))
            if fts_available:
                connection.execute("DELETE FROM library_tasks_fts WHERE task_id = ?", (task_id,))
            connection.commit()
        finally:
            connection.close()
    from .community import clear_community_context
    from .study import remove_cards_for_evidence

    remove_cards_for_evidence(evidence_ids)
    clear_community_context(task_id)
    remove_task_evidence(task_id)


@_catalog_operation
def rebuild_index() -> dict:
    catalog = catalog_status(DATA_DIR)
    if catalog["state"] in {"corrupt", "incompatible"} or catalog.get("unresolved_sidecars") or (catalog["recovery_required"] and not any(TASK_DIR.glob("*/task.json"))):
        return {"status": "blocked", "indexed": 0, "skipped": 0, "catalog": catalog,
                "code": "catalog_recovery_required", "schema_version": LIBRARY_SCHEMA_VERSION}
    with _lock:
        connection, fts_available = _connect(allow_missing=True)
        try:
            connection.execute("DELETE FROM library_tasks")
            if fts_available:
                connection.execute("DELETE FROM library_tasks_fts")
            connection.commit()
        finally:
            connection.close()
    indexed = 0
    skipped = 0
    clear_task_evidence()
    for path in sorted(TASK_DIR.glob("*/task.json")):
        try:
            record = TaskRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            skipped += 1
            continue
        indexed += int(index_task(record))
    return {"status": "partial" if catalog["recovery_required"] else "pass", "indexed": indexed, "skipped": skipped,
            "schema_version": LIBRARY_SCHEMA_VERSION, "catalog": catalog_status(DATA_DIR)}


def _search_term(value: str) -> str:
    tokens = [re.sub(r"[^\w\u4e00-\u9fff.-]+", " ", part).strip() for part in str(value or "").split()]
    return " AND ".join(f'"{token.replace(chr(34), "")}"' for token in tokens if token)


def search_library(query: str = "", limit: int = 50) -> list[dict[str, object]]:
    limit = max(1, min(int(limit or 50), 200))
    with _lock:
        connection, fts_available = _connect()
        try:
            term = _search_term(query)
            if term and fts_available:
                rows = connection.execute(
                    """
                    SELECT t.* FROM library_tasks_fts f
                    JOIN library_tasks t ON t.task_id = f.task_id
                    WHERE library_tasks_fts MATCH ?
                    ORDER BY t.updated_at DESC LIMIT ?
                    """,
                    (term, limit),
                ).fetchall()
                if rows:
                    return [_library_search_result(row, query) for row in rows]
            if term:
                like = f"%{str(query).strip()}%"
                rows = connection.execute(
                    "SELECT * FROM library_tasks WHERE title LIKE ? OR source LIKE ? OR content LIKE ? ORDER BY updated_at DESC LIMIT ?",
                    (like, like, like, limit),
                ).fetchall()
            else:
                rows = connection.execute("SELECT * FROM library_tasks ORDER BY updated_at DESC LIMIT ?", (limit,)).fetchall()
            return [_library_search_result(row, query) for row in rows]
        finally:
            connection.close()


def library_status() -> dict[str, object]:
    with _lock:
        catalog = catalog_status(DATA_DIR)
        if catalog["state"] != "healthy":
            return {"schema_version": LIBRARY_SCHEMA_VERSION, "catalog": catalog,
                    "indexed_task_count": catalog["indexed_task_count"], "material_count": catalog["material_count"],
                    "fts_available": False, "path": str(_db_path()),
                    "bytes": _db_path().stat().st_size if _db_path().exists() else 0}
        connection, fts_available = _connect()
        try:
            count = int(connection.execute("SELECT COUNT(*) FROM library_tasks").fetchone()[0])
            material_count = int(connection.execute("SELECT COUNT(*) FROM library_materials").fetchone()[0])
            path = _db_path()
            return {
                "schema_version": LIBRARY_SCHEMA_VERSION,
                "catalog": catalog,
                "indexed_task_count": count,
                "material_count": material_count,
                "fts_available": fts_available,
                "path": str(path),
                "bytes": path.stat().st_size if path.exists() else 0,
            }
        finally:
            connection.close()


def duplicate_groups() -> list[dict[str, object]]:
    """Return media-fingerprint groups that can be reviewed before cleanup."""
    with _lock:
        connection, _ = _connect()
        try:
            rows = connection.execute(
                """SELECT fingerprint, COUNT(*) AS count, GROUP_CONCAT(task_id) AS task_ids
                   FROM library_tasks
                   WHERE fingerprint != ''
                   GROUP BY fingerprint HAVING COUNT(*) > 1
                   ORDER BY count DESC"""
            ).fetchall()
            return [
                {"fingerprint": row["fingerprint"], "count": int(row["count"]), "task_ids": str(row["task_ids"] or "").split(",")}
                for row in rows
            ]
        finally:
            connection.close()


@_catalog_operation
def backup_library() -> Path:
    """Create a SQLite-consistent index snapshot (not a full data backup)."""
    if catalog_status(DATA_DIR)["recovery_required"]:
        raise CatalogUnavailable("catalog_recovery_required")
    export_dir = DATA_DIR / "exports"
    export_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target = export_dir / f"learnnote-library-{stamp}-{uuid4().hex[:8]}.sqlite3"
    with _lock:
        source, _ = _connect()
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
            destination.commit()
        finally:
            destination.close()
            source.close()
    snapshots = sorted(
        (
            path for path in export_dir.glob("learnnote-library-*.sqlite3")
            if re.fullmatch(r"learnnote-library-\d{8}-\d{6}-[0-9a-f]{8}\.sqlite3", path.name)
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for stale in snapshots[10:]:
        try:
            stale.unlink()
        except OSError:
            continue
    return target


@_catalog_operation
def restore_library(backup_path: Path) -> dict[str, object]:
    """Logically migrate a validated task index into a fresh local database."""
    candidate = Path(backup_path).resolve()
    if not candidate.is_file():
        raise ValueError("library_backup_missing")
    if candidate.stat().st_size > LIBRARY_BACKUP_MAX_BYTES:
        raise ValueError("library_backup_too_large")
    try:
        source = sqlite3.connect(candidate)
        try:
            integrity = str(source.execute("PRAGMA integrity_check").fetchone()[0])
            schema = source.execute(
                "SELECT value FROM library_meta WHERE key = 'schema_version'"
            ).fetchone()
            table = source.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'library_tasks'").fetchone()
            columns = {str(row[1]) for row in source.execute("PRAGMA table_info(library_tasks)").fetchall()}
            objects = source.execute(
                "SELECT type, name FROM sqlite_master WHERE type IN ('trigger', 'view') AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        finally:
            source.close()
    except sqlite3.Error as exc:
        raise ValueError("library_backup_invalid") from exc
    required_columns = {
        "task_id", "title", "source", "source_type", "mode", "status",
        "created_at", "updated_at", "note_path", "media_path", "content",
    }
    if (
        integrity.lower() != "ok"
        or not schema
        or str(schema[0]) not in {"1", "2", str(LIBRARY_SCHEMA_VERSION)}
        or not table
        or not required_columns.issubset(columns)
        or objects
    ):
        raise ValueError("library_backup_schema_mismatch")

    ensure_dirs()
    target = _db_path()
    temporary = TEMP_DIR / f"library-restore-{uuid4().hex}.sqlite3"
    rollback_created = False
    try:
        with _lock:
            source = sqlite3.connect(candidate)
            source.row_factory = sqlite3.Row
            destination = sqlite3.connect(temporary)
            destination.row_factory = sqlite3.Row
            try:
                fts_available = _ensure_schema(destination)
                checkpoint_expr = "checkpoint" if "checkpoint" in columns else "'' AS checkpoint"
                fingerprint_expr = "fingerprint" if "fingerprint" in columns else "'' AS fingerprint"
                rows = source.execute(
                    f"""SELECT task_id, title, source, source_type, mode, status, {checkpoint_expr},
                               created_at, updated_at, note_path, media_path, {fingerprint_expr}, content
                        FROM library_tasks LIMIT 100001"""
                ).fetchall()
                if len(rows) > 100000:
                    raise ValueError("library_backup_too_many_rows")
                for row in rows:
                    values = (
                        str(row["task_id"] or "")[:128],
                        str(row["title"] or "")[:500],
                        _safe_url(str(row["source"] or "")),
                        str(row["source_type"] or "")[:40],
                        str(row["mode"] or "")[:40],
                        str(row["status"] or "")[:40],
                        str(row["checkpoint"] or "")[:80],
                        str(row["created_at"] or "")[:80],
                        str(row["updated_at"] or "")[:80],
                        "",
                        "",
                        str(row["fingerprint"] or "")[:160],
                        str(row["content"] or "")[:2_000_000],
                    )
                    if not values[0]:
                        raise ValueError("library_backup_invalid_row")
                    destination.execute(
                        """INSERT INTO library_tasks(task_id, title, source, source_type, mode, status, checkpoint,
                                                     created_at, updated_at, note_path, media_path, fingerprint, content)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        values,
                    )
                    if fts_available:
                        destination.execute(
                            "INSERT INTO library_tasks_fts(task_id, title, source, content) VALUES (?, ?, ?, ?)",
                            (values[0], values[1], values[2], values[12]),
                        )
                destination.commit()
                if str(destination.execute("PRAGMA integrity_check").fetchone()[0]).lower() != "ok":
                    raise ValueError("library_backup_invalid")
            finally:
                destination.close()
                source.close()

            if target.is_file():
                export_dir = DATA_DIR / "exports"
                export_dir.mkdir(parents=True, exist_ok=True)
                rollback = export_dir / f"learnnote-library-pre-restore-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:8]}.sqlite3"
                live = connect_catalog(target)
                snapshot = sqlite3.connect(rollback)
                try:
                    live.backup(snapshot)
                    snapshot.commit()
                    rollback_created = True
                finally:
                    snapshot.close()
                    live.close()
            # The database also owns documents and canonical evidence. Restore
            # only the validated task projection in one SQLite transaction;
            # replacing the whole file silently erased those unrelated tables.
            live = connect_catalog(target)
            sanitized = sqlite3.connect(temporary)
            try:
                live_fts = _ensure_schema(live)
                live.execute("BEGIN IMMEDIATE")
                live.execute("DELETE FROM library_tasks")
                if live.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='task_projection_revisions'").fetchone():
                    live.execute("DELETE FROM task_projection_revisions")
                if live_fts:
                    live.execute("DELETE FROM library_tasks_fts")
                for row in sanitized.execute("SELECT task_id, title, source, source_type, mode, status, checkpoint, created_at, updated_at, note_path, media_path, fingerprint, content FROM library_tasks"):
                    live.execute("INSERT INTO library_tasks(task_id,title,source,source_type,mode,status,checkpoint,created_at,updated_at,note_path,media_path,fingerprint,content) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", row)
                    if live_fts:
                        live.execute("INSERT INTO library_tasks_fts(task_id,title,source,content) VALUES (?,?,?,?)", (row[0], row[1], row[2], row[12]))
                live.commit()
            except Exception:
                live.rollback()
                raise
            finally:
                sanitized.close()
                live.close()
                temporary.unlink(missing_ok=True)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    status = library_status()
    status.update({"backup_scope": "task_index_only", "restore_scope": "task_index_only", "rollback_snapshot_created": rollback_created})
    return status


def preview_document_material(filename: str, content: bytes, content_type: str = "", encoding: str = "") -> dict[str, object]:
    """Inspect an explicitly selected file without saving raw bytes or an index."""
    safe_name = _safe_material_filename(filename)
    if Path(safe_name).suffix.lower() not in SUPPORTED_DOCUMENT_SUFFIXES:
        raise ValueError("material_type_unsupported")
    if not content:
        raise ValueError("material_file_empty")
    if len(content) > MATERIAL_IMPORT_MAX_BYTES:
        raise ValueError("material_file_too_large")
    text, source_type, metadata = extract_import_text_with_metadata(safe_name, content, content_type, encoding=encoding)
    source_text = re.sub(r"(?m)^\[第\s+\d+\s+页\]\s*$", "", text).strip()
    ocr_required = source_type == "pdf" and not source_text
    return {
        "schema_version": 1,
        "filename": filename,
        "source_type": source_type,
        "byte_size": len(content),
        "page_count": metadata.get("page_count"),
        "estimated_storage_bytes": 2 * len(content) + 3 * len(text.encode("utf-8")),
        "estimate_scope": "original_copy_raw_recovery_and_text_index_excludes_optional_ocr",
        "route": "local_pdf_ocr_optional" if ocr_required else "local_text_extraction",
        "ocr_required": ocr_required,
        "encoding": metadata.get("encoding", ""),
        "preview": source_text[:1200],
        "saved": False,
        "external_transmission": False,
    }


def material_capabilities() -> dict[str, object]:
    from .pdf_ocr import ocr_available
    return {
        "schema_version": MATERIAL_SCHEMA_VERSION,
        "document_import": {
            "endpoint": "/api/library/materials/import",
            "suffixes": sorted(SUPPORTED_DOCUMENT_SUFFIXES),
            "max_bytes": MATERIAL_IMPORT_MAX_BYTES,
            "anchors": ["pdf_page", "document_section", "paragraph"],
            "scanned_pdf_ocr": {
                "endpoint": "/api/library/materials/{material_id}/ocr",
                "optional": True,
                "available": ocr_available(),
                "verification": "unreviewed",
            },
        },
        "local_video": {
            "upload_endpoint": "/api/tasks/local",
            "register_endpoint": "/api/library/materials/register-task/{task_id}",
            "suffixes": sorted(SUPPORTED_LOCAL_VIDEO_SUFFIXES),
            "duplicates_media": False,
            "anchor_source": "task transcript and visual evidence",
        },
        "privacy": {
            "storage": "local-only",
            "accounts_required": False,
            "telemetry": False,
            "remote_ocr": False,
        },
    }


def _material_row(row: sqlite3.Row, *, deduplicated: bool = False) -> dict[str, object]:
    try:
        evidence_ids = json.loads(row["evidence_ids_json"] or "[]")
    except (TypeError, ValueError):
        evidence_ids = []
    try:
        metadata = json.loads(row["metadata_json"] or "{}")
    except (TypeError, ValueError):
        metadata = {}
    material_id = str(row["material_id"] or "")[:128]
    expected_file = (DATA_DIR / "materials" / material_id / _safe_material_filename(str(row["filename"] or "material"))).resolve()
    material_root = (DATA_DIR / "materials" / material_id).resolve()
    stored_locally = bool(expected_file.parent == material_root and expected_file.is_file())
    return {
        "material_id": material_id,
        "schema_version": int(row["schema_version"]),
        "title": row["title"],
        "filename": row["filename"],
        "source_type": row["source_type"],
        "content_type": row["content_type"],
        "source_uri": row["source_uri"],
        "sha256": row["sha256"],
        "byte_size": int(row["byte_size"]),
        "status": row["status"],
        "linked_task_id": row["linked_task_id"],
        "anchor_count": int(row["anchor_count"]),
        "evidence_ids": evidence_ids if isinstance(evidence_ids, list) else [],
        "owns_evidence": bool(row["owns_evidence"]),
        "stored_locally": stored_locally,
        "metadata": metadata if isinstance(metadata, dict) else {},
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "deduplicated": bool(deduplicated),
    }


def list_materials(limit: int = 100, source_type: str = "") -> list[dict[str, object]]:
    cap = max(1, min(int(limit or 100), 500))
    with _lock:
        connection, _ = _connect()
        try:
            if source_type:
                rows = connection.execute(
                    "SELECT * FROM library_materials WHERE source_type = ? ORDER BY updated_at DESC LIMIT ?",
                    (str(source_type)[:40], cap),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM library_materials ORDER BY updated_at DESC LIMIT ?",
                    (cap,),
                ).fetchall()
        finally:
            connection.close()
    return [_material_row(row) for row in rows]


def _library_search_result(row: sqlite3.Row, query: str = "") -> dict[str, object]:
    content = " ".join(str(row["content"] or "").split())
    needle = str(query or "").strip().casefold()
    offset = content.casefold().find(needle) if needle else -1
    start = max(0, original_casefold_offset(content, offset) - 90) if offset >= 0 else 0
    snippet = content[start : start + 320]
    if start:
        snippet = "…" + snippet
    if start + 320 < len(content):
        snippet += "…"
    return {
        "task_id": row["task_id"],
        "title": row["title"],
        "source": row["source"],
        "source_type": row["source_type"],
        "mode": row["mode"],
        "status": row["status"],
        "checkpoint": row["checkpoint"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "snippet": snippet,
    }


def get_material(material_id: str) -> dict[str, object]:
    with _lock:
        connection, _ = _connect()
        try:
            row = connection.execute(
                "SELECT * FROM library_materials WHERE material_id = ?",
                (str(material_id or "")[:128],),
            ).fetchone()
        finally:
            connection.close()
    if row is None:
        raise ValueError("material_not_found")
    return _material_row(row)


def delete_material(material_id: str) -> dict[str, object]:
    """Permanently remove one app-owned material and only its own evidence."""

    material_key = str(material_id or "")[:128]
    with assistant_records.source_deletion("material", material_key, DATA_DIR):
        return _delete_material_locked(material_key)


@_catalog_operation
def _delete_material_locked(material_key):
    with _lock:
        connection, _ = _connect()
        try:
            row = connection.execute("SELECT * FROM library_materials WHERE material_id = ?", (material_key,)).fetchone()
        finally:
            connection.close()
    if row is None:
        raise ValueError("material_not_found")
    try:
        evidence_ids = [str(value) for value in json.loads(row["evidence_ids_json"] or "[]") if str(value)]
    except (TypeError, ValueError):
        evidence_ids = []

    owns_evidence = bool(row["owns_evidence"])
    if owns_evidence:
        material_root = (DATA_DIR / "materials").resolve()
        owned_root = (material_root / material_key).resolve()
        if owned_root.parent != material_root:
            raise ValueError("invalid_material_path")
        filename = _safe_material_filename(str(row["filename"] or "material"))
        owned_file = (owned_root / filename).resolve()
        if owned_file.parent != owned_root:
            raise ValueError("invalid_material_path")
    removed = 0
    with _lock:
        connection, _ = _connect()
        try:
            if owns_evidence:
                ensure_evidence_schema(connection)
            connection.execute("BEGIN IMMEDIATE")
            if owns_evidence:
                removed = remove_material_evidence_in_transaction(connection, material_key, evidence_ids)
            connection.execute("DELETE FROM library_materials WHERE material_id = ?", (material_key,))
            if owns_evidence and owned_file.is_file():
                owned_file.unlink()
            connection.commit()
        finally:
            connection.close()
    if owns_evidence and owned_root.is_dir():
        try:
            owned_root.rmdir()
        except OSError:
            # Never widen deletion to unknown files in a recovered folder.
            pass
    edition_key = hashlib.sha256(f"material:{material_key}".encode()).hexdigest()
    (DATA_DIR / "user-editions" / f"{edition_key}.json").unlink(missing_ok=True)
    return {
        "material_id": material_key,
        "deleted": True,
        "deleted_evidence_count": removed,
    }


def _safe_material_filename(filename: str) -> str:
    name = Path(str(filename or "material")).name
    name = re.sub(r"[<>:\"/\\|?*\x00-\x1f]+", "_", name).strip(" ._")
    name = name or "material"
    # Keep the extension and leave room for atomic-write suffixes on
    # filesystems whose filename limit is measured in UTF-8 bytes.
    suffix = Path(name).suffix
    if len(suffix) > 20:
        suffix = ""
    stem = name[:-len(suffix)] if suffix else name
    stem = stem[:180 - len(suffix)]
    from .text_cleanup import truncate_utf8_text
    stem = truncate_utf8_text(stem, 200 - len(suffix.encode("utf-8")))
    name = (stem.rstrip(" ._") or "material") + suffix
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{index}" for index in range(1, 10)), *(f"LPT{index}" for index in range(1, 10))}
    if Path(name).stem.upper() in reserved:
        name = f"_{name}"
    return name


def _split_long_section(text: str, max_chars: int = 6000) -> list[str]:
    normalized = "\n".join(line.rstrip() for line in str(text or "").splitlines()).strip()
    if not normalized:
        return []
    chunks: list[str] = []
    remaining = normalized
    while len(remaining) > max_chars:
        split_at = max(
            remaining.rfind("\n\n", 0, max_chars),
            remaining.rfind("。", 0, max_chars),
            remaining.rfind(". ", 0, max_chars),
        )
        if split_at < max_chars // 3:
            split_at = max_chars
        chunks.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def _compact_document_sections(text: str, paragraphs: list[str]) -> list[tuple[str, str]]:
    """Retry a rejected document with adjoining paragraphs in one source span.

    Existing documents keep their original anchor numbering and labels. Never
    coalesce PDF pages, discard paragraphs or increase the catalog's ID limit.
    """
    for budget in (1200, 6000):
        packed: list[tuple[str, str]] = []
        cursor = 0
        i = 0
        while i < len(paragraphs):
            first = i
            start = text.index(paragraphs[i], cursor)
            cursor = start + len(paragraphs[i])
            i += 1
            while i < len(paragraphs):
                end = text.index(paragraphs[i], cursor) + len(paragraphs[i])
                if end - start > budget:
                    break
                cursor = end
                i += 1
            label = f"第 {i} 段" if i == first + 1 else f"第 {first + 1}–{i} 段"
            body = text[start:cursor]
            chunks = [body] if len(body) <= 6000 else _split_long_section(body)
            for chunk in chunks:
                packed.append((f"section {len(packed) + 1} · {label}", chunk))
            if len(packed) > MATERIAL_MAX_ANCHORS:
                break
        else:
            return packed
    raise ValueError("material_anchor_limit_exceeded")


def _document_sections(text: str, suffix: str) -> list[tuple[str, str]]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n+", text) if part.strip()]
    sections = []
    heading = ""
    for paragraph in paragraphs:
        first_line = paragraph.splitlines()[0].strip()
        if suffix in {".md", ".markdown"} and first_line.startswith("#"):
            heading = first_line.lstrip("#").strip()[:180]
        for chunk in _split_long_section(paragraph):
            locator = f"section {len(sections) + 1}"
            if heading:
                locator += f" · {heading}"
            sections.append((locator, chunk))
            if len(sections) > MATERIAL_MAX_ANCHORS:
                return _compact_document_sections(text, paragraphs)
    return sections


def _material_sections(filename: str, content: bytes, content_type: str, encoding: str = "", *, preserve_original: bool = True) -> tuple[str, list[tuple[str, str]], dict[str, object]]:
    text, evidence_source_type, decoding = extract_import_text_with_metadata(filename, content, content_type, encoding=encoding)
    suffix = Path(filename).suffix.lower()
    sections: list[tuple[str, str]] = []
    raw_info = preserve_raw_import(content, filename) if preserve_original else {"sha256": hashlib.sha256(content).hexdigest(), "byte_count": len(content)}
    metadata: dict[str, object] = {
        "extraction": "local",
        "ocr_performed": False,
        **decoding,
        "raw_sha256": raw_info["sha256"],
        "raw_byte_count": raw_info["byte_count"],
        "source_revision": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "filename": filename,
        "content_type": content_type,
    }
    if suffix == ".pdf" or evidence_source_type == "pdf":
        pieces = re.split(r"(?m)^\[第\s+(\d+)\s+页\]\s*$", text)
        if len(pieces) > 1:
            for index in range(1, len(pieces), 2):
                page_number = pieces[index]
                page_text = pieces[index + 1] if index + 1 < len(pieces) else ""
                for part_index, chunk in enumerate(_split_long_section(page_text), start=1):
                    locator = f"page {page_number}"
                    if part_index > 1:
                        locator += f" part {part_index}"
                    sections.append((locator, chunk))
                    if len(sections) > MATERIAL_MAX_ANCHORS:
                        raise ValueError("material_anchor_limit_exceeded")
        metadata["anchor_type"] = "pdf_page"
        metadata["ocr_required"] = not bool(sections)
    else:
        sections = _document_sections(text, suffix)
        metadata["anchor_type"] = "document_section"
    if not sections and evidence_source_type != "pdf":
        raise ValueError("material_no_extractable_text")
    if not sections and evidence_source_type == "pdf":
        metadata["status"] = "ocr_required"
    return evidence_source_type, sections, metadata


def _find_material_by_sha(connection: sqlite3.Connection, digest: str) -> sqlite3.Row | None:
    return connection.execute("SELECT * FROM library_materials WHERE sha256 = ?", (digest,)).fetchone()


@_catalog_operation
def import_document_material(filename: str, content: bytes, content_type: str = "", encoding: str = "") -> dict[str, object]:
    safe_name = _safe_material_filename(filename)
    suffix = Path(safe_name).suffix.lower()
    if suffix not in SUPPORTED_DOCUMENT_SUFFIXES:
        if suffix in SUPPORTED_LOCAL_VIDEO_SUFFIXES or str(content_type or "").lower().startswith("video/"):
            raise ValueError("local_video_use_task_upload")
        raise ValueError("material_type_unsupported")
    if not content:
        raise ValueError("material_file_empty")
    if len(content) > MATERIAL_IMPORT_MAX_BYTES:
        raise ValueError("material_file_too_large")
    digest = hashlib.sha256(content).hexdigest()
    with _lock:
        connection, _ = _connect()
        try:
            existing = _find_material_by_sha(connection, digest)
        finally:
            connection.close()
    if existing is not None:
        return _material_row(existing, deduplicated=True)

    evidence_source_type, sections, metadata = _material_sections(safe_name, content, content_type, encoding=encoding)
    if encoding:
        metadata["decoding_hint"] = str(encoding).strip()[:40]
    material_id = uuid4().hex
    source_uri = f"local://materials/{material_id}"
    title = Path(safe_name).stem[:500] or "本地学习资料"
    material_dir = DATA_DIR / "materials" / material_id
    stored_path = material_dir / safe_name
    temporary = material_dir / f".{safe_name}.{uuid4().hex}.tmp"
    try:
        material_dir.mkdir(parents=True, exist_ok=False)
        temporary.write_bytes(content)
        temporary.replace(stored_path)
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        try:
            material_dir.rmdir()
        except OSError:
            pass
        raise ValueError("material_storage_failed") from exc

    now = datetime.now(timezone.utc).isoformat()
    record_source_type = "text" if suffix == ".txt" else evidence_source_type
    metadata.update({"suffix": suffix, "original_filename": safe_name})
    material_status = str(metadata.get("status") or "ready")
    try:
        with _lock:
            connection, _ = _connect()
            try:
                # Create tables before reserving the write lock: schema setup
                # uses executescript, which can end an existing transaction.
                ensure_evidence_schema(connection)
                connection.execute("BEGIN IMMEDIATE")
                existing = _find_material_by_sha(connection, digest)
                if existing is not None:
                    connection.rollback()
                    temporary.unlink(missing_ok=True)
                    stored_path.unlink(missing_ok=True)
                    try:
                        material_dir.rmdir()
                    except OSError:
                        pass
                    return _material_row(existing, deduplicated=True)
                evidence = (
                    record_to_material_evidence(
                        evidence_id=f"material-{material_id}-{index:04d}",
                        source_type=evidence_source_type,
                        title=title,
                        source_uri=source_uri,
                        locator=locator,
                        text=text,
                        material_id=material_id,
                        filename=safe_name,
                        decoding_metadata=metadata,
                    )
                    for index, (locator, text) in enumerate(sections, start=1)
                )
                evidence_ids = insert_material_evidence_in_transaction(connection, material_id, evidence)
                connection.execute(
                    """INSERT INTO library_materials
                       (material_id, schema_version, title, filename, source_type, content_type,
                        source_uri, sha256, byte_size, status, linked_task_id, anchor_count,
                        evidence_ids_json, owns_evidence, stored_path, metadata_json, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        material_id,
                        MATERIAL_SCHEMA_VERSION,
                        title,
                        safe_name,
                        record_source_type,
                        str(content_type or "")[:200],
                        source_uri,
                        digest,
                        len(content),
                        material_status,
                        len(evidence_ids),
                        json.dumps(evidence_ids, ensure_ascii=False),
                        1 if evidence_ids else 0,
                        str(stored_path),
                        json.dumps(metadata, ensure_ascii=False),
                        now,
                        now,
                    ),
                )
                row = connection.execute("SELECT * FROM library_materials WHERE material_id = ?", (material_id,)).fetchone()
                result = _material_row(row)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            finally:
                connection.close()
    except Exception:
        stored_path.unlink(missing_ok=True)
        try:
            material_dir.rmdir()
        except OSError:
            pass
        raise
    return result


def record_to_material_evidence(
    *,
    evidence_id: str,
    source_type: str,
    title: str,
    source_uri: str,
    locator: str,
    text: str,
    material_id: str,
    filename: str,
    decoding_metadata: dict[str, object] | None = None,
):
    from .models import SourceEvidence

    allowed_source_type = source_type if source_type in {"video", "pdf", "markdown", "webpage", "task"} else "task"
    return SourceEvidence(
        evidence_id=evidence_id,
        source_type=allowed_source_type,
        title=title,
        source_uri=source_uri,
        locator=locator,
        text=text,
        metadata={
            "kind": "material",
            "material_id": material_id,
            "filename": filename,
            "source_revision": hashlib.sha256(str(text).encode("utf-8")).hexdigest(),
            **{
                key: (decoding_metadata or {}).get(key)
                for key in (
                    "raw_sha256",
                    "raw_byte_count",
                    "content_type",
                    "encoding",
                    "encoding_source",
                    "encoding_confidence",
                    "declared_encoding",
                    "decoding_hint",
                    "replacement_character_count",
                    "normalization_version",
                    "encoding_repaired",
                    "mojibake_score",
                )
                if (decoding_metadata or {}).get(key) not in (None, "")
            },
        },
    )


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def task_material_source_uri(record: TaskRecord) -> str:
    """Stable, sanitized source identity shared by video aliases and readers."""
    return _safe_url(record.page_url) or f"local://tasks/{record.id}"


def register_task_material(record: TaskRecord) -> dict[str, object]:
    from .task_media_guard import available_current_media
    from .task_paths import TaskArtifactUnavailable, artifact_name
    try:
        media_path = available_current_media(record, TASK_DIR / record.id)
    except TaskArtifactUnavailable:
        media_path = None
    digest = str(record.source_identity.media_sha256 or "").strip()
    if not digest and media_path and media_path.is_file():
        digest = _file_sha256(media_path)
    if not digest:
        digest = hashlib.sha256(f"task\0{record.id}".encode("utf-8")).hexdigest()
    with _lock:
        connection, _ = _connect()
        try:
            existing = _find_material_by_sha(connection, digest)
        finally:
            connection.close()
    if existing is not None:
        return _material_row(existing, deduplicated=True)

    from .knowledge import evidence_for_task

    anchors = evidence_for_task(record.id, limit=500)
    evidence_ids = [str(item.get("evidence_id") or "") for item in anchors if item.get("evidence_id")]
    material_id = uuid4().hex
    now = datetime.now(timezone.utc).isoformat()
    source_uri = task_material_source_uri(record)
    filename = artifact_name(record.media_path or record.source_media_path or "")
    status = "ready" if record.status == "success" else ("failed" if record.status == "failed" else "processing")
    metadata = {
        "registration": "existing_task",
        "task_status": record.status,
        "task_checkpoint": record.checkpoint,
        "original_media_duplicated": False,
    }
    with _lock:
        connection, _ = _connect()
        try:
            # Evidence loading releases the process lock. Recheck after taking
            # the SQLite write reservation so concurrent registrations also
            # converge when they arrive through different processes.
            connection.execute("BEGIN IMMEDIATE")
            existing = _find_material_by_sha(connection, digest)
            if existing is not None:
                return _material_row(existing, deduplicated=True)
            connection.execute(
                """INSERT INTO library_materials
                   (material_id, schema_version, title, filename, source_type, content_type,
                    source_uri, sha256, byte_size, status, linked_task_id, anchor_count,
                    evidence_ids_json, owns_evidence, stored_path, metadata_json, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 'video', ?, ?, ?, ?, ?, ?, ?, ?, 0, '', ?, ?, ?)""",
                (
                    material_id,
                    MATERIAL_SCHEMA_VERSION,
                    record.title[:500],
                    filename[:180],
                    "video/*",
                    source_uri,
                    digest,
                    media_path.stat().st_size if media_path and media_path.is_file() else 0,
                    status,
                    record.id,
                    len(evidence_ids),
                    json.dumps(evidence_ids, ensure_ascii=False),
                    json.dumps(metadata, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            connection.commit()
            row = connection.execute("SELECT * FROM library_materials WHERE material_id = ?", (material_id,)).fetchone()
        finally:
            connection.close()
    return _material_row(row)


def material_anchors(material_id: str, limit: int = 500) -> list[dict[str, object]]:
    material = get_material(material_id)
    evidence_ids = [str(item) for item in material["evidence_ids"] if str(item)]
    if not evidence_ids:
        return []
    cap = max(1, min(int(limit or 500), 1000))
    selected = evidence_ids[:cap]
    placeholders = ",".join("?" for _ in selected)
    connection = connect_catalog(_db_path())
    connection.row_factory = sqlite3.Row
    try:
        rows = connection.execute(
            f"SELECT * FROM source_evidence WHERE evidence_id IN ({placeholders})",
            tuple(selected),
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        connection.close()
    by_id = {row["evidence_id"]: row for row in rows}
    result: list[dict[str, object]] = []
    for evidence_id in selected:
        row = by_id.get(evidence_id)
        if row is None:
            continue
        try:
            metadata = json.loads(row["metadata_json"] or "{}")
        except (TypeError, ValueError):
            metadata = {}
        result.append({
            "evidence_id": row["evidence_id"],
            "source_type": row["source_type"],
            "title": row["title"],
            "source_uri": row["source_uri"],
            "locator": row["locator"],
            "text": row["text"],
            "task_id": row["task_id"],
            "metadata": metadata,
        })
    return result


def material_source_path(material_id: str) -> Path:
    material = get_material(material_id)
    root = (DATA_DIR / "materials").resolve()
    candidate = (root / material["material_id"] / _safe_material_filename(material["filename"])).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        raise ValueError("material_source_missing")
    return candidate


def material_content(material_id: str) -> str:
    material = get_material(material_id)
    try:
        source = material_source_path(material_id)
        if source.stat().st_size > MATERIAL_IMPORT_MAX_BYTES:
            raise ValueError("material_file_too_large")
        encoding = str((material.get("metadata") or {}).get("decoding_hint") or "")
        text, _ = extract_import_text(source.name, source.read_bytes(), material["content_type"], encoding=encoding)
        if material.get("status") == "ocr_required" or (material.get("metadata") or {}).get("ocr_performed"):
            raise ValueError("material_no_extractable_text")
        return text
    except ValueError as exc:
        if str(exc) not in {"material_source_missing", "material_no_extractable_text"}:
            raise
        # Old index-only documents remain readable from their complete anchors.
        anchors = material_anchors(material_id, 1000)
        if not anchors:
            if str(exc) == "material_no_extractable_text" and material["source_type"] == "pdf" and not material["evidence_ids"]:
                # Only a valid scan with no indexed text gets an empty reader.
                # Missing evidence from a prior OCR must still report failure.
                if _file_sha256(source) != material["sha256"]:
                    raise ValueError("material_source_integrity_mismatch") from exc
                return ""
            raise
        return "\n\n".join(str(item["text"]) for item in anchors)


def redecode_document_material(material_id: str, encoding: str, *, expected_updated_at: str | None = None) -> dict[str, object]:
    """Re-parse one stored text document from its unchanged original bytes."""
    return _rewrite_document_material(material_id, encoding, rebuilding=False, expected_updated_at=expected_updated_at)


def rebuild_document_material(material_id: str) -> dict[str, object]:
    """Restore missing evidence rows without changing their source identities."""
    return _rewrite_document_material(material_id, "", rebuilding=True)


@_catalog_operation
def _rewrite_document_material(material_id: str, encoding: str, *, rebuilding: bool, expected_updated_at: str | None = None) -> dict[str, object]:
    requested = str(encoding or "").strip()[:40]
    if not requested and not rebuilding:
        raise ValueError("material_redecode_encoding_required")
    with _lock:
        material = get_material(material_id)
        if expected_updated_at is not None and material.get("updated_at") != expected_updated_at:
            raise ValueError("material_redecode_changed_reload_required")
        if material.get("linked_task_id"):
            raise ValueError("material_rebuild_requires_document")
        if not rebuilding and (str(material.get("source_type") or "") == "pdf" or Path(str(material.get("filename") or "")).suffix.lower() == ".pdf"):
            raise ValueError("material_redecode_pdf_unsupported")
        source = material_source_path(material_id)
        if source.stat().st_size > MATERIAL_IMPORT_MAX_BYTES:
            raise ValueError("material_file_too_large")
        raw = source.read_bytes()
        raw_sha256 = hashlib.sha256(raw).hexdigest()
        if raw_sha256 != str(material.get("sha256") or ""):
            raise ValueError("material_source_integrity_mismatch")

        filename = str(material.get("filename") or source.name)
        content_type = str(material.get("content_type") or "")
        metadata = dict(material.get("metadata") or {})
        if rebuilding:
            requested = str(metadata.get("decoding_hint") or "")
        if rebuilding and metadata.get("ocr_performed"):
            from .pdf_ocr_cache import read_ocr_cache
            try:
                ocr = read_ocr_cache(material, source.parent)
            except ValueError as exc:
                raise ValueError("material_rebuild_ocr_cache_invalid") from exc
            sections = [(f"page {max(1, int(page.get('page') or 1))}", str(page.get("text") or "").strip())
                        for page in ocr["pages"] if isinstance(page, dict) and str(page.get("text") or "").strip()]
            source_type, decoding = "pdf", metadata.copy()
        else:
            source_type, sections, decoding = _material_sections(filename, raw, content_type, encoding=requested)
        if rebuilding and decoding.get("source_revision") != metadata.get("source_revision"):
            raise ValueError("material_rebuild_revision_changed")
        if not sections:
            raise ValueError("material_redecode_empty")
        if len(sections) > MATERIAL_MAX_ANCHORS:
            raise ValueError("material_anchor_limit_exceeded")

        current_ids = [str(value) for value in material.get("evidence_ids") or [] if str(value)]
        if not current_ids:
            raise ValueError("material_redecode_evidence_missing")
        if rebuilding and (len(current_ids) != len(sections) or len(set(current_ids)) != len(current_ids) or any(not key.startswith(f"material-{material_id}-") for key in current_ids)):
            raise ValueError("material_rebuild_identity_invalid")
        updated_at = datetime.now(timezone.utc).isoformat()
        new_ids: list[str] = []
        items: list[SourceEvidence] = []
        for index, (locator, text) in enumerate(sections, start=1):
            evidence_id = current_ids[index - 1] if index <= len(current_ids) else f"material-{material_id}-redecoded-{decoding['source_revision'][:12]}-{index:04d}"
            new_ids.append(evidence_id)
            items.append(record_to_material_evidence(
                evidence_id=evidence_id,
                source_type=source_type,
                title=str(material.get("title") or filename),
                source_uri=str(material.get("source_uri") or f"local://materials/{material_id}"),
                locator=locator,
                text=text,
                material_id=material_id,
                filename=filename,
                decoding_metadata=decoding,
            ))
            if rebuilding and metadata.get("ocr_performed"):
                page = next(page for page in ocr["pages"] if f"page {page['page']}" == locator)
                items[-1].metadata.update({"ocr_performed": True, "ocr_verified": False,
                                           "ocr_confidence": page["confidence"], "verification": "unreviewed"})

        previous_revision = str(metadata.get("source_revision") or "")
        metadata.update(decoding)
        metadata.update({
            "decoding_hint": requested,
            "raw_sha256": raw_sha256,
            "raw_byte_count": len(raw),
            "source_revision": str(decoding.get("source_revision") or ""),
            "suffix": Path(filename).suffix.lower(),
            "original_filename": filename,
        })
        operation = {"reindexed_at": updated_at} if rebuilding else {
            "redecoded": True, "redecoded_at": updated_at, "redecoded_from_revision": previous_revision,
        }
        metadata.update(operation)

        # Evidence rows and the material's current anchor list share the same
        # SQLite file. Commit both together; on failure the old anchors remain.
        connection, _ = _connect()
        try:
            ensure_evidence_schema(connection)
            connection.commit()
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute("SELECT * FROM library_materials WHERE material_id=?", (material_id,)).fetchone()
            if current is None:
                raise ValueError("material_not_found")
            current_material = _material_row(current)
            if any(current_material[field] != material[field] for field in ("updated_at", "sha256", "filename", "evidence_ids", "metadata")):
                raise ValueError("material_rebuild_changed_reload_required")
            row = connection.execute(
                "SELECT created_at FROM source_evidence WHERE evidence_id=?",
                (current_ids[0],),
            ).fetchone()
            if row is None and not rebuilding:
                raise ValueError("material_redecode_evidence_missing")
            evidence_fts = bool(connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_evidence_fts'"
            ).fetchone())
            for item in items:
                existing = connection.execute(
                    "SELECT created_at, task_id, metadata_json FROM source_evidence WHERE evidence_id=?",
                    (item.evidence_id,),
                ).fetchone()
                if existing is None and item.evidence_id in current_ids and not rebuilding:
                    raise ValueError("material_redecode_evidence_missing")
                if existing is not None and (existing["task_id"] or json.loads(existing["metadata_json"] or "{}").get("material_id") != material_id):
                    raise ValueError("material_rebuild_identity_invalid")
                evidence_metadata = dict(item.metadata or {})
                evidence_metadata.update(operation)
                created_at = str(existing["created_at"]) if existing is not None else updated_at
                connection.execute(
                    """INSERT OR REPLACE INTO source_evidence
                       (evidence_id,schema_version,source_type,title,source_uri,locator,text,task_id,metadata_json,created_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (item.evidence_id,item.schema_version,item.source_type,item.title[:500],item.source_uri[:1000],
                     item.locator[:300],item.text[:2_000_000],item.task_id[:128],json.dumps(evidence_metadata,ensure_ascii=False)[:20_000],created_at),
                )
                if evidence_fts:
                    connection.execute("DELETE FROM source_evidence_fts WHERE evidence_id=?", (item.evidence_id,))
                    connection.execute(
                        "INSERT INTO source_evidence_fts(evidence_id,title,source_uri,locator,text) VALUES (?,?,?,?,?)",
                        (item.evidence_id,item.title[:500],item.source_uri[:1000],item.locator[:300],item.text[:2_000_000]),
                    )
            material_update = connection.execute(
                """UPDATE library_materials
                   SET anchor_count=?, evidence_ids_json=?, status=?, metadata_json=?, updated_at=?
                   WHERE material_id=?""",
                (len(new_ids),json.dumps(new_ids,ensure_ascii=False),str(material["status"] if rebuilding else metadata.get("status") or "ready"),
                 json.dumps(metadata,ensure_ascii=False),updated_at,str(material_id)),
            )
            if material_update.rowcount != 1:
                raise ValueError("material_not_found")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        return get_material(material_id)


@_catalog_operation
def apply_material_ocr(material_id: str, ocr_result: dict) -> dict:
    from .pdf_ocr import summarize_ocr
    from .pdf_ocr_cache import _revision, read_ocr_cache

    with _lock:
        material = get_material(material_id)
        if material["source_type"] != "pdf":
            raise ValueError("material_ocr_requires_pdf")
        source = material_source_path(material_id)
        if _file_sha256(source) != material["sha256"]:
            raise ValueError("material_source_integrity_mismatch")
        cached = read_ocr_cache(material, source.parent)
        pages = ocr_result.get("pages") if isinstance(ocr_result, dict) else None
        if not isinstance(pages, list) or not pages:
            raise ValueError("material_ocr_invalid_result")
        total = ocr_result.get("page_count") or (cached or {}).get("page_count") or max(int(page.get("page") or 0) for page in pages)
        batch = summarize_ocr(pages, total, engine=ocr_result.get("engine", ""), failed_pages=ocr_result.get("failed_pages") or [])
        if cached and cached["page_count"] != batch["page_count"]:
            raise ValueError("material_ocr_invalid_result")
        # Existing pages win, including successful blank pages. Concurrent/retried
        # batches cannot overwrite already usable text or its confidence.
        merged = {page["page"]: page for page in batch["pages"]}
        merged.update({page["page"]: page for page in (cached or {}).get("pages", [])})
        result = summarize_ocr(list(merged.values()), total, engine=(cached or {}).get("engine") or batch["engine"], failed_pages=batch["failed_pages"])
        revision = _revision(result)
        cache_path = source.parent / f"ocr-{revision}.json"
        serialized = json.dumps(result, ensure_ascii=False, indent=2)
        if len(serialized.encode("utf-8")) > MATERIAL_IMPORT_MAX_BYTES:
            raise ValueError("material_ocr_cache_too_large")
        old_metadata = dict(material.get("metadata") or {})
        old_cache = source.parent / Path(str(old_metadata.get("ocr_path") or "ocr.json")).name
        now = datetime.now(timezone.utc).isoformat()
        scores = [page["confidence"] for page in result["pages"] if page["confidence"] is not None]
        metadata = {**old_metadata, "ocr_performed": True, "ocr_engine": result["engine"], "ocr_path": str(cache_path),
                    "ocr_verified": False, "ocr_page_count": result["page_count"],
                    "ocr_processed_page_count": result["processed_page_count"],
                    "ocr_missing_page_range": result["missing_page_range"], "ocr_missing_pages": result["missing_pages"],
                    "ocr_confidence": round(sum(scores) / len(scores), 4) if scores else None,
                    "source_revision": revision}
        anchors = {row["locator"]: row["evidence_id"] for row in material_anchors(material_id, 1000)}
        if cached:
            previous_pages = [page for page in cached["pages"] if page["text"]]
            previous_ids = material["evidence_ids"]
            if len(previous_pages) != len(previous_ids):
                raise ValueError("material_ocr_identity_invalid")
            for page, evidence_id in zip(previous_pages, previous_ids):
                anchors.setdefault(f"page {page['page']}", evidence_id)
        connection, _ = _connect()
        wrote_cache = False
        try:
            ensure_evidence_schema(connection)
            connection.commit()
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute("SELECT * FROM library_materials WHERE material_id=?", (material_id,)).fetchone()
            if current is None or any(_material_row(current)[field] != material[field] for field in ("updated_at", "sha256", "filename", "evidence_ids", "metadata")):
                raise ValueError("material_ocr_changed_reload_required")
            evidence_fts = bool(connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='source_evidence_fts'").fetchone())
            evidence_ids = []
            for page in result["pages"]:
                if not page["text"]:
                    continue
                locator = f"page {page['page']}"
                evidence_id = anchors.get(locator) or f"material-{material_id}-ocr-{page['page']:04d}"
                existing = connection.execute("SELECT * FROM source_evidence WHERE evidence_id=?", (evidence_id,)).fetchone()
                if existing is not None and (existing["task_id"] or json.loads(existing["metadata_json"] or "{}").get("material_id") != material_id):
                    raise ValueError("material_ocr_identity_invalid")
                item = record_to_material_evidence(evidence_id=evidence_id, source_type="pdf", title=material["title"],
                                                          source_uri=material["source_uri"], locator=locator, text=page["text"],
                                                          material_id=material_id, filename=material["filename"])
                item.metadata.update({"ocr_performed": True, "ocr_verified": False, "ocr_confidence": page["confidence"], "verification": "unreviewed"})
                connection.execute("""INSERT OR REPLACE INTO source_evidence
                    (evidence_id,schema_version,source_type,title,source_uri,locator,text,task_id,metadata_json,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (item.evidence_id, item.schema_version, item.source_type, item.title, item.source_uri, item.locator,
                     item.text, "", json.dumps(item.metadata, ensure_ascii=False), existing["created_at"] if existing else now))
                if evidence_fts:
                    connection.execute("DELETE FROM source_evidence_fts WHERE evidence_id=?", (evidence_id,))
                    connection.execute("INSERT INTO source_evidence_fts(evidence_id,title,source_uri,locator,text) VALUES (?,?,?,?,?)",
                                       (evidence_id, item.title, item.source_uri, item.locator, item.text))
                evidence_ids.append(evidence_id)
            # Publish an immutable cache before the SQLite pointer. A failure or
            # interruption leaves the previous pointer/cache/anchors usable.
            if cache_path.exists():
                if cache_path.resolve().parent != source.parent.resolve() or _revision(json.loads(cache_path.read_text(encoding="utf-8"))) != revision:
                    raise ValueError("material_ocr_cache_invalid")
            else:
                _atomic_text(cache_path, serialized)
                wrote_cache = True
            connection.execute("""UPDATE library_materials SET status=?, anchor_count=?, evidence_ids_json=?,
                owns_evidence=1, metadata_json=?, updated_at=? WHERE material_id=?""",
                ("ocr_partial" if result["missing_pages"] else "ready", len(evidence_ids), json.dumps(evidence_ids),
                 json.dumps(metadata, ensure_ascii=False), now, material_id))
            connection.commit()
        except Exception:
            connection.rollback()
            if wrote_cache:
                try:
                    cache_path.unlink(missing_ok=True)
                except OSError:
                    pass
            raise
        finally:
            connection.close()
        # Only remove our superseded generated cache after the new pointer commits.
        if old_cache != cache_path and re.fullmatch(r"ocr-[a-f0-9]{64}\.json", old_cache.name):
            try:
                old_cache.unlink(missing_ok=True)
            except OSError:
                pass
        return get_material(material_id)
