"""The phone notifier: rare, never at night, never twice."""
import datetime as dt
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'packages/radar'))
import notify as nt  # noqa: E402

NOON = dt.datetime(2026, 12, 24, 20, tzinfo=dt.timezone.utc)


def event(n, points=95, **more):
    return {'id': str(n), 'points': points, 'hold': False, 'trust': '较高', 'publishers': list('abcdef'), 'first_seen': '2026-12-24T18:00:00Z', 'm': [[f'm{n}', 0]], **more}


class NotifyTests(unittest.TestCase):
    def ids(self, events, sent=(), now=NOON):
        return [e['id'] for e in nt.chosen(events, list(sent), now)]

    def test_only_big_well_supported_fresh_news(self):
        self.assertEqual(self.ids([event(1), event(2, 80), event(3, trust='一般'), event(4, publishers=['a']), event(5, hold=True), event(6, first_seen='2026-12-23T18:00:00Z')]), ['1'])

    def test_at_most_three_a_day_and_never_twice(self):
        self.assertEqual(len(self.ids([event(n) for n in range(6)])), 3)
        sent = [{'id': 'old', 'day': '2026-12-24', 'm': ['m1']}]
        self.assertEqual(self.ids([event(1), event(2, near=[['old', 0.8]]), event(3)], sent), ['3'])

    def test_silent_at_night(self):
        self.assertEqual(self.ids([event(1)], now=dt.datetime(2026, 12, 24, 8, tzinfo=dt.timezone.utc)), [])


if __name__ == '__main__':
    unittest.main()
