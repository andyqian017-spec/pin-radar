"""Offline tests for packages/radar/judge.py with a fake model."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'packages/radar'))
import judge as jd  # noqa: E402

NOW = '2026-12-21T22:00:00Z'


def item(n, title, lang='en', source='bbc_world', domain='world_politics'):
    return {'id': str(n), 'source_id': source, 'publisher': source, 'title': title, 'url': f'https://x.test/{n}', 'summary': '',
            'domain': domain, 'lang': lang, 'source_kind': 'media', 'source_published_at': '2026-12-21T20:00:00Z',
            'first_seen_at': NOW, 'last_seen_at': NOW}


class Fake:
    def __init__(self):
        self.calls = []

    def choose(self, system, user, allowed):
        self.calls.append((allowed, user))
        if allowed == 'YN':
            return {'Y': 0.95, 'N': 0.05}
        if allowed.startswith('AEP'):
            return {'P': 1.0}
        if allowed == 'NF':
            return {'N': 1.0}
        if allowed == 'ABCDE':
            return {'A': 1.0}
        if 'broken' in user:
            raise ValueError('no usable answer')
        return {'4': 0.5, '5': 0.5} if 'attack' in user else {'1': 1.0}


class JudgeTests(unittest.TestCase):
    def run_once(self, items, model, d, budget=1000):
        (Path(d) / 'latest.json').write_text(json.dumps({'generated_at': NOW, 'items': items}))
        return jd.run(Path(d), model, budget)

    def test_rates_once_and_remembers(self):
        with tempfile.TemporaryDirectory() as d:
            model = Fake()
            rows = [item(1, 'Drone attack on market'), item(2, 'Cake recipe')]
            self.assertEqual(self.run_once(rows, model, d)['rated'], 2)
            n = len(model.calls)
            second = self.run_once(rows, model, d)
            self.assertEqual((second['rated'], len(model.calls)), (0, n))

    def test_minor_news_gets_one_question_only(self):
        with tempfile.TemporaryDirectory() as d:
            model = Fake()
            self.run_once([item(1, 'Cake recipe'), item(2, 'Drone attack on market')], model, d)
            asked = [allowed for allowed, user in model.calls if 'Cake' in user]
            self.assertEqual(asked, ['12345'])
            self.assertEqual(len([1 for _, user in model.calls if 'Drone' in user]), 6)  # weight, kind, feature, topic, single accident, matters elsewhere

    def test_bad_answer_is_skipped_not_guessed(self):
        with tempfile.TemporaryDirectory() as d:
            out = self.run_once([item(1, 'broken headline'), item(2, 'Drone attack on market')], Fake(), d)
            self.assertEqual((out['rated'], out['failed']), (1, 1))

    @unittest.skipUnless(importlib.util.find_spec('numpy'), 'needs numpy')
    def test_borderline_pair_is_joined_by_the_model(self):
        rows = [item(1, 'Drone attack on crowded market in Sudan'), item(2, 'Dozens die as traders come under fire attack')]
        near = {rows[0]['title']: [1, 0, 0], rows[1]['title']: [.75, .66, 0]}  # alike, not enough alone
        from meaning import pack
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'latest.json').write_text(json.dumps({'generated_at': NOW, 'items': rows}))
            out = jd.run(Path(d), Fake(), 1000, embed=lambda texts: [pack(near[t.split('. ')[0]]) for t in texts])
            self.assertEqual((out['embedded'], out['compared'], out['failed']), (2, 1, 0))
            book = json.loads((Path(d) / 'judge.json').read_text())
            book['vectors'] = json.loads((Path(d) / 'vectors.json').read_text())
            weights = json.loads((ROOT / 'packages/radar/weights.json').read_text())
            self.assertEqual(len(jd.rank.build(rows, weights, NOW, book)), 1)

    def test_a_yes_is_asked_again_in_the_other_order(self):
        class Moody:
            asked = 0
            def choose(self, system, user, allowed):
                Moody.asked += 1
                return {'Y': 0.87 if user.startswith('1: Farm') else 0.0}
        a, b = {'title': 'Farm bill signed', 'summary': ''}, {'title': 'Coal tariff signed', 'summary': ''}
        self.assertEqual(jd.both_ways(Moody(), 'x', a, b), (0.435, True))
        self.assertEqual(jd.both_ways(Moody(), 'x', b, a), (0.0, False))
        self.assertEqual(Moody.asked, 3)

    def test_most_promising_event_is_rated_first(self):
        with tempfile.TemporaryDirectory() as d:
            rows = [item(i, f'Small{i} item{i} note{i}') for i in range(20)]
            rows += [item(90 + n, 'Introducing GPT-7', source=s, domain='ai_cs') for n, s in enumerate(['openai_news', 'npr_news', 'verge'])]
            model = Fake()
            self.run_once(rows, model, d)
            self.assertIn('GPT-7', model.calls[0][1])

    def test_budget_stops_the_work(self):
        with tempfile.TemporaryDirectory() as d:
            ticks = iter(range(0, 100000, 10))
            (Path(d) / 'latest.json').write_text(json.dumps({'generated_at': NOW, 'items': [item(i, f'Topic{i} word{i} attack{i}') for i in range(50)]}))
            out = jd.run(Path(d), Fake(), 100, clock=lambda: next(ticks))
            self.assertLess(out['rated'], 50)


if __name__ == '__main__':
    unittest.main()
