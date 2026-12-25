"""The phone notifier: rare, never at night, never twice."""
import contextlib
import datetime as dt
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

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


    def test_first_message_says_it_works_and_the_topic_is_never_printed(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / 'index.html').write_text('const D={"generated_at":"2026-12-24T20:00:00Z","events":[]};')
            argv = ['x', '--data', str(d), '--page', str(d / 'index.html')]
            out, sent = io.StringIO(), []
            with mock.patch.dict('os.environ', {'NTFY_TOPIC': 'secret-topic'}), mock.patch('sys.argv', argv), contextlib.redirect_stdout(out):
                with mock.patch.object(nt.urllib.request, 'urlopen', side_effect=OSError('secret-topic')):
                    nt.main()
                self.assertFalse((d / 'sent.json').exists())
                with mock.patch.object(nt.urllib.request, 'urlopen', side_effect=lambda r, timeout: sent.append(r.data) or io.BytesIO()):
                    nt.main()
                    nt.main()
            self.assertEqual(len(sent), 1)
            self.assertNotIn('secret-topic', out.getvalue() + (d / 'sent.json').read_text())


if __name__ == '__main__':
    unittest.main()
