import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from runin import dashboard
from runin.storage import initialize


class DashboardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        initialize(root)
        self.db = sqlite3.connect(root/'runin.sqlite')
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("INSERT INTO processing_runs VALUES(1,'1','test','1','t','t','completed',NULL)")
        self.db.execute("""INSERT INTO activities(activity_id,start_utc,local_date,subtype,environment,
            description,processing_id) VALUES(1,'2026-12-10T10:00:00Z','2026-12-10','running',
            'outdoors','private notes',1)""")
        self.db.execute("INSERT INTO workout_families VALUES ('360s','s',360)")
        self.db.execute("""INSERT INTO workouts(activity_id,category,status,family,environment,completed_reps,flags)
                        VALUES(1,'intervals','verified','360s','outdoors',2,'')""")
        self.bounds = ('2026-12-10','2026-12-10')

    def test_form_preserves_repetitions_and_omits_disputed_lactate(self):
        self.db.execute("UPDATE activities SET title='6×6 min', timezone='Europe/Oslo' WHERE activity_id=1")
        self.db.executemany("""INSERT INTO workout_intervals(
                            activity_id,rep,effective_pace_s_km,recorded_pace_s_km,mean_hr,max_hr)
                            VALUES(1,?,235,237,154,163)""", [(1,), (2,)])
        self.db.executemany("""INSERT INTO lactate_measurements(activity_id,rep,mmol_l,status)
                            VALUES(1,?,?,?)""", [(1,1.4,'linked'), (2,1.5,'conflict'), (2,1.6,'conflict')])
        item, = dashboard.form(self.db,self.bounds)
        self.assertNotIn("description",item)
        self.assertEqual(item["title"], "6×6 min")
        self.assertEqual(item["local_time"], "11:00")
        point = item["points"][0]
        self.assertEqual((point["pace"],point["recorded_pace_s_km"],point["hr"],point["max_hr"]),
                         (235,237,154,163))
        self.assertIsNone(point["temperature_label"])
        self.db.execute("""INSERT INTO activity_laps(activity_id,lap_number,start_utc,fields_json)
                           VALUES(1,1,'t','{"avg_temperature":20}')""")
        self.db.execute("UPDATE workout_intervals SET lap_number=1 WHERE activity_id=1 AND rep=1")
        item, = dashboard.form(self.db,self.bounds)
        self.assertEqual(item["points"][0]["temperature_label"], "Warm")
        self.assertEqual([p["lactate"] for p in item["points"]],[1.4,None])
        self.db.execute("UPDATE workouts SET status='ambiguous'")
        self.assertFalse(dashboard.form(self.db,self.bounds))

    def test_official_bests_ignore_recorded_times_and_period(self):
        for aid, day, result in [(1, '2026-12-10', None), (2, '2025-01-01', 1060),
                                 (3, '2025-05-02', 1045), (4, '2026-10-10', 1045)]:
            if aid != 1:
                self.db.execute("""INSERT INTO activities
                    (activity_id,local_date,start_utc,subtype,environment,processing_id)
                    VALUES(?,?,?,'running','outdoors',1)""", (aid,day,day+'T10:00:00Z'))
                self.db.execute("""INSERT INTO workouts(activity_id,category,status,environment,completed_reps,flags)
                    VALUES(?,'race','verified','outdoors',0,'')""", (aid,))
            self.db.execute("""INSERT INTO races
                (activity_id,name,category,official_distance_m,official_time_s,recorded_time_s)
                VALUES(?,'Test','5K',5000,?,990)""", (aid,result))
            if aid == 1:
                self.assertEqual(dashboard.race_bests(self.db), {})
        self.assertEqual(dashboard.race_bests(self.db), {
            '5K': dict(day='2025-05-02',name='Test',seconds=1045,distance_m=5000)})

    def test_long_runs_exclude_intervals_even_without_parsed_reps(self):
        self.db.execute("UPDATE activities SET distance_m=19000, title='Long Sunday'")
        for category in ('intervals', 'reference'):
            self.db.execute("UPDATE workouts SET category=?,completed_reps=0", (category,))
            self.assertEqual(dashboard.long_runs(self.db, self.bounds), [])
            self.assertIsNone(dashboard.long_run(self.db, 1))
        self.db.execute("UPDATE workouts SET category='unclassified',family=NULL")
        for title, note in [('10xNG', ''), ('Hills intervall', ''), ('Sunday', 'I3 p120s')]:
            self.db.execute("UPDATE activities SET title=?,description=?", (title, note))
            self.assertFalse(dashboard.long_runs(self.db, self.bounds))
            self.assertIsNone(dashboard.long_run(self.db, 1))

    def test_long_run_threshold_applies_to_list_and_detail(self):
        self.db.execute("UPDATE workouts SET category='easy',family=NULL,completed_reps=0")
        self.db.execute("UPDATE activities SET distance_m=16500")
        with patch.object(dashboard.settings, 'long_run_km', 16.5):
            self.assertFalse(dashboard.long_runs(self.db, self.bounds))
            self.assertIsNone(dashboard.long_run(self.db, 1))
            self.db.execute("UPDATE activities SET distance_m=16501")
            self.assertEqual(len(dashboard.long_runs(self.db, self.bounds)), 1)
            self.assertIsNotNone(dashboard.long_run(self.db, 1))

    def test_long_run_temperature_matches_session(self):
        self.db.execute("UPDATE workouts SET category='long',family=NULL,completed_reps=0")
        self.db.execute("UPDATE activities SET distance_m=20000")
        self.assertIsNone(dashboard.long_run(self.db, 1)["temperature_label"])
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,temperature_c)
            VALUES(1,?,'t',?,?)""", [(0,0,18),(1,1,None),(2,2,21.8)])
        for surface, expected in [('outdoors','Moderate'), ('treadmill','Cool')]:
            self.db.execute("UPDATE activities SET environment=?", (surface,))
            run = dashboard.long_run(self.db, 1)
            self.assertEqual(run["temperature_label"], expected)
            self.assertEqual(run["temperature_label"], dashboard.session(self.db, 1)["temperature_label"])
            self.assertNotIn("avg_temperature_c", run)

    def test_long_run_drift_matches_details_and_uses_whole_run_pace(self):
        self.db.execute("UPDATE workouts SET category='easy',completed_reps=0")
        self.db.execute("UPDATE activities SET title='Sunday',distance_m=20000,timer_s=6200")
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,distance_m,hr_bpm,temperature_c)
            VALUES(1,?,'t',?,?,?,18)""",
            [(i,6*i,20*i,140+i/100) for i in range(1001)])
        trend, = dashboard.long_run_drift_trend(self.db, self.bounds)
        details = dashboard.long_run(self.db, 1)
        sections = details["drift_sections"]

        self.assertEqual(trend["pace"], 310)
        self.assertEqual(sections[0]["pace"], 300)
        self.assertEqual(trend["temperature_label"], details["temperature_label"])
        self.assertEqual(trend["section_hr"], [section["hr"] for section in sections])
        self.assertEqual(trend["section_pace"], [section["pace"] for section in sections])
        self.assertEqual(trend["middle"], sections[1]["drift"])
        self.assertEqual(trend["final"], sections[2]["drift"])
        self.assertAlmostEqual(trend["final"], 1 - 142.5 / 148.5)

        self.db.execute("UPDATE activities SET environment='treadmill'")
        self.assertEqual(dashboard.long_run_drift_trend(self.db, self.bounds), [])
        self.assertEqual(len(dashboard.long_runs(self.db, self.bounds)), 1)
        self.assertEqual(dashboard.long_run(self.db, 1)["drift_sections"], sections)

        self.db.execute("UPDATE activities SET environment='outdoors'")
        self.db.execute("UPDATE activity_samples SET hr_bpm=NULL WHERE distance_m>=14000")
        self.assertEqual(dashboard.long_run_drift_trend(self.db, self.bounds), [])
        self.assertIsNone(dashboard.long_run(self.db, 1)["drift_sections"][2]["drift"])

    def test_long_runs_filter_and_full_recording(self):
        self.db.execute("UPDATE workouts SET category='easy',family=NULL,completed_reps=0")
        self.db.execute("UPDATE activities SET title='LONG Sunday', distance_m=18000")
        self.assertEqual(dashboard.long_runs(self.db, self.bounds), [])
        self.db.execute("UPDATE activities SET distance_m=18500, title='Sunday'")

        self.assertFalse(dashboard.long_runs(self.db, ('2026-12-11','2026-12-31')))
        self.assertEqual(dashboard.long_runs(self.db, self.bounds),
                         [dict(activity_id=1, title='Sunday',
                               day='2026-12-10', description='private notes', distance_m=18500)])
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,distance_m,altitude_m,hr_bpm,cadence_spm)
            VALUES(1,?,'t',?,?,?,?,?)""",
            [(0,0,0,10,120,170),(1,300,1000,20,140,180),(2,5550,18500,15,150,175)])
        run = dashboard.long_run(self.db, 1)
        self.assertIsNone(run['route'])
        self.assertEqual(run['profile'][-1], (18500,15))
        self.assertEqual(len(run['splits']), 19)
        self.assertEqual(run['splits'][-1]['distance_m'], 500)
        first = run['splits'][0]
        self.assertEqual((first['mean_hr'], first['max_hr'], first['mean_cadence_spm']), (130,140,175))

    def test_map_tiles_align_with_equator_and_wrap_at_date_line(self):
        background = dashboard._map_tiles(1, 0.5, 1 / 4096)
        self.assertEqual(background['size'], 256)
        self.assertEqual(len(background['tiles']), 4)
        self.assertIn(dict(key="4/0/8", x=240, y=110), background['tiles'])
        self.assertIn(dict(key="4/15/7", x=-16, y=-146), background['tiles'])

    def test_route_marks_each_kilometre_and_keeps_distances(self):
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,distance_m,latitude_deg,longitude_deg)
            VALUES(1,?,'t',?,?,?,10)""",
            [(i, i*10, i*100, 60+i/1000) for i in range(63)])
        route = dashboard._route_map(self.db, 1)
        self.assertEqual([m[2] for m in route['markers']], list(range(1, 7)))
        self.assertEqual(route['paths'][0][-1][2], 6200)

    def test_route_is_north_up_and_breaks_at_gps_gaps(self):
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,distance_m,latitude_deg,longitude_deg)
            VALUES(1,?,'t',?,?,?,?)""",
            [(0,0,0,60,10),(1,10,50,60.001,10),(2,1000,5000,60.01,10.01),
             (3,1010,5050,60.01,10.011)])
        route = dashboard._route_map(self.db, 1)
        first, second = route['paths']
        self.assertGreater(first[0][1], first[1][1])
        self.assertLess(second[0][0], second[1][0])
        self.assertEqual(route['markers'], [[*second[0][:2], 5]])

    def test_race_clock_and_splits(self):
        self.db.execute("INSERT INTO races(activity_id,name,category,official_distance_m,official_time_s,recorded_time_s,result_source,official_pace_s_km) VALUES(1,'Test','5K',5000,1000,1004,'caption',200)")
        self.db.execute("""INSERT INTO race_splits(activity_id,split_number,distance_m,split_s,cumulative_s)
                        VALUES(1,1,1000,201,201)""")
        race, = dashboard.races(self.db,self.bounds)
        self.assertEqual(race["official_time_s"],1000)
        self.assertEqual(race["splits"][0]["split_s"],201)
        self.assertFalse(dashboard.races(self.db,('2026-12-11','2026-12-31')))

    def test_race_map_uses_corrected_timer_and_profile_distance(self):
        self.assertIsNone(dashboard.race_route(self.db, 1))
        self.db.execute("""INSERT INTO races(activity_id,name,category,race_start_s,race_end_s)
                        VALUES(1,'Hill','5K',100,140)""")
        self.assertIsNone(dashboard.race_route(self.db, 1)['route'])
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,distance_m,latitude_deg,longitude_deg,altitude_m)
            VALUES(1,?,'t',?,?,?,10,?)""",
            [(0,0,0,59,10),(1,100,4,None,12),(2,110,54,60,14),
             (3,130,154,60.001,15),(4,140,204,60.002,16),(5,160,208,61,17)])
        route = dashboard.race_route(self.db, 1)['route']
        self.assertEqual([p[2] for p in route['paths'][0]], [50,150,200])
        self.assertEqual(route['paths'][0][-1][2], dashboard._race_profile(self.db, 1)[-1][0])

    def test_profile_uses_corrected_race_distance_and_keeps_gaps(self):
        self.db.execute("""INSERT INTO races(activity_id,name,category,race_start_s,race_end_s)
                        VALUES(1,'Hill','5K',100,140)""")
        self.assertEqual(dashboard._race_profile(self.db,1), [])
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,distance_m,altitude_m)
            VALUES(1,?,'t',?,?,?)""", [(0,0,0,900),(1,100,4,-2),(2,110,54,0),
                (3,120,104,None),(4,130,154,4),(5,140,204,6),(6,160,208,990)])
        race, = dashboard.races(self.db,self.bounds)
        self.assertEqual(race["profile"], [(0,-2),(50,0),(100,None),(150,4),(200,6)])

    def test_profile_preserves_untrimmed_distance_and_flat_endpoints(self):
        self.db.execute("INSERT INTO races(activity_id,name,category) VALUES(1,'Flat','5K')")
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,distance_m,altitude_m)
            VALUES(1,?,'t',?,?,10)""", [(0,0,3),(1,1,6),(2,2,9)])
        self.assertEqual(dashboard._race_profile(self.db,1), [(3,10),(9,10)])

    def test_race_elevation_groups_watch_laps_and_keeps_partial(self):
        self.db.executemany("""INSERT INTO activity_laps
            (activity_id,lap_number,start_utc,distance_m,fields_json) VALUES(1,?,'t',?,?)""",
            [(1,500,'{"total_ascent":23,"total_descent":0}'),
             (2,500,'{"total_ascent":7,"total_descent":2}'),
             (3,55,'{"total_ascent":0,"total_descent":4}')])
        parts = [dict(distance_m=1000),dict(distance_m=52)]
        source = dashboard._split_elevation(self.db,dict(activity_id=1),parts)
        self.assertEqual(source, "laps")
        self.assertEqual([(p["ascent_m"],p["descent_m"]) for p in parts], [(30,2),(0,4)])

    def test_race_elevation_estimate_respects_totals_and_trim(self):
        self.db.execute("""INSERT INTO races(activity_id,name,category,race_start_s,race_end_s)
                        VALUES(1,'Hill','5K',100,140)""")
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,altitude_m) VALUES(1,?,'t',?,?)""",
            [(0,0,900)]+[(i+1,100+i,20-abs(i-20)) for i in range(41)])
        parts = [dict(distance_m=1000,cumulative_s=20),dict(distance_m=1000,cumulative_s=40)]
        race = dict(activity_id=1,ascent_m=17,descent_m=15)
        self.assertEqual(dashboard._split_elevation(self.db,race,parts),"estimated")
        self.assertEqual([(p["ascent_m"],p["descent_m"]) for p in parts],[(17,0),(0,15)])

    def test_picker_and_sample_alignment(self):
        self.db.execute("UPDATE activities SET title='6x6min'")
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,speed_mps,hr_bpm,cadence_spm,distance_m)
            VALUES(1,?,'t',?,?,150,174,430)""", [(i,t,v) for i,(t,v) in enumerate(
                [(0,3),(10,4),(12,0),(15,5),(16,4),(18,4)])])
        self.db.execute("UPDATE workouts SET status='ambiguous'")
        item, = dashboard.workouts(self.db,self.bounds)
        self.assertEqual(item['title'], '6x6min')
        self.assertNotIn('description',item)
        self.assertFalse(dashboard.workouts(self.db, ('2026-12-11','2026-12-12')))
        self.assertEqual(len(dashboard.trace(self.db,1)['samples']),6)
        self.assertIsNone(dashboard.trace(self.db,2))
        self.db.executemany("""INSERT INTO workout_intervals
            (activity_id,rep,start_utc,duration_s,reported_pace_s_km) VALUES(1,?,?,2,233)""",
            [(1,'2026-12-10T10:00:10Z'),(2,'2026-12-10T10:00:16Z')])
        trace = dashboard.trace(self.db,1)
        self.assertTrue(trace['aligned'])
        self.assertEqual([r[0] for r in trace['samples']], [0,2,5,6])
        self.assertEqual([r[2] for r in trace['samples']], [250,None,200,250])
        self.assertEqual([r[5] for r in trace['samples']], [1,-1,-1,2])
        self.db.execute("UPDATE activities SET environment='treadmill'")
        self.assertEqual([r[2] for r in dashboard.trace(self.db,1)['samples']], [233,None,200,233])

    def test_picker_keeps_all_runs_without_samples(self):
        for title, category in [('4x1000m rolig + 6x1000m hardt', 'intervals'),
                                ('Easy', 'easy'), (None, 'unclassified')]:
            self.db.execute("UPDATE activities SET title=?", (title,))
            self.db.execute("UPDATE workouts SET category=?", (category,))
            item, = dashboard.workouts(self.db, self.bounds)
            self.assertEqual(item['title'], title)
        self.db.execute("DELETE FROM workouts")
        self.assertEqual(len(dashboard.workouts(self.db, self.bounds)), 1)

    def test_session_includes_entire_stream_and_separate_treadmill_pace(self):
        self.assertIsNone(dashboard.session(self.db, 2))
        self.assertEqual(dashboard.session(self.db, 1)["samples"], [])
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,hr_bpm,speed_mps,cadence_spm,temperature_c)
            VALUES(1,?,'t',?,150,4,174,0)""", [(i,i) for i in range(5)])
        self.db.execute("""INSERT INTO workout_intervals
            (activity_id,rep,start_utc,duration_s,reported_pace_s_km)
            VALUES(1,1,'2026-12-10T10:00:01Z',2,233)""")
        outdoor = dashboard.session(self.db, 1)
        self.assertEqual(outdoor["first_rep_s"], 1)
        self.assertEqual(outdoor["reported"], [])
        self.assertEqual(outdoor["zones"], {})
        self.db.execute("UPDATE activities SET environment='treadmill'")
        result = dashboard.session(self.db, 1)
        self.assertEqual(result["reported"], [(1,3,233)])
        self.assertEqual(result["samples"], [(i,150,4,174,0) for i in range(5)])
        self.assertEqual(result["duration"], 4)
        self.assertEqual(result["description"], "private notes")

    def test_first_rep_does_not_depend_on_reported_pace(self):
        self.db.execute("UPDATE activities SET environment='treadmill',elapsed_s=600")
        self.assertIsNone(dashboard.session(self.db, 1)["first_rep_s"])
        self.db.executemany("""INSERT INTO workout_intervals
            (activity_id,rep,start_utc,duration_s,reported_pace_s_km) VALUES(1,?,?,120,?)""",
            [(1,'2026-12-10T10:00:00Z',None),(2,'2026-12-10T10:03:00Z',230)])
        result = dashboard.session(self.db, 1)
        self.assertEqual(result["first_rep_s"], 0)
        self.assertEqual(result["reported"], [(180,300,230)])

    def test_session_details_without_samples(self):
        self.db.execute("UPDATE activities SET rpe_raw=20, feel_raw=0")
        self.db.execute("INSERT INTO zone_definitions VALUES(1,'t','RUNNING',50,120,140,150,165,185)")
        self.db.execute("INSERT INTO zone_coverage VALUES(1,1,1,1,0,0,0)")
        self.db.executemany("INSERT INTO activity_zones VALUES(1,?,?,0)",
                            [('I1',0),('I2',120.5),('Unknown',3)])
        result = dashboard.session(self.db, 1)
        self.assertTrue(result["assumed"])
        self.assertEqual(result["zones"], {"I1":0,"I2":120.5,"Unknown":3})
        self.assertEqual((result["rpe_raw"],result["feel_raw"]), (20,0))
        self.assertEqual(result["samples"], [])

    def test_session_temperature_uses_valid_samples_and_surface(self):
        self.assertIsNone(dashboard.session(self.db, 1)["temperature_label"])
        self.db.executemany("""INSERT INTO activity_samples
            (activity_id,sequence,timestamp_utc,elapsed_s,temperature_c)
            VALUES(1,?,'t',?,?)""", [(i,i,t) for i,t in enumerate([0, None, 30, 30])])
        result = dashboard.session(self.db, 1)
        self.assertEqual(result["avg_temperature_c"], 20)
        self.assertEqual(result["temperature_label"], "Warm")
        self.db.execute("UPDATE activities SET environment='treadmill'")
        self.assertEqual(dashboard.session(self.db, 1)["temperature_label"], "Cool")

    def test_temperature_bands(self):
        labels = ['Very cool', 'Cool', 'Moderate', 'Warm', 'Very warm', 'Hot']
        for surface, bounds in [('treadmill', [18,21,23,25,27]), ('outdoors', [14,17,20,23,26])]:
            for i, limit in enumerate(bounds):
                self.assertEqual(dashboard._temperature_label(surface, limit-0.1), labels[i])
                self.assertEqual(dashboard._temperature_label(surface, limit), labels[i+1])
        self.assertIsNone(dashboard._temperature_label('outdoors', None))
        self.assertIsNone(dashboard._temperature_label('unknown', 20))

    def test_lap_comparison(self):
        self.db.executemany("""INSERT INTO activity_laps
            (activity_id,lap_number,start_utc,avg_hr,timer_s,distance_m,avg_cadence_spm)
            VALUES(1,?,'t',?,?,?,175)""",
            [(1,120,300,1000),(2,151,120,500),(3,None,60,0),(4,155,110,500),(5,123,200,600)])
        self.db.execute("UPDATE activity_laps SET max_hr=169")
        self.assertEqual(dashboard.lap_comparison(self.db,1)['points'][0]['max_hr'],169)
        self.db.executemany("""INSERT INTO workout_intervals
            (activity_id,rep,lap_number,reported_pace_s_km,mean_hr,max_hr) VALUES(1,?,?,230,160,?)""",
            [(1,2,162),(2,4,165)])
        self.db.execute("UPDATE activities SET rpe_raw=20, feel_raw=75")
        self.db.executemany("""INSERT INTO lactate_measurements(activity_id,rep,mmol_l,status)
                            VALUES(1,?,?,?)""", [(1,1.4,'linked'), (2,1.5,'conflict'), (2,1.6,'conflict')])
        self.db.execute("""UPDATE activity_laps SET fields_json='{"avg_temperature":20}'
                           WHERE lap_number=2""")
        result = dashboard.lap_comparison(self.db,1)
        self.assertEqual(result['description'], 'private notes')
        self.assertEqual((result['rpe_raw'], result['feel_raw']), (20,75))
        points = result['points']
        self.assertEqual([p['temperature_label'] for p in points], ['Warm', None])
        self.assertEqual([p['lactate'] for p in points], [1.4,None])
        self.assertEqual([p['lap'] for p in points], [1,2])
        self.assertEqual([p['hr'] for p in points], [160,160])
        self.db.execute('UPDATE workout_intervals SET mean_hr=NULL WHERE rep=2')
        self.assertIsNone(dashboard.lap_comparison(self.db,1)['points'][1]['hr'])
        self.assertEqual([p['max_hr'] for p in points], [162,165])
        self.assertEqual([p['pace'] for p in points], [240,220])
        self.assertEqual([p['rep'] for p in points], [1,2])
        self.db.execute("UPDATE activities SET environment='treadmill'")
        self.assertEqual(dashboard.lap_comparison(self.db,1)['points'][0]['pace'],230)
        self.assertEqual(dashboard.lap_comparison(self.db,1)['points'][0]['temperature_label'], 'Cool')
        self.assertIsNone(dashboard.lap_comparison(self.db,2))

    def test_comparison_uses_reference_cadence_only_for_work_reps(self):
        self.db.execute("""INSERT INTO activity_laps
            (activity_id,lap_number,start_utc,avg_cadence_spm,avg_speed_mps)
            VALUES(1,1,'t',175,4)""")
        def point():
            return dashboard.lap_comparison(self.db, 1)["points"][0]

        self.assertEqual(point()["cad"], 175)
        self.assertEqual(point()["pace"], 250)
        self.db.execute("""INSERT INTO workout_intervals
            (activity_id,rep,lap_number,mean_cadence_spm,mean_fit_cadence_spm)
            VALUES(1,1,1,178.25,179.1)""")
        self.assertEqual(point()["cad"], 178.25)
        self.assertIsNone(point()["hr"])
        self.db.execute("UPDATE workout_intervals SET mean_cadence_spm=NULL,mean_hr=150")
        self.assertIsNone(point()["cad"])
        self.assertEqual(point()["hr"], 150)

    def test_unparsed_recovery(self):
        self.db.executemany("""INSERT INTO activity_laps
            (activity_id,lap_number,start_utc,elapsed_s,avg_speed_mps,intensity)
            VALUES(1,?,'t',?,?,?)""", [(1,180,4,'interval'),(2,60,2,'interval'),
            (3,180,4,'interval'),(4,45,4,'interval'),(5,180,4,'interval'),(6,60,2,'rest')])
        points = dashboard.lap_comparison(self.db,1)['points']
        self.assertEqual([p['lap'] for p in points], [1,2,3,4])
