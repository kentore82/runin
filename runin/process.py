"""Process local archive versions without a network connection."""
import argparse
import fcntl
import json
import os
import sqlite3
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from multiprocessing import get_context
from itertools import batched
from pathlib import Path
from time import monotonic

from runin.archive import now
from runin.events import emit
from runin.normalize import activity_rows, health_rows

from runin.workouts import analyze
from runin.training import training

VERSIONS = {"activity": "fit2-workout2", "health": "1"}
ACTIVITY = {"activity_summary", "activity_detail", "activity_fit"}
HEALTH = {"daily_summary", "sleep", "hrv"}


def latest_inputs(raw):
    groups = defaultdict(dict)
    for kind, source, oid in raw.execute("""
        SELECT object_type,source_id,id FROM raw_objects
        WHERE (object_type,source_id,version) IN
        (SELECT object_type,source_id,max(version) FROM raw_objects GROUP BY object_type,source_id)
    """):
        if kind in ACTIVITY:
            groups["activity", source][kind] = oid
        elif kind in HEALTH:
            groups["health", source][kind] = oid
    return groups


def write_rows(db, rows):
    # Table and column names come exclusively from our fixed normalization mappings.
    for table, batch in rows.items():
        if batch:
            columns = ",".join(batch[0])
            params = ",".join(":" + column for column in batch[0])
            conflict = " ON CONFLICT(family) DO NOTHING" if table == "workout_families" else ""
            db.executemany(f"INSERT INTO {table} ({columns}) VALUES ({params}){conflict}", batch)


def prepare(db, processor, source, ids, force):
    if processor == "activity" and ids.keys() != ACTIVITY:
        return "incomplete"
    version = VERSIONS[processor]
    previous = db.execute("""
        SELECT id,processor_version,status FROM processing_runs
        WHERE resource_key=? AND processor=? ORDER BY id DESC LIMIT 1
    """, (source, processor)).fetchone()
    if not force and previous and previous[1:] == (version, "completed"):
        old = db.execute("SELECT raw_object_id FROM processing_inputs WHERE processing_run_id=?", (previous[0],))
        if set(ids.values()) == {row[0] for row in old}:
            return "unchanged"

    started = monotonic()
    with db:
        run_id = db.execute("""
            INSERT INTO processing_runs (resource_key,processor,processor_version,started_at,status)
            VALUES (?,?,?,?,'running')
        """, (source, processor, version, now())).lastrowid
        db.executemany("INSERT INTO processing_inputs VALUES (?,?)", [(run_id, oid) for oid in ids.values()])
    emit("process.start", run=run_id, resource=processor, inputs=len(ids))
    return run_id, started


def read_inputs(raw, ids):
    return {k: raw.execute("SELECT payload FROM raw_objects WHERE id=?", (oid,)).fetchone()[0]
            for k, oid in ids.items()}


def commit_result(db, processor, source, run_id, started, inputs, future):
    try:
        if processor == "activity":
            rows = future.result() if future else activity_rows(inputs, run_id)
            if str(rows["activities"][0]["activity_id"]) != source:
                raise ValueError("wrong_source")
            event = json.loads(inputs["activity_summary"]).get("eventType") or {}
            analyze(rows, event.get("typeKey") == "race")
            delete = "DELETE FROM activities WHERE activity_id=?"
        else:
            rows = health_rows(inputs, run_id, source)
            delete = "DELETE FROM daily_health WHERE day=?"
        with db:
            db.execute(delete, (source,))
            write_rows(db, rows)
            db.execute("UPDATE processing_runs SET status='completed',finished_at=? WHERE id=?", (now(), run_id))
    except Exception as exc:
        # External data may occur in exception messages. Only expose the error class.
        known = {"fit_archive", "fit_integrity", "fit_decode", "health_date", "activity_identity", "wrong_source"}
        code = str(exc) if str(exc) in known else type(exc).__name__
        with db:
            db.execute("UPDATE processing_runs SET status='failed',finished_at=?,quality_flags=? WHERE id=?",
                       (now(), code, run_id))
        emit("process.failed", run=run_id, resource=processor, error=code)
        return "failed"
    if processor == "activity":
        workout = rows["workouts"][0]
        emit("analysis.result", run=run_id, status=workout["status"], flags=workout["flags"] or "none")
    emit("process.committed", run=run_id, **{k: len(v) for k, v in rows.items()},
         elapsed_ms=round((monotonic() - started) * 1000))
    return "completed"


def process_groups(raw, db, groups, force):
    counts = Counter()
    pool = None
    try:
        for batch in batched(groups.items(), 8):
            ready = []
            for (kind, source), ids in batch:
                item = prepare(db, kind, source, ids, force)
                if isinstance(item, str):
                    counts[item] += 1
                else:
                    ready.append((kind, source, *item, read_inputs(raw, ids)))
            # Only bulk imports need additional decoders. SQLite stays on this thread.
            if pool is None and sum(k == "activity" for k, *_ in ready) >= 4:
                pool = ProcessPoolExecutor(max_workers=4, mp_context=get_context("spawn"))
            jobs = [(row, pool.submit(activity_rows, row[4], row[2])
                     if pool and row[0] == "activity" else None) for row in ready]
            for row, future in jobs:
                counts[commit_result(db, *row, future)] += 1
            if ready and counts.total() % 40 == 0:
                emit("process.progress", scanned=counts.total(), total=len(groups), **counts)
    finally:
        if pool:
            pool.shutdown()
    if counts["unchanged"]:
        emit("process.unchanged", groups=counts["unchanged"])
    return counts


def process(root, force=False):
    with (root / ".process.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            emit("process.busy")
            return False
        with closing(sqlite3.connect((root / "raw.sqlite").resolve().as_uri() + "?mode=ro", uri=True)) as raw, \
                closing(sqlite3.connect(root / "runin.sqlite")) as db:
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.execute("""UPDATE processing_runs SET status='failed',quality_flags='interrupted',
                           finished_at=? WHERE status='running'""", (now(),))
            groups = latest_inputs(raw)
            emit("process.scan", groups=len(groups), force=force)
            counts = process_groups(raw, db, groups, force)
            try:
                training(raw, db, force)
            except Exception as exc:
                emit("metrics.failed", error=type(exc).__name__)
                counts["failed"] += 1
            emit("process.finish", completed=counts["completed"], unchanged=counts["unchanged"],
                 incomplete=counts["incomplete"], failed=counts["failed"])
            return not (counts["failed"] or counts["incomplete"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true", help="Recalculate even unchanged inputs")
    args = parser.parse_args()
    os.umask(0o077)
    raise SystemExit(0 if process(Path(os.getenv("RUNIN_DATA_DIR", "data")), args.force) else 1)
