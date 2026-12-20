import unittest
import tempfile
from datetime import date, datetime
from pathlib import Path

import backfill_reviews as bf


class BackfillTests(unittest.TestCase):
    def setUp(self):
        self.start, self.end = date(2026, 9, 30), date(2026, 10, 9)
        self.dates = ['2026-09-30', '2026-10-08', '2026-10-09']
        self.now = datetime(2026, 10, 9, 17, tzinfo=bf.CN)

    def test_skip_holidays_and_existing_records(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            (cache/'2026-10-08.json').touch()
            self.assertEqual(bf.plan(self.start, self.end, self.dates, cache, self.now),
                             ['2026-09-30', '2026-10-09'])

    def test_reject_partial_or_unclosed(self):
        with tempfile.TemporaryDirectory() as folder:
            for days, now in [(self.dates[::2], self.now), (self.dates, self.now.replace(hour=16))]:
                with self.assertRaises(ValueError):
                    bf.plan(self.start, self.end, days, Path(folder), now)

    def test_bad_data_stays_unknown(self):
        def unavailable(*args):
            raise ValueError('no data')
        entry = dict(date=self.dates[-1], previous=self.dates[-2], changes={}, warnings=[])
        bf.fill(entry, unavailable, unavailable)
        self.assertNotIn('limit_down', entry)
        self.assertNotIn('broker_limit_up', entry)
        self.assertEqual(entry['changes'], {})
        self.assertEqual(len(entry['warnings']), 4)
        self.assertIn('事后补录', entry['source'])

    def test_quote_days(self):
        entry = dict(date=self.dates[1], previous=self.dates[0], changes={}, warnings=[])
        bf.fill(entry, lambda code, d: self.dates.index(d), lambda *args: '')
        for code in ['cs932000', 'hkHSI']:
            self.assertEqual(entry['changes'][code], [0, 1])


if __name__ == '__main__':
    unittest.main()
