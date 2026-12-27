"""Workout interpretation, interval observations and race splits."""
from alembic import op

revision = "runin_003"
down_revision = "runin_002"


def upgrade():
    op.execute("""
        CREATE TABLE workout_families (
            family TEXT PRIMARY KEY NOT NULL, basis TEXT NOT NULL, work_length INTEGER
        )
    """)
    op.execute("""
        CREATE TABLE workouts (
            activity_id INTEGER PRIMARY KEY REFERENCES activities ON DELETE CASCADE,
            family TEXT REFERENCES workout_families, category TEXT NOT NULL,
            status TEXT NOT NULL, environment TEXT NOT NULL, incline_pct REAL,
            incline_source TEXT, reported_recovery_s REAL, typical_recovery_s REAL,
            completed_reps INTEGER NOT NULL, flags TEXT NOT NULL
        )
    """)
    op.create_index("ix_family", "workouts", ["family","environment","incline_pct","reported_recovery_s"])
    op.execute("""
        CREATE TABLE workout_intervals (
            activity_id INTEGER REFERENCES workouts ON DELETE CASCADE,
            rep INTEGER, block INTEGER, lap_number INTEGER,
            start_utc TEXT, duration_s REAL, window_offset_s INTEGER,
            hr_count INTEGER, cadence_count INTEGER, mean_hr REAL, max_hr REAL, mean_cadence_spm REAL, mean_fit_cadence_spm REAL,
            recovery_s REAL, min_recovery_hr REAL, nominal_recovery_s REAL, recovery_deviation INTEGER,
            recorded_pace_s_km REAL, reported_pace_s_km REAL, effective_pace_s_km REAL,
            PRIMARY KEY(activity_id,rep),
            FOREIGN KEY(activity_id,lap_number) REFERENCES activity_laps
        ) WITHOUT ROWID
    """)
    op.create_index("ix_pace","workout_intervals",["effective_pace_s_km","activity_id"])
    op.execute("""
        CREATE TABLE lactate_measurements (
            id INTEGER PRIMARY KEY, activity_id INTEGER REFERENCES workouts ON DELETE CASCADE,
            rep INTEGER, reported_rep INTEGER, mmol_l REAL NOT NULL, source TEXT, status TEXT,
            FOREIGN KEY(activity_id,rep) REFERENCES workout_intervals ON DELETE CASCADE
        )
    """)
    op.execute("""
        CREATE TABLE races (
            activity_id INTEGER PRIMARY KEY REFERENCES workouts ON DELETE CASCADE,
            name TEXT NOT NULL, category TEXT NOT NULL, official_distance_m REAL,
            official_time_s INTEGER, recorded_time_s REAL, result_source TEXT, official_pace_s_km REAL
        )
    """)
    op.execute("""
        CREATE TABLE race_splits (
            activity_id INTEGER REFERENCES races ON DELETE CASCADE, split_number INTEGER,
            distance_m REAL, split_s REAL, cumulative_s REAL, mean_hr REAL, mean_cadence_spm REAL, mean_fit_cadence_spm REAL,
            PRIMARY KEY(activity_id,split_number)
        ) WITHOUT ROWID
    """)
