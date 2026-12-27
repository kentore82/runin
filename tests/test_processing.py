import io
import json
import sqlite3
import struct
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from contextlib import closing, redirect_stdout
from pathlib import Path

from garmin_fit_sdk import CrcCalculator

from runin.normalize import health_rows
from runin.process import process
from runin.storage import initialize


def recording():
    # A single FIT record (message 20) with time, latitude, HR and fractional cadence.
    fields = bytes([253, 4, 134, 0, 4, 133, 3, 1, 2, 4, 1, 2, 53, 1, 2])
    definition = struct.pack("<BBBHB", 64, 0, 0, 20, 5) + fields
    record = struct.pack("<BIiBBB", 0, 1000000000, 2**29, 145, 86, 64)
    data = struct.pack("<BBHI4s", 12, 16, 2100, len(definition + record), b".FIT") + definition + record
    crc = CrcCalculator.calculate_crc(data, 0, len(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("sample.fit", data + struct.pack("<H", crc))
    return out.getvalue()


class ProcessingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        initialize(self.root)
        self.db = sqlite3.connect(self.root / "runin.sqlite")
        self.addCleanup(self.db.close)

    def archive(self, kind, payload, version=1):
        if isinstance(payload, dict):
            payload = json.dumps(payload).encode()
        with closing(sqlite3.connect(self.root / "raw.sqlite")) as db, db:
            db.execute("""INSERT INTO raw_objects VALUES
                (NULL,?,?,'2026-10-01','2026-10-01',?,'test',NULL,'test',?,?)""",
                       (kind, "5" if kind.startswith("activity") else "2026-10-01",
                        version, len(payload), payload))

    def test_decode_and_repeat(self):
        self.archive("activity_summary", {"activityType": {"typeKey": "running"},
                                        "activityId": 5, "startTimeLocal": "2026-10-01"})
        self.archive("activity_detail", {"activityId": 5, "summaryDTO": {}, "description": "private text",
                                          "timeZoneUnitDTO": {"timeZone": "Europe/Oslo"}})
        self.archive("activity_fit", recording())
        log = io.StringIO()
        with redirect_stdout(log):
            self.assertTrue(process(self.root))
            self.assertTrue(process(self.root))
        self.assertNotIn("private text", log.getvalue())
        self.assertIn("process.unchanged", log.getvalue())
        self.assertEqual(self.db.execute("SELECT timezone FROM activities").fetchone(), ("Europe/Oslo",))
        self.assertEqual(self.db.execute("SELECT count(*) FROM processing_inputs").fetchone(), (3,))
        self.assertEqual(self.db.execute(
            "SELECT latitude_deg,hr_bpm,cadence_spm,longitude_deg FROM activity_samples"
        ).fetchall(), [(45, 145, 173, None)])
        self.archive("activity_fit", b"corrupt", 2)
        self.assertFalse(process(self.root))
        self.assertEqual(self.db.execute("SELECT count(*) FROM activity_samples").fetchone(), (1,))

    def test_manual_session_without_stream(self):
        summary = {"activityType": {"typeKey": "running"}, "activityId": 5,
                   "startTimeLocal": "2026-10-01", "duration": 120, "distance": 400}
        self.archive("activity_summary", summary)
        self.archive("activity_detail", {"activityId": 5, "summaryDTO": {}})
        self.archive("activity_fit", recording())
        messages = {"session_mesgs": [{"start_time": "2026-10-01T07:30:00Z"}]}
        with patch("runin.normalize.Decoder.read", return_value=(messages, [])):
            self.assertFalse(process(self.root))
            self.archive("activity_summary", dict(summary, manualActivity=True), 2)
            self.assertTrue(process(self.root))
        self.assertEqual(self.db.execute("SELECT timer_s,distance_m FROM activities").fetchone(), (120, 400))
        self.assertEqual(self.db.execute("SELECT count(*) FROM activity_samples").fetchone(), (0,))

    def test_nap_only_keeps_raw_and_omits_sleep(self):
        from runin.archive import validate, ImportFailure
        day = "2025-01-01"
        payload = b'{"sleepNeed": {}, "napTimeSeconds": 1200}'
        self.assertTrue(validate("sleep", day, payload))
        self.assertEqual(health_rows({"sleep": payload}, 1, day)["sleep"], [])
        with self.assertRaises(ImportFailure):
            validate("sleep", day, b'{"sleepNeed":{},"sleepTimeSeconds":1200}')

    def test_health_transaction_and_retry(self):
        self.archive("daily_summary", {"calendarDate": "2026-10-01", "totalSteps": 100})
        self.assertTrue(process(self.root))
        self.archive("daily_summary", {"calendarDate": "2026-10-01", "totalSteps": 200}, 2)
        self.db.execute("""CREATE TRIGGER interrupt BEFORE INSERT ON daily_health
            BEGIN SELECT RAISE(ABORT, 'interrupted'); END""")
        self.assertFalse(process(self.root))
        self.assertEqual(self.db.execute("SELECT steps FROM daily_health").fetchone(), (100,))
        self.db.execute("DROP TRIGGER interrupt")
        self.assertTrue(process(self.root))
        self.assertEqual(self.db.execute("SELECT steps FROM daily_health").fetchall(), [(200,)])

    def test_missing_health_is_not_zero(self):
        rows = health_rows({"daily_summary": '{"calendarDate":"2026-10-01","averageStressLevel":-1}'},
                           1, "2026-10-01")
        self.assertIsNone(rows["daily_health"][0]["stress_avg"])
        self.assertIsNone(rows["daily_health"][0]["hrv_ms"])
        self.assertEqual(rows["sleep"], [])
