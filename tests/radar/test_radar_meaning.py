"""Offline tests for packages/radar/meaning.py with hand-made vectors."""
from pathlib import Path
import sys
import unittest

try:
    import numpy  # noqa: F401
except ImportError:
    raise unittest.SkipTest('needs numpy')

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'packages/radar'))
import meaning as mn  # noqa: E402
import rank as rk  # noqa: E402


def row(n, title, hour=0, lang='en', source='bbc_world', kind='media', day='2026-12-21'):
    return {'id': str(n), 'key': rk.title_key(title), 'title': title, 'titles': [rk.tokens(title)], 'hour': hour, 'lang': lang,
            'source_id': source, 'source_kind': kind, 'alone': False, 'source_published_at': day + 'T12:00:00Z'}


def groups(rows, vectors, answers=None):
    vec = {r['key']: mn.pack(v) for r, v in zip(rows, vectors)}
    return sorted(sorted(i['id'] for i in g) for g in mn.group(rows, vec, answers or {}, 0.6, 0.4))


class MeaningTests(unittest.TestCase):
    def test_chinese_and_english_reports_meet(self):
        rows = [row(1, 'China confirms MERS cases'), row(2, '新疆報告三例病例', lang='zh')]
        self.assertEqual(groups(rows, [[1, 0], [.95, .31]]), [['1', '2']])

    def test_a_bridge_headline_does_not_chain_two_events(self):
        rows = [row(1, 'Congress passes chip curbs'), row(2, 'Congress approves chip curbs'), row(3, 'Leader meets president in Florida'),
                row(4, 'Leader to meet president in Florida'), row(5, 'Leader to meet president, Congress passes chip curbs')]
        out = groups(rows, [[1, 0, 0], [1, .1, 0], [0, 1, 0], [.1, 1, 0], [.7, .7, 0]])
        self.assertFalse(any('1' in g and '3' in g for g in out))

    def test_wide_event_lists_its_developments(self):
        def part(n, title, vec, source, hour):
            r = {**row(n, title, hour, source=source), 'publisher': source, 'url': f'https://x.test/{n}', 'time': f'2026-12-21T{hour:02}:00:00Z', 'first_seen_at': f'2026-12-21T{hour:02}:05:00Z', 'exact': True}
            return r, vec
        rows = [part(n, f'Missiles hit the capital {n}', [1, 0, 0], s, 9) for n, s in enumerate('abc')]
        rows += [part(10 + n, f'Bridge traffic halted {n}', [0, 1, 0], s, 5) for n, s in enumerate('abc')]
        items = [r for r, _ in rows]
        vec = {r['key']: mn.pack(v) for r, v in rows}
        event = {'id': '0', 'middle': '2026-12-21T05:00:00Z'}

        out = rk.developments(items, event, vec, {})
        self.assertEqual([p[0][:6] for p in out], ['Bridge'])
        self.assertEqual(event['middle'], '2026-12-21T09:00:00Z')

    def test_new_turn_revives_an_old_event(self):
        def part(n, title, vec, source, hour):
            return {**row(n, title, hour, source=source), 'publisher': source, 'url': f'https://x.test/{n}', 'time': f'2026-12-21T{hour:02}:00:00Z', 'first_seen_at': f'2026-12-21T{hour:02}:05:00Z', 'exact': True}, vec
        rows = [part(n, f'Congress passes chip bill {n}', [1, 0, 0], s, 3) for n, s in enumerate('abc')]
        rows += [part(10 + n, f'President doubts he will sign {n}', [0, 1, 0], s, 17) for n, s in enumerate('abc')]
        event = {'id': '0', 'middle': '2026-12-21T03:00:00Z'}
        rk.developments([r for r, _ in rows], event, {r['key']: mn.pack(v) for r, v in rows}, {})
        self.assertEqual(event['middle'], '2026-12-21T17:00:00Z')
        self.assertEqual([t[1][:9] for t in event['turns'] if t[0] > '2026-12-21T12'], ['President'])

    def test_two_wikipedia_lines_of_one_day_stay_apart(self):
        rows = [row(1, 'Five people are killed when a bus crashes', source='wiki_current'), row(2, 'Twelve people are killed when a bus crashes', source='wiki_current')]
        self.assertEqual(groups(rows, [[1, 0], [1, 0]]), [['1'], ['2']])

    def test_same_words_far_apart_in_time_stay_apart(self):
        rows = [row(1, 'Bus crash kills five'), row(2, 'Bus crash kills five people', hour=80)]
        self.assertEqual(groups(rows, [[1, 0], [1, 0]]), [['1'], ['2']])

    def test_a_clear_no_blocks_a_chain(self):
        rows = [row(1, 'Alpha opens models'), row(2, 'Partners wanted for Ada'), row(3, 'Restrictions loosened')]
        a, b, c = (r['key'] for r in rows)
        vec = [[1, 0, 0], [.7, .7, 0], [.7, .1, .7]]
        yes = {f'{a}|{b}': {'p': .95}, f'{a}|{c}': {'p': .93}}
        self.assertEqual(groups(rows, vec, yes), [['1', '2', '3']])
        self.assertEqual(groups(rows, vec, {**yes, f'{b}|{c}': {'p': .2}}), [['1', '2'], ['3']])


if __name__ == '__main__':
    unittest.main()
