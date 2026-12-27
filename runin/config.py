"""Non-secret settings shared by the dashboard, scheduler and import commands."""
import os
import re
from datetime import date, datetime
from math import isfinite
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class Settings:
    def __init__(self, env):
        def read(name, default, parse):
            try:
                return parse(env.get(name, default).strip())
            except (ValueError, OverflowError, ZoneInfoNotFoundError):
                raise ValueError(f"Invalid {name}") from None

        self.timezone = read("RUNIN_TIMEZONE", "Europe/Oslo", ZoneInfo)
        self.start = read("RUNIN_HISTORY_START", "2024-07-01", date.fromisoformat)
        if self.start > datetime.now(self.timezone).date():
            raise ValueError("RUNIN_HISTORY_START cannot be in the future")
        self.hours = read("RUNIN_SYNC_HOURS", "07,11,18,22", _hours)
        self.long_run_km = read("RUNIN_LONG_RUN_KM", "18", _positive)
        self.timeout = read("RUNIN_GARMIN_TIMEOUT", "30", _positive)
        self.tile_url = read("RUNIN_MAP_TILE_URL", "https://tile.openstreetmap.org/{z}/{x}/{y}.png", _tiles)
        self.tile_origin = "https://" + urlsplit(self.tile_url).netloc


def _hours(value):
    if not re.fullmatch(r"[0-9]{1,2}(?:\s*,\s*[0-9]{1,2})*", value):
        raise ValueError
    hours = [int(part) for part in value.split(",")]
    if min(hours) < 0 or max(hours) > 23 or len(set(hours)) != len(hours):
        raise ValueError
    return tuple(sorted(hours))


def _positive(value):
    number = float(value)
    if not isfinite(number) or number <= 0:
        raise ValueError
    return number


def _tiles(value):
    # The origin enters CSP and the template is public. Accept only HTTPS paths.
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?/[a-zA-Z0-9._/{}-]+", value):
        raise ValueError
    url = urlsplit(value)
    if not url.hostname or url.port == 0:
        raise ValueError
    for token in ("{z}", "{x}", "{y}"):
        if value.count(token) != 1:
            raise ValueError
    if re.search(r"[{}]", re.sub(r"\{[zxy]\}", "", value)):
        raise ValueError
    return value


settings = Settings(os.environ)
