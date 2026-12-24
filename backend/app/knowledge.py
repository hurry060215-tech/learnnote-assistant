from __future__ import annotations

import html
import hashlib
import json
import re
import sqlite3
from collections.abc import Collection, Iterable
from html.parser import HTMLParser
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .config import DATA_DIR, ensure_dirs
from .embeddings import semantic_rank
from .text_corruption import has_high_confidence_corruption, mojibake_score
from .models import SourceEvidence
from .text_cleanup import (
    TEXT_NORMALIZATION_VERSION,
    TextDecodingError,
    canonicalize_unicode_text,
    decode_text_bytes,
    declared_text_encoding,
)


KNOWLEDGE_SCHEMA_VERSION = 1
MAX_IMPORTED_PDF_PAGES = 500
MAX_EXTRACTED_TEXT_CHARS = 5_000_000
_TOKEN_RE = re.compile(r"[A-Za-z0-9_\u4e00-\u9fff-]{2,}")


class _VisibleTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._hidden_depth = 0
        self._pre_depth = 0
        self._code_parts: list[str] | None = None
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() in {"script", "style", "noscript", "template"}:
            self._hidden_depth += 1
        if self._hidden_depth:
            return
        tag = tag.lower()
        if tag == "pre":
            self.parts.append("\n\n```\n")
            self._pre_depth += 1
        elif tag == "code" and not self._pre_depth and self._code_parts is None:
            self._code_parts = []
        elif not self._pre_depth:
            if re.fullmatch(r"h[1-6]", tag):
                self.parts.append("\n\n" + "#" * int(tag[1]) + " ")
            elif tag in {"p", "div", "section", "article", "blockquote"}:
                self.parts.append("\n\n")
            elif tag == "li":
                self.parts.append("\n- ")
            elif tag == "br":
                self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style", "noscript", "template"} and self._hidden_depth:
            self._hidden_depth -= 1
            return
        if self._hidden_depth:
            return
        if tag.lower() == "code" and self._code_parts is not None:
            literal = "".join(self._code_parts)
            marker = "`" * (max((len(run) for run in re.findall(r"`+", literal)), default=0) + 1)
            padding = " " if literal.startswith("`") or literal.endswith("`") else ""
            self.parts.append(marker + padding + literal + padding + marker)
            self._code_parts = None
        elif tag.lower() == "pre" and self._pre_depth:
            self._pre_depth -= 1
            self.parts.append("\n```\n\n")
        elif not self._pre_depth and (tag.lower() in {"p", "div", "section", "article", "blockquote"} or re.fullmatch(r"h[1-6]", tag.lower())):
            self.parts.append("\n\n")

    def close(self) -> None:
        super().close()
        if self._code_parts is not None:
            # An unmatched tag cannot exempt the rest of a document.
            self.parts.extend(self._code_parts)
            self._code_parts = None

    def handle_data(self, data: str) -> None:
        if not self._hidden_depth and self._code_parts is not None:
            self._code_parts.append(data)
        elif not self._hidden_depth and (self._pre_depth or data.strip() or "\n" not in data):
            self.parts.append(data)


def _db_path() -> Path:
    return DATA_DIR / "library.sqlite3"


def preserve_raw_import(content: bytes, filename: str = "") -> dict[str, object]:
    """Store the exact uploaded bytes next to the decoded evidence metadata."""
    raw = bytes(content or b"")
    digest = hashlib.sha256(raw).hexdigest()
    suffix = re.sub(r"[^a-z0-9]+", "", Path(filename or "").suffix.lower())[:12]
    target = DATA_DIR / "raw-imports" / f"{digest}{suffix}"
    if not target.is_file():
        temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_bytes(raw)
            temporary.replace(target)
        except OSError as exc:
            temporary.unlink(missing_ok=True)
            raise ValueError("import_raw_storage_failed") from exc
    return {"sha256": digest, "byte_count": len(raw)}


def _raw_import_path(raw_sha256: str) -> Path:
    digest = str(raw_sha256 or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("raw_import_missing")
    root = (DATA_DIR / "raw-imports").resolve()
    candidates = [path for path in root.glob(f"{digest}*") if path.is_file()]
    if len(candidates) != 1 or candidates[0].resolve().parent != root:
        raise ValueError("raw_import_missing")
    return candidates[0]


def _connect() -> sqlite3.Connection:
    from .catalog_guard import connect_catalog
    ensure_dirs()
    connection = connect_catalog(_db_path())
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout=30000")
        ensure_evidence_schema(connection)
        return connection
    except BaseException:
        connection.close()
        raise


def ensure_evidence_schema(connection: sqlite3.Connection) -> None:
    """Initialize the rebuildable evidence projection on an existing connection."""
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS source_evidence (
          evidence_id TEXT PRIMARY KEY,
          schema_version INTEGER NOT NULL,
          source_type TEXT NOT NULL,
          title TEXT NOT NULL,
          source_uri TEXT NOT NULL,
          locator TEXT NOT NULL,
          text TEXT NOT NULL,
          task_id TEXT NOT NULL,
          metadata_json TEXT NOT NULL,
          created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS source_evidence_task_idx ON source_evidence(task_id);
        CREATE TABLE IF NOT EXISTS task_projection_revisions (
          task_id TEXT PRIMARY KEY,
          signature TEXT NOT NULL
        );
        """
    )
    existed = _fts_available(connection)
    connection.execute("SAVEPOINT evidence_fts_initialization")
    try:
        connection.execute(
            """CREATE VIRTUAL TABLE IF NOT EXISTS source_evidence_fts USING fts5(
               evidence_id UNINDEXED, title, source_uri, locator, text
            )"""
        )
        if not existed:
            connection.execute("INSERT INTO source_evidence_fts(evidence_id,title,source_uri,locator,text) SELECT evidence_id,title,source_uri,locator,text FROM source_evidence")
        connection.execute("RELEASE evidence_fts_initialization")
    except sqlite3.OperationalError:
        connection.execute("ROLLBACK TO evidence_fts_initialization")
        connection.execute("RELEASE evidence_fts_initialization")


def _fts_available(connection: sqlite3.Connection) -> bool:
    return bool(connection.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'source_evidence_fts'").fetchone())


def _tokens(value: str) -> list[str]:
    return [token.lower() for token in _TOKEN_RE.findall(str(value or ""))]


def _fts_query(value: str) -> str:
    return " AND ".join(f'"{token.replace(chr(34), "")}"' for token in _tokens(value))


def _prepare_evidence(evidence: SourceEvidence) -> SourceEvidence:
    # Search projections may collapse whitespace, but canonical evidence must
    # retain code fences, paragraphs, tables and indentation for reading/export.
    text = str(evidence.text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise ValueError("evidence_text_required")
    return evidence.model_copy(update={
        "schema_version": KNOWLEDGE_SCHEMA_VERSION,
        "evidence_id": evidence.evidence_id or uuid4().hex,
        "text": text[:2_000_000],
    })


def _write_evidence(connection, item: SourceEvidence, fts_available: bool, *, replace_existing: bool = True):
    # A new document or a task whose previous rows were removed must never
    # overwrite another owner's evidence, even if an id collides.
    insert = "INSERT OR REPLACE" if replace_existing else "INSERT"
    connection.execute(
        insert + """ INTO source_evidence
           (evidence_id, schema_version, source_type, title, source_uri, locator, text,
            task_id, metadata_json, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            item.evidence_id,
            item.schema_version,
            item.source_type,
            item.title[:500],
            item.source_uri[:1000],
            item.locator[:300],
            item.text,
            item.task_id[:128],
            json.dumps(item.metadata, ensure_ascii=False)[:20_000],
            datetime.now(timezone.utc).isoformat(),
        ),
    )
    if fts_available:
        if replace_existing:
            connection.execute("DELETE FROM source_evidence_fts WHERE evidence_id = ?", (item.evidence_id,))
        connection.execute(
            "INSERT INTO source_evidence_fts(evidence_id, title, source_uri, locator, text) VALUES (?, ?, ?, ?, ?)",
            (item.evidence_id, item.title, item.source_uri, item.locator, item.text),
        )


def add_evidence(evidence: SourceEvidence) -> SourceEvidence:
    item = _prepare_evidence(evidence)
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        previous = connection.execute("SELECT task_id FROM source_evidence WHERE evidence_id=?", (item.evidence_id,)).fetchone()
        _write_evidence(connection, item, _fts_available(connection))
        connection.execute("DELETE FROM task_projection_revisions WHERE task_id IN (?, ?)",
                           (item.task_id, previous[0] if previous else item.task_id))
        connection.commit()
    finally:
        connection.close()
    return item


def insert_material_evidence_in_transaction(connection, material_id: str, evidence: Iterable[SourceEvidence]) -> list[str]:
    """Add a new document's anchors inside the caller's catalog transaction."""
    fts = _fts_available(connection)
    ids = []
    for entry in evidence:
        item = _prepare_evidence(entry)
        if item.task_id or not material_id or item.metadata.get("material_id") != material_id:
            raise ValueError("evidence_material_mismatch")
        _write_evidence(connection, item, fts, replace_existing=False)
        ids.append(item.evidence_id)
    return ids


def remove_material_evidence_in_transaction(connection, material_id: str, evidence_ids: list[str]) -> int:
    """Delete just this document's anchors, including indexed text, in batches."""
    fts = _fts_available(connection)
    count = 0
    # Keep below the host parameter limit on older SQLite builds.
    for start in range(0, len(evidence_ids), 500):
        ids = evidence_ids[start:start + 500]
        where = "WHERE evidence_id IN (" + ",".join("?" for _ in ids) + ")"
        for owner, encoded in connection.execute("SELECT task_id, metadata_json FROM source_evidence " + where, ids):
            meta = json.loads(encoded)
            if owner or not isinstance(meta, dict) or meta.get("material_id") != material_id:
                raise ValueError("evidence_material_mismatch")
        if fts:
            connection.execute("DELETE FROM source_evidence_fts " + where, ids)
        count += connection.execute("DELETE FROM source_evidence " + where, ids).rowcount
    return count


def replace_task_evidence_in_transaction(connection, task_id: str, evidence: list[SourceEvidence]) -> None:
    """Publish evidence inside the caller's transaction; never commit it here."""
    if not task_id or len(task_id) > 128:
        raise ValueError("invalid_evidence_task")
    items = [_prepare_evidence(item) for item in evidence]
    if any(item.task_id != task_id for item in items) or len({item.evidence_id for item in items}) != len(items):
        raise ValueError("evidence_task_mismatch")
    for item in items:
        owner = connection.execute("SELECT task_id FROM source_evidence WHERE evidence_id=?", (item.evidence_id,)).fetchone()
        if owner is not None and owner[0] != task_id:
            raise ValueError("evidence_id_owned_by_another_source")
    fts = _fts_available(connection)
    if fts:
        connection.execute("DELETE FROM source_evidence_fts WHERE evidence_id IN (SELECT evidence_id FROM source_evidence WHERE task_id=?)", (task_id,))
    connection.execute("DELETE FROM source_evidence WHERE task_id=?", (task_id,))
    connection.execute("DELETE FROM task_projection_revisions WHERE task_id=?", (task_id,))
    for item in items:
        _write_evidence(connection, item, fts, replace_existing=False)


def replace_task_evidence(task_id: str, evidence: list[SourceEvidence]) -> None:
    """Replace one task projection atomically with one connection/commit."""
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        replace_task_evidence_in_transaction(connection, task_id, evidence)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def remove_task_evidence(task_id: str) -> None:
    if not task_id:
        return
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        # The FTS id is UNINDEXED. Remove a task in one pass, while the
        # authoritative rows still identify exactly which ids it owns.
        if _fts_available(connection):
            connection.execute(
                "DELETE FROM source_evidence_fts WHERE evidence_id IN "
                "(SELECT evidence_id FROM source_evidence WHERE task_id=?)", (task_id,))
        connection.execute("DELETE FROM source_evidence WHERE task_id = ?", (task_id,))
        connection.execute("DELETE FROM task_projection_revisions WHERE task_id=?", (task_id,))
        connection.commit()
    finally:
        connection.close()


def clear_task_evidence() -> None:
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        if _fts_available(connection):
            connection.execute(
                "DELETE FROM source_evidence_fts WHERE evidence_id IN "
                "(SELECT evidence_id FROM source_evidence WHERE task_id != '')")
        connection.execute("DELETE FROM source_evidence WHERE task_id != ''")
        connection.execute("DELETE FROM task_projection_revisions")
        connection.commit()
    finally:
        connection.close()


def remove_evidence(evidence_id: str) -> bool:
    connection = _connect()
    try:
        row = connection.execute("SELECT evidence_id, task_id FROM source_evidence WHERE evidence_id = ?", (str(evidence_id or "")[:128],)).fetchone()
        if row is None:
            return False
        connection.execute("DELETE FROM source_evidence WHERE evidence_id = ?", (row[0],))
        connection.execute("DELETE FROM task_projection_revisions WHERE task_id=?", (row[1],))
        if _fts_available(connection):
            connection.execute("DELETE FROM source_evidence_fts WHERE evidence_id = ?", (row[0],))
        connection.commit()
        return True
    finally:
        connection.close()


def search_evidence(query: str = "", limit: int = 12, mode: str = "lexical", *, evidence_ids: Collection[str] | None = None, canonical_only: bool = False) -> list[dict[str, object]]:
    # None means the existing library-wide search. An empty explicit scope must
    # never become a global fallback, including when semantic search is enabled.
    if evidence_ids is not None and not evidence_ids:
        return []
    limit = max(1, min(int(limit or 12), 50))
    semantic_mode = str(mode or "lexical").lower() in {"embedding", "semantic", "local-embedding"}
    query_limit = 500 if semantic_mode else limit
    connection = _connect()
    try:
        predicates = []
        if evidence_ids is not None:
            # A temporary membership table avoids SQLite's parameter limit for
            # long courses. Only IDs are loaded; evidence text remains bounded
            # by query_limit, after membership is enforced in every SQL path.
            connection.execute("CREATE TEMP TABLE question_scope (evidence_id TEXT PRIMARY KEY) WITHOUT ROWID")
            connection.executemany("INSERT OR IGNORE INTO question_scope VALUES (?)", ((value,) for value in evidence_ids))
            predicates.append("e.evidence_id IN (SELECT evidence_id FROM question_scope)")
        if canonical_only:
            predicates.extend([
                "e.source_type != 'community'",
                "e.locator NOT IN ('note', 'generated-note')",
                "COALESCE(json_extract(e.metadata_json, '$.kind'), '') NOT IN ('note', 'community', 'generated-note', 'review-draft', 'transcript-draft')",
                "COALESCE(json_extract(e.metadata_json, '$.review_required'), 0) = 0",
                "COALESCE(json_extract(e.metadata_json, '$.evidence_quality'), '') != 'review_required'",
            ])
        scope = " AND ".join(predicates) or "1=1"
        like_text = str(query).strip()
        escape = ""
        if evidence_ids is not None:
            like_text = like_text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            escape = " ESCAPE '\\'"
        like = f"%{like_text}%"
        like_match = " OR ".join(f"e.{column} LIKE ?{escape}" for column in ("title", "source_uri", "locator", "text"))
        term = _fts_query(query)
        if term and _fts_available(connection):
            try:
                rows = connection.execute(
                    f"""SELECT e.*, bm25(source_evidence_fts) AS score FROM source_evidence_fts f
                       JOIN source_evidence e ON e.evidence_id = f.evidence_id
                       WHERE source_evidence_fts MATCH ? AND {scope}
                       ORDER BY score ASC, e.created_at DESC LIMIT ?""",
                    (term, query_limit),
                ).fetchall()
            except sqlite3.OperationalError:
                rows = []
            if not rows:
                rows = connection.execute(
                    f"SELECT e.* FROM source_evidence e WHERE {scope} AND ({like_match}) ORDER BY e.created_at DESC LIMIT ?",
                    (like, like, like, like, query_limit),
                ).fetchall()
        else:
            if term or (evidence_ids is not None and str(query).strip()):
                rows = connection.execute(
                    f"SELECT e.* FROM source_evidence e WHERE {scope} AND ({like_match}) ORDER BY e.created_at DESC LIMIT ?",
                    (like, like, like, like, query_limit),
                ).fetchall()
            else:
                rows = connection.execute(f"SELECT e.* FROM source_evidence e WHERE {scope} ORDER BY e.created_at DESC LIMIT ?", (query_limit,)).fetchall()
    finally:
        connection.close()
    result: list[dict[str, object]] = []
    for row in rows:
        result.append({
            "evidence_id": row["evidence_id"],
            "schema_version": int(row["schema_version"]),
            "source_type": row["source_type"],
            "title": row["title"],
            "source_uri": row["source_uri"],
            "locator": row["locator"],
            "text": row["text"],
            "task_id": row["task_id"],
            "metadata": json.loads(row["metadata_json"] or "{}"),
            "score": float(row["score"]) if "score" in row.keys() and row["score"] is not None else 0.0,
        })
    if semantic_mode and (result or evidence_ids is None):
        if evidence_ids is not None:
            return semantic_rank(query, result, limit, local_only=True)
        return semantic_rank(query, result, limit)
    return result


def evidence_for_task(task_id: str, limit: int = 200) -> list[dict[str, object]]:
    if not str(task_id or "").strip():
        return []
    connection = _connect()
    try:
        rows = connection.execute(
            "SELECT * FROM source_evidence WHERE task_id = ? ORDER BY created_at ASC LIMIT ?",
            (str(task_id or "")[:128], max(1, min(int(limit or 200), 500))),
        ).fetchall()
    finally:
        connection.close()
    return [
        {
            "evidence_id": row["evidence_id"], "schema_version": int(row["schema_version"]),
            "source_type": row["source_type"], "title": row["title"], "source_uri": row["source_uri"],
            "locator": row["locator"], "text": row["text"], "task_id": row["task_id"],
            "metadata": json.loads(row["metadata_json"] or "{}"),
        }
        for row in rows
    ]


def evidence_by_ids(evidence_ids: list[str], limit: int = 100) -> list[dict[str, object]]:
    ordered = []
    seen = set()
    for value in evidence_ids:
        item = str(value or "")[:128]
        if item and item not in seen:
            seen.add(item)
            ordered.append(item)
        if len(ordered) >= max(1, min(int(limit or 100), 500)):
            break
    if not ordered:
        return []
    connection = _connect()
    try:
        placeholders = ",".join("?" for _ in ordered)
        rows = connection.execute(
            f"SELECT * FROM source_evidence WHERE evidence_id IN ({placeholders})",
            tuple(ordered),
        ).fetchall()
    finally:
        connection.close()
    by_id = {str(row["evidence_id"]): row for row in rows}
    return [
        {
            "evidence_id": row["evidence_id"], "schema_version": int(row["schema_version"]),
            "source_type": row["source_type"], "title": row["title"], "source_uri": row["source_uri"],
            "locator": row["locator"], "text": row["text"], "task_id": row["task_id"],
            "metadata": json.loads(row["metadata_json"] or "{}"), "created_at": row["created_at"],
        }
        for evidence_id in ordered
        if (row := by_id.get(evidence_id)) is not None
    ]


def evidence_ids_for_task(task_id: str) -> set[str]:
    connection = _connect()
    try:
        return {str(row[0]) for row in connection.execute("SELECT evidence_id FROM source_evidence WHERE task_id=?", (task_id,))}
    finally:
        connection.close()


def answer_from_evidence(question: str, limit: int = 6, mode: str = "lexical", *, evidence_ids: Collection[str] | None = None, canonical_only: bool = False) -> dict[str, object]:
    hits = search_evidence(question, limit, mode, evidence_ids=evidence_ids, canonical_only=canonical_only)
    if not hits:
        return {
            "answer": "资料库中没有找到足够的证据，未生成无依据答案。",
            "grounded": False,
            "citations": [],
            "results": [],
            "retrieval_method": mode,
        }
    snippets = []
    citations = []
    for item in hits:
        text = str(item["text"])
        snippets.append(f"[{item['title']} · {item['locator']}] {text[:360]}")
        citations.append({
            "evidence_id": item["evidence_id"],
            "title": item["title"],
            "source_type": item["source_type"],
            "locator": item["locator"],
            "source_uri": item["source_uri"],
            "source_kind": "task" if item.get("task_id") else "material" if item.get("metadata", {}).get("material_id") else "",
            "source_id": item.get("task_id") or item.get("metadata", {}).get("material_id") or "",
            "start": item.get("metadata", {}).get("start") if isinstance(item.get("metadata"), dict) and isinstance(item.get("metadata", {}).get("start"), (int, float)) else None,
            "end": item.get("metadata", {}).get("end") if isinstance(item.get("metadata"), dict) and isinstance(item.get("metadata", {}).get("end"), (int, float)) else None,
        })
    return {
        "answer": "根据资料库中的可追溯证据：\n" + "\n".join(snippets),
        "grounded": True,
        "citations": citations,
        "results": hits,
        "retrieval_method": mode,
    }


def extract_import_text_with_metadata(filename: str, content: bytes, content_type: str = "", encoding: str = "") -> tuple[str, str, dict[str, object]]:
    suffix = Path(filename or "").suffix.lower()
    declared_encoding = declared_text_encoding(
        content_type,
        content,
        html_hint=suffix in {".html", ".htm"},
    )
    if suffix == ".pdf" or "pdf" in content_type.lower():
        from .pdf_process import extract_pdf_isolated
        return extract_pdf_isolated(content, MAX_IMPORTED_PDF_PAGES, MAX_EXTRACTED_TEXT_CHARS)
    try:
        decoded_info = decode_text_bytes(
            content,
            source=Path(filename or "document").name,
            encoding=encoding,
            declared_encoding=declared_encoding,
        )
    except TextDecodingError as exc:
        code = "text_mojibake_detected" if str(exc).startswith("text_mojibake_detected") else "text_encoding_unsupported"
        raise ValueError(code) from exc
    if len(decoded_info.text) > MAX_EXTRACTED_TEXT_CHARS:
        raise ValueError("extracted_text_too_large")
    if suffix in {".html", ".htm"} or "html" in content_type.lower():
        parser = _VisibleTextParser()
        parser.feed(decoded_info.text)
        parser.close()
        visible_text = "".join(parser.parts).strip()
        # Entity expansion is another decoding boundary: raw ASCII HTML can
        # otherwise hide corruption that only appears in the visible text.
        if has_high_confidence_corruption(visible_text):
            raise ValueError("text_mojibake_detected")
        return visible_text, "webpage", {
            "encoding": decoded_info.encoding,
            "decoding_source": "strict-lossless",
            "encoding_source": decoded_info.encoding_source,
            "encoding_confidence": decoded_info.encoding_confidence,
            "declared_encoding": declared_encoding,
            "replacement_character_count": visible_text.count("\ufffd"),
            "normalization_version": decoded_info.normalization_version,
            "encoding_repaired": decoded_info.repaired,
            "mojibake_score": mojibake_score(visible_text),
        }
    return decoded_info.text, "markdown" if suffix in {".md", ".markdown"} else "task", {
        "encoding": decoded_info.encoding,
        "decoding_source": "strict-lossless",
        "encoding_source": decoded_info.encoding_source,
        "encoding_confidence": decoded_info.encoding_confidence,
        "declared_encoding": declared_encoding,
        "replacement_character_count": decoded_info.replacement_character_count,
        "normalization_version": decoded_info.normalization_version,
        "encoding_repaired": decoded_info.repaired,
        "mojibake_score": decoded_info.mojibake_score,
    }


def extract_import_text(filename: str, content: bytes, content_type: str = "", encoding: str = "") -> tuple[str, str]:
    text, source_type, _metadata = extract_import_text_with_metadata(filename, content, content_type, encoding)
    return text, source_type


def redecode_evidence(evidence_id: str, encoding: str = "") -> dict[str, object]:
    """Re-decode an imported text evidence item from its preserved raw bytes."""

    items = evidence_by_ids([evidence_id], limit=1)
    if not items:
        raise ValueError("evidence_not_found")
    item = items[0]
    metadata = dict(item.get("metadata") or {})
    if item.get("source_type") == "pdf":
        raise ValueError("pdf_redecode_not_supported")
    raw_path = _raw_import_path(str(metadata.get("raw_sha256") or ""))
    raw = raw_path.read_bytes()
    filename = str(metadata.get("filename") or raw_path.name)
    content_type = str(metadata.get("content_type") or "")
    text, _source_type, decode_metadata = extract_import_text_with_metadata(filename, raw, content_type, encoding=encoding)
    if not str(text or "").strip():
        raise ValueError("evidence_text_required")
    metadata.update(decode_metadata)
    metadata.update({
        "decoding_hint": str(encoding or "")[:40],
        "source_revision": hashlib.sha256(str(text).encode("utf-8")).hexdigest(),
        "redecoded": True,
        "raw_sha256": hashlib.sha256(raw).hexdigest(),
        "raw_byte_count": len(raw),
    })
    connection = _connect()
    try:
        connection.execute(
            "UPDATE source_evidence SET text=?, metadata_json=? WHERE evidence_id=?",
            (str(text)[:2_000_000], json.dumps(metadata, ensure_ascii=False)[:20_000], str(evidence_id)[:128]),
        )
        if _fts_available(connection):
            connection.execute("DELETE FROM source_evidence_fts WHERE evidence_id=?", (str(evidence_id)[:128],))
            connection.execute(
                "INSERT INTO source_evidence_fts(evidence_id,title,source_uri,locator,text) VALUES (?,?,?,?,?)",
                (str(evidence_id)[:128], item.get("title", ""), item.get("source_uri", ""), item.get("locator", ""), str(text)[:2_000_000]),
            )
        connection.commit()
    finally:
        connection.close()
    refreshed = evidence_by_ids([evidence_id], limit=1)
    if not refreshed:
        raise ValueError("evidence_not_found")
    return refreshed[0]
