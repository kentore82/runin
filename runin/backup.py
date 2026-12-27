"""Create a consistent local pair and test restoring each database."""
import fcntl
import os
import sqlite3
import sys
import tempfile
from contextlib import ExitStack
from contextlib import closing
from pathlib import Path


def backup(root, dest):
    with ExitStack() as stack, tempfile.TemporaryDirectory() as tmp:
        for filename in (".sync.lock", ".process.lock"):
            lock = stack.enter_context((root / filename).open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        dest.mkdir(mode=0o700)
        for name in ("raw.sqlite", "runin.sqlite"):
            with (closing(sqlite3.connect((root/name).resolve().as_uri()+"?mode=ro", uri=True)) as src,
                  closing(sqlite3.connect(dest/name)) as copy,
                  closing(sqlite3.connect(Path(tmp)/name)) as restored):
                src.backup(copy)
                copy.backup(restored)
                if (restored.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or
                        restored.execute("PRAGMA foreign_key_check").fetchone()):
                    raise RuntimeError("restore check failed")
                print(name, "restore verified")


if __name__ == "__main__":
    os.umask(0o077)
    backup(Path(os.getenv("RUNIN_DATA_DIR", "data")), Path(sys.argv[1]))
