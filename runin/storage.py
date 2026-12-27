"""SQLite connections and independent, forward-only migration histories."""
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import URL, create_engine, event
from sqlalchemy.pool import NullPool

MIGRATIONS = Path(__file__).with_name("migrations")
DATABASES = ("raw", "runin")


def engine_for(path):
    engine = create_engine(
        URL.create("sqlite", database=str(path)),
        poolclass=NullPool,
        connect_args={"timeout": 5},
    )

    @event.listens_for(engine, "connect")
    def configure(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


def initialize(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    revisions = {}
    for name in DATABASES:
        config = Config()
        config.set_main_option("path_separator", "os")
        config.set_main_option("script_location", str(MIGRATIONS))
        config.set_main_option("version_locations", str(MIGRATIONS / name / "versions"))
        revisions[name] = ScriptDirectory.from_config(config).get_current_head()
        with engine_for(directory / f"{name}.sqlite").begin() as connection:
            # sqlite3's legacy transaction mode otherwise commits DDL immediately.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
    return revisions


def ready(directory, revisions):
    for name in DATABASES:
        path = directory / f"{name}.sqlite"
        if not path.is_file():
            return False
        with engine_for(path).connect() as connection:
            version = connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar_one()
            if version != revisions[name]:
                return False
    return True
