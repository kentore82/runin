"""Backfill peak HR using the same distance buckets as mean HR."""
from alembic import op

from runin.races import splits

revision = "runin_006"
down_revision = "runin_005"


def upgrade():
    db = op.get_bind()
    db.exec_driver_sql("ALTER TABLE race_splits ADD COLUMN max_hr INTEGER")
    for aid, start, end in db.exec_driver_sql(
        "SELECT activity_id,race_start_s,race_end_s FROM races"
    ).all():
        samples = db.exec_driver_sql("""
            SELECT elapsed_s,distance_m,hr_bpm FROM activity_samples
            WHERE activity_id=? AND (? IS NULL OR elapsed_s BETWEEN ? AND ?)
            AND distance_m IS NOT NULL ORDER BY sequence
        """, (aid, start, start, end)).all()
        if not samples:
            continue
        baseline = samples[0][1] if start else 0
        rows = splits(aid, (dict(elapsed_s=t-(start or 0),distance_m=d-baseline,hr_bpm=hr)
                            for t,d,hr in samples))
        if rows:
            db.exec_driver_sql("""
                UPDATE race_splits SET max_hr=:max_hr
                WHERE activity_id=:activity_id AND split_number=:split_number
            """, rows)
