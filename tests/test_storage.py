import tempfile
import unittest
from pathlib import Path

from sqlalchemy.exc import IntegrityError

from runin.storage import engine_for, initialize, ready


class StorageTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "data"
        self.versions = initialize(self.root)

    def test_repeated_start_preserves_data(self):
        self.assertTrue(ready(self.root, self.versions))
        self.assertNotEqual(self.versions["raw"], self.versions["runin"])
        for name in self.versions:
            with engine_for(self.root / f"{name}.sqlite").begin() as db:
                db.exec_driver_sql("CREATE TABLE marker (id INTEGER PRIMARY KEY)")
                db.exec_driver_sql("INSERT INTO marker VALUES (42)")
        self.assertEqual(initialize(self.root), self.versions)
        for name in self.versions:
            with engine_for(self.root / f"{name}.sqlite").connect() as db:
                self.assertEqual(db.exec_driver_sql("SELECT id FROM marker").scalar_one(), 42)

    def test_missing_archive_fails_readiness_without_recreating(self):
        archive = self.root / "raw.sqlite"
        archive.rename(self.root / "moved.sqlite")
        self.assertFalse(ready(self.root, self.versions))
        self.assertFalse(archive.exists())

    def test_constraints(self):
        with engine_for(self.root / "runin.sqlite").begin() as db:
            with self.assertRaises(IntegrityError):
                db.exec_driver_sql("INSERT INTO processing_inputs VALUES (999, 1)")
        with engine_for(self.root / "raw.sqlite").begin() as db:
            query = """INSERT INTO raw_objects VALUES
                (NULL,'test','1','2026-12-25','2026-12-25T07:00:00Z',1,'test',NULL,'test',1,X'00')"""
            db.exec_driver_sql(query)
            with self.assertRaises(IntegrityError):
                db.exec_driver_sql(query)
