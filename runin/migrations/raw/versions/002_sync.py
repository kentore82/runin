"""Record and resume individual archive requests."""
from alembic import op

revision = "raw_002"
down_revision = "raw_001"


def upgrade():
    op.execute("""
        CREATE TABLE sync_runs (
            id INTEGER PRIMARY KEY,
            scope TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL CHECK(status IN ('running','partial','completed'))
        )
    """)
    op.execute("""
        CREATE TABLE sync_items (
            run_id INTEGER NOT NULL REFERENCES sync_runs(id),
            object_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending','created','updated','unchanged','empty','failed')),
            attempts INTEGER NOT NULL DEFAULT 0,
            last_attempt_at TEXT,
            error_code TEXT,
            raw_object_id INTEGER REFERENCES raw_objects(id),
            PRIMARY KEY(run_id, object_type, source_id)
        )
    """)
    op.create_index("ix_sync_scope", "sync_runs", ["scope", "status"])
    op.create_index("ix_sync_status", "sync_items", ["run_id", "status"])
