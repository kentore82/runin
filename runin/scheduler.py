"""One local worker. Local wall-clock slots are independent of UTC offset."""
import fcntl
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

from runin.events import emit
from runin.garmin import ImportFailure
from runin.config import settings
from runin.history import START, refresh
from runin.process import process

SECRET = Path("/run/secrets/garmin")


def slot(at):
    local = at.astimezone(settings.timezone)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0)
    hours = settings.hours
    hour = max((h for h in hours if h <= local.hour), default=hours[-1] - 24)
    return midnight + timedelta(hours=hour)


def archive_status(root):
    with closing(sqlite3.connect((root / "raw.sqlite").as_uri()+"?mode=ro", uri=True)) as db:
        last = db.execute("""SELECT max(finished_at) FROM sync_runs
            WHERE scope LIKE 'history/%' AND status='completed'""").fetchone()[0]
        job = db.execute("""SELECT id,status FROM sync_runs WHERE scope LIKE 'history/%'
                            ORDER BY id DESC LIMIT 1""").fetchone()
        result = dict(last=last, pending=0, failed=0, empty=0, total=0)
        if not job:
            return result
        for state, count in db.execute("SELECT status,count(*) FROM sync_items WHERE run_id=? GROUP BY status",
                                       (job[0],)):
            result["total"] += count
            if state in ("pending", "failed", "empty"):
                result[state] = count
        return result


def coverage(root):
    # Only include whole dates. A second run on the same day may still be pending.
    with closing(sqlite3.connect((root / "raw.sqlite").as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("ATTACH DATABASE ? AS app", ((root / "runin.sqlite").as_uri()+"?mode=ro",))
        job = db.execute("SELECT id,scope FROM sync_runs WHERE scope LIKE 'history/%' ORDER BY id LIMIT 1").fetchone()
        if not job:
            return {}
        end = job[1].split("/")[1]
        runs = db.execute("""SELECT max(reference_date) FROM raw_objects r WHERE object_type='activity_summary'
                            AND NOT EXISTS(SELECT 1 FROM app.zone_coverage z WHERE z.activity_id=r.source_id)""").fetchone()[0]
        health = db.execute("""SELECT max(source_id) FROM sync_items WHERE run_id=?
            AND object_type IN ('daily_summary','sleep','hrv') AND status IN ('pending','failed')""",
                            (job[0],)).fetchone()[0]
        def since(missing):
            if not missing:
                return START.isoformat()
            if missing >= end:
                return "pending"
            return (datetime.fromisoformat(missing).date()+timedelta(days=1)).isoformat()
        return dict(runs_zoned_from=since(runs), health_checked_from=since(health), through=end)


def importing(root):
    with (root / ".sync.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True


class Worker:
    def __init__(self, root, secret=SECRET):
        self.root, self.secret = root, secret
        self.enabled = secret.is_file()
        self.wake = threading.Event()
        self.stopped = threading.Event()
        self.lock = threading.Lock()
        self.active = False
        self.error = None
        self.thread = threading.Thread(target=self.loop, daemon=True)
        self.attempted = None
        self.following = False

    def status(self):
        return dict(archive_status(self.root), enabled=self.enabled, active=self.active or self.wake.is_set() or importing(self.root),
                    error=self.error)

    def manual(self):
        with self.lock:
            if not self.enabled or self.active or self.wake.is_set() or importing(self.root):
                return False
            self.wake.set()
            return True

    def loop(self):
        emit("sync.ready", enabled=self.enabled, timezone=settings.timezone.key,
             hours=",".join(f"{h:02}" for h in settings.hours))
        startup = True
        while not self.stopped.is_set():
            try:
                self.tick(startup)
                startup = False
            except Exception as exc:
                self.error = str(exc) if isinstance(exc, ImportFailure) else getattr(exc, "sqlite_errorname", type(exc).__name__)
                emit("sync.failed", error=self.error)
            finally:
                self.active = False
            self.wake.wait(30)

    def tick(self, startup=False):
        external = importing(self.root)
        info = archive_status(self.root)
        current = slot(datetime.now(settings.timezone))
        due = not info["last"] or datetime.fromisoformat(info["last"]) < current
        with self.lock:
            manual = self.wake.is_set()
            self.wake.clear()
            scheduled = self.enabled and due and self.attempted != current
            fetch = (manual or scheduled) and not external
            self.active = fetch or startup or external or self.following
            self.following = external
        if not self.active:
            return
        if startup and fetch:
            # Replay committed local inputs even if Garmin is offline.
            process(self.root)
        if fetch:
            self.attempted = current
            emit("sync.start", trigger="manual" if manual else "scheduled", slot=current.isoformat())
            with self.secret.open() as lines, ThreadPoolExecutor(max_workers=1) as executor:
                download = executor.submit(refresh, self.root, lines)
                while not download.done():
                    try:
                        download.result(timeout=45)
                    except TimeoutError:
                        if not download.done():
                            process(self.root)
                            emit("sync.coverage", **coverage(self.root), **archive_status(self.root))
                success = download.result()
            self.error = None if success else "partial"
        ok = process(self.root)
        if not external and not ok:
            self.error = "processing"
        emit("sync.coverage", **coverage(self.root), **archive_status(self.root))

    def close(self):
        self.stopped.set()
        self.wake.set()
        self.thread.join(timeout=3)
