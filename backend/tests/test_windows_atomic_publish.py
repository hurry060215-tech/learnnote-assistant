import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.storage import atomic_write_text


class WindowsPublishTests(unittest.TestCase):
    def test_transient_and_persistent_read_locks_keep_old_bytes_until_replaced(self):
        original = Path.replace
        for failures in (1, 6):
            with self.subTest(failures=failures), tempfile.TemporaryDirectory() as temp:
                target = Path(temp) / "partial_note.json"
                target.write_text("old", encoding="utf-8")
                attempts = []

                def replace(source, destination):
                    attempts.append(source)
                    self.assertEqual(target.read_text(encoding="utf-8"), "old")
                    if len(attempts) <= failures:
                        error = PermissionError("destination busy")
                        error.winerror = 5
                        raise error
                    return original(source, destination)

                with patch.object(Path, "replace", replace), patch("app.storage.time.sleep"):
                    if failures == 1:
                        atomic_write_text(target, "new")
                        self.assertEqual(target.read_text(encoding="utf-8"), "new")
                    else:
                        with self.assertRaises(PermissionError):
                            atomic_write_text(target, "new")
                        self.assertEqual(target.read_text(encoding="utf-8"), "old")
                self.assertEqual(len(set(attempts)), 1)
                self.assertEqual(list(target.parent.iterdir()), [target])
