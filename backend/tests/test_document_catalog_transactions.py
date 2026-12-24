"""New local documents and their searchable passages have a single publication point."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from app import knowledge, library
from app.models import SourceEvidence


class DocumentCatalogTransactions(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for module in (library, knowledge):
            stack.enter_context(patch.object(module, "DATA_DIR", self.root))
            stack.enter_context(patch.object(module, "ensure_dirs", return_value=None))
        self.db = self.root / "library.sqlite3"

    def snapshot(self):
        with closing(sqlite3.connect(self.db)) as db:
            return {table: db.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
                    for table in ("library_materials", "source_evidence", "source_evidence_fts")}

    def test_thousand_passages_one_commit_reimport_and_bounded_fts_deletion(self):
        body = "\n\n".join(f"测量编号 {i} 记录观测点的空气温度。" for i in range(1000))
        trace = []
        connect = library._connect

        def instrument():
            db, available = connect()
            db.set_trace_callback(trace.append)
            return db, available

        with patch.object(library, "_connect", side_effect=instrument):
            doc = library.import_document_material("lesson.md", body.encode())
        self.assertEqual(sum(s == "COMMIT" for s in trace), 1)
        anchors = library.material_anchors(doc["material_id"], 1000)
        self.assertEqual([row["text"] for row in anchors], body.split("\n\n"))
        self.assertEqual(anchors[-1]["evidence_id"], f"material-{doc['material_id']}-1000")
        self.assertTrue(library.import_document_material("renamed.md", body.encode())["deduplicated"])
        keep = library.import_document_material("other.md", b"Other passage")
        trace.clear()
        with patch.object(library, "_connect", side_effect=instrument):
            removed = library.delete_material(doc["material_id"])
        self.assertEqual(removed["deleted_evidence_count"], 1000)
        self.assertEqual(sum(s == "COMMIT" for s in trace), 1)
        self.assertLessEqual(sum(s.startswith("DELETE FROM source_evidence_fts ") for s in trace), 2)
        snapshot = self.snapshot()
        for table in ("source_evidence", "source_evidence_fts"):
            self.assertEqual([r[0] for r in snapshot[table]], keep["evidence_ids"])

    def test_other_connection_never_sees_partially_published_passages_on_error(self):
        library.import_document_material("kept.md", b"Untouched")
        initial = self.snapshot()
        write = knowledge._write_evidence
        observed = []

        def interrupt(*args, **kwargs):
            write(*args, **kwargs)
            observed.append(self.snapshot())
            if len(observed) == 2:
                raise sqlite3.OperationalError("interrupted")

        with patch.object(knowledge, "_write_evidence", side_effect=interrupt):
            with self.assertRaisesRegex(sqlite3.OperationalError, "interrupted"):
                library.import_document_material("later.txt", b"first\n\nsecond\n\nthird")
        self.assertEqual(observed, [initial, initial])
        self.assertEqual(self.snapshot(), initial)
        self.assertFalse(list((self.root / "materials").glob("*/later.txt")))
        self.assertEqual(library.import_document_material("later.txt", b"first\n\nsecond\n\nthird")["anchor_count"], 3)

    def test_repeated_simultaneous_imports_publish_one_owner(self):
        with ThreadPoolExecutor(2) as pool:
            a, b = pool.map(lambda name: library.import_document_material(name, b"first\n\nsecond"), ("a.md", "b.md"))
        self.assertEqual(a["material_id"], b["material_id"])
        self.assertNotEqual(a["deduplicated"], b["deduplicated"])
        self.assertEqual(len(self.snapshot()["source_evidence"]), 2)

    def test_import_aborts_on_existing_evidence_id_without_replacing_another_owner(self):
        identity = uuid4()
        foreign = knowledge.add_evidence(SourceEvidence(
            evidence_id=f"material-{identity.hex}-0002", task_id="owned-task", text="Other source"))
        with patch.object(library, "uuid4", return_value=identity):
            with self.assertRaises(sqlite3.IntegrityError):
                library.import_document_material("new.md", b"first\n\nsecond")
        snapshot = self.snapshot()
        self.assertEqual(snapshot["library_materials"], [])
        for table in ("source_evidence", "source_evidence_fts"):
            self.assertEqual([r[0] for r in snapshot[table]], [foreign.evidence_id])

    def test_mismatched_deletion_keeps_every_file_and_index_record(self):
        doc = library.import_document_material("first.md", b"first\n\nsecond")
        other = library.import_document_material("other.md", b"Other")
        key = doc["material_id"]
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("UPDATE library_materials SET evidence_ids_json=? WHERE material_id=?",
                       (json.dumps(doc["evidence_ids"] + other["evidence_ids"]), key))
            db.commit()
        before = self.snapshot()
        with self.assertRaisesRegex(ValueError, "evidence_material_mismatch"):
            library.delete_material(key)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(library.material_source_path(key).read_bytes(), b"first\n\nsecond")


if __name__ == "__main__":
    unittest.main()
