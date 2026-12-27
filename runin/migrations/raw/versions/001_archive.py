"""Immutable resource versions. Sync bookkeeping follows in milestone 2."""
from alembic import op

revision = "raw_001"
down_revision = None


def upgrade():
    op.execute("""
        CREATE TABLE raw_objects (
            id INTEGER PRIMARY KEY,
            object_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            reference_date TEXT NOT NULL,
            retrieved_at TEXT NOT NULL,
            version INTEGER NOT NULL CHECK (version > 0),
            content_type TEXT NOT NULL,
            compression TEXT,
            content_hash TEXT NOT NULL,
            size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
            payload BLOB NOT NULL,
            UNIQUE (object_type, source_id, version)
        )
    """)
    op.create_index("ix_raw_date", "raw_objects", ["reference_date", "object_type"])
