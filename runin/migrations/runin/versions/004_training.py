"""Observed Garmin zone configurations, training coverage and weight readings."""
from alembic import op

revision = "runin_004"
down_revision = "runin_003"


def upgrade():
    op.execute("""
        CREATE TABLE zone_definitions (
            raw_id INTEGER PRIMARY KEY, observed_at TEXT NOT NULL, sport TEXT NOT NULL,
            floor1 INTEGER NOT NULL, floor2 INTEGER NOT NULL, floor3 INTEGER NOT NULL,
            floor4 INTEGER NOT NULL, floor5 INTEGER NOT NULL, max_hr INTEGER
        )
    """)
    op.execute("""
        CREATE TABLE zone_coverage (
            activity_id INTEGER PRIMARY KEY REFERENCES activities ON DELETE CASCADE,
            definition_id INTEGER NOT NULL REFERENCES zone_definitions,
            assumed INTEGER NOT NULL, version INTEGER NOT NULL,
            unallocated_m REAL, overcount_m REAL, timer_difference_s REAL
        )
    """)
    op.execute("""
        CREATE TABLE activity_zones (
            activity_id INTEGER REFERENCES zone_coverage ON DELETE CASCADE,
            zone TEXT NOT NULL, duration_s REAL NOT NULL, distance_m REAL NOT NULL,
            PRIMARY KEY(activity_id,zone)
        ) WITHOUT ROWID
    """)
    op.execute("""
        CREATE TABLE weight_measurements (
            timestamp_utc TEXT PRIMARY KEY NOT NULL, day TEXT NOT NULL,
            weight_kg REAL NOT NULL CHECK(weight_kg>0), bmi REAL, body_fat_pct REAL,
            body_water_pct REAL, fields_json TEXT NOT NULL, raw_id INTEGER NOT NULL
        )
    """)
    op.create_index("ix_weight_day", "weight_measurements", ["day"])
