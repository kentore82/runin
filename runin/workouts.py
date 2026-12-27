"""Classify recorded work laps and keep Garmin observations distinct."""
import re
from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime
from statistics import fmean, median

from runin.races import race_result, race_splits

SET = re.compile(r"(?<!\d)(\d{1,3})\s*[x×]\s*(\d{1,5})\s*(min|km|m|s)?(?:\s*/\s*(\d+))?", re.I)
PACE = re.compile(r"(?:(\d{1,3})[x×])?(?:(\d{1,2}):)?([0-5]\d)$", re.I)
PAUSE = re.compile(r"\bp\s*(\d{1,3})\s*s\b", re.I)


def pace_list(note):
    line = note.split("\n")[0].split("🩸")[0]
    result, minute = [], None
    for block in line.split("+"):
        match = re.search(r"(?<![\d:])(?:\d{1,3}[x×])?(?:\d{1,2}:)?[0-5]\d(?:,\s*(?:\d{1,3}[x×])?(?:\d{1,2}:)?[0-5]\d)*(?!\d)", block, re.I)
        if not match:
            continue
        for token in match[0].split(","):
            part = PACE.fullmatch(token.strip())
            repeats, mins, secs = part.groups()
            if mins is not None:
                minute = int(mins)
            if minute is None or len(result)+int(repeats or 1) > 500:
                return []
            result.extend([minute*60+int(secs)] * int(repeats or 1))
    return result


def reported(aid, note, count, flags):
    paces = pace_list(note)
    if len(paces) != count:
        if paces:
            flags.add("pace_count")
        paces = [None]*count
    samples = set()
    for match in re.finditer(r"(?<![\d:])(\d{1,2}[.,]\d{1,2})\s*\((\d{1,3})\)", note):
        samples.add((int(match[2]), float(match[1].replace(",", ".")), "shorthand"))
    for line in note.splitlines():
        cells = [s.strip() for s in line.strip(" |").split("|")]
        if len(cells) < 5 or not re.fullmatch(r"\d{1,3}", cells[0]):
            continue
        rep = int(cells[0])
        if not 1 <= rep <= count:
            continue
        if re.fullmatch(r"\d{1,2}:[0-5]\d", cells[1]):
            mins, secs = cells[1].split(":")
            value = int(mins)*60+int(secs)
            if paces[rep-1] not in (None, value):
                flags.add("pace_conflict")
                value = None
            paces[rep-1] = value
        if len(cells) >= 6 and re.fullmatch(r"\d{1,2}[.,]\d{1,2}", cells[-1]):
            samples.add((rep, float(cells[-1].replace(",", ".")), "table"))
    lactate = []
    for rep, value in sorted({(r, v) for r, v, _ in samples}):
        source = "+".join(sorted(s for r, v, s in samples if (r, v) == (rep, value)))
        linked = rep if 1 <= rep <= count else None
        conflict = len({v for r,v,_ in samples if r == rep}) > 1
        status = "conflict" if conflict else ("linked" if linked else "unmatched")
        if status != "linked":
            flags.add("lactate_" + status)
        lactate.append(dict(activity_id=aid, rep=linked, reported_rep=rep,
                            mmol_l=value, source=source, status=status))
    return paces, lactate


def structure(title, note, laps):
    """Return family, basis, nominal length, planned count and aligned work indices."""
    text = title + " " + note.split("\n")[0]
    match = SET.search(title) or SET.search(note.split(" - ")[0].split("\n")[0])
    if not match:
        # Infer only a clear alternating pattern with short intervening pauses.
        if len(laps) < 5:
            return None
        rounded = [round(l["elapsed_s"]/15)*15 for l in laps]
        common = Counter(s for s in rounded if s in (180,240,360,600)).most_common()
        if not common or common[0][1] < 3:
            return None
        duration = common[0][0]
        indices = [i for i,s in enumerate(rounded) if s == duration]
        if any(b != a+2 or rounded[a+1] > 120 for a,b in zip(indices,indices[1:])):
            return None
        return f"{duration}s", "s", duration, None, indices
    planned, length, unit, rest = match.groups()
    length, planned = int(length), int(planned)
    unit = (unit or "").lower()
    distance = unit == "km" or (unit == "m" and length >= 100) or (not unit and length >= 100)
    if unit == "km":
        length *= 1000
    elif not distance and unit != "s" and not rest and length < 30:
        length *= 60
    if not length:
        return None
    basis = "m" if distance else "s"
    family = f"{length}{basis}"
    if rest:
        family += "/" + rest
    if "referanse" in text.lower() or "reference" in text.lower():
        family = "reference_" + family
    expected = [length]*planned
    if length == 600 and re.search(r"4\s*[,/-]\s*3\s*[,/-]\s*2\s*[,/-]\s*1", text):
        family = "progression_10min_4321"
        expected += [240,180,120,60]
    if planned > 500 or not expected:
        return None

    def matches(index, size):
        lap = laps[index]
        value = lap["distance_m" if distance else "elapsed_s"]
        tolerance = size*.05 if distance else min(10, max(3, size*.04))
        return value is not None and abs(value-size) <= tolerance

    candidates = []
    for first in range(len(laps)):
        if candidates and first <= candidates[-1][-1] and first % 2 == candidates[-1][0] % 2:
            continue
        if not matches(first, length):
            continue
        indices = []
        for i in range(first, len(laps), 2):
            size = expected[min(len(indices), len(expected)-1)]
            if i > first and i+1 == len(laps) and laps[i].get("trigger_type") == "session_end" and len(indices) >= len(expected):
                break
            if not matches(i, size):
                break
            indices.append(i)
        candidates.append(indices)
    indices = max(candidates, key=len, default=[])
    if len(indices) < 2 or sum(len(c)==len(indices) for c in candidates)>1:
        indices = []
    return family, basis, length, len(expected), indices


def metrics(samples, laps, indices, nominal_s, pauses, progression):
    times = [datetime.fromisoformat(r["timestamp_utc"]).timestamp() for r in samples]

    boundaries = [datetime.fromisoformat(l["start_utc"]).timestamp() for l in laps]

    def window(idx, skip=0):
        lap = laps[idx]
        start = datetime.fromisoformat(lap["start_utc"]).timestamp()
        # FIT samples at transitions belong to the ending lap. Include second 60.
        left = bisect_left(times, start+skip) if skip or not idx else bisect_right(times, start)
        end = boundaries[idx+1] if idx+1 < len(laps) else start+lap["elapsed_s"]
        return samples[left:bisect_right(times, end)]

    rows = []
    for i, idx in enumerate(indices):
        lap = laps[idx]
        duration = lap["elapsed_s"]
        block = 2 if progression and i >= 5 else 1
        nominal = [240,180,120,60][min(i-5,3)] if block == 2 else nominal_s
        skip = 60 if (nominal or duration) >= 180 else 0
        observed = window(idx, skip)
        hr = [r["hr_bpm"] for r in observed if r["hr_bpm"]]
        cad = [r["cadence_spm"] for r in observed if r["cadence_spm"] is not None]
        peak = max((r["hr_bpm"] for r in window(idx) if r["hr_bpm"]), default=None)
        recovery = laps[idx+1] if i+1 < len(indices) else None
        pause = recovery["elapsed_s"] if recovery else None
        minimum = min((r["hr_bpm"] for r in window(idx+1) if r["hr_bpm"]), default=None) if recovery else None
        pace = (lap["timer_s"] or duration)*1000/lap["distance_m"] if lap["distance_m"] else None
        rows.append(dict(rep=i+1, block=block, lap_number=lap["lap_number"], start_utc=lap["start_utc"],
                         duration_s=duration, window_offset_s=skip, hr_count=len(hr), cadence_count=len(cad),
                         mean_hr=fmean(hr) if hr else None, mean_fit_cadence_spm=fmean(cad) if cad else None,
                         mean_cadence_spm=fmean(2*int(v/2) for v in cad) if cad else None,
                         max_hr=peak, recovery_s=pause, min_recovery_hr=minimum, recorded_pace_s_km=pace))
    for row in rows:
        block = row["block"]
        observed = [r["recovery_s"] for r in rows if r["block"] == block and r["recovery_s"] is not None]
        nominal = pauses[min(block-1,len(pauses)-1)] if pauses else (median(observed) if observed else None)
        row["nominal_recovery_s"] = nominal
        row["recovery_deviation"] = (abs(row["recovery_s"]-nominal)>10
                                     if row["recovery_s"] is not None and nominal is not None else None)
    return rows


def analyze(rows, garmin_race=False):
    a = rows["activities"][0]
    aid, env = a["activity_id"], a["environment"]
    title, note = a.get("title") or "", a.get("description") or ""
    laps, samples = rows["activity_laps"], rows["activity_samples"]
    text = (title+" "+note).lower()
    flags = set()
    family = incline = incline_source = typical = None
    intervals, lactate = [], []
    if env == "treadmill":
        grade = re.search(r"(\d{1,2}(?:[.,]\d+)?)\s*%", title)
        incline = float(grade[1].replace(",", ".")) if grade else 0
        incline_source = "caption" if grade else "default"
    pauses = [int(p) for p in PAUSE.findall(text)]
    race = race_result(a, garmin_race)
    plan = structure(title, note, laps)
    status = "inferred"
    if race and not plan:
        category = "race"
        if race["result_source"] == "conflict":
            flags.add("result_conflict")
    elif plan:
        family, basis, length, expected, indices = plan
        progression = family.startswith("progression")
        category = "reference" if family.startswith("reference") else "intervals"
        rows["workout_families"] = [dict(family=family,basis=basis,work_length=length)]
        if not pauses and "/" in family:
            pauses = [int(family.split("/")[1])]
        intervals = metrics(samples, laps, indices, length if basis=="s" else None, pauses, progression)
        if not intervals or race:
            status = "ambiguous"
            flags.add("structure_conflict")
        elif expected is None:
            flags.add("inferred_from_laps")
        elif len(intervals) != expected:
            flags.add("rep_count")
        else:
            status = "verified"
        paces, lactate = reported(aid, note, len(intervals), flags)
        if category == "reference" and paces and paces[0] not in (None, 235):
            # Flag deviations from the documented 3:55 opener without overriding Garmin.
            flags.add("reference_opener_differs")
        measured = [r["recovery_s"] for r in intervals if r["recovery_s"] is not None]
        typical = median(measured) if measured else None
        for row, pace in zip(intervals, paces):
            effective = pace if env == "treadmill" else row["recorded_pace_s_km"]
            if effective is None:
                flags.add("missing_pace")
            if row["recovery_deviation"]:
                flags.add("recovery_deviation")
            if not row["hr_count"] or not row["cadence_count"]:
                flags.add("missing_samples")
            row.update(activity_id=aid, reported_pace_s_km=pace, effective_pace_s_km=effective)
    elif re.search(r"\b(langtur|long run|sunday long)\b",text):
        category = "long"
    elif re.search(r"\b(easy|rolig|restitusjon)\b",text):
        category = "easy"
    elif re.search(r"\b(tempo|lt1|lt2|terskel)\b",text):
        category = "continuous_quality"
    else:
        category = status = "unclassified"
    rows["workouts"] = [dict(activity_id=aid, family=family, category=category, status=status,
                             environment=env, incline_pct=incline, incline_source=incline_source,
                             reported_recovery_s=pauses[0] if pauses else None, typical_recovery_s=typical,
                             completed_reps=len(intervals), flags=",".join(sorted(flags)))]
    rows["workout_intervals"] = intervals
    rows["lactate_measurements"] = lactate
    if race and not plan:
        rows["races"] = [race]
        rows["race_splits"] = race_splits(race, a.get("start_utc"), samples, rows.get("timer_events", []))
