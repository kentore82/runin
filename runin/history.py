"""Resumable discovery and bounded downloads with a single archive writer."""
import fcntl
import json
import os
import sqlite3
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from runin.archive import RUN_TYPES, metric_requests, now, store, validate
from runin.config import settings
from runin.events import emit
from runin.garmin import Garmin, ImportFailure

START = settings.start
PATHS = {
    "activity_detail": "/activity-service/activity/{}",
    "activity_fit": "/download-service/files/activity/{}",
    "daily_summary": "/usersummary-service/usersummary/daily?calendarDate={}",
    "sleep": "/sleep-service/sleep/dailySleep?date={}",
    "hrv": "/hrv-service/hrv/{}",
    "hr_zones": "/biometric-service/heartRateZones/v2",
    "weight": "/weight-service/weight/all/{}",
}


def previous(db, kind, source):
    return db.execute("""SELECT id,version,content_hash FROM raw_objects
        WHERE object_type=? AND source_id=? ORDER BY version DESC LIMIT 1""", (kind, source)).fetchone()


def catalogue(client, start, end):
    seen = set()
    for offset in range(0, 100000, 100):
        rows = json.loads(client.get(
            f"/activitylist-service/activities/search/activities?startDate={start}&endDate={end}"
            f"&start={offset}&limit=100") or b"[]")
        if not isinstance(rows, list):
            raise ImportFailure("invalid_catalogue")
        before = len(seen)
        for row in rows:
            source = str(int(row["activityId"]))
            if source in seen:
                continue
            seen.add(source)
            day = date.fromisoformat(row["startTimeLocal"][:10])
            if start <= day <= end and row["activityType"]["typeKey"] in RUN_TYPES:
                yield source, day, row
        if len(rows) < 100:
            return
        if len(seen) == before:
            break
    raise ImportFailure("catalogue_limit")


def plan(db, client, today):
    last = db.execute("""SELECT scope FROM sync_runs WHERE scope LIKE 'history/%'
                          AND status='completed' ORDER BY id DESC LIMIT 1""").fetchone()
    anchor = date.fromisoformat(last[0].split("/")[1]) if last else START
    start = max(START, anchor - timedelta(days=2))
    health = max(START, anchor - timedelta(days=6))
    emit("history.discovery", start=start, end=today)
    runs = list(catalogue(client, start, today))
    with db:
        rid = db.execute("INSERT INTO sync_runs(scope,started_at,status) VALUES (?,?,'running')",
                         (f"history/{today}", now())).lastrowid
        jobs = []
        for source, day, row in runs:
            old = previous(db, "activity_summary", source)
            if not old or day >= today - timedelta(days=2):
                payload = json.dumps(row, ensure_ascii=False).encode()
                status, oid = store(db, "activity_summary", source, str(day), payload,
                                    validate("activity_summary", source, payload), old)
                db.execute("""INSERT INTO sync_items(run_id,object_type,source_id,status,raw_object_id)
                              VALUES (?,'activity_summary',?,?,?)""", (rid, source, status, oid))
            if day >= today - timedelta(days=2) or not previous(db, "activity_detail", source):
                jobs.append(("activity_detail", source))
            if not previous(db, "activity_fit", source):
                jobs.append(("activity_fit", source))
        for kind, source in metric_requests(health, today):
            if kind == "hr_zones" and db.execute(
                    "SELECT 1 FROM sync_items WHERE object_type='hr_zones' AND raw_object_id IS NOT NULL AND last_attempt_at>=?",
                    (datetime.combine(today, datetime.min.time(), settings.timezone).astimezone(ZoneInfo("UTC")).isoformat(),)).fetchone():
                continue
            jobs.append((kind, source))
        for i in range((today-health).days+1):
            jobs.extend((kind, str(today-timedelta(days=i))) for kind in ("daily_summary", "hrv", "sleep"))
        db.executemany("INSERT INTO sync_items(run_id,object_type,source_id) VALUES (?,?,?)",
                       [(rid, kind, source) for kind, source in jobs])
    emit("history.planned", run=rid, runs=len(runs), downloads=len(jobs))
    return rid


def download(client, kind, source):
    try:
        payload = client.get(PATHS[kind].format(source))
        return payload, validate(kind, source, payload), None
    except ImportFailure as exc:
        return None, None, str(exc)
    except Exception:
        return None, None, "invalid_response"


def collect(db, client, today):
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    pending = db.execute("""SELECT id,scope FROM sync_runs WHERE scope LIKE 'history/%'
                            AND status!='completed' ORDER BY id LIMIT 1""").fetchone()
    rid = pending[0] if pending else plan(db, client, today)
    if pending:
        with db:
            db.execute("UPDATE sync_runs SET status='running',finished_at=NULL WHERE id=?", (rid,))
    jobs = db.execute("""SELECT object_type,source_id FROM sync_items WHERE run_id=?
                         AND status IN ('pending','failed') ORDER BY rowid""", (rid,)).fetchall()
    counts = Counter()
    emit("history.start", run=rid, remaining=len(jobs))
    # Spread bulk traffic across the minute instead of consuming the entire
    # allowance at once. Keep short, incremental refreshes responsive.
    bulk = len(jobs) > 80
    with ThreadPoolExecutor(max_workers=5) as pool:
        for i in range(0, len(jobs), 5):
            started = time.monotonic()
            batch = [(k, s, pool.submit(download, client, k, s)) for k, s in jobs[i:i+5]]
            stop = False
            for kind, source, future in batch:
                payload, canonical, error = future.result()
                day = source.split("/")[0]
                if kind.startswith("activity_"):
                    day = db.execute("""SELECT reference_date FROM raw_objects WHERE
                        object_type='activity_summary' AND source_id=? ORDER BY version DESC LIMIT 1""",
                                     (source,)).fetchone()[0]
                elif kind == "hr_zones":
                    day = str(today)
                with db:
                    if error:
                        status, oid = "failed", None
                        emit("history.error", resource=kind, code=error)
                        stop |= error in ("http_401", "http_403", "http_429", "connection")
                    else:
                        status, oid = store(db, kind, source, day, payload, canonical, previous(db, kind, source))
                    db.execute("""UPDATE sync_items SET status=?,raw_object_id=?,attempts=attempts+1,
                        last_attempt_at=?,error_code=? WHERE run_id=? AND object_type=? AND source_id=?""",
                               (status, oid, now(), error, rid, kind, source))
                counts[status] += 1
            if i % 50 == 0 or stop:
                emit("history.progress", run=rid, feed=kind, date=day, attempted=sum(counts.values()), total=len(jobs), **counts)
            if stop:
                break
            if bulk and i + 5 < len(jobs):
                time.sleep(max(0, 3.2 - (time.monotonic() - started)))
    status = "partial" if counts["failed"] else "completed"
    with db:
        db.execute("UPDATE sync_runs SET status=?,finished_at=? WHERE id=?", (status, now(), rid))
    emit("history.finish", run=rid, status=status, **counts)
    if pending and status == "completed" and pending[1] < f"history/{today}":
        # A restart can finish an older queue. Discover the intervening days too.
        return collect(db, client, today)
    return status == "completed"


def refresh(root, lines):
    key = next((line.partition("=")[2].strip().strip("'\"") for line in lines
                if line.startswith("GARMIN_API_KEY=")), "")
    if not key:
        raise ImportFailure("missing_key")
    with (root / ".sync.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with closing(sqlite3.connect(root / "raw.sqlite", timeout=30)) as db:
            return collect(db, Garmin(key), datetime.now(settings.timezone).date())


if __name__ == "__main__":
    try:
        sys.exit(0 if refresh(Path(os.getenv("RUNIN_DATA_DIR", "data")), sys.stdin) else 1)
    except Exception as exc:
        emit("history.failed", error=str(exc) if isinstance(exc, ImportFailure) else type(exc).__name__)
        sys.exit(1)
