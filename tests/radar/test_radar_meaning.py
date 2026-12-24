"""Offline tests for packages/radar/meaning.py with hand-made vectors."""
import json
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

    def test_trust_counts_only_reports_of_the_headline(self):
        w = json.loads((ROOT / 'packages/radar/weights.json').read_text())
        names = ['Reuters', 'BBC', 'AP News', 'NPR']
        base = {'exact': True, 'first_seen_at': '2026-12-21T09:05:00Z', 'url': 'https://x.test/', 'time': '2026-12-21T09:00:00Z'}
        words = ['Ports attacked by hackers', 'Hospital systems offline after breach', 'Minister blames gangs for wave', 'Agencies shut online services']
        rows = [{**row(n, t, 9), **base, 'publisher': p} for n, (t, p) in enumerate(zip(words, names))]
        lead = {**row(9, 'Vendor says calls jumped 3,000%', 9), **base, 'publisher': 'TechCrunch'}
        event = {'id': '9', 'middle': base['time'], 'trust': '较高', 'trust_why': ['5 家主流媒体各自在报'], 'hold': False}
        vec = {**{r['key']: mn.pack([1, 0]) for r in rows}, lead['key']: mn.pack([0, 1])}
        rk.developments(rows + [lead], event, vec, {}, w)
        self.assertNotEqual(event['trust'], '较高')
        self.assertTrue(any('整件事有' in x or '没有主流' in x for x in event['trust_why']), event['trust_why'])

    def test_a_stranger_is_taken_out_of_a_wide_event(self):
        rows = [{**row(n, f'Lender agrees loan for country one, report {n}'), 'publisher': p} for n, p in enumerate(['A', 'B', 'C', 'D'])]
        rows += [{**row(10 + n, f'Lender agrees bailout for country two, note {n}'), 'publisher': p} for n, p in enumerate(['A', 'B'])]
        vec = {r['key']: mn.pack([1, .0, .02 * n]) for n, r in enumerate(rows[:4])} | {r['key']: mn.pack([.45, .893, .02 * n]) for n, r in enumerate(rows[4:])}
        small, large = mn.SMALL, mn.LARGE
        mn.SMALL, mn.LARGE = 0.45, 0.30
        try:
            together = mn.group(rows, vec, {}, 0.6, 0.4)
            self.assertEqual(len(together), 1)
            asked = mn.doubts(rows, vec, {})
            self.assertEqual(len(asked), 1)
            by = {r['id']: r['key'] for r in rows}
            key = '|'.join(sorted(by[i] for i in asked[0]))
            self.assertEqual(sorted(len(g) for g in mn.group(rows, vec, {key: {'p': 0.03}}, 0.6, 0.4)), [2, 4])
            self.assertEqual(len(mn.group(rows, vec, {key: {'p': 0.3}}, 0.6, 0.4)), 1)
            self.assertEqual(mn.doubts(rows, vec, {key: {'p': 0.3}}), [])
        finally:
            mn.SMALL, mn.LARGE = small, large

    def test_headline_is_what_most_outlets_say(self):
        w = json.loads((ROOT / 'packages/radar/weights.json').read_text())
        rows = [{**row(n, t, h), 'publisher': p} for n, (t, p, h) in enumerate([
            ('Actor dies at 96', 'Reuters', 1), ('Famous actor dies aged 96', 'BBC', 2), ('Actor, screen legend, dead at 96', 'AP News', 3), ('He found paradise in a small town', 'NPR', 9)])]
        vec = {r['key']: mn.pack(v) for r, v in zip(rows, [[1, 0], [1, .1], [1, .15], [.5, .9]])}
        self.assertIn('96', rk.headline(rows, {}, vec, w, lambda i: False)['title'])

    def test_neighbours_are_events_of_one_affair(self):
        vec = {'a': mn.pack([1, 0]), 'b': mn.pack([.9, .4]), 'c': mn.pack([0, 1])}
        out = mn.neighbours([['a'], ['b'], ['c']], vec)
        self.assertEqual([[n for n, _ in x] for x in out], [[1], [0], []])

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
