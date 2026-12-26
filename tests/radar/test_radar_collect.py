"""Offline tests for packages/radar/collect.py. No network."""
import datetime as dt
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('radar_collect', ROOT / 'packages/radar/collect.py')
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)

RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>
<item><title>Fed holds rates</title><link>https://www.example.gov/a/?utm_source=x&amp;id=1#top</link>
<pubDate>Tue, 15 Dec 2026 19:00:00 GMT</pubDate><description>&lt;p&gt;Policy   statement&lt;/p&gt;</description></item>
<item><title></title><link>https://www.example.gov/empty</link></item>
<item><title>No link</title></item>
</channel></rss>"""

ATOM = b"""<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Model card</title><link rel="self" href="https://x.test/self"/><link rel="alternate" href="https://Blog.Test/post/"/>
<updated>2026-12-14T08:30:00+08:00</updated><summary>Short</summary></entry></feed>"""

GEO = json.dumps({'features': [{'properties': {'title': 'M 6.1 - Somewhere', 'url': 'https://earthquake.usgs.gov/e/1',
                                              'time': 1797300000000, 'mag': 6.1, 'alert': 'yellow', 'tsunami': 0}}]}).encode()

FEED = {'id': 'f1', 'domain': 'economy_finance', 'lang': 'en', 'kind': 'official', 'url': 'https://www.example.gov/rss'}


class ParseTests(unittest.TestCase):
    def test_rss_normalizes_and_strips_tracking(self):
        items = rc.normalize(FEED, rc.parse_xml(RSS), '2026-12-15T20:00:00Z')
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]['url'], 'https://www.example.gov/a?id=1')
        self.assertEqual(items[0]['source_published_at'], '2026-12-15T19:00:00Z')
        self.assertEqual(items[0]['summary'], 'Policy statement')

    def test_atom_alternate_link_and_timezone(self):
        rows = rc.parse_xml(ATOM)
        self.assertEqual(rows[0]['url'], 'https://Blog.Test/post/')
        self.assertEqual(rows[0]['published'], '2026-12-14T00:30:00Z')
        self.assertEqual(rc.canonical_url(rows[0]['url']), 'https://blog.test/post')

    def test_geojson(self):
        rows = rc.parse_geojson(GEO)
        self.assertIn('M6.1', rows[0]['summary'])
        self.assertTrue(rows[0]['published'].endswith('Z'))

    def test_entity_and_garbage_rejected(self):
        with self.assertRaises(rc.FeedError):
            rc.parse_xml(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss/>')
        with self.assertRaises(rc.FeedError):
            rc.parse_xml(b'<html><body>not closed')

    def test_unsafe_urls_rejected(self):
        for url in ('javascript:alert(1)', 'ftp://a/b', 'https://user@host/x', ''):
            self.assertIsNone(rc.canonical_url(url))

    def test_long_summary_truncated(self):
        self.assertLessEqual(len(rc.clean_text('x ' * 500, rc.SUMMARY_CHARS)), rc.SUMMARY_CHARS)


class RetentionTests(unittest.TestCase):
    def test_team_and_tag_pages_are_left_out(self):
        feed = {'id': 'ap', 'domain': 'general', 'lang': 'en', 'kind': 'media', 'publisher': 'AP News', 'min_words': 5}
        titles = ['Green Bay Packers - AP News', 'College football | Latest News & Updates today - AP News', 'Pakistan closes Al Jazeera bureau over rules - AP News']
        rows = [{'url': f'https://x.test/{i}', 'title': t} for i, t in enumerate(titles)]
        self.assertEqual([r['title'] for r in rc.normalize(feed, rows, '2026-12-26T00:00:00Z')], ['Pakistan closes Al Jazeera bureau over rules'])

    def test_old_item_still_listed_keeps_its_first_sighting(self):
        now = dt.datetime(2026, 12, 21, 22, tzinfo=dt.timezone.utc)
        old = {'url': 'https://a.test/1', 'source_id': 'a', 'first_seen_at': '2026-12-10T00:00:00Z', 'last_seen_at': '2026-12-21T21:45:00Z', 'source_published_at': '2026-12-10T00:00:00Z'}
        gone = {**old, 'url': 'https://a.test/2', 'last_seen_at': '2026-12-20T00:00:00Z'}
        self.assertEqual([i['url'] for i in rc.merge([old, gone], [], now)], ['https://a.test/1'])


class NewFormatTests(unittest.TestCase):
    def test_undeclared_prefix_is_tolerated(self):
        raw = b'<rss><channel><item><title>A claim &nbsp; here</title><link>https://a.test/1</link><foo:bar>x</foo:bar></item></channel></rss>'
        self.assertEqual(rc.parse_xml(raw)[0]['url'], 'https://a.test/1')

    def test_wikipedia_current_events(self):
        text = ("*[[Sudan war]]\n**At least 40 people are killed in an [[Airstrike|attack]] on a market in Sudan. "
                "[https://a.test/x (Al Jazeera)]\n**No source here, so it is skipped by the parser")
        raw = json.dumps({'parse': {'wikitext': {'*': text}}}).encode()
        rows = rc.parse_wiki(raw, dt.date(2026, 12, 21))
        self.assertEqual([(r['title'], r['url'], r['publisher']) for r in rows],
                         [('At least 40 people are killed in an attack on a market in Sudan.', 'https://a.test/x', 'Al Jazeera')])


class RunTests(unittest.TestCase):
    def test_run_merge_keeps_first_seen_and_reports_errors(self):
        with tempfile.TemporaryDirectory() as d:
            feeds = Path(d) / 'feeds.json'
            bad = {**FEED, 'id': 'bad', 'url': 'https://bad.test/rss'}
            feeds.write_text(json.dumps({'feeds': [FEED, bad]}))

            def fake(url):
                if 'bad' in url:
                    raise rc.FeedError('HTTP_404')
                return 200, RSS
            t1 = dt.datetime(2026, 12, 15, 20, tzinfo=dt.timezone.utc)
            report = rc.run(feeds, Path(d) / 'out', fetcher=fake, now=t1)
            self.assertEqual((report['feeds_ok'], report['feeds_total']), (1, 2))
            self.assertEqual(report['feeds'][0]['error'], 'HTTP_404')
            t2 = t1 + dt.timedelta(hours=1)
            rc.run(feeds, Path(d) / 'out', fetcher=fake, now=t2)
            latest = json.loads((Path(d) / 'out/latest.json').read_text())
            self.assertEqual(latest['item_count'], 1)
            self.assertEqual(latest['items'][0]['first_seen_at'], '2026-12-15T20:00:00Z')

    def test_old_items_expire(self):
        old = {'url': 'https://a/b', 'source_id': 's', 'first_seen_at': '2026-11-01T00:00:00Z',
               'source_published_at': '2026-11-01T00:00:00Z'}
        now = dt.datetime(2026, 12, 15, tzinfo=dt.timezone.utc)
        self.assertEqual(rc.merge([old], [], now), [])

    def test_cross_source_duplicate_marked(self):
        a = {'url': 'https://a/b', 'source_id': 's1', 'first_seen_at': '2026-12-15T00:00:00Z', 'source_published_at': None}
        b = {**a, 'source_id': 's2', 'first_seen_at': '2026-12-15T05:00:00Z'}
        out = rc.merge([a], [b], dt.datetime(2026, 12, 15, 6, tzinfo=dt.timezone.utc))
        self.assertEqual(out[0]['also_in'], ['s1'])
        self.assertEqual(out[0]['first_seen_at'], '2026-12-15T00:00:00Z')

    def test_disabled_feed_skipped_and_stale_flagged(self):
        old_rss = RSS.replace(b'Tue, 15 Dec 2026', b'Tue, 01 Jan 2019')
        with tempfile.TemporaryDirectory() as d:
            feeds = Path(d) / 'feeds.json'
            feeds.write_text(json.dumps({'feeds': [FEED, {**FEED, 'id': 'off', 'enabled': False}]}))
            report = rc.run(feeds, Path(d) / 'out', fetcher=lambda u: (200, old_rss))
            self.assertEqual(report['feeds_total'], 1)
            self.assertEqual(report['feeds'][0]['status'], 'stale')

    def test_undated_item_does_not_come_back_as_new(self):
        t0 = dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc)
        items = []
        for day in (0, 6, 8, 9):
            now = t0 + dt.timedelta(days=day)
            row = {'url': 'https://a/b', 'source_id': 'faa', 'source_published_at': None,
                   'first_seen_at': rc.utc_iso(now), 'last_seen_at': rc.utc_iso(now)}
            items = rc.merge(items, [row], now)
            self.assertEqual(items[0]['first_seen_at'], '2026-12-01T00:00:00Z')
            self.assertTrue(items[0]['age_unknown'])
        self.assertEqual(rc.merge(items, [], t0 + dt.timedelta(days=20)), [])
        new = {**row, 'url': 'https://a/new'}
        self.assertNotIn('age_unknown', [i for i in rc.merge(items, [new], now) if i['url'] == new['url']][0])

    def test_future_date_clamped_and_google_related_parsed(self):
        raw = (b'<rss><channel><item><title>Big story - Reuters</title><link>https://n.test/1</link>'
               b'<pubDate>Fri, 01 Jan 2100 00:00:00 GMT</pubDate><source url="https://r.test">Reuters</source>'
               b'<description>&lt;ol&gt;&lt;li&gt;&lt;a href="x"&gt;Big story&lt;/a&gt;&amp;nbsp;&lt;font color="1"&gt;Reuters&lt;/font&gt;&lt;/li&gt;'
               b'&lt;li&gt;&lt;a href="y"&gt;Story, big&lt;/a&gt;&amp;nbsp;&lt;font color="1"&gt;AP News&lt;/font&gt;&lt;/li&gt;&lt;/ol&gt;</description></item></channel></rss>')
        item = rc.normalize({**FEED, 'kind': 'editor'}, rc.parse_xml(raw), '2026-12-15T20:00:00Z')[0]
        self.assertEqual((item['title'], item['publisher'], item['position']), ('Big story', 'Reuters', 1))
        self.assertEqual([x['publisher'] for x in item['related']], ['Reuters', 'AP News'])
        self.assertEqual(item['source_published_at'], '2026-12-15T20:00:00Z')

    def test_double_escaped_markup_removed(self):
        self.assertEqual(rc.clean_text('a&amp;nbsp;b &amp;lt;b&amp;gt;c', 99), 'a b c')

    def test_a_feed_that_rests_at_weekends_is_not_down(self):
        empty = lambda url: (200, b'<rss version="2.0"><channel><title>T</title></channel></rss>')
        self.assertEqual([rc.collect_one({**FEED, 'may_be_empty': m}, '2026-12-26T20:00:00Z', empty)[0]['status'] for m in (True, False)], ['ok', 'error'])

    def test_agency_sport_is_skipped_but_news_is_not(self):
        feed = next(f for f in json.loads((ROOT / 'packages/radar/feeds.json').read_text())['feeds'] if f['id'] == 'ap_news')
        sport = ['Jets take on the Wild after shootout victory', 'Thompson, Pistons to visit Giddey, Bulls', 'Hurricanes play the Penguins, look to extend home win streak', 'Dallas faces Phoenix, looks for 4th straight win']
        news = ['A Boko Haram raid kills 56 Chadian soldiers', 'Shares fall in Japan and China after US stocks finish a second straight winning week', 'Storms are still disrupting travel as the holidays provide no break from winter’s grasp']
        rows = [{'url': f'https://x.test/{n}', 'title': t} for n, t in enumerate(sport + news)]
        self.assertEqual([i['title'] for i in rc.normalize(feed, rows, '2026-12-26T20:00:00Z')], news)

    def test_catalog_valid(self):
        data = json.loads((ROOT / 'packages/radar/feeds.json').read_text())
        ids = [f['id'] for f in data['feeds']]
        self.assertEqual(len(ids), len(set(ids)))
        domains = {f['domain'] for f in data['feeds']}
        self.assertEqual(len(domains - {'general'}), 9)
        self.assertTrue(all(f['url'].startswith('https://') for f in data['feeds']))


if __name__ == '__main__':
    unittest.main()
