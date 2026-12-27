import io
import json
import sqlite3
import tempfile
import unittest
import zipfile
from pathlib import Path

from runin.archive import sync
from runin.garmin import Garmin, ImportFailure
from runin.storage import initialize

DAY = "2026-12-24"


class Fixture:
    def __init__(self):
        self.calls = []
        self.description = "first"
        self.fail = False

    def get(self, path):
        self.calls.append(path)
        if "search" in path:
            return json.dumps([
                {"activityId": 11, "startTimeLocal": DAY, "activityType": {"typeKey": "cycling"}},
                {"activityId": 12, "startTimeLocal": DAY, "activityType": {"typeKey": "treadmill_running"}},
            ]).encode()
        if "download" in path:
            if self.fail:
                raise ImportFailure("http_503")
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, "w") as archive:
                archive.writestr("activity.fit", b"12345678.FIT")
            return stream.getvalue()
        if "activity-service" in path:
            return json.dumps({"activityId": 12, "description": self.description}).encode()
        return b'{"calendarDate":"2026-12-24"}'


class ArchiveTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        initialize(root)
        self.db = sqlite3.connect(root / "raw.sqlite")
        self.addCleanup(self.db.close)
        self.client = Fixture()

    def test_duplicate_and_metadata_edit(self):
        self.assertEqual(sync(self.db, self.client, DAY)[2], {"created": 6})
        self.assertEqual(sync(self.db, self.client, DAY)[2], {"unchanged": 6})
        self.client.description = "edited"
        self.assertEqual(sync(self.db, self.client, DAY)[2], {"updated": 1, "unchanged": 5})
        self.assertEqual(sum("download" in path for path in self.client.calls), 1)
        details = self.db.execute("SELECT payload FROM raw_objects WHERE object_type='activity_detail' ORDER BY version")
        self.assertEqual([json.loads(r[0])["description"] for r in details], ["first", "edited"])
        self.assertFalse(self.db.execute("SELECT 1 FROM raw_objects WHERE source_id='11'").fetchone())

    def test_resume_only_failed_download(self):
        self.client.fail = True
        run, state, _ = sync(self.db, self.client, DAY)
        self.assertEqual(state, "partial")
        self.client.fail = False
        self.client.calls.clear()
        self.assertEqual(sync(self.db, self.client, DAY)[:2], (run, "completed"))
        self.assertEqual(self.client.calls, ["/download-service/files/activity/12"])

    def test_bad_health_date_is_not_archived(self):
        get = self.client.get
        self.client.get = lambda path: b'{"calendarDate":"2026-12-23"}' if "sleep" in path else get(path)
        self.assertEqual(sync(self.db, self.client, DAY)[1], "partial")
        self.assertFalse(self.db.execute("SELECT 1 FROM raw_objects WHERE object_type='sleep'").fetchone())
        self.client.get = get
        self.assertEqual(sync(self.db, self.client, DAY)[2], {"created": 6})

    def test_transaction_rolls_back_when_item_update_fails(self):
        self.db.execute("""CREATE TRIGGER interrupt BEFORE UPDATE OF raw_object_id ON sync_items
            BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            sync(self.db, self.client, DAY)
        self.assertEqual(self.db.execute("SELECT count(*) FROM raw_objects").fetchone()[0], 0)
        self.db.execute("DROP TRIGGER interrupt")
        self.assertEqual(sync(self.db, self.client, DAY), (1, "completed", {"created": 6}))

    def test_excluded_activity(self):
        self.assertEqual(sync(self.db, self.client, DAY, 11)[1], "partial")
        self.assertEqual(self.db.execute("SELECT count(*) FROM raw_objects").fetchone()[0], 0)

    def test_rate_limit_and_token_refresh(self):
        responses = iter([(200, None, b"expired"), (401, None, b""), (200, None, b"new"),
                          (429, "4", b""), (200, None, b"ok")])
        delays = []
        client = Garmin("fixture", lambda *_: next(responses), delays.append)
        self.assertEqual(client.get("/test"), b"ok")
        self.assertEqual(delays, [4])
