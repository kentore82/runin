"""Local API. Garmin sync runs separately from readiness."""
import os
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from runin import dashboard
from runin.events import emit
from runin.scheduler import Worker
from runin.storage import initialize, ready
from runin.training import annual_totals, weeks


@asynccontextmanager
async def lifespan(app):
    os.umask(0o077)
    app.state.directory = Path(os.getenv("RUNIN_DATA_DIR", "data")).resolve()
    emit("storage.migrating")
    app.state.revisions = initialize(app.state.directory)
    emit("storage.ready", **app.state.revisions)
    worker = app.state.worker = Worker(app.state.directory)
    worker.thread.start()
    try:
        yield
    finally:
        worker.close()


app = FastAPI(title="Runin", lifespan=lifespan, docs_url=None, redoc_url=None)


WEB = Path(__file__).with_name("web")
app.mount("/assets", StaticFiles(directory=WEB), name="assets")


@app.middleware("http")
async def prevent_caching(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    )
    return response


@app.get("/")
def home():
    return FileResponse(WEB / "index.html")


@app.get("/api/coverage")
def coverage():
    uri = (app.state.directory / "runin.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        runs, first, last, days = db.execute("""
            SELECT (SELECT count(*) FROM activities),min(day),max(day),
                   (SELECT count(*) FROM daily_health)
            FROM (SELECT local_date AS day FROM activities UNION ALL SELECT day FROM daily_health)
        """).fetchone()
    return dict(runs=runs, first=first, last=last, days=days,
                today=datetime.now(ZoneInfo("Europe/Oslo")).date().isoformat())


@app.get("/api/form")
def form(start: date, end: date):
    return observations("form", start, end)


@app.get("/api/races/bests")
def race_bests():
    uri = (app.state.directory / "runin.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        return dashboard.race_bests(db)


@app.get("/api/races")
def races(start: date, end: date):
    return observations("races", start, end)


@app.get("/healthz")
def health():
    try:
        if ready(app.state.directory, app.state.revisions):
            return {"status": "ok", "schemas": app.state.revisions}
    except SQLAlchemyError:
        pass
    raise HTTPException(status_code=503, detail="Storage unavailable")


def observations(view, start, end):
    if start < date(2024, 7, 1) or end < start or (end-start).days > 36600:
        raise HTTPException(422, "Invalid date range")
    uri = (app.state.directory / "runin.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        if view == "training":
            return weeks(db, start, end)
        db.row_factory = sqlite3.Row
        if view in ("form", "races", "workouts"):
            return {"form": dashboard.form, "races": dashboard.races, "workouts": dashboard.workouts}[view](db, (start.isoformat(), end.isoformat()))
        queries = {
            "health": """SELECT day,resting_hr,hrv_ms,stress_avg AS stress,score AS sleep_score,duration_s AS sleep_s
                         FROM daily_health LEFT JOIN sleep USING(day) WHERE day BETWEEN ? AND ? ORDER BY day""",
            "weight": """SELECT day,timestamp_utc,weight_kg FROM weight_measurements
                         WHERE day BETWEEN ? AND ? ORDER BY timestamp_utc""",
        }
        return [dict(row) for row in db.execute(queries[view], (start.isoformat(), end.isoformat()))]


@app.get("/api/training/years")
def training_years():
    uri = (app.state.directory / "runin.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        return annual_totals(db)


@app.get("/api/training")
def weekly_training(start: date, end: date):
    return observations("training", start, end)


@app.get("/api/health")
def daily_health(start: date, end: date):
    return observations("health", start, end)


@app.get("/api/weight")
def weight_history(start: date, end: date):
    return observations("weight", start, end)

@app.get("/api/sync")
def sync_status():
    return app.state.worker.status()


@app.post("/api/sync", status_code=202)
def sync_now(request: Request):
    if request.headers.get("X-Runin-Sync") != "1" or request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        raise HTTPException(403, "Local dashboard only")
    if not app.state.worker.manual():
        raise HTTPException(409, "Sync busy or disabled")
    return {"queued": True}


@app.get("/api/workouts")
def workout_list(start: date, end: date):
    return observations("workouts", start, end)


def _workout_detail(activity_id, projection):
    """Read each projection from one consistent snapshot."""
    uri = (app.state.directory / "runin.sqlite").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute("BEGIN")
        result = projection(db, activity_id)
    if result is None:
        raise HTTPException(404, "Unknown activity")
    return result


@app.get("/api/workouts/{activity_id}")
def workout_trace(activity_id: int):
    return _workout_detail(activity_id, dashboard.trace)


@app.get("/api/workouts/{activity_id}/laps")
def workout_laps(activity_id: int):
    return _workout_detail(activity_id, dashboard.lap_comparison)


@app.get("/api/workouts/{activity_id}/session")
def workout_session(activity_id: int):
    return _workout_detail(activity_id, dashboard.session)
