"""Processing provenance. Archive IDs refer to the separate raw database."""
from alembic import op

revision = "runin_001"
down_revision = None


def upgrade():
    op.execute("""
        CREATE TABLE processing_runs (
            id INTEGER PRIMARY KEY,
            resource_key TEXT NOT NULL,
            processor TEXT NOT NULL,
            processor_version TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed')),
            quality_flags TEXT
        )
    """)
    op.create_index("ix_processing_resource", "processing_runs", ["resource_key", "processor", "id"])
    op.execute("""
        CREATE TABLE processing_inputs (
            processing_run_id INTEGER NOT NULL REFERENCES processing_runs(id),
            raw_object_id INTEGER NOT NULL,
            PRIMARY KEY (processing_run_id, raw_object_id)
        )
    """)
