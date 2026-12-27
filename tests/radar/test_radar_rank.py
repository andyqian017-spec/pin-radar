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

    def test_side_story_does_not_supply_the_headline(self):
        rows = [item(1, 'techcrunch', 'Anthropic releases new Sonnet and Opus models', 10), item(2, 'verge', 'Anthropic releases Opus 5.6 and Sonnet 5.6', 10),
                item(3, 'techmeme', 'Anthropic releases Claude Opus 5.6 and Sonnet 5.6 (Anna Lee/Bloomberg)', 11, kind='editor', position=1),
                item(4, 'gnews_anthropic', 'Anthropic pilots a speed limit with Opus 5.6 on self-improvement', 14, kind='company')]
        self.assertIn('releases', rk.build(rows, W, NOW)[0]['title'])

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


class ModelRatingTests(unittest.TestCase):
    def book(self, **marks):
        return {'marks': {rk.title_key(t): {'imp': i, 'kind': k} for t, (i, k) in marks.items()}, 'same': {}}

    def test_quiet_serious_news_beats_popular_trivia(self):
        serious, trivia = 'Drone attack on market kills dozens', 'Studio film breaks weekend record'
        rows = [item(1, 'aljazeera', serious, domain='world_politics')]
        rows += [item(2 + i, s, trivia, domain='economy_finance') for i, s in enumerate(['cnbc_top', 'bbc_world', 'npr_news', 'verge', 'sky'])]
        book = self.book(**{serious: (4.6, {'A': 1}), trivia: (2.2, {'A': 1})})
        self.assertEqual(rk.build(rows, W, NOW, book)[0]['title'], serious)

    def test_opinion_is_pushed_down_and_claim_lowers_trust(self):
        rows = [item(1, 'bbc_world', 'Why the central bank is wrong', publisher='BBC'), item(2, 'npr_news', 'Minister took bribes, aides allege', publisher='NPR')]
        book = self.book(**{'Why the central bank is wrong': (3.6, {'C': .9}), 'Minister took bribes, aides allege': (3.6, {'B': .9, 'A': .1})})
        first, second = rk.build(rows, W, NOW, book)
        self.assertEqual((first['id'], first['trust']), ('2', '待证实'))
        self.assertLess(second['points'], first['points'])

    def test_unrated_event_cannot_reach_top_levels(self):
        e = rk.build([item(i, s, 'Introducing GPT-7') for i, s in enumerate(['a', 'b', 'c', 'd', 'e'])], W, NOW, self.book())[0]
        self.assertEqual(rk.level(e, W), '可略过')

    def test_roundup_does_not_swallow_a_real_story(self):
        rows = [item(1, 'un_news_en', 'World News in Brief: attacks, floods, concern over MERS'), item(2, 'stat_news', 'China confirms first MERS cases')]
        self.assertEqual(len(rk.build(rows, W, NOW)), 2)

    def test_single_outlet_waits_for_a_second_one(self):
        t = 'Generals seize power in the capital'
        book = self.book(**{t: (4.9, {'A': 1})})
        one = rk.build([item(1, 'npr_news', t, publisher='NPR')], W, NOW, book)[0]
        two = rk.build([item(1, 'npr_news', t, publisher='NPR'), item(2, 'bbc_world', 'Generals seize power in capital, president detained', publisher='BBC')], W, NOW, book)[0]
        self.assertEqual((rk.level(one, W), rk.level(two, W)), ('值得看', '必看'))

    def test_feature_is_pushed_down(self):
        t = 'Bank stocks face risks next year'
        book = self.book(**{t: (4.2, {'A': 1})})
        plain = rk.build([item(1, 'npr_news', t)], W, NOW, book)[0]['points']
        book['marks'][rk.title_key(t)]['feature'] = 0.6
        self.assertLess(rk.build([item(1, 'npr_news', t)], W, NOW, book)[0]['points'], plain)

    def test_opinion_neither_leads_nor_sinks_a_big_event(self):
        news, view = 'House passes chip export bill', 'Chip export bill passed by House is a win for some'
        book = self.book(**{news: (4.6, {'A': 1}), view: (3.0, {'C': .9})})
        e = rk.build([item(1, 'npr_news', news, 10), item(2, 'techmeme', view, 14, kind='editor')], W, NOW, book)[0]
        self.assertEqual(e['title'], news)
        self.assertIn('4.6', str(e['reasons'][0]) + '4.6' * (e['reasons'][0][1] >= 60))

    def test_edited_article_keeps_its_first_time(self):
        row = {**item(1, 'cbs_top', 'Dam fails'), 'source_published_at': '2026-12-21T21:30:00Z', 'first_seen_at': '2026-12-21T15:07:00Z'}
        self.assertEqual(rk.when(row), ('2026-12-21T15:07:00Z', 'about'))

    def test_date_only_is_not_shown_as_a_minute(self):
        row = {**item(1, 'nature_news', 'Cells map'), 'source_published_at': '2026-12-21T00:00:00Z', 'first_seen_at': '2026-12-21T16:12:00Z'}
        self.assertEqual(rk.when(row), ('2026-12-21T16:12:00Z', False))

    def test_late_follow_up_does_not_make_an_old_story_new(self):
        t = 'Dam fails in Ecuador valley'
        rows = [{**item(n, src, f'{t} {x}'), 'source_published_at': f'2026-12-2{d}T10:00:00Z', 'first_seen_at': f'2026-12-2{d}T10:05:00Z'}
                for n, (src, x, d) in enumerate([('bbc_world', 'overnight', 0), ('npr_news', 'today', 0), ('verge', 'again', 1)])]
        e = rk.build(rows, W, NOW)[0]
        self.assertEqual((e['first'][:10], e['time'][:10], e['middle'][:10]), ('2026-12-20', '2026-12-21', '2026-12-20'))

    def test_death_toll_jump_is_a_turn(self):
        rows = [item(n, src, t, h) for n, (src, t, h) in enumerate([('bbc_world', 'Quake in Peru kills 4', 8), ('npr_news', 'Quake in Peru kills 5', 9), ('verge', 'Quake in Peru kills 60', 14)])]
        for r in rows:
            r['first_seen_at'] = r['source_published_at']
        self.assertEqual([t[1] for t in rk.build(rows, W, NOW)[0]['turns']], ['Quake in Peru kills 60'])

    def test_desk_uses_the_model_but_corrects_ai_firms(self):
        t, u = 'OpenAI offers firms its newest models', 'NATO sends anti-drone units to Romania'
        book = {'same': {}, 'marks': {rk.title_key(t): {'imp': 4, 'kind': {'A': 1}, 'topic': {'B': .9}}, rk.title_key(u): {'imp': 4, 'kind': {'A': 1}, 'topic': {'P': .9}}}}
        out = {e['title']: e['domain'] for e in rk.build([item(1, 'npr_news', t, domain='business'), item(2, 'bbc_world', u, domain='economy_finance')], W, NOW, book)}
        self.assertEqual(out, {t: 'ai_cs', u: 'world_politics'})

    def test_what_a_dozen_outlets_report_is_not_hidden(self):
        t = 'Beloved film director dies'
        outlets = ['Reuters', 'CNN', 'NBC News', 'BBC', 'AP News', 'NPR', 'CBS News', 'ABC News', 'The Guardian', 'The New York Times', 'The Washington Post', 'Bloomberg', 'Al Jazeera', 'CNBC']
        rel = [{'title': f'{t} {p} {n} own wording here{n}', 'publisher': p} for n, p in enumerate(outlets)]
        book = {'same': {}, 'marks': {rk.title_key(t): {'imp': 2, 'kind': {}}}}
        e = rk.build([item(1, 'gnews_top', t, kind='editor', related=rel, publisher='Reuters')], W, NOW, book)[0]
        self.assertEqual(rk.level(e, W), '值得看')

    def test_a_possibility_is_never_must_read(self):
        t, u = 'President weighing strikes on island', 'President orders strikes on island in May'
        book = self.book(**{t: (4.9, {'A': 1}), u: (4.9, {'A': 1})})
        def level_of(title):
            rows = [item(1, 'npr_news', title, publisher='NPR'), item(2, 'bbc_world', title + ' tonight says aide', publisher='BBC')]
            return rk.level(rk.build(rows, W, NOW, book)[0], W)
        self.assertEqual((level_of(t), level_of(u)), ('值得看', '必看'))

    def test_day_page_is_closed_after_a_day_and_does_not_repeat(self):
        t = 'Generals seize power in the capital'
        rows = [item(1, 'npr_news', t, publisher='NPR'), item(2, 'bbc_world', t + ' overnight', publisher='BBC')]
        e = rk.build(rows, W, NOW, self.book(**{t: (4.9, {'A': 1})}))
        old = {'2026-12-01': [{'title': 'old', 'm': ['x']}]}
        days = rk.remember(old, e, W, NOW)
        self.assertEqual((sorted(days), len(days['2026-12-21'])), (['2026-12-01', '2026-12-21'], 1))
        told = {'2026-12-20': [{'title': t, 'm': [m[:8] for m in e[0]['members']]}]}
        self.assertNotIn('2026-12-21', rk.remember(told, e, W, NOW))

    def test_self_check_names_what_was_ranked_low(self):
        rows = [item(1, 'wiki_current', 'Two men are sentenced in Pattaya', kind='editor')]
        e = rk.build(rows, W, NOW, self.book(**{'Two men are sentenced in Pattaya': (1.5, {})}))
        out = rk.self_check({'items': rows}, e, W, rk.hours(NOW))
        self.assertEqual((out['listed'], out['shown'], len(out['low'])), (1, 0, 1))

    def test_a_line_only_wikipedia_has_stays_low(self):
        t = 'Five civilians are injured by shelling in one town'
        alone = rk.build([item(1, 'wiki_current', t, kind='editor')], W, NOW, self.book(**{t: (4.2, {'A': 1})}))[0]
        both = rk.build([item(1, 'wiki_current', t, kind='editor'), item(2, 'bbc_world', t + ' today', publisher='BBC')], W, NOW, self.book(**{t: (4.2, {'A': 1})}))[0]
        self.assertLess(alone['points'], both['points'])
        self.assertTrue(alone['hold'])

    def test_a_live_page_never_leads_while_a_report_exists(self):
        live, report = 'War live: Air strike hits vessel at port of Ras Isa', 'Air strike hits vessel at port of Ras Isa, sources say'
        rows = [item(1, 'aljazeera', live, publisher='Al Jazeera'), item(2, 'bbc_world', report, publisher='BBC')]
        e = rk.build(rows, W, NOW, self.book(**{live: (4.6, {'A': 1}), report: (3.6, {'A': 1})}))
        self.assertEqual([x['title'] for x in e], [report])

    def test_denial_is_shown(self):
        rows = [item(1, 'bbc_world', 'Serbia arms plant blast blamed on Russia', 10), item(2, 'npr_news', 'Serbia arms plant blast: Russia denies role in blast', 9)]
        self.assertIn('denies', rk.build(rows, W, NOW)[0]['denial'][0])

    def test_factcheck_never_ranks_but_warns(self):
        rows = [item(1, 'snopes', 'Did the mayor ban bicycles in Springfield town?', kind='factcheck'),
                item(2, 'bbc_world', 'Mayor ban on bicycles in Springfield town begins', publisher='BBC')]
        e = rk.build(rows, W, NOW)
        self.assertEqual(len(e), 1)
        self.assertIn('有相关的事实核查，先看它', e[0]['trust_why'])
        alone = rk.build(rows[:1], W, NOW)[0]
        self.assertEqual((alone['domain'], alone['points']), ('factcheck', 0))


class SecondLookTests(unittest.TestCase):
    def points(self, rows):
        book = {'marks': {rk.title_key(r['title']): {'imp': 4.8, 'kind': {'A': 1}} for r in rows}, 'same': {}}
        return {r[0]: r[1] for r in rk.build(rows, W, NOW, book)[0]['reasons']}

    def test_a_story_nobody_follows_sinks_after_four_hours(self):
        self.assertNotIn('4 小时没有第二家跟进', self.points([item(1, 'bbc_world', 'Officer tells class to shoot', 20)]))
        self.assertIn('4 小时没有第二家跟进', self.points([item(1, 'bbc_world', 'Officer tells class to shoot', 12)]))
        self.assertNotIn('4 小时没有第二家跟进', self.points([item(1, 'fed_press', 'Board raises rates by a point', 12, kind='official')]))

    def test_a_lone_accident_loses_points_unless_dozens_die(self):
        def score(title, local):
            row = item(1, 'bbc_world', title, 20)
            return {r[0] for r in rk.build([row], W, NOW, {'marks': {rk.title_key(title): {'imp': 4.1, 'kind': {'A': 1}, 'local': local}}, 'same': {}})[0]['reasons']}
        self.assertIn('孤立的事故或案件', score('Fire in care home leaves 14 dead', 0.96))
        self.assertNotIn('孤立的事故或案件', score('Fire in care home leaves 74 dead', 0.96))
        self.assertNotIn('孤立的事故或案件', score('Drone strike on school leaves 7 dead', 0.4))

    def test_broadcast_titles_and_labels_go(self):
        rows = [item(1, 'cbs_top', '12/26: CBS Saturday Morning', domain='general'), item(2, 'abc_top', 'WATCH: Storm floods a town in Georgia', domain='general')]
        self.assertEqual([e['title'] for e in rk.build(rows, W, NOW)], ['Storm floods a town in Georgia'])

    def test_a_post_only_on_hacker_news_stays_below_worth(self):
        rows = [item(1, 'hn_front', 'Show HN: GPT-9 beats every open model on all benchmarks', 21, kind='editor', position=1, publisher='github.com')]
        self.assertIn('只在 Hacker News 上，不进“值得看”', self.points(rows))
        self.assertLess(sum(self.points(rows).values()), W['levels']['worth'])
        self.assertIn('只在 Hacker News 上，不进“值得看”', self.points([item(1, 'hn_front', 'Logic Theorist', 21, kind='editor', position=9, publisher='example.org')]))
        # A lab that opens its weights often shows up there first: no ceiling.
        self.assertNotIn('只在 Hacker News 上，不进“值得看”', self.points([item(1, 'hn_front', 'GLM-5.4 Weights Released', 21, kind='editor', position=1, publisher='z.ai')]))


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
        rel = [{'title': f'{title} {p} {n} own wording here{n}', 'publisher': p} for n, p in enumerate(outlets)]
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

    def test_copies_of_one_agency_story_count_once(self):
        rel = [{'title': 'Dam fails in Ecuador', 'publisher': p} for p in ('Reuters', 'CNN', 'NBC News', 'BBC')]
        e = rk.build([item(1, 'gnews_world', 'Dam fails in Ecuador', domain='world_politics', kind='editor', related=rel, publisher='Reuters')], W, NOW)[0]
        self.assertEqual(e['trust'], '一般')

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
