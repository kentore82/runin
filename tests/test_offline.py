"""Exercise actual ASGI startup and persistence in an isolated data directory."""
import json
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


class OfflineStartupTest(unittest.TestCase):
    def start_and_check(self, root):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            listener.listen()
            command = [
                sys.executable, "-m", "uvicorn", "runin.app:app",
                "--fd", str(listener.fileno()), "--log-level", "warning", "--no-access-log",
            ]
            env = {"RUNIN_DATA_DIR": str(root), "PYTHONDONTWRITEBYTECODE": "1"}
            process = subprocess.Popen(command, env=env, pass_fds=(listener.fileno(),))
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                self.assertIsNone(process.poll(), "Server exited during startup")
                try:
                    with urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1) as result:
                        self.assertEqual(json.load(result)["status"], "ok")
                        return
                except (URLError, TimeoutError):
                    time.sleep(0.05)
            self.fail("Server failed to become ready")
        finally:
            process.terminate()
            process.wait(timeout=5)

    def test_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.start_and_check(root)
            for name in ("raw", "runin"):
                path = root / f"{name}.sqlite"
                self.assertEqual(path.stat().st_mode & 0o077, 0)
                db = sqlite3.connect(path)
                with db:
                    db.execute("CREATE TABLE persistence_check (value TEXT)")
                    db.execute("INSERT INTO persistence_check VALUES (?)", (name,))
                db.close()
            self.start_and_check(root)
            for name in ("raw", "runin"):
                db = sqlite3.connect(root / f"{name}.sqlite")
                self.assertEqual(db.execute("SELECT value FROM persistence_check").fetchone(), (name,))
                db.close()
