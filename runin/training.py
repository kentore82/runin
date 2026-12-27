"""Allocate active timer intervals to Garmin zones and retain coverage differences."""
import json
from bisect import bisect_right
from datetime import date, datetime, timedelta

from runin.events import emit
from runin.normalize import utc

VERSION = 1
ZONES = ("Unknown", "I1", "I2", "I3", "I4", "I5")
MAX_GAP_S = 5


def definition(payload):
    options = {item.get("sport"): item for item in json.loads(payload)}
    config = options.get("RUNNING") or options.get("DEFAULT")
    if not config:
        raise ValueError("missing_running_zones")
    floors = [config[f"zone{i}Floor"] for i in range(1, 6)]
    if not all(isinstance(x, int) and x > 0 for x in floors) or sorted(set(floors)) != floors:
        raise ValueError("invalid_floors")
    return config["sport"], floors, config.get("maxHeartRateUsed")


def load_metrics(raw, db):
    for oid, observed, payload in raw.execute(
        "SELECT id,retrieved_at,payload FROM raw_objects WHERE object_type='hr_zones' ORDER BY id"
    ):
        sport, floors, maximum = definition(payload)
        db.execute("INSERT OR IGNORE INTO zone_definitions VALUES (?,?,?,?,?,?,?,?,?)",
                   (oid, observed, sport, *floors, maximum))
    # Different range requests can contain the same weigh-in. Later observations win.
    for oid, payload in raw.execute("SELECT id,payload FROM raw_objects WHERE object_type='weight' ORDER BY id"):
        for row in json.loads(payload):
            if not row.get("weight") or row["weight"] < 0:
                continue
            db.execute("""
                INSERT INTO weight_measurements VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(timestamp_utc) DO UPDATE SET
                    day=excluded.day, weight_kg=excluded.weight_kg, bmi=excluded.bmi,
                    body_fat_pct=excluded.body_fat_pct, body_water_pct=excluded.body_water_pct,
                    fields_json=excluded.fields_json, raw_id=excluded.raw_id
                WHERE excluded.raw_id > weight_measurements.raw_id
            """, (utc(row["timestampGMT"]), date.fromisoformat(row["calendarDate"]).isoformat(),
                  row["weight"]/1000, row.get("bmi"), row.get("bodyFat"), row.get("bodyWater"),
                  json.dumps(row), oid))


def active_windows(events, end):
    """Return disjoint timer windows, in seconds since activity start."""
    start = None if events and events[0][1] == "start" else 0
    windows = []
    for sec, kind in events:
        sec = max(0, min(end, sec))
        if kind == "start" and start is None:
            start = sec
        elif kind.startswith("stop") and start is not None:
            if sec > start:
                windows.append((start, sec))
            start = None
    if start is not None and end > start:
        windows.append((start, end))
    return windows


def timer_windows(db, aid, origin, elapsed, timer):
    events = [((datetime.fromisoformat(t)-origin).total_seconds(), kind) for t,kind in db.execute(
        "SELECT timestamp_utc,event_type FROM timer_events WHERE activity_id=? ORDER BY sequence", (aid,)
    )]
    return active_windows(events, max(elapsed or timer, timer, events[-1][0] if events else 0))


def allocate(samples, windows, floors, timer_s, distance_m):
    """Samples are (elapsed seconds, HR, cumulative Garmin metres) in recording order."""
    totals = {key: [0., 0.] for key in ZONES}
    remaining = timer_s
    window = 0
    previous = None
    for sec, hr, metres in samples:
        if previous is None:
            previous = sec, hr, metres
            continue
        t, bpm, last_m = previous
        if sec < t:
            continue
        previous = sec, hr, metres
        if sec == t:
            continue
        while window < len(windows) and windows[window][1] <= t:
            window += 1
        if window == len(windows):
            break
        i, active = window, 0.
        while i < len(windows) and windows[i][0] < sec:
            start, stop = windows[i]
            active += max(0, min(stop, sec) - max(start, t))
            i += 1
        if active <= 0:
            continue
        continuous = active == sec-t
        known = continuous and sec-t <= MAX_GAP_S and bpm and hr
        zone = ZONES[bisect_right(floors, bpm)] if known else "Unknown"
        duration = min(remaining, active)
        totals[zone][0] += duration
        remaining -= duration
        if continuous and last_m is not None and metres is not None and metres >= last_m:
            totals[zone][1] += metres-last_m
    totals["Unknown"][0] += remaining
    difference = None if distance_m is None else distance_m-sum(d for _, d in totals.values())
    # Float precision in summary metres differs slightly from FIT centimetres.
    if difference is not None and abs(difference) < .01:
        difference = 0.
    return totals, difference


def training(raw, db, force=False):
    with db:
        load_metrics(raw, db)
    configs = db.execute("SELECT * FROM zone_definitions ORDER BY observed_at,raw_id").fetchall()
    weights = db.execute("SELECT count(*) FROM weight_measurements").fetchone()[0]
    emit("metrics.ready", zone_versions=len(configs), weigh_ins=weights)
    if not configs:
        emit("zones.pending", reason="no_definitions")
        return
    observed = [datetime.fromisoformat(c[1]) for c in configs]
    count = assumed_count = discrepancies = 0
    for aid, start, timer, elapsed, distance, old_version in db.execute("""
        SELECT a.activity_id,start_utc,timer_s,elapsed_s,distance_m,c.version
        FROM activities a LEFT JOIN zone_coverage c USING(activity_id)
    """).fetchall():
        if old_version == VERSION and not force:
            continue
        if timer is None or timer < 0:
            emit("zones.pending", reason="missing_timer")
            continue
        origin = datetime.fromisoformat(start)
        index = bisect_right(observed, origin) - 1
        config = configs[max(0,index)]
        windows = timer_windows(db, aid, origin, elapsed, timer)
        samples = db.execute("""SELECT elapsed_s,hr_bpm,distance_m FROM activity_samples
                              WHERE activity_id=? ORDER BY sequence""", (aid,))
        totals, delta = allocate(samples, windows, config[3:8], timer, distance)
        clock_delta = timer - sum(b-a for a,b in windows)
        with db:
            db.execute("DELETE FROM zone_coverage WHERE activity_id=?", (aid,))
            db.execute("INSERT INTO zone_coverage VALUES (?,?,?,?,?,?,?)",
                       (aid,config[0],index<0,VERSION,None if delta is None else max(0,delta),
                        None if delta is None else max(0,-delta),clock_delta))
            db.executemany("INSERT INTO activity_zones VALUES (?,?,?,?)",
                           [(aid,k,*v) for k,v in totals.items()])
        count += 1
        assumed_count += index < 0
        discrepancies += delta != 0 or abs(clock_delta) > 1
    emit("zones.finish", calculated=count, assumed=assumed_count, discrepancies=discrepancies)


def annual_totals(db):
    """Group by Garmin local calendar year, independently of the weekly range."""
    # Sum activities separately so each distance and timer is counted once.
    years = {}
    for year, first, last, count, metres, seconds in db.execute("""
        SELECT substr(local_date,1,4), min(local_date), max(local_date), count(*),
               sum(distance_m), sum(timer_s)
        FROM activities GROUP BY 1 ORDER BY 1 DESC
    """):
        years[year] = dict(year=year, first=first, last=last, activities=count,
                           distance_m=metres, timer_s=seconds, zones={})
    for year, zone, seconds in db.execute("""
        SELECT substr(local_date,1,4), zone, sum(duration_s)
        FROM activities JOIN activity_zones USING(activity_id) GROUP BY 1,2
    """):
        years[year]["zones"][zone] = seconds
    return list(years.values())


def weeks(db, start, end):
    """Inclusive Garmin dates. Never multiply health data by the number of runs."""
    result = []
    while start <= end:
        last = min(end, start+timedelta(days=6-start.weekday()))
        bounds = start.isoformat(), last.isoformat()
        runs = db.execute("""
            SELECT count(*),sum(distance_m),sum(timer_s),count(c.activity_id),sum(c.assumed),
                   sum(unallocated_m),sum(overcount_m),count(*)-count(distance_m)
            FROM activities LEFT JOIN zone_coverage c USING(activity_id)
            WHERE local_date BETWEEN ? AND ?
        """, bounds).fetchone()
        readings = db.execute("""
            SELECT avg(resting_hr),avg(hrv_ms),avg(score),avg(duration_s),avg(stress_avg),
                   count(resting_hr),count(hrv_ms),count(score),count(duration_s),count(stress_avg)
            FROM daily_health LEFT JOIN sleep USING(day) WHERE day BETWEEN ? AND ?
        """, bounds).fetchone()
        keys = ["resting_hr","hrv_ms","sleep_score","sleep_s","stress"]
        zones = {zone: {"duration_s": seconds, "distance_m": metres} for zone, seconds, metres in db.execute("""
            SELECT zone,sum(duration_s),sum(z.distance_m) FROM activity_zones z JOIN activities USING(activity_id)
            WHERE local_date BETWEEN ? AND ? GROUP BY zone
        """, bounds)}
        for value in zones.values():
            value["time_pct"] = 100*value["duration_s"]/runs[2] if runs[2] else None
            value["distance_pct"] = 100*value["distance_m"]/runs[1] if runs[1] and not runs[7] else None
        result.append(dict(start=bounds[0], end=bounds[1], partial=(last-start).days<6,
                           activities=runs[0], distance_m=runs[1], timer_s=runs[2], zoned_runs=runs[3],
                           assumed_runs=runs[4] or 0, unallocated_m=runs[5], overcount_m=runs[6],
                           missing_distances=runs[7], zones=zones, averages=dict(zip(keys,readings[:5])),
                           valid_days=dict(zip(keys,readings[5:]))))
        start = last+timedelta(days=1)
    return result
