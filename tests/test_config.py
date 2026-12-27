import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch

from runin.config import Settings
from runin.scheduler import slot


class SettingsTest(unittest.TestCase):
    def test_defaults(self):
        config = Settings({})
        self.assertEqual(config.hours, (7, 11, 18, 22))
        self.assertEqual(config.timezone.key, 'Europe/Oslo')
        self.assertEqual(config.start, date(2024, 7, 1))
        self.assertEqual(config.long_run_km, 18)
        self.assertEqual(config.timeout, 30)
        self.assertEqual(config.tile_origin, 'https://tile.openstreetmap.org')

    def test_custom_schedule_before_first_slot(self):
        config = Settings(dict(RUNIN_TIMEZONE='UTC', RUNIN_SYNC_HOURS='16, 08'))
        with patch('runin.scheduler.settings', config):
            self.assertEqual(slot(datetime(2026, 1, 1, 5, tzinfo=timezone.utc)),
                             datetime(2025, 12, 31, 16, tzinfo=timezone.utc))

    def test_invalid_settings(self):
        for name, values in {
            'TIMEZONE': ['Unknown/Invalid'],
            'SYNC_HOURS': ['', '0,24', '01,1', '6:00'],
            'HISTORY_START': ['2026-02-30', '9999-12-31'],
            'LONG_RUN_KM': ['0', 'nan', '-1'],
            'GARMIN_TIMEOUT': ['inf', 'slow', '-5'],
            'MAP_TILE_URL': ['http://example.org/{z}/{x}/{y}', 'https://example.org/{z}',
                             'https://user@example.org/{z}/{x}/{y}', 'https://a;/{z}/{x}/{y}'],
        }.items():
            key = 'RUNIN_' + name
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, key):
                    Settings({key: value})
