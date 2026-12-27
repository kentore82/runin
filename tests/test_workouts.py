import unittest
from datetime import datetime, timedelta, timezone

from runin.races import race_result, race_splits, splits
from runin.workouts import analyze, metrics, pace_list, reported, structure


def ts(sec):
    return (datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=sec)).isoformat()


def laps_for(durations):
    laps = []
    start = 0
    for i, duration in enumerate(durations):
        laps.append(dict(lap_number=i+1, start_utc=ts(start), elapsed_s=duration,
                         timer_s=duration, distance_m=duration*4))
        start += duration
    return laps


def point(sec, hr, cadence=175):
    return dict(timestamp_utc=ts(sec), hr_bpm=hr, cadence_spm=cadence)


class WorkoutTest(unittest.TestCase):
    def test_windows_and_boundaries(self):
        samples = [point(1,190), point(59,160), point(60,144,173), point(140,146,None),
                   point(240,None,174), point(241,130), point(300,100), point(301,110),
                   point(360,150), point(541,70)]
        first, last = metrics(samples, laps_for([240,60,240,300]), [0,2], 240, [60], False)
        self.assertEqual(first["mean_hr"],145)
        self.assertEqual(first["max_hr"],190)
        self.assertEqual(first["mean_cadence_spm"],173)
        self.assertEqual(first["mean_fit_cadence_spm"],173.5)
        self.assertEqual(first["min_recovery_hr"],100)
        self.assertEqual(last["mean_hr"],150)
        self.assertIsNone(last["min_recovery_hr"])

    def test_short_and_distance_windows(self):
        for seconds in (45,60,120,180,360,600):
            row, = metrics([point(1,110),point(seconds,150)], laps_for([seconds]),
                           [0], seconds, [], False)
            self.assertEqual(row["mean_hr"], 130 if seconds<=120 else 150)
        row, = metrics([point(1,110),point(60,150)],laps_for([210]),[0],None,[],False)
        self.assertEqual(row["mean_hr"],150)

    def test_shorthand(self):
        self.assertEqual(pace_list("I2/3 - 4:29,2x26,24,21 + 4:17,14,11,09 p60s"),
                         [269,266,266,264,261,257,254,251,249])
        self.assertEqual(pace_list("I2 - 2x4:37,2x33,30 + 26,23,18,15 p60s"),
                         [277,277,273,273,270,266,263,258,255])

    def test_lactate_conflicts(self):
        flags = set()
        paces, values = reported(1,"3:55,52 🩸1.4(1),1.7(2)\n2 | 3:52 | 146 | 155 | 175 | — | 1,8",2,flags)
        self.assertEqual(paces,[235,232])
        self.assertEqual([v["status"] for v in values],["linked","conflict","conflict"])
        self.assertIn("lactate_conflict", flags)

    def test_variants_and_grade(self):
        for count in (5,6,7):
            rows = {"activities":[dict(activity_id=1,title="6x6min 5%",environment="treadmill",
                                      description="p60s")],
                    "activity_laps":laps_for([900]+[360,60]*(count-1)+[360,300]),"activity_samples":[]}
            analyze(rows)
            w = rows["workouts"][0]
            self.assertEqual((w["family"],w["incline_pct"],w["completed_reps"]),("360s",5,count))
            self.assertEqual(w["status"],"verified" if count==6 else "inferred")
            self.assertIsNone(rows["workout_intervals"][0]["effective_pace_s_km"])

    def test_outdoors_and_recovery(self):
        rows = {"activities":[dict(activity_id=2,title="3×1000m",environment="outdoors",
                                  description="3:53,51,49 p60s")],
                "activity_laps":laps_for([250,70,250,71,250]),"activity_samples":[]}
        analyze(rows)
        reps = rows["workout_intervals"]
        self.assertEqual([r["recovery_deviation"] for r in reps],[False,True,None])
        self.assertEqual(reps[0]["effective_pace_s_km"],250)
        self.assertIsNone(rows["workouts"][0]["incline_pct"])

    def test_laps_can_identify_missing_caption(self):
        plan = structure("Running", "", laps_for([800,360,60,361,60,359,300]))
        self.assertEqual(plan, ("360s", "s", 360, None, [1,3,5]))

    def test_short_repeats_and_ambiguous_structure(self):
        self.assertEqual(structure("40×45/15", "", laps_for([45,15]*40))[0],"45s/15")
        self.assertEqual(structure("6x6min", "", laps_for([200,70,130]))[-1],[])


class RaceTest(unittest.TestCase):
    def test_official_result_and_categories(self):
        for distance,category,clock in [(5000,"5K","22:00"),(10000,"10K","46:00"),
                                        (21097.5,"half","1:42:00"), (42195,"marathon","3:45:00")]:
            a = dict(activity_id=42,title="Fjordløpet", description="Offisiell "+clock,
                     distance_m=distance+23, elapsed_s=3000)
            row = race_result(a)
            self.assertEqual(row["category"], category)
            self.assertEqual(row["recorded_time_s"], 3000)
            self.assertEqual(row["result_source"], "description")
            a.update(title="Race "+clock, description="")
            self.assertEqual(race_result(a)["result_source"],"caption")
            a.update(title="Race")
            self.assertEqual(race_result(a)["result_source"],"unofficial")
        self.assertIsNone(race_result(dict(title="Easy 5K", distance_m=5000)))

    def test_untagged_caption_and_warmup(self):
        a = dict(activity_id=42, title="Fjord 10K 34:12", timer_s=2054, distance_m=10025)
        self.assertEqual(race_result(a)["official_time_s"], 2052)
        a.update(title="Fjordmila", description="34:12 / 3:25 - PB")
        self.assertEqual(race_result(a)["official_time_s"], 2052)
        a.update(title="Fjordløpet - Oppvarming", description="")
        self.assertIsNone(race_result(a))
        a.update(title="Fjord 10K")
        self.assertIsNone(race_result(a))
        self.assertEqual(race_result(a, garmin_race=True)["result_source"], "unofficial")

    def test_interpolation_and_partial_split(self):
        samples = [dict(distance_m=d,elapsed_s=t,hr_bpm=h,cadence_spm=178)
                   for d,t,h in [(500,100,120),(999,199,140),(1001,201,150),(2000,400,160),(2097.5,419,165)]]
        rows = splits(1,samples)
        self.assertEqual([r["split_s"] for r in rows],[200,200,19])
        self.assertEqual([r["mean_hr"] for r in rows],[130,155,165])
        self.assertEqual([r["max_hr"] for r in rows],[140,160,165])
        self.assertEqual(rows[-1]["distance_m"],97.5)
        self.assertEqual(rows[-1]["mean_cadence_spm"],178)

    def test_peak_hr_at_crossing_and_missing_partial(self):
        rows = splits(1, [dict(distance_m=d,elapsed_s=t,hr_bpm=h)
                          for d,t,h in [(0,0,120),(1000,200,173),(1001,201,None)]])
        self.assertEqual([r["max_hr"] for r in rows], [173,None])

    def test_race_edges_and_internal_pause(self):
        race = dict(activity_id=1, official_distance_m=5000, official_time_s=1021)
        events = [dict(timestamp_utc=ts(t), event_type="start" if i%2==0 else "stop_all")
                  for i,t in enumerate([0,4,104,504,524,1124,1135,1138])]
        samples = [dict(elapsed_s=t,distance_m=d,hr_bpm=h,cadence_spm=h+10)
                   for t,d,h in [(0,0,90),(4,3,90),(104,3,150),(304,1003,160),
                                 (504,2003,160),(524,2003,160),(724,3003,160),
                                 (924,4003,160),(1124,5003,160),(1138,5006,90)]]
        result = race_splits(race,ts(0),samples,events)
        self.assertEqual([r["split_s"] for r in result],[200,200,220,200,200])
        self.assertEqual(result[0]["mean_hr"],155)
        self.assertEqual(result[0]["mean_cadence_spm"],165)
        self.assertEqual(race["recorded_time_s"],1020)
        self.assertEqual(race["official_time_s"],1021)
        self.assertEqual((race["race_start_s"],race["race_end_s"]),(104,1124))

    def test_preserve_real_running_and_incomplete_event_streams(self):
        samples = [dict(elapsed_s=t,distance_m=d) for t,d in [(0,0),(9,35),(30,35),(1030,5000)]]
        events = [dict(timestamp_utc=ts(t),event_type=kind)
                  for t,kind in [(0,"start"),(9,"stop"),(30,"start"),(1030,"stop")]]
        for stream in (events,events[:-1],[]):
            race = dict(activity_id=1, official_distance_m=5000)
            self.assertEqual(race_splits(race,ts(0),samples,stream),splits(1,samples))
            self.assertNotIn("race_start_s",race)
