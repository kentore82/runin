"""Minimal Personal API client. No redirects or logging of headers or bodies."""
import http.client
import time
import threading
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from runin.config import settings


class ImportFailure(Exception):
    """Only pass fixed error codes to this exception."""


_connections = threading.local()


def request(path, authorization, method):
    if not hasattr(_connections, "conn"):
        _connections.conn = http.client.HTTPSConnection("personal.connectapi.garmin.com", timeout=settings.timeout)
    conn = _connections.conn
    try:
        conn.request(method, path, headers={"Authorization": authorization})
        response = conn.getresponse()
        return response.status, response.getheader("Retry-After"), response.read()
    except Exception:
        conn.close()
        raise


def retry_delay(header, attempt):
    if not header:
        return 2 ** attempt
    if header.isdigit():
        return int(header)
    try:
        return max(0, (parsedate_to_datetime(header) - datetime.now(timezone.utc)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return 2 ** attempt


class Garmin:
    def __init__(self, key, send=request, sleep=time.sleep):
        self._key = key
        self.lock = threading.Lock()
        self._token = None
        self.send = send
        self.sleep = sleep

    def fetch(self, path, auth, method="GET"):
        for attempt in range(3):
            try:
                status, wait, data = self.send(path, auth, method)
            except (OSError, http.client.HTTPException):
                status, wait = 0, None
            if status == 200:
                return data
            if status == 204 and method == "GET":
                return None
            if status not in (0, 408, 429, 500, 502, 503, 504) or attempt == 2:
                raise ImportFailure(f"http_{status}" if status else "connection")
            self.sleep(retry_delay(wait, attempt))

    def get(self, path):
        for attempt in range(2):
            with self.lock:
                if not self._token:
                    data = self.fetch(
                        "/personalapitoken-service/personal-api/personal-api-key/token",
                        "ApiKey " + self._key, "POST",
                    )
                    self._token = data.decode("ascii").strip()
                    if not self._token or not self._token.isprintable():
                        raise ImportFailure("invalid_token")
                token = self._token
            try:
                return self.fetch(path, "Bearer " + token)
            except ImportFailure as exc:
                if str(exc) != "http_401" or attempt:
                    raise
                with self.lock:
                    if token == self._token:
                        self._token = None
