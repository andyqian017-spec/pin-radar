"""Offline tests for packages/radar/rank.py, built from headlines seen in real runs."""
import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('radar_rank', ROOT / 'packages/radar/rank.py')
rk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rk)
W = json.loads((ROOT / 'packages/radar/weights.json').read_text())
NOW = '2026-12-21T22:00:00Z'


def item(n, source, title, hour=20, domain='ai_cs', kind='media', **k):
    t = f'2026-12-21T{hour:02}:00:00Z'
    return {'id': str(n), 'source_id': source, 'publisher': k.pop('publisher', source), 'title': title, 'url': f'https://x.test/{n}',
            'summary': '', 'domain': domain, 'lang': 'en', 'source_kind': kind, 'source_published_at': t,
            'first_seen_at': t, 'last_seen_at': NOW, **k}


class RankTests(unittest.TestCase):
    def test_nine_hour_old_model_release_beats_fresh_small_news(self):
        small = [item(i, 'verge', t, 21) for i, t in enumerate(['Halide camera app review', 'YouTube TV ends a feature', 'New laptop stand tested'])]
        events = rk.build(small + [item(9, 'openai_news', 'Introducing GPT-7', 13, kind='company')], W, NOW)
        self.assertEqual(events[0]['title'], 'Introducing GPT-7')
        self.assertIn(['新 AI 模型', 26], events[0]['reasons'])

    def test_same_model_headlines_become_one_event(self):
        rows = [item(1, 'techcrunch', 'Anthropic releases new Sonnet and Opus models'),
                item(2, 'techmeme', 'Anthropic releases Claude Opus 5.6 and Sonnet 5.6 for coding (Anna Lee/Bloomberg)', kind='editor', position=1),
                item(3, 'hn_front', 'Opus 5.6 and Sonnet 5.6', kind='editor', position=2, publisher='Hacker News')]
        events = rk.build(rows, W, NOW)
        self.assertEqual(len([e for e in events if '3' in e['members'] and '2' in e['members']]), 1)
        self.assertIn('Bloomberg', next(e for e in events if '2' in e['members'])['publishers'])

    def test_unrelated_stories_stay_apart(self):
        rows = [item(1, 'bbc_world', 'Two polar bears killed in Iceland after rare sighting', domain='world_politics'),
                item(2, 'guardian_world', 'Iceland volcano forces two villages to evacuate', domain='world_politics')]
        self.assertEqual(len(rk.build(rows, W, NOW)), 2)

    def test_developing_story_shows_newest_headline_and_time(self):
        rows = [item(1, 'cnbc_top', 'SpaceX aborts Starship Flight 16 test launch', 2),
                item(2, 'npr_news', 'SpaceX Starship Flight 16 test launch reaches orbit', 21)]
        events = rk.build(rows, W, NOW)
        self.assertEqual(len(events), 1)
        self.assertIn('reaches orbit', events[0]['title'])
        self.assertTrue(events[0]['time'].startswith('2026-12-21T21'))

    def test_repost_with_new_time_does_not_hide_newer_report(self):
        old = 'Russia suspends rail traffic on Kerch bridge after latest strike'
        rows = [item(1, 'guardian_world', old, 13, 'world_politics'), item(2, 'gnews_world', old, 20, 'world_politics', 'editor', position=3),
                item(3, 'bbc_world', 'Rail traffic resumes on Kerch bridge a day after strike', 19, 'world_politics')]
        events = rk.build(rows, W, NOW)
        self.assertEqual(len(events), 1)
        self.assertIn('resumes', events[0]['title'])

    def test_long_headline_joins_short_ones(self):
        rows = [item(1, 'cnbc_top', 'House passes AI export control bills, sending them to Trump amid Nvidia scandal'),
                item(2, 'techmeme', 'House votes 331-0 to pass a chip export control package with AI Overwatch, MATCH, and Chip Security acts, sending it to Trump after unanimous Senate approval', kind='editor', position=2)]
        self.assertEqual(len(rk.build(rows, W, NOW)), 1)

    def test_mers_reports_from_three_outlets_merge(self):
        rows = [item(1, 'gnews_health', 'What to know about MERS cases in China after 1st cases reported in more than a decade', 17, 'medicine', 'editor', position=2),
                item(2, 'stat_news', 'New cases of the coronavirus MERS confirmed in China, raising questions about spread', 14, 'medicine'),
                item(3, 'guardian_world', 'China confirms first Mers virus cases since 2015, including one death', 5, 'world_politics')]
        self.assertEqual(len(rk.build(rows, W, NOW)), 1)

    def test_google_list_is_not_counted_as_independent_coverage(self):
        rel = [{'title': f'Gadget story {i}', 'publisher': f'P{i}'} for i in range(5)]
        e = rk.build([item(1, 'gnews_technology', 'Gadget story', kind='editor', position=5, related=rel)], W, NOW)[0]
        self.assertFalse([r for r in e['reasons'] if '个来源都在报' in r[0]])

    def test_rule_false_positives(self):
        def labels(title, domain):
            return [r[0] for r in rk.build([item(1, 'bbc_world', title, domain=domain)], W, NOW)[0]['reasons']]
        self.assertNotIn('战争与安全', labels('Football match halted after swarm of bees invades pitch', 'world_politics'))
        self.assertNotIn('央行利率', labels('Philip R. Lane: The December 2026 monetary policy decision', 'economy_finance'))
        self.assertIn('央行利率', labels('Monetary policy decisions', 'economy_finance'))
        self.assertIn('央行利率', labels('Fed holds interest rates steady', 'economy_finance'))

    def test_hn_only_item_is_single_source_and_unknown_age_hidden(self):
        rows = [item(1, 'hn_front', 'Show HN: a tool', kind='editor', position=1, publisher='Hacker News'),
                {**item(2, 'faa_press', 'Old notice', kind='official'), 'age_unknown': True}]
        events = rk.build(rows, W, NOW)
        self.assertEqual([e['trust'] for e in events], ['待证实'])

    def test_shortlist_caps_one_domain(self):
        rows = [item(i, f's{i}', f'{w} {w}ing alpha{i}') for i, w in enumerate('red blue green pink teal gold gray'.split())]
        rows.append(item(99, 'bbc_world', 'Quiet world story', 10, 'world_politics'))
        top = rk.shortlist(rk.build(rows, W, NOW), W, rk.hours(NOW))
        self.assertEqual(sum(e['domain'] == 'ai_cs' for e in top), 5)
        self.assertEqual(top[-1]['domain'], 'world_politics')


class SameWordTests(unittest.TestCase):
    def test_same_story_in_different_words(self):
        titles = ['EU sends experts to Serbia to help investigate explosives factory blasts', 'Russia accused of involvement in deadly Serbia factory blasts',
                  'European investigators to help Serbia establish cause of deadly explosion', 'Russia rejects links to Serbia blast as EU investigators launch probe']
        rows = [item(i, s, t, domain='world_politics') for i, (s, t) in enumerate(zip(['guardian_world', 'aljazeera', 'bbc_world', 'npr_news'], titles))]
        rows.append(item(9, 'bbc_zh_x', 'Serbian police arrest former PM and eight others over corruption', domain='world_politics'))
        # Word rarity needs a realistic amount of other news around the story.
        rows += [item(100 + i, 'cnbc_top', f'Topic{i} company{i} reports result{i} for quarter{i}') for i in range(300)]
        groups = [e['members'] for e in rk.build(rows, W, NOW)]
        self.assertIn(['0', '1', '2', '3'], [sorted(g) for g in groups])
        self.assertIn(['9'], groups)


class TrustTests(unittest.TestCase):
    def one(self, title, source='gnews_world', outlets=(), **k):
        rel = [{'title': title, 'publisher': p} for p in outlets]
        k.setdefault('kind', 'editor')
        return rk.build([item(1, source, title, domain=k.pop('domain', 'world_politics'), related=rel, position=2, **k)], W, NOW)[0]

    def test_big_outlets_beat_small_sites(self):
        big = self.one('Dam fails in Ecuador', outlets=['Reuters', 'AP News', 'BBC'])
        small = self.one('Dam fails in Ecuador', outlets=['KarloBag.eu', 'Superpower Daily', 'www.trendingtopics.eu'])
        self.assertEqual((big['trust'], small['trust']), ('较高', '待证实'))
        self.assertGreater(big['points'], small['points'])

    def test_accusation_is_lowered_even_when_widely_reported(self):
        e = self.one('Russia accused of involvement in factory blasts', outlets=['Reuters', 'BBC', 'The New York Times'])
        self.assertEqual(e['trust'], '一般')
        self.assertIn('标题是指控、传闻或推测', e['trust_why'])

    def test_company_statement_alone_is_not_high(self):
        self.assertEqual(self.one('Introducing GPT-7', 'openai_news', kind='company', domain='ai_cs')['trust'], '一般')

    def test_outlet_name_variants_count_once(self):
        self.assertEqual(len(rk.strict_outlets({'The New York Times', 'New York Times', 'Bloomberg.com', 'Bloomberg', 'Science Alert', 'BBC News', 'ABC News - Breaking News, Latest News and Videos'}, W)), 4)

    def test_casualties_and_conflicting_numbers(self):
        rows = [item(1, 'bbc_world', 'Flood in Ecuador town leaves 19 dead', domain='world_politics', publisher='BBC'),
                item(2, 'guardian_world', 'Flood in Ecuador town leaves 12 dead', 10, 'world_politics', publisher='The Guardian')]
        e = rk.build(rows, W, NOW)[0]
        self.assertIn('各家数字不一致', e['trust_why'])
        self.assertIn('重大伤亡', [x[0] for x in e['reasons']])


if __name__ == '__main__':
    unittest.main()
