import fcntl
import json
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from test_archive import Fixture
from runin.backup import backup
from runin.history import START, catalogue, collect
from runin.scheduler import Worker, archive_status, coverage, slot
from runin.storage import initialize


class Feed(Fixture):
    def get(self, path):
        if "search" in path:
            return super().get(path).replace(b"2026-12-24", b"2024-07-01")
        if "activity" in path:
            return super().get(path)
        self.calls.append(path)
        if "weight" in path:
            return b"[]"
        if "heartRateZones" in path:
            return b'[{"sport":"RUNNING"}]'
        if "sleep" in path:
            return None
        return json.dumps({"calendarDate": path[-10:]}).encode()


class HistoryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        initialize(self.root)
        self.db = sqlite3.connect(self.root / "raw.sqlite")
        self.addCleanup(self.db.close)
        self.feed = Feed()

    def test_pagination(self):
        def page(path):
            if "start=100&" in path:
                return b"[]"
            return json.dumps([{"activityId": i, "activityType": {"typeKey": "running"},
                                "startTimeLocal": str(START)} for i in range(100)]).encode()
        with patch.object(self.feed, "get", page):
            self.assertEqual(len(list(catalogue(self.feed, START, START))), 100)

    def test_resume_and_refresh(self):
        self.feed.fail = True
        self.assertFalse(collect(self.db, self.feed, START))
        self.assertEqual(archive_status(self.root)["failed"], 1)
        self.feed.calls.clear()
        self.feed.fail = False
        self.assertTrue(collect(self.db, self.feed, START))
        self.assertEqual(self.feed.calls, ["/download-service/files/activity/12"])
        self.assertEqual(archive_status(self.root)["empty"], 1)
        self.assertEqual(coverage(self.root)["health_checked_from"], str(START))
        self.feed.description = "change"
        self.assertTrue(collect(self.db, self.feed, START))
        self.assertEqual(sum("download" in p for p in self.feed.calls), 1)
        self.assertEqual(self.db.execute("SELECT count(*) FROM raw_objects WHERE object_type='activity_detail'").fetchone()[0], 2)
        self.assertEqual(archive_status(self.root)["failed"], 0)

    def test_downtime_and_overlap(self):
        collect(self.db, self.feed, START)
        self.feed.calls.clear()
        collect(self.db, self.feed, START + timedelta(days=14))
        self.assertEqual(sum("sleep" in p for p in self.feed.calls), 15)
        self.feed.calls.clear()
        collect(self.db, self.feed, START + timedelta(days=14))
        self.assertIn("startDate=2024-07-13", self.feed.calls[0])
        self.assertEqual(sum("sleep" in p for p in self.feed.calls), 7)
        self.assertFalse(any("activity-service" in p for p in self.feed.calls))

    def test_backup_and_lock(self):
        backup(self.root, self.root/"pair")
        self.assertTrue((self.root/"pair"/"raw.sqlite").exists())
        with (self.root/".process.lock").open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                backup(self.root, self.root/"second")

    def test_oslo(self):
        for month, offset in [(1,1),(7,2)]:
            for hour in [7,11,18,22]:
                at = datetime(2026, month, 12, hour-offset, tzinfo=timezone.utc)
                self.assertEqual(slot(at), at)
                self.assertLess(slot(at-timedelta(seconds=1)), at)

    def test_manual_and_schedule(self):
        key = self.root/"secret"
        worker = Worker(self.root, key)
        self.assertFalse(worker.manual())
        key.touch()
        worker = Worker(self.root, key)
        with patch("runin.scheduler.refresh", return_value=True) as fetch:
            worker.tick()
            worker.tick()
            self.assertEqual(fetch.call_count, 1)
            self.assertTrue(worker.manual())
            self.assertFalse(worker.manual())
            worker.tick()
            self.assertEqual(fetch.call_count, 2)
            with (self.root/".sync.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                self.assertFalse(worker.manual())
