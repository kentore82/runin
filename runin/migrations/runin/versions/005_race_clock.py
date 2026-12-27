"""Record race-only boundaries and refresh affected historical splits."""
from alembic import op

from runin.races import race_splits

revision = "runin_005"
down_revision = "runin_004"


def upgrade():
    db = op.get_bind()
    db.exec_driver_sql("ALTER TABLE races ADD COLUMN race_start_s REAL")
    db.exec_driver_sql("ALTER TABLE races ADD COLUMN race_end_s REAL")
    races = db.exec_driver_sql("""
        SELECT activity_id, official_distance_m, start_utc
        FROM races JOIN activities USING(activity_id)
    """).mappings().all()
    for row in races:
        aid = row["activity_id"]
        events = db.exec_driver_sql("""
            SELECT timestamp_utc,event_type FROM timer_events WHERE activity_id=? ORDER BY sequence
        """, (aid,)).mappings().all()
        if len(events) < 4:
            continue
        samples = db.exec_driver_sql("""
            SELECT elapsed_s,distance_m,hr_bpm,cadence_spm FROM activity_samples
            WHERE activity_id=? ORDER BY sequence
        """, (aid,)).mappings().all()
        race = dict(row)
        result = race_splits(race, row["start_utc"], samples, events)
        if "race_start_s" not in race or not result:
            continue
        db.exec_driver_sql("""
            UPDATE races SET race_start_s=?,race_end_s=?,recorded_time_s=? WHERE activity_id=?
        """, (race["race_start_s"],race["race_end_s"],race["recorded_time_s"],aid))
        db.exec_driver_sql("DELETE FROM race_splits WHERE activity_id=?", (aid,))
        db.exec_driver_sql("""
            INSERT INTO race_splits(activity_id,split_number,distance_m,split_s,cumulative_s,
                                    mean_hr,mean_cadence_spm)
            VALUES(:activity_id,:split_number,:distance_m,:split_s,:cumulative_s,
                   :mean_hr,:mean_cadence_spm)
        """, result)
