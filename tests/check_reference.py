"""Optional offline check using private/reference.md and the local database. Run from the repo root."""
import csv
import re
import sqlite3
from contextlib import closing
from pathlib import Path


def verify(db, document):
    sessions = re.findall(r'Original file: .activity_(\d+)\.tcx.\s+```csv\n(.*?)```', document, re.S)
    if len(sessions) != 2:
        raise ValueError("Expected two documented reference sessions")
    checked = recoveries = 0
    for aid, block in sessions:
        rows = db.execute("""
            SELECT rep,mean_hr,max_hr,mean_cadence_spm,min_recovery_hr
            FROM workout_intervals WHERE activity_id=? ORDER BY rep
        """, (int(aid),))
        for actual, expected in zip(rows, csv.reader(block.splitlines()[1:]), strict=True):
            rep, _, hr, peak, cadence, recovery, _ = expected
            targets = (int(rep),float(hr),int(peak),float(cadence),int(recovery) if recovery else None)
            for name, value, target in zip(("rep","hr","peak","cadence","recovery"),actual,targets):
                if value != target and (value is None or target is None or abs(value-target)>0.0005):
                    raise ValueError(f"Mismatch at rep {rep} in {name}")
            checked += 1
            recoveries += bool(recovery)
    print(f"Reference checks passed: {checked} reps, {recoveries} recoveries")


if __name__ == "__main__":
    with closing(sqlite3.connect("file:data/runin.sqlite?mode=ro", uri=True)) as db:
        verify(db, Path("private/reference.md").read_text())
