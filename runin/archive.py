"""One run and one health day. Explicit dates allow deterministic replay."""
import hashlib
import io
import json
import sqlite3
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from runin.events import emit
from runin.garmin import ImportFailure

RUN_TYPES = {"running", "treadmill_running", "trail_running", "track_running", "street_running"}


def now():
    return datetime.now(timezone.utc).isoformat()


def discover(client, day, activity_id):
    candidates = []
    for start in range(0, 1000, 100):
        rows = json.loads(client.get(
            f"/activitylist-service/activities/search/activities?startDate={day}&endDate={day}"
            f"&start={start}&limit=100"
        ) or b"[]")
        if not isinstance(rows, list):
            raise ImportFailure("invalid_catalogue")
        for row in rows:
            kind = row["activityType"]["typeKey"]
            if row["startTimeLocal"][:10] != day or kind not in RUN_TYPES:
                continue
            if activity_id is None and kind == "treadmill_running":
                candidates.append(row)
            elif activity_id == row["activityId"]:
                candidates.append(row)
        if len(rows) < 100:
            break
    else:
        raise ImportFailure("catalogue_limit")
    if len(candidates) != 1:
        raise ImportFailure("expected_one_run_specify_activity_id")
    return candidates[0]


def sleep_metadata_only(record):
    # Garmin sometimes returns sleep needs and naps with no overnight recording.
    return (record.get("calendarDate") is None and
            any(k in record for k in ("sleepNeed", "nextSleepNeed", "napTimeSeconds")) and
            not any(record.get(k) for k in ("sleepStartTimestampGMT", "sleepEndTimestampGMT",
                                            "sleepTimeSeconds", "sleepScores")))


def validate(kind, source, payload):
    if payload is None:
        if kind.startswith("activity_"):
            raise ImportFailure("missing_activity")
        return None
    if kind == "activity_fit":
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            fits = [f for f in archive.infolist() if f.filename.lower().endswith(".fit")]
            if len(fits) != 1 or fits[0].file_size > 64 * 1024 * 1024:
                raise ImportFailure("invalid_archive")
            if archive.read(fits[0])[8:12] != b".FIT":
                raise ImportFailure("invalid_fit")
        return payload
    obj = json.loads(payload)
    if kind in ("hr_zones", "weight"):
        if not isinstance(obj, list) or any(not isinstance(item, dict) for item in obj):
            raise ImportFailure("invalid_list")
        if kind == "hr_zones" and not obj:
            raise ImportFailure("empty_zones")
        return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    if not isinstance(obj, dict) or not obj or obj.get("error"):
        raise ImportFailure("invalid_object")
    if kind.startswith("activity_") and str(obj.get("activityId")) != source:
        raise ImportFailure("activity_mismatch")
    if kind in ("sleep", "daily_summary", "hrv"):
        record = obj.get("hrvSummary", obj)
        if kind == "sleep" and sleep_metadata_only(obj):
            return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
        if not isinstance(record, dict) or record.get("calendarDate") != source:
            raise ImportFailure("health_date_mismatch")
    # Ignore JSON key ordering and whitespace for comparison only.
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def store(db, kind, source, day, payload, canonical, previous):
    if canonical is None:
        return "empty", None
    digest = hashlib.sha256(canonical).hexdigest()
    if previous and previous["content_hash"] == digest:
        return "unchanged", previous["id"]
    version = previous["version"] + 1 if previous else 1
    mime = "application/zip" if kind == "activity_fit" else "application/json"
    result = db.execute("""
        INSERT INTO raw_objects (object_type,source_id,reference_date,retrieved_at,
            version,content_type,content_hash,size_bytes,payload) VALUES (?,?,?,?,?,?,?,?,?)
    """, (kind, source, day, now(), version, mime, digest, len(payload), payload))
    return ("updated" if previous else "created"), result.lastrowid


def metric_requests(start, end):
    yield "hr_zones", "running"
    while start <= end:
        last = min(end, start + timedelta(days=179))
        yield "weight", f"{start}/{last}"
        start = last + timedelta(days=1)


def sync(db, client, day, activity_id=None, *, metrics_until=None):
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    scope = f"{day}/{activity_id or 'treadmill'}"
    if metrics_until:
        scope = f"metrics/{day}/{metrics_until}"
    run = db.execute("SELECT id FROM sync_runs WHERE scope=? AND status!='completed'", (scope,)).fetchone()
    with db:
        if run:
            run_id = run["id"]
            db.execute("UPDATE sync_runs SET status='running',finished_at=NULL WHERE id=?", (run_id,))
        else:
            run_id = db.execute("INSERT INTO sync_runs(scope,started_at,status) VALUES (?,?,'running')",
                                (scope, now())).lastrowid
            jobs = (metric_requests(date.fromisoformat(day), metrics_until)
                    if metrics_until else [("activity_summary", day)])
            db.executemany("INSERT INTO sync_items(run_id,object_type,source_id) VALUES (?,?,?)",
                           [(run_id, k, source) for k, source in jobs])
    paths = {
        "activity_detail": "/activity-service/activity/{}",
        "activity_fit": "/download-service/files/activity/{}",
        "daily_summary": "/usersummary-service/usersummary/daily?calendarDate={}",
        "sleep": "/sleep-service/sleep/dailySleep?date={}",
        "hrv": "/hrv-service/hrv/{}",
    }
    if metrics_until:
        paths = {"hr_zones": "/biometric-service/heartRateZones/v2",
                 "weight": "/weight-service/weight/all/{}"}
    emit("archive.start", run=run_id, resumed=bool(run))
    attempted = set()
    while True:
        pending = db.execute("""SELECT object_type,source_id FROM sync_items
            WHERE run_id=? AND status IN ('pending','failed') ORDER BY rowid""", (run_id,))
        item = next((row for row in pending if tuple(row) not in attempted), None)
        pending.close()
        if not item:
            break
        kind, source = item
        attempted.add((kind, source))
        key = (run_id, kind, source)
        with db:
            db.execute("""UPDATE sync_items SET attempts=attempts+1,last_attempt_at=?
                WHERE run_id=? AND object_type=? AND source_id=?""", (now(), *key))
        try:
            if kind == "activity_summary":
                row = discover(client, day, activity_id)
                source = str(int(row["activityId"]))
                payload = json.dumps(row, ensure_ascii=False).encode()
            previous = db.execute("""SELECT id,version,content_hash FROM raw_objects
                WHERE object_type=? AND source_id=? ORDER BY version DESC LIMIT 1""", (kind, source)).fetchone()
            reuse = previous and kind == "activity_fit"
            if not reuse:
                if kind != "activity_summary":
                    payload = client.get(paths[kind].format(source))
                canonical = validate(kind, source, payload)
        except (ImportFailure, ValueError, TypeError, KeyError, zipfile.BadZipFile) as exc:
            code = str(exc) if isinstance(exc, ImportFailure) else "invalid_response"
            with db:
                db.execute("""UPDATE sync_items SET status='failed',error_code=?
                    WHERE run_id=? AND object_type=? AND source_id=?""", (code, *key))
            emit("archive.failed", run=run_id, resource=kind, error=code)
            if code in ("http_429", "http_401", "http_403", "connection"):
                break
            continue
        with db:
            if reuse:
                status, object_id = "unchanged", previous["id"]
            else:
                reference = day
                if kind == "weight":
                    reference = source.split("/")[0]
                elif kind == "hr_zones":
                    reference = datetime.now(ZoneInfo("Europe/Oslo")).date().isoformat()
                status, object_id = store(db, kind, source, reference, payload, canonical, previous)
            db.execute("""UPDATE sync_items SET status=?,raw_object_id=?,error_code=NULL
                WHERE run_id=? AND object_type=? AND source_id=?""", (status, object_id, *key))
            if kind == "activity_summary":
                db.executemany("INSERT INTO sync_items(run_id,object_type,source_id) VALUES (?,?,?)",
                               [(run_id, k, source if k.startswith("activity_") else day) for k in paths])
        emit("archive.item", run=run_id, resource=kind, status=status)
    counts = Counter(row[0] for row in db.execute("SELECT status FROM sync_items WHERE run_id=?", (run_id,)))
    outcome = "partial" if counts["failed"] or counts["pending"] else "completed"
    with db:
        db.execute("UPDATE sync_runs SET status=?,finished_at=? WHERE id=?", (outcome, now(), run_id))
    return run_id, outcome, dict(counts)
