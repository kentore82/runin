import json
import sqlite3
import tempfile
import unittest
from datetime import date
from pathlib import Path

from runin.archive import metric_requests, sync
from runin.storage import initialize
from runin.training import active_windows, annual_totals, allocate, definition, training, weeks

FLOORS = [50,120,140,150,165]


def zones(floors=FLOORS, sport="DEFAULT"):
    return {"sport":sport, **{f"zone{i}Floor":floor for i,floor in enumerate(floors,1)}}


class AllocationTest(unittest.TestCase):
    def test_running_priority_and_boundaries(self):
        payload = json.dumps([zones([1,2,3,4,5]),zones(sport="RUNNING")])
        self.assertEqual(definition(payload)[1], FLOORS)
        points = [(i,h,i*3) for i,h in enumerate(FLOORS+[175,140])]
        totals,delta = allocate(points,[(0,6)],FLOORS,6,18)
        self.assertEqual(totals["I1"],[1,3])
        self.assertEqual(totals["I5"],[2,6])
        self.assertEqual(delta,0)

    def test_pauses_gaps_and_missing_hr(self):
        events = [(0,"start"),(3,"stop_all"),(10,"start"),(20,"stop")]
        windows = active_windows(events,20)
        points = [(0,127,0),(3,127,9),(10,142,9),(16,142,28),(17,None,31),(18,154,34),(20,153,40)]
        totals,delta = allocate(points,windows,FLOORS,13,43)
        self.assertEqual(totals["Unknown"],[8,25])
        self.assertEqual(totals["I2"],[3,9])
        self.assertEqual(totals["I4"],[2,6])
        self.assertEqual(delta,3)

    def test_calibration_and_timer_rounding(self):
        totals,delta = allocate([(0,142,0),(2,144,6)],[(0,2)],FLOORS,1.9,5)
        self.assertEqual(totals["I3"],[1.9,6])
        self.assertEqual(delta,-1)
        totals,delta = allocate([],[],FLOORS,4,None)
        self.assertEqual(totals["Unknown"],[4,0])
        self.assertIsNone(delta)

    def test_weight_request_ranges(self):
        jobs = list(metric_requests(date(2024,7,1),date(2026,12,25)))
        self.assertEqual(jobs[0],("hr_zones","running"))
        self.assertEqual(len(jobs),7)
        self.assertTrue(jobs[-1][1].endswith("2026-12-25"))


class TrainingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        initialize(root)
        self.db = sqlite3.connect(root/"runin.sqlite")
        self.raw = sqlite3.connect(root/"raw.sqlite")
        self.addCleanup(self.db.close)
        self.addCleanup(self.raw.close)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("INSERT INTO processing_runs VALUES(1,'a','test','1','t','t','completed',NULL)")
        self.db.executemany("""INSERT INTO activities(activity_id,local_date,start_utc,environment,
            subtype,distance_m,timer_s,processing_id) VALUES (?,'2026-03-29','2026-03-29T10:00:00+00:00',
            'outdoors','running',1000,300,1)""", [(1,),(2,)])

    def test_years_use_local_date_and_count_each_run_once(self):
        self.db.execute("""INSERT INTO activities(activity_id,local_date,start_utc,environment,
            subtype,distance_m,timer_s,processing_id) VALUES (3,'2025-12-31','2026-01-01T00:00:00Z',
            'treadmill','treadmill_running',500,120,1)""")
        self.db.execute("INSERT INTO zone_definitions VALUES(1,'t','RUNNING',50,120,140,150,165,185)")
        for aid in (1,2):
            self.db.execute("INSERT INTO zone_coverage VALUES(?,1,1,1,0,0,0)", (aid,))
            self.db.executemany("INSERT INTO activity_zones VALUES(?,?,?,0)",
                                [(aid,'I1',280),(aid,'I2',0),(aid,'Unknown',20)])
        latest, previous = annual_totals(self.db)
        self.assertEqual((latest["year"],latest["distance_m"],latest["timer_s"]), ("2026",2000,600))
        self.assertEqual(latest["zones"], {"I1":560,"I2":0,"Unknown":40})
        self.assertEqual((previous["year"],previous["distance_m"],previous["zones"]), ("2025",500,{}))

    def test_weekly_averages_with_double_run_rest_days_and_partial_week(self):
        self.db.executemany("INSERT INTO daily_health(day,resting_hr,hrv_ms,processing_id) VALUES(?,?,?,1)",
                            [("2026-03-28",42,60),("2026-03-29",44,None),("2026-03-30",40,80)])
        self.db.execute("INSERT INTO sleep(day,score,duration_s) VALUES('2026-03-28',80,27000)")
        a,b = weeks(self.db,date(2026,3,23),date(2026,3,30))
        self.assertFalse(a["partial"])
        self.assertTrue(b["partial"])
        self.assertEqual(a["distance_m"],2000)
        self.assertEqual(a["timer_s"],600)
        self.assertEqual(a["averages"]["resting_hr"],43)
        self.assertEqual(a["averages"]["hrv_ms"],60)
        self.assertEqual(a["averages"]["sleep_s"],27000)
        self.assertEqual(b["activities"],0)
        self.assertIsNone(b["averages"]["sleep_score"])

    def test_daily_and_weekly_fields_match(self):
        from runin.app import app, observations
        original = getattr(app.state, "directory", None)
        self.addCleanup(setattr, app.state, "directory", original)
        app.state.directory = Path(self.db.execute("PRAGMA database_list").fetchone()[2]).parent
        with self.db:
            self.db.execute("INSERT INTO daily_health(day,stress_avg,processing_id) VALUES('2026-03-29',12,1)")
        day = date(2026,3,29)
        daily, = observations("health", day, day)
        week, = observations("training", day, day)
        self.assertEqual(week["averages"], {k:v for k,v in daily.items() if k!="day"})

    def test_versions_and_weight_replay(self):
        class Stub:
            floor = 120
            def get(self,path):
                if "weight" in path:
                    return json.dumps([dict(calendarDate="2026-03-29",timestampGMT=t,weight=70000)
                                       for t in [1774780000000,1774780200000]]).encode()
                return json.dumps([zones([50,self.floor,140,150,165])]).encode()
        client = Stub()
        for floor in [120,121,121]:
            client.floor = floor
            self.assertEqual(sync(self.raw,client,"2026-03-29",metrics_until=date(2026,3,30))[1],"completed")
            training(self.raw,self.db)
        self.assertEqual(self.db.execute("SELECT count(*) FROM zone_definitions").fetchone(),(2,))
        self.assertEqual(self.db.execute("SELECT count(*),avg(weight_kg) FROM weight_measurements").fetchone(),(2,70))
        self.assertEqual(self.db.execute("SELECT DISTINCT definition_id,assumed FROM zone_coverage").fetchall(),[(1,1)])
        self.assertEqual(self.db.execute("SELECT count(*) FROM activity_zones").fetchone(),(12,))
