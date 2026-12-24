"""Time local import and task indexing with generated data in an empty directory."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from statistics import median
import sys
import tempfile
import time


def measure(work, setup=lambda: None):
    values = []
    for _ in range(6):
        setup()
        begin = time.perf_counter_ns()
        result = work()
        elapsed = (time.perf_counter_ns() - begin) / 1_000_000
        assert result
        values.append(round(elapsed, 3))
    return {"first_ms": values[0], "median_ms": median(values[1:]), "times_ms": values[1:]}


def run(source, data):
    sys.path.insert(0, str(source.resolve() / "backend"))
    os.environ["LEARNNOTE_DATA_DIR"] = str(data)
    from app import library, knowledge, storage, text_cleanup
    from app.config import DATA_DIR, TASK_DIR, ensure_dirs
    from app.models import TaskRecord

    if DATA_DIR.resolve() != data.resolve() or TASK_DIR.resolve() != data.resolve() / "tasks":
        raise RuntimeError("The benchmark requires an isolated data directory")
    ensure_dirs()
    report = {"document_anchors": 1000, "transcripts": []}
    # Every document has a distinct digest. Keep the growing catalog between
    # imports and validate the source and every stored paragraph outside timing.
    docs = []
    for index in range(6):
        text = "\n\n".join(f"观察点 {n} 记录温度和测量高度。 Reading {index} at location {n}." for n in range(1000))
        docs.append(text.encode())
    pending = iter(docs)
    report["document_import"] = measure(lambda: library.import_document_material("lesson.md", next(pending)))
    records = library.list_materials()
    assert len(records) == len(docs)
    originals = {hashlib.sha256(body).hexdigest(): body for body in docs}
    for doc in records:
        key = doc["material_id"]
        original = originals[doc["sha256"]]
        assert library.material_source_path(key).read_bytes() == original
        assert [row["text"] for row in library.material_anchors(key, 1000)] == original.decode().split("\n\n")
    pending = iter([row["material_id"] for row in records])
    report["document_remove"] = measure(lambda: library.delete_material(next(pending)))
    assert not library.list_materials()
    with closing(sqlite3.connect(data / "library.sqlite3")) as db:
        for table in ("source_evidence", "source_evidence_fts"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0

    for n in (360, 4320, 7200):
        root = TASK_DIR / f"benchmark-{n}"
        root.mkdir()
        path = root / "transcript.json"
        cues = [{"start": i*1.5, "end": (i+1)*1.5,
                 "text": f"第{i+1}节，假如气温相差 1 度或两度，必须看同一高度。 We compare temperature readings at eye level."}
                for i in range(n)]
        cues[-1]["text"] += " LastParagraphSentinel."
        raw = json.dumps({"language": "zh", "segments": cues, "full_text": "\n".join(c["text"] for c in cues),
                          "source": "browser-subtitle", "warning": "", "provenance": {}}, ensure_ascii=False, indent=2)
        encoded = raw.encode()
        record = TaskRecord(id=root.name, title="Synthetic temperature recordings", source_type="local",
                            created_at="2026-12-24", updated_at="2026-12-24", transcript_path=str(path),
                            mode="subtitle_only", checkpoint="transcript_ready")
        decoded = measure(lambda: text_cleanup.decode_text_bytes(encoded))
        assert text_cleanup.decode_text_bytes(encoded).text == raw
        # Replacing the same owned file forces the real publication path on
        # every iteration. Identical progress-only saves are measured separately.
        indexed = measure(lambda: library.index_task(record), lambda: storage.atomic_write_text(path, raw))
        unchanged = measure(lambda: library.index_task(record))
        ids = knowledge.evidence_ids_for_task(record.id)
        matches = knowledge.search_evidence("LastParagraphSentinel", limit=20)
        found = any(row["task_id"] == record.id and row["metadata"].get("start") == cues[-1]["start"]
                    and row["text"] == cues[-1]["text"] for row in matches)
        report["transcripts"].append({"cues": n, "seconds": n*1.5, "characters": len(raw),
                                      "sha256": hashlib.sha256(encoded).hexdigest(), "decoding": decoded,
                                      "republication": indexed, "unchanged": unchanged,
                                      "evidence_count": len(ids), "last_cue_found": found})
    return report


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python catalog-latency-benchmark.py /path/to/checkout")
    with tempfile.TemporaryDirectory(prefix="learnnote-catalog-benchmark-") as tmp:
        print(json.dumps(run(Path(sys.argv[1]), Path(tmp)), indent=2))
