"""Local dashboard projections. Keep raw files and GPS coordinates out of the UI."""
import re
import sqlite3
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from statistics import fmean
from math import asinh, ceil, floor, hypot, log2, pi, radians, tan

from .config import settings
from .races import splits as kilometre_splits


def form(db, bounds):
    efforts = defaultdict(list)
    for row in db.execute("""
        SELECT i.activity_id, i.rep, i.block, i.effective_pace_s_km AS pace,
               i.recorded_pace_s_km, i.duration_s, i.mean_hr AS hr, i.max_hr,
               i.mean_cadence_spm AS cadence, a.environment,
               json_extract(lap.fields_json, '$.avg_temperature') AS temperature,
               i.recovery_s, i.nominal_recovery_s, i.recovery_deviation,
               (SELECT l.mmol_l FROM lactate_measurements l
                WHERE l.activity_id=i.activity_id AND l.rep=i.rep AND l.status='linked') AS lactate
        FROM workout_intervals i JOIN activities a ON a.activity_id=i.activity_id
        LEFT JOIN activity_laps lap ON lap.activity_id=i.activity_id AND lap.lap_number=i.lap_number
        WHERE a.local_date BETWEEN ? AND ? ORDER BY i.activity_id,i.rep
    """, bounds):
        point = dict(row)
        point["temperature_label"] = _temperature_label(point.pop("environment"), point.pop("temperature"))
        efforts[row["activity_id"]].append(point)
    sessions = []
    for row in db.execute("""
        SELECT a.activity_id,a.local_date AS day,a.start_utc,a.timezone,a.title,
               a.environment,a.feel_raw,a.rpe_raw,
               w.family,w.incline_pct,w.reported_recovery_s,w.typical_recovery_s,w.flags,
               f.basis,f.work_length
        FROM activities a JOIN workouts w USING(activity_id) JOIN workout_families f USING(family)
        WHERE a.local_date BETWEEN ? AND ? AND w.status IN ('verified','inferred')
        ORDER BY a.start_utc, a.activity_id
    """, bounds):
        session = dict(row)
        start = datetime.fromisoformat(session.pop("start_utc"))
        zone_name = session.pop("timezone")
        try:
            zone = ZoneInfo(zone_name) if zone_name else settings.timezone
        except (ValueError, ZoneInfoNotFoundError):
            zone = settings.timezone
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        sessions.append(dict(session, local_time=start.astimezone(zone).strftime("%H:%M"),
                             points=efforts[row["activity_id"]]))
    return sessions


def _split_elevation(db, race, rows, *, race_window=True):
    """Prefer whole FIT laps. Estimate only when laps cross kilometre boundaries."""
    if not rows:
        return None
    aid = race["activity_id"]
    laps = db.execute("""
        SELECT distance_m, json_extract(fields_json,'$.total_ascent'),
               json_extract(fields_json,'$.total_descent')
        FROM activity_laps WHERE activity_id=? ORDER BY lap_number
    """, (aid,)).fetchall()
    # A corrected race start can move the watch lap boundaries by up to 10 m.
    if laps and all(all(v is not None for v in lap) for lap in laps):
        groups = []
        distance = target = 0
        index = 0
        for row in rows:
            target += row["distance_m"]
            begin = index
            while index < len(laps) and distance < target - .01:
                if index > begin and abs(distance-target) <= 10 and distance+laps[index][0] > target+10:
                    break
                distance += laps[index][0]
                index += 1
            if begin == index or abs(distance-target) > 10:
                break
            group = laps[begin:index]
            groups.append((sum(l[1] for l in group), sum(l[2] for l in group)))
        if len(groups) == len(rows):
            for row, (up, down) in zip(rows, groups):
                row.update(ascent_m=up, descent_m=down)
            return "laps"

    samples = db.execute("""
        SELECT elapsed_s-coalesce(race_start_s,0), altitude_m
        FROM activity_samples s LEFT JOIN races r ON r.activity_id=s.activity_id AND ?
        WHERE s.activity_id=? AND (race_start_s IS NULL OR elapsed_s BETWEEN race_start_s AND race_end_s)
        ORDER BY sequence
    """, (race_window, aid)).fetchall()
    if len(samples) < 2 or any(h is None for _, h in samples):
        return None
    # Smooth short watch fluctuations, then apportion each direction independently.
    profile = [(t, fmean(r[1] for r in samples[max(0,i-5):i+6]))
               for i,(t,_) in enumerate(samples)]
    weights = [[0.,0.] for _ in rows]
    index = 0
    for (t,h),(end,height) in zip(profile,profile[1:]):
        if end <= t:
            continue
        rate = abs(height-h)/(end-t)
        while index < len(rows) and t < end:
            boundary = rows[index]["cumulative_s"]
            if t >= boundary:
                index += 1
                continue
            stop = min(boundary,end)
            weights[index][int(height<h)] += rate*(stop-t)
            t = stop
    for j, field in enumerate(("ascent_m","descent_m")):
        total = race[field]
        scale = sum(w[j] for w in weights)
        if total is None or (total and not scale):
            continue
        # Round cumulative metres so displayed splits add up to the watch total.
        cumulative = previous = 0
        for row, weight in zip(rows, weights):
            cumulative += weight[j]
            metres = round(total*cumulative/scale) if scale else 0
            row[field] = metres-previous
            previous = metres
    return "estimated" if any(k in rows[0] for k in ("ascent_m","descent_m")) else None


def _race_profile(db, aid, *, race_window=True):
    """Return distance and watch altitude only, on the race split distance axis."""
    records = db.execute("""
        SELECT s.distance_m,s.altitude_m,r.race_start_s
        FROM activity_samples s LEFT JOIN races r ON r.activity_id=s.activity_id AND ?
        WHERE s.activity_id=? AND (r.race_start_s IS NULL
              OR s.elapsed_s BETWEEN r.race_start_s AND r.race_end_s)
        ORDER BY s.sequence
    """, (race_window, aid))
    baseline = None
    points = []
    for distance, altitude, start in records:
        if distance is None:
            continue
        if baseline is None:
            baseline = distance if start else 0
        metres = round(distance-baseline, 2)
        if metres < 0 or (points and metres < points[-1][0]):
            continue
        height = round(altitude, 1) if altitude is not None else None
        if points and metres == points[-1][0]:
            points[-1] = (metres, height)
        elif len(points) >= 2 and points[-1][1] == points[-2][1] == height:
            # Only the ends of a level section are needed to draw it.
            points[-1] = (metres, height)
        else:
            points.append((metres, height))
    return points if sum(h is not None for _, h in points) >= 2 else []


# Some sessions have explicit recovery or repeat notation but no parsed work laps.
_INTERVAL_TITLE = re.compile(r"\bintervall?(?:s|er|økt)?\b|\b\d+\s*[x×]\s*(?:ng\b|\d)", re.I)
_RECOVERY = re.compile(r"\bp\s*\d{1,3}(?:/\d{1,3})*\s*s\b", re.I)


def _long_run_rows(db, condition, params, *, include_trend_fields=False):
    rows = db.execute(f"""
        SELECT a.activity_id,a.title,a.local_date AS day,a.description,a.distance_m,a.timer_s,a.environment
        FROM activities a LEFT JOIN workouts w USING(activity_id)
        WHERE a.distance_m > ? AND {condition}
          AND coalesce(w.category,'') NOT IN ('intervals','reference')
          AND coalesce(w.completed_reps,0)=0
        ORDER BY a.local_date DESC,a.start_utc DESC
    """, (settings.long_run_km * 1000, *params))
    for row in rows:
        title = row["title"] or ""
        if _INTERVAL_TITLE.search(title) or _RECOVERY.search(title + " " + (row["description"] or "")):
            continue
        run = dict(row, title=title or "Untitled run")
        if not include_trend_fields:
            del run["timer_s"], run["environment"]
        yield run


def long_runs(db, bounds):
    return list(_long_run_rows(db, "a.local_date BETWEEN ? AND ?", bounds))


def _drift_sections(samples, length):
    if not length or length <= 2000:
        return []
    step = (length - 2000) / 3
    bounds = [2000, 2000 + step, 2000 + 2 * step, length]
    totals = [[0.0, 0.0, 0.0] for _ in range(3)]
    previous = None
    for distance, time, hr in samples:
        if distance is None or time is None:
            continue
        if previous is not None:
            start, start_time, start_hr = previous
            dt, span = time - start_time, distance - start
            if 0 < dt <= 10 and 0 < span <= 12 * dt and hr and start_hr and min(hr, start_hr) > 0:
                for i, (lower, upper) in enumerate(zip(bounds, bounds[1:])):
                    left, right = max(start, lower), min(distance, upper)
                    if left >= right:
                        continue
                    seconds = dt * (right - left) / span
                    pulse = start_hr + (hr - start_hr) * ((left + right) / 2 - start) / span
                    totals[i][0] += right - left
                    totals[i][1] += seconds
                    totals[i][2] += seconds * pulse
        previous = (distance, time, hr)
    efficiency = [metres / pulse if metres >= .9 * step else None for metres, _, pulse in totals]
    reference = efficiency[0]
    return [
        dict(pace=1000 * seconds / metres if metres else None,
             hr=pulse / seconds if seconds else None,
             drift=1 - value / reference if reference and value else None)
        for (metres, seconds, pulse), value in zip(totals, efficiency)
    ]


def long_run_drift_trend(db, bounds):
    runs = _long_run_rows(db, "a.local_date BETWEEN ? AND ?", bounds, include_trend_fields=True)
    result = []
    for run in runs:
        if run["environment"] == "treadmill":
            continue
        if not run["timer_s"] or run["timer_s"] <= 0:
            continue
        samples = db.execute("""
            SELECT distance_m,elapsed_s,hr_bpm,temperature_c FROM activity_samples
            WHERE activity_id=? ORDER BY sequence
        """, (run["activity_id"],)).fetchall()
        length = max((r["distance_m"] for r in samples if r["distance_m"] is not None), default=0)
        sections = _drift_sections((r[:3] for r in samples), length)
        if not sections or any(section["drift"] is None for section in sections):
            continue
        _, label = _workout_temperature(run["environment"], (r["temperature_c"] for r in samples))
        result.append(dict(temperature_label=label, day=run["day"], pace=1000 * run["timer_s"] / run["distance_m"],
                           middle=sections[1]["drift"], final=sections[2]["drift"],
                           section_hr=[section["hr"] for section in sections],
                           section_pace=[section["pace"] for section in sections]))
    return result


def _map_tiles(cx, cy, scale):
    """Visible Web Mercator tiles only. Scale is world width per SVG unit."""
    zoom = min(19, max(0, ceil(-log2(256 * scale))))
    count = 2 ** zoom
    size = 1 / (count * scale)
    left, top = cx * count - 240 / size, cy * count - 110 / size
    tiles = []
    for x in range(floor(left), ceil(left + 480 / size)):
        for y in range(max(0, floor(top)), min(count, ceil(top + 220 / size))):
            tiles.append(dict(key=f"{zoom}/{x % count}/{y}",
                              x=(x-left)*size, y=(y-top)*size))
    return dict(size=size, tiles=tiles, url=settings.tile_url)


def race_route(db, aid):
    if not db.execute("SELECT 1 FROM races WHERE activity_id=?", (aid,)).fetchone():
        return None
    return {"route": _route_map(db, aid, race_window=True)}


def _route_map(db, aid, *, race_window=False):
    """Project locally to a north-up 480 x 220 canvas without returning GPS coordinates."""
    rows = db.execute("""
        SELECT s.latitude_deg,s.longitude_deg,s.distance_m,s.elapsed_s,r.race_start_s
        FROM activity_samples s LEFT JOIN races r ON r.activity_id=s.activity_id AND ?
        WHERE s.activity_id=? AND (r.race_start_s IS NULL
              OR s.elapsed_s BETWEEN r.race_start_s AND r.race_end_s)
        ORDER BY s.sequence
    """, (race_window, aid))
    baseline = None
    tracks = []
    segment = []
    last = None
    for lat, lon, distance, elapsed, start in rows:
        # Match the elevation profile even when GPS starts after the timer.
        if distance is not None:
            if baseline is None:
                baseline = distance if start else 0
            distance = round(distance-baseline, 2)
        if (lat is None or lon is None or not -85.05112878 <= lat <= 85.05112878 or
                not -180 <= lon <= 180 or (lat == 0 and lon == 0)):
            continue
        if last is None:
            origin_lon = lon
        if last is None or elapsed - last > 60:
            segment = []
            tracks.append(segment)
        last = elapsed
        # Unwrap near the date line so a crossing stays on adjacent tiles.
        x = (origin_lon + (lon-origin_lon+180) % 360) / 360
        y = (1 - asinh(tan(radians(lat))) / pi) / 2
        segment.append((x, y, distance))
    points = [p for track in tracks for p in track]
    if len(points) < 2:
        return None
    xs, ys, _ = zip(*points)
    width, height = max(xs)-min(xs), max(ys)-min(ys)
    scale = max(width/440, height/180)
    if not scale:
        return None
    cx, cy = min(xs)+width/2, min(ys)+height/2
    paths, markers = [], []
    target = 1000
    for track in tracks:
        path = []
        for x, y, distance in track:
            point = [round(240+(x-cx)/scale, 2), round(110+(y-cy)/scale, 2), distance]
            if not path or hypot(point[0]-path[-1][0], point[1]-path[-1][1]) >= 0.12:
                path.append(point)
            if distance is not None and distance >= target:
                markers.append([*point[:2], int(distance)//1000])
                target = (int(distance)//1000+1)*1000
        if path[-1] != point:
            path.append(point)
        if len(path) > 1:
            paths.append(path)
    return dict(paths=paths, markers=markers, background=_map_tiles(cx, cy, scale)) if paths else None


def long_run(db, aid):
    db.row_factory = sqlite3.Row
    if next(_long_run_rows(db, "a.activity_id=?", (aid,)), None) is None:
        return None
    run = db.execute("""
        SELECT activity_id,local_date AS day,distance_m,elapsed_s,timer_s,
               avg_hr,max_hr,avg_cadence_spm,ascent_m,descent_m,environment
        FROM activities WHERE activity_id=?
    """, (aid,)).fetchone()
    samples = db.execute("""
        SELECT distance_m,elapsed_s,hr_bpm,cadence_spm,temperature_c FROM activity_samples
        WHERE activity_id=? ORDER BY sequence
    """, (aid,)).fetchall()
    _, label = _workout_temperature(run["environment"], (r["temperature_c"] for r in samples))
    parts = kilometre_splits(aid, map(dict, samples))
    source = _split_elevation(db, run, parts, race_window=False)
    profile = _race_profile(db, aid, race_window=False)
    drift_samples = [(r["distance_m"], r["elapsed_s"], r["hr_bpm"]) for r in samples]
    length = max((d for d, _, _ in drift_samples if d is not None), default=0)
    return dict(run, temperature_label=label, splits=parts, elevation_source=source, route=_route_map(db, aid),
                profile=profile, drift_samples=drift_samples, drift_sections=_drift_sections(drift_samples, length))


def race_bests(db):
    """First occurrence of the fastest official time in each imported category."""
    return {category: dict(name=name, day=day, seconds=seconds, distance_m=metres)
            for category, name, day, seconds, metres in db.execute("""
        SELECT category,name,local_date,official_time_s,official_distance_m FROM (
            SELECT r.category,r.name,a.local_date,r.official_time_s,r.official_distance_m,
                   row_number() OVER (PARTITION BY r.category
                       ORDER BY r.official_time_s,a.start_utc,r.activity_id) AS place
            FROM races r JOIN activities a USING(activity_id)
            WHERE r.official_time_s > 0
        ) WHERE place=1
    """)}


def races(db, bounds):
    splits = defaultdict(list)
    for row in db.execute("""
        SELECT s.activity_id,split_number,s.distance_m,split_s,cumulative_s,mean_hr,s.max_hr,mean_cadence_spm
        FROM race_splits s JOIN activities a USING(activity_id)
        WHERE a.local_date BETWEEN ? AND ? ORDER BY s.activity_id, split_number
    """, bounds):
        splits[row["activity_id"]].append(dict(row))
    results = []
    for row in db.execute("""
        SELECT r.activity_id,r.name,r.category,r.official_distance_m,r.official_time_s,
               a.ascent_m,a.descent_m,r.recorded_time_s,r.result_source,r.official_pace_s_km,a.local_date AS day,
               CASE WHEN r.race_start_s IS NULL THEN a.avg_hr ELSE (
                   SELECT avg(hr_bpm) FROM activity_samples
                   WHERE activity_id=r.activity_id AND elapsed_s BETWEEN r.race_start_s AND r.race_end_s
               ) END AS avg_hr,
               CASE WHEN r.race_start_s IS NULL THEN a.distance_m ELSE (
                   SELECT sum(distance_m) FROM race_splits WHERE activity_id=r.activity_id
               ) END AS distance_m
        FROM races r JOIN activities a USING(activity_id)
        WHERE a.local_date BETWEEN ? AND ? ORDER BY a.start_utc DESC
    """, bounds):
        parts = splits[row["activity_id"]]
        source = _split_elevation(db, row, parts)
        results.append(dict(row, splits=parts, elevation_source=source,
                            profile=_race_profile(db, row["activity_id"])))
    return results


def workouts(db, bounds):
    """List individual runs without requiring a recognized interval structure."""
    return [dict(row) for row in db.execute("""
        SELECT a.activity_id AS id, a.local_date AS day, a.title, a.environment,
               a.elapsed_s, a.processing_id
        FROM activities a
        WHERE a.local_date BETWEEN ? AND ?
        ORDER BY a.local_date DESC, a.start_utc DESC, a.activity_id DESC
    """, bounds)]


def _reported_pace(environment, pace):
    """Only treadmill workouts can override recorded pace."""
    return pace if environment == "treadmill" and pace and pace > 0 else None


def trace(db, aid):
    """Elapsed FIT samples and rep boundaries only. No interpolation or averaging."""
    activity = db.execute("SELECT start_utc,environment FROM activities WHERE activity_id=?", (aid,)).fetchone()
    if not activity:
        return None
    start = datetime.fromisoformat(activity[0])
    reps = []
    for rep, timestamp, duration, pace in db.execute("""
        SELECT rep,start_utc,duration_s,reported_pace_s_km FROM workout_intervals
        WHERE activity_id=? ORDER BY rep
    """, (aid,)):
        if not timestamp or not duration:
            continue
        offset = (datetime.fromisoformat(timestamp)-start).total_seconds()
        reps.append(dict(rep=rep, start=offset, end=offset+duration,
                         pace=_reported_pace(activity[1], pace)))
    origin = reps[0]['start'] if reps else 0
    stop = reps[-1]['end'] if reps else None
    samples = []
    index = 0
    for t, hr, speed, cadence, metres in db.execute("""
        SELECT elapsed_s,hr_bpm,speed_mps,cadence_spm,distance_m FROM activity_samples
        WHERE activity_id=? AND elapsed_s>=? ORDER BY elapsed_s,sequence
    """, (aid, origin)):
        if stop is not None and t >= stop:
            break
        while index < len(reps) and t >= reps[index]['end']:
            index += 1
        # Positive rep numbers indicate work, negative numbers the following recovery.
        phase = reported = None
        if index < len(reps):
            if t >= reps[index]['start']:
                phase, reported = reps[index]['rep'], reps[index]['pace']
            elif index:
                phase = -reps[index-1]['rep']
        pace = reported or (round(1000 / speed) if speed and speed > 0 else None)
        samples.append((round(t-origin), hr, pace, cadence, metres, phase, bool(reported)))
    return dict(aligned=bool(reps), samples=samples)


def _is_recovery(laps, index):
    """For unparsed recordings, require a short, slower lap between two efforts."""
    if not 0 < index < len(laps) - 1:
        return False
    before, current, after = laps[index-1:index+2]
    seconds = current["elapsed_s"]
    if not seconds or seconds > 180:
        return False
    for neighbor in (before, after):
        if not neighbor["elapsed_s"] or seconds > neighbor["elapsed_s"] * .6:
            return False
        if current["avg_speed_mps"] is None or not neighbor["avg_speed_mps"]:
            return False
        if current["avg_speed_mps"] > neighbor["avg_speed_mps"] * .85:
            return False
    return True


_TEMP_THRESHOLDS = {
    "treadmill": (18, 21, 23, 25, 27),
    "outdoors": (14, 17, 20, 23, 26),
}
_TEMP_LABELS = ("Very cool", "Cool", "Moderate", "Warm", "Very warm", "Hot")


def _workout_temperature(environment, readings):
    valid = [value for value in readings if value is not None]
    average = fmean(valid) if valid else None
    return average, _temperature_label(environment, average)


def _temperature_label(environment, temperature):
    thresholds = _TEMP_THRESHOLDS.get(environment)
    if thresholds is None or type(temperature) not in (int, float):
        return None
    return _TEMP_LABELS[bisect_right(thresholds, temperature)]


def _lap_pace(lap):
    """Recorded seconds/km, preferring the lap timer over watch speed."""
    metres, timer = lap["distance_m"], lap["timer_s"]
    if metres and metres > 0 and timer and timer > 0:
        return 1000 * timer / metres
    speed = lap["avg_speed_mps"]
    return 1000 / speed if speed and speed > 0 else None


def lap_comparison(db, aid):
    """Use the same work window for HR and cadence, or whole unparsed laps."""
    cursor = db.cursor()
    cursor.row_factory = sqlite3.Row
    activity = cursor.execute("""
        SELECT environment,description,rpe_raw,feel_raw FROM activities WHERE activity_id=?
    """, (aid,)).fetchone()
    if activity is None:
        return None
    environment = activity["environment"]
    reps = {row["lap_number"]: row for row in cursor.execute("""
        SELECT lap_number,rep,reported_pace_s_km,max_hr,mean_hr,mean_cadence_spm
        FROM workout_intervals WHERE activity_id=? AND lap_number IS NOT NULL
    """, (aid,))}
    lactate = dict(cursor.execute("""
        SELECT rep,mmol_l FROM lactate_measurements
        WHERE activity_id=? AND status='linked' AND rep IS NOT NULL
    """, (aid,)))
    laps = cursor.execute("""
        SELECT lap_number,avg_hr,avg_speed_mps,avg_cadence_spm,distance_m,timer_s,elapsed_s,intensity,max_hr,
               json_extract(fields_json, '$.avg_temperature') AS temperature
        FROM activity_laps WHERE activity_id=? ORDER BY lap_number
    """, (aid,)).fetchall()
    points = []
    for index, lap in enumerate(laps):
        if lap["intensity"] in ("rest", "recovery"):
            continue
        effort = reps.get(lap["lap_number"])
        if reps and effort is None:
            continue
        if not reps and _is_recovery(laps, index):
            continue
        if effort is None:
            rep = reported = None
            hr, peak, cadence = lap["avg_hr"], lap["max_hr"], lap["avg_cadence_spm"]
        else:
            rep = effort["rep"]
            reported = _reported_pace(environment, effort["reported_pace_s_km"])
            hr, peak, cadence = effort["mean_hr"], effort["max_hr"], effort["mean_cadence_spm"]
        metres, timer = lap["distance_m"], lap["timer_s"]
        points.append(dict(
            lap=len(points)+1, rep=rep, hr=hr or None, max_hr=peak or None, cad=cadence,
            pace=reported or _lap_pace(lap), reported=bool(reported), lactate=lactate.get(rep),
            temperature_label=_temperature_label(environment, lap["temperature"]),
            km=metres/1000 if metres is not None else None,
            duration=timer if timer is not None else lap["elapsed_s"],
        ))
    return dict(aligned=bool(reps), points=points, description=activity["description"],
                rpe_raw=activity["rpe_raw"], feel_raw=activity["feel_raw"])


def session(db, aid):
    """Full elapsed FIT timeline. Do not include coordinates or raw fields."""
    activity = db.execute("""
        SELECT a.start_utc,a.environment,a.elapsed_s,a.timer_s,a.description,a.rpe_raw,a.feel_raw,c.assumed
        FROM activities a LEFT JOIN zone_coverage c USING(activity_id) WHERE a.activity_id=?
    """, (aid,)).fetchone()
    if activity is None:
        return None
    start, environment, elapsed, timer, description, rpe, feel, assumed = activity
    origin = datetime.fromisoformat(start)
    rows = db.execute("""
        SELECT elapsed_s,hr_bpm,speed_mps,cadence_spm,temperature_c FROM activity_samples
        WHERE activity_id=? ORDER BY sequence
    """, (aid,)).fetchall()
    duration = max(elapsed or 0, timer or 0, max((r[0] for r in rows), default=0))
    reported = []
    first_rep_s = None
    for rep, stamp, length, pace in db.execute("""
        SELECT rep,start_utc,duration_s,reported_pace_s_km FROM workout_intervals
        WHERE activity_id=? AND start_utc IS NOT NULL ORDER BY rep
    """, (aid,)):
        offset = (datetime.fromisoformat(stamp) - origin).total_seconds()
        if rep == 1 and 0 <= offset <= duration:
            first_rep_s = offset
        if _reported_pace(environment, pace) and length and length > 0:
            reported.append((offset, offset + length, pace))

    zones = dict(db.execute("""
        SELECT zone,duration_s FROM activity_zones WHERE activity_id=?
    """, (aid,)))
    average, label = _workout_temperature(environment, (row[4] for row in rows))
    return dict(avg_temperature_c=average, temperature_label=label,
                duration=duration, first_rep_s=first_rep_s, samples=[tuple(row) for row in rows],
                reported=reported, zones=zones, assumed=bool(assumed),
                description=description, rpe_raw=rpe, feel_raw=feel)
