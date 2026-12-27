"""Keep chip results separate from the recorded distance and clock."""
import re
from datetime import datetime
from statistics import fmean

DISTANCES = {"5K": 5000, "10K": 10000, "half": 21097.5, "marathon": 42195}
CLOCK = re.compile(r"(?<![\d:])(\d{1,3}):([0-5]\d)(?::([0-5]\d))?(?![\d:]|\s*/\s*(?:km|mi))", re.I)


def race_result(activity, garmin_race=False):
    title = activity.get("title") or ""
    note = activity.get("description") or ""
    if activity.get("environment") == "treadmill" or re.search(
            r"\b(oppvarming|nedjogg|warm[ -]?up|cool[ -]?down)\b", title, re.I):
        return None
    explicit = garmin_race or re.search(
        r"\b(race|konkurranse|parkrun|maraton|marathon|halvmaraton)\b|\w+(løpet|mila)\b|🏁",
        title, re.I) or re.search(r"\b(chip time|nettotid|offisiell|official)\b", title+" "+note, re.I)
    distance = activity.get("distance_m") or 0
    options = [k for k, d in DISTANCES.items() if abs(distance - d) <= d * .04]
    if len(options) != 1:
        return None
    category = options[0]
    official_m = DISTANCES[category]
    recorded = activity.get("elapsed_s") or activity.get("timer_s")
    candidates = {}
    for source, value in (("caption", title), ("description", note)):
        for match in CLOCK.finditer(value):
            a, b, c = match.groups()
            seconds = (int(a)*3600 + int(b)*60 + int(c)) if c else int(a)*60 + int(b)
            if 120 <= seconds * 1000 / official_m <= 900:
                candidates[seconds] = source
    if not explicit:
        # A named result like “Fjord 10K 34:12” often has no event type.
        timer = activity.get("timer_s") or recorded
        if not timer or not any(origin == "caption" and abs(seconds-timer) <= timer*.05
                                for seconds, origin in candidates.items()):
            return None
    official = next(iter(candidates)) if len(candidates) == 1 else None
    name = CLOCK.sub("", title).strip(" -–|") or category
    return dict(activity_id=activity["activity_id"], name=name, category=category,
                official_distance_m=official_m, official_time_s=official, recorded_time_s=recorded,
                result_source=candidates.get(official, "conflict" if candidates else "unofficial"),
                official_pace_s_km=official*1000/official_m if official else None)


def splits(aid, samples):
    """Interpolate crossing time between adjacent distance readings on the FIT clock."""
    result = []
    last_d = last_t = previous = 0
    target = 1000
    bucket = []

    def finish(distance, clock):
        def mean(field):
            values = [p[field] for p in bucket if p.get(field) is not None]
            return fmean(values) if values else None
        result.append(dict(activity_id=aid, split_number=len(result)+1,
                           distance_m=distance-(target-1000), split_s=clock-previous,
                           cumulative_s=clock, mean_hr=mean("hr_bpm"),
                           max_hr=max((p["hr_bpm"] for p in bucket if p.get("hr_bpm") is not None), default=None),
                           mean_cadence_spm=mean("cadence_spm")))
        bucket.clear()

    for row in samples:
        d, t = row["distance_m"], row["elapsed_s"]
        if d is None or d < last_d or t < last_t:
            continue
        while d > target:
            clock = last_t + (target-last_d)*(t-last_t)/(d-last_d)
            finish(target, clock)
            previous = clock
            target += 1000
        bucket.append(row)
        if d == target:
            finish(target, t)
            target += 1000
            previous = t
        last_d, last_t = d, t
    if last_d > target-1000:
        finish(last_d, last_t)
    return result


def race_splits(race, start_utc, samples, events):
    """Trim stationary timer checks at the edges, keeping elapsed time between them."""
    aid = race["activity_id"]
    bounds = _race_bounds(start_utc, samples, events, race.get("official_distance_m"))
    if bounds is None:
        return splits(aid, samples)
    start, end, baseline = bounds
    race.update(race_start_s=start, race_end_s=end, recorded_time_s=end-start)
    adjusted = (dict(row, elapsed_s=row["elapsed_s"]-start, distance_m=row["distance_m"]-baseline)
                for row in samples if start <= row["elapsed_s"] <= end and row["distance_m"] is not None)
    return splits(aid, adjusted)


def _race_bounds(start_utc, samples, events, official_m):
    """Require paired events and observed boundary distances before moving either edge."""
    if not start_utc or not official_m or not samples or len(events) < 4:
        return None
    origin = datetime.fromisoformat(start_utc)
    windows = []
    opened = None
    for event in events:
        t = (datetime.fromisoformat(event["timestamp_utc"]) - origin).total_seconds()
        kind = event["event_type"]
        if kind == "start" and opened is None and t >= 0 and (not windows or t >= windows[-1][1]):
            opened = t
        elif kind.startswith("stop") and opened is not None and t >= opened:
            windows.append((opened, t))
            opened = None
        else:
            return None
    if opened is not None or len(windows) < 2:
        return None

    distances = {r["elapsed_s"]: r["distance_m"] for r in samples if r["distance_m"] is not None}
    first, last = windows[0][0], windows[-1][1]
    if first != 0 or last not in distances or samples[-1]["elapsed_s"] != last:
        return None
    # At most ten active seconds and ten metres in total at each edge.
    # Require a substantial stop before the next recording starts.
    start, end = first, last
    active = 0
    for i, (a, b) in enumerate(windows[:-1]):
        active += b-a
        if active > 10:
            break
        resume = windows[i+1][0]
        if resume-b >= 10 and 0 <= distances.get(resume, -1) <= 10:
            start = resume
    active = 0
    for i in range(len(windows)-1, 0, -1):
        a, b = windows[i]
        active += b-a
        if active > 10:
            break
        stop = windows[i-1][1]
        if a-stop >= 10 and stop in distances and 0 <= distances[last]-distances[stop] <= 10:
            end = stop
    if (start, end) == (first, last) or end <= start:
        return None
    baseline = distances[start] if start else 0
    if abs(distances[end]-baseline-official_m) > .04*official_m:
        return None
    return start, end, baseline
