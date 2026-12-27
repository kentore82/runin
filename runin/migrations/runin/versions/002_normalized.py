"""Normalized activity and daily observations. All instants are UTC ISO strings."""
from alembic import op

revision = "runin_002"
down_revision = "runin_001"


def upgrade():
    op.execute("""
        CREATE TABLE activities (
            activity_id INTEGER PRIMARY KEY, local_date TEXT NOT NULL,
            start_utc TEXT NOT NULL, timezone TEXT, title TEXT, description TEXT,
            subtype TEXT NOT NULL, environment TEXT NOT NULL,
            distance_m REAL, elapsed_s REAL, timer_s REAL, moving_s REAL,
            avg_hr REAL, max_hr REAL, avg_cadence_spm REAL, ascent_m REAL, descent_m REAL,
            load REAL, aerobic_effect REAL, anaerobic_effect REAL, calories REAL,
            feel_raw INTEGER, rpe_raw INTEGER,
            processing_id INTEGER NOT NULL REFERENCES processing_runs(id)
        )
    """)
    op.create_index("ix_activity_date", "activities", ["local_date", "environment"])
    op.execute("""
        CREATE TABLE activity_laps (
            activity_id INTEGER REFERENCES activities ON DELETE CASCADE,
            lap_number INTEGER, start_utc TEXT NOT NULL, elapsed_s REAL, timer_s REAL,
            distance_m REAL, avg_hr REAL, max_hr REAL, avg_cadence_spm REAL,
            avg_speed_mps REAL, trigger_type TEXT, intensity TEXT, fields_json TEXT,
            PRIMARY KEY(activity_id,lap_number)
        ) WITHOUT ROWID
    """)
    op.execute("""
        CREATE TABLE activity_samples (
            activity_id INTEGER REFERENCES activities ON DELETE CASCADE,
            sequence INTEGER, timestamp_utc TEXT NOT NULL, elapsed_s REAL,
            distance_m REAL, hr_bpm INTEGER, cadence_spm REAL, speed_mps REAL,
            altitude_m REAL, latitude_deg REAL, longitude_deg REAL, power_w REAL,
            ground_contact_ms REAL, vertical_oscillation_mm REAL, vertical_ratio_pct REAL,
            step_length_mm REAL, contact_balance_pct REAL, temperature_c REAL,
            respiration_brpm REAL, extra_json TEXT,
            PRIMARY KEY(activity_id,sequence)
        ) WITHOUT ROWID
    """)
    op.create_index("ix_samples_time", "activity_samples", ["activity_id", "timestamp_utc"])
    op.execute("""
        CREATE TABLE timer_events (
            activity_id INTEGER REFERENCES activities ON DELETE CASCADE,
            sequence INTEGER, timestamp_utc TEXT NOT NULL, event_type TEXT NOT NULL,
            PRIMARY KEY(activity_id,sequence)
        ) WITHOUT ROWID
    """)
    op.execute("""
        CREATE TABLE daily_health (
            day TEXT PRIMARY KEY NOT NULL, resting_hr REAL, stress_avg REAL, stress_max REAL,
            battery_high REAL, battery_low REAL, battery_charged REAL, battery_drained REAL,
            steps INTEGER, active_kcal REAL, spo2_pct REAL, respiration_brpm REAL,
            hrv_ms REAL, hrv_week_ms REAL, hrv_low_ms REAL, hrv_high_ms REAL,
            hrv_status TEXT, processing_id INTEGER NOT NULL REFERENCES processing_runs(id)
        )
    """)
    op.execute("""
        CREATE TABLE sleep (
            day TEXT PRIMARY KEY NOT NULL REFERENCES daily_health ON DELETE CASCADE,
            start_utc TEXT, end_utc TEXT, duration_s INTEGER, score INTEGER,
            deep_s INTEGER, light_s INTEGER, rem_s INTEGER, awake_s INTEGER,
            avg_hr REAL, respiration_brpm REAL
        )
    """)
    op.execute("""
        CREATE TABLE hrv_samples (
            day TEXT REFERENCES daily_health ON DELETE CASCADE,
            sequence INTEGER, timestamp_utc TEXT NOT NULL, hrv_ms REAL,
            PRIMARY KEY(day,sequence)
        ) WITHOUT ROWID
    """)
    op.create_index("ix_hrv_time", "hrv_samples", ["timestamp_utc"])
