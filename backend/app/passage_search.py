"""Find a literal passage in original material anchors and timed subtitle cues.

The existing catalog owns all text. A search creates no second index and reads
neither generated summaries nor personal notes. Only a bounded excerpt leaves
this function. Recheck the actual source when a reader follows a result.
"""
from __future__ import annotations

from contextlib import closing
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sqlite3

from .catalog_guard import CatalogUnavailable, catalog_guard, orphaned_sidecars, validate_catalog_version

PAGE_SIZE = 12
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_CUE = re.compile(r"([0-9]{5,9})")


def _source(db: sqlite3.Connection, row: sqlite3.Row, tables: set[str], owners: dict) -> dict | None:
    try:
        meta = json.loads(row["metadata_json"])
    except (TypeError, ValueError, RecursionError):
        return None
    if not isinstance(meta, dict):
        return None
    key = row["evidence_id"]
    if row["task_id"]:
        source = row["task_id"]
        if ("library_tasks" not in tables or row["source_type"] != "video" or meta.get("kind") != "transcript"
                or meta.get("material_id") or not _ID.fullmatch(source)):
            return None
        prefix = f"task-{source}-transcript-"
        index = key.removeprefix(prefix)
        if not key.startswith(prefix) or not _CUE.fullmatch(index):
            return None
        start, end = meta.get("start"), meta.get("end")
        if not all(type(n) in (int, float) and 0 <= n <= 1e9 and math.isfinite(n) for n in (start, end)) or end < start:
            return None
        identity = ("task", source)
        if identity not in owners:
            owners[identity] = db.execute("SELECT title FROM library_tasks WHERE task_id=?", (source,)).fetchone()
        task = owners[identity]
        if not task:
            return None
        return {"source_kind": "task", "source_id": source, "title": task["title"][:500],
                "start": start, "end": end, "cue_index": int(index)}
    source = meta.get("material_id")
    if ("library_materials" not in tables or meta.get("kind") != "material" or not isinstance(source, str)
            or not _ID.fullmatch(source)):
        return None
    identity = ("material", source)
    if identity not in owners:
        entry = db.execute(
            "SELECT title, evidence_ids_json FROM library_materials "
            "WHERE material_id=? AND linked_task_id='' AND owns_evidence=1", (source,),
        ).fetchone()
        try:
            ids = json.loads(entry["evidence_ids_json"]) if entry else None
        except (TypeError, ValueError, RecursionError):
            ids = None
        owners[identity] = (entry["title"], set(ids)) if (
            isinstance(ids, list) and len(ids) <= 1000 and all(isinstance(i, str) for i in ids)
        ) else None
    owner = owners[identity]
    if not owner or key not in owner[1]:
        return None
    return {"source_kind": "material", "source_id": source, "title": owner[0][:500],
            "locator": row["locator"][:180]}


def _snippet(text: str, at: int, length: int) -> dict:
    # SQLite instr counts code points. Range and String.slice in the browser
    # count UTF-16 units. Preserve the exact source (including whitespace).
    begin = max(0, at - 56)
    end = min(len(text), at + length + 76)
    return {
        "excerpt": text[begin:end], "excerpt_start": len(text[:begin].encode("utf-16-le")) // 2,
        "matched_text": text[at:at + length], "match_start": len(text[begin:at].encode("utf-16-le")) // 2,
        "prefix_omitted": begin > 0, "suffix_omitted": end < len(text),
    }


def search_passages(root: Path, query: str, scope: str, before: int | None = None) -> dict:
    """One hit per original anchor. Newest indexed first, using a rowid seek.

    instr performs literal matching even for %, _ and quotes. SQLite lower
    folds ASCII case without expanding the source or shifting Unicode offsets.
    """
    result = {"results": [], "next_before": None}
    query = query.strip()
    if not query or len(query) > 160 or "\x00" in query or scope not in {"all", "material", "task"}:
        raise ValueError("passage_query_invalid")
    db_path = root / "library.sqlite3"
    if db_path.is_symlink() or orphaned_sidecars(db_path):
        raise CatalogUnavailable("catalog_unavailable")
    if not db_path.is_file() or not db_path.stat().st_size:
        if any(p.is_dir() for p in (root / "materials").glob("*")):
            raise CatalogUnavailable("catalog_recovery_required")
        return result
    # Keep the recovery boundary and snapshot across both anchor and owner
    # lookups. Do not create an empty catalog during first-run search.
    with catalog_guard(root), closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        validate_catalog_version(db)
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "source_evidence" not in tables:
            return result
        rows = db.execute(
            """SELECT rowid, evidence_id, task_id, source_type, locator, text, metadata_json,
                      instr(lower(text), lower(:term)) AS hit
               FROM source_evidence
               WHERE rowid < :before
                 AND ((:scope != 'task' AND task_id='' AND evidence_id GLOB 'material-*-*')
                   OR (:scope != 'material' AND task_id!='' AND evidence_id GLOB 'task-*-transcript-*'))
                 AND source_type != 'community' AND instr(lower(text), lower(:term)) > 0
               ORDER BY rowid DESC""",
            {"term": query, "scope": scope, "before": before if before is not None else 2**63 - 1},
        )
        owners = {}
        last = None
        for row in rows:
            if len(owners) >= 64:
                owners.clear()
            source = _source(db, row, tables, owners)
            if not source:
                continue
            if len(result["results"]) == PAGE_SIZE:
                result["next_before"] = last
                break
            last = row["rowid"]
            text = row["text"]
            result["results"].append({**source, **_snippet(text, row["hit"] - 1, len(query)),
                                      "evidence_id": row["evidence_id"], "revision": sha256(text.encode()).hexdigest()})
    return result
