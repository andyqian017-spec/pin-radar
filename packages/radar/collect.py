#!/usr/bin/env python3
"""PIN Radar collector: public feeds -> normalized, de-duplicated metadata.

Standard library only. Stores title, link, times and a short summary; never
full articles. No X, no AI, no scheduler. Runs on GitHub Actions.

Usage: python3 packages/radar/collect.py --feeds packages/radar/feeds.json --out data/radar
"""
from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import hashlib
import html
import json
import re
import sys
import time
import time
import urllib.error
import zlib
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

MAX_BYTES = 4 * 1024 * 1024
TIMEOUT = 20
DEFAULT_MAX_ITEMS = 40
RETAIN_DAYS = 3.5  # the page shows 72 hours
STALE_DAYS = 30
MAX_RETAINED = 9000
SUMMARY_CHARS = 280
UA = 'PIN-Radar/0.1 (+personal non-commercial reader; metadata only)'
TRACKING = re.compile(r'^(utm_|fbclid$|gclid$|mc_cid$|mc_eid$|ref$|cmpid$|ocid$)', re.I)


class FeedError(ValueError):
    pass


def utc_iso(ts: dt.datetime) -> str:
    return ts.astimezone(dt.timezone.utc).replace(microsecond=0).isoformat().replace('+00:00', 'Z')


def now_iso() -> str:
    return utc_iso(dt.datetime.now(dt.timezone.utc))


def parse_time(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip()
    try:
        parsed = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        parsed = None
    if parsed is None:
        try:
            parsed = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return utc_iso(parsed)


def canonical_url(url: str) -> str | None:
    if not url:
        return None
    parts = urlsplit(url.strip())
    if parts.scheme not in ('http', 'https') or not parts.netloc or '@' in parts.netloc:
        return None
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.match(k)])
    path = parts.path or '/'
    if len(path) > 1 and path.endswith('/'):
        path = path[:-1]
    return urlunsplit(('https', parts.netloc.lower(), path, query, ''))


def clean_text(value: str | None, limit: int) -> str:
    if not value:
        return ''
    text = value
    for _ in range(2):  # some feeds escape their markup twice
        text = html.unescape(re.sub(r'<[^>]+>', ' ', text))
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def local(tag: str) -> str:
    return tag.rsplit('}', 1)[-1] if '}' in tag else tag.split(':')[-1]


def child_text(node, *names) -> str | None:
    for child in node:
        if local(child.tag) in names and (child.text or '').strip():
            return child.text
    return None


RELATED = re.compile(r'<li>\s*<a [^>]*>(.*?)</a>.*?<font[^>]*>(.*?)</font>', re.S)


def related_coverage(description: str | None) -> list[dict]:
    """Google News lists other outlets' headlines for the same story."""
    return [{'title': clean_text(t, 300), 'publisher': clean_text(p, 80)}
            for t, p in RELATED.findall(description or '')][:8]


def parse_xml(raw: bytes) -> list[dict]:
    head = raw[:4096].upper()
    if b'<!ENTITY' in head:
        raise FeedError('XML_ENTITY_REJECTED')
    clean = re.sub(rb'[\x00-\x08\x0b\x0c\x0e-\x1f]', b'', raw).lstrip()
    # Strict first. Then forgive stray ampersands and HTML-only entities such as
    # &nbsp;, and last also tags with an undeclared prefix.
    amps = re.sub(rb'&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)', b'&amp;', clean)
    prefix = re.sub(rb'<(/?)([A-Za-z]\w*):(\w+)', rb'<\1\2_\3', amps)
    for text in (clean, amps, prefix):
        try:
            root = ET.fromstring(text)
            break
        except ET.ParseError as exc:
            error = exc
    else:
        raise FeedError(f'PARSE_FAILED {str(error)[:60]}')
    entries = [n for n in root.iter() if local(n.tag) in ('item', 'entry')]
    out = []
    for node in entries:
        link = None
        for child in node:
            if local(child.tag) == 'link':
                href = child.attrib.get('href')
                rel = child.attrib.get('rel', 'alternate')
                if href and rel == 'alternate':
                    link = href
                    break
                if not href and (child.text or '').strip():
                    link = child.text.strip()
                    break
        if not link:
            guid = child_text(node, 'guid', 'id')
            if guid and guid.startswith('http'):
                link = guid.strip()
        description = child_text(node, 'description', 'summary', 'content')
        related = related_coverage(description)
        out.append({
            'title': clean_text(child_text(node, 'title'), 300),
            'url': link,
            'publisher': clean_text(child_text(node, 'source'), 80),
            'related': related,
            'published': parse_time(child_text(node, 'pubDate', 'published', 'updated', 'date', 'issued')),
            'summary': '' if related else clean_text(description, SUMMARY_CHARS),
        })
    return out


def parse_geojson(raw: bytes) -> list[dict]:
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise FeedError('PARSE_FAILED') from exc
    out = []
    for feat in data.get('features', []) if isinstance(data, dict) else []:
        p = feat.get('properties') or {}
        ms = p.get('time')
        published = utc_iso(dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc)) if isinstance(ms, (int, float)) else None
        out.append({'title': clean_text(p.get('title'), 300), 'url': p.get('url'),
                    'published': published,
                    'summary': clean_text(f"M{p.get('mag')} · alert={p.get('alert') or 'none'} · tsunami={p.get('tsunami')}", SUMMARY_CHARS)})
    return out


WIKI_LINK = re.compile(r'\[(https?://[^\s\]]+)\s*\(?([^\])]*)\)?\]')


def parse_wiki(raw: bytes, day: dt.date) -> list[dict]:
    """Wikipedia's hand-picked current events. One row per bullet that cites a source."""
    try:
        text = json.loads(raw)['parse']['wikitext']['*']
    except (ValueError, KeyError, TypeError) as exc:
        raise FeedError('PARSE_FAILED') from exc
    out = []
    for line in text.splitlines():
        links = WIKI_LINK.findall(line)
        if not line.startswith('*') or not links:
            continue
        body = WIKI_LINK.sub('', line.lstrip('* '))
        body = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', body)
        body = re.sub(r'\{\{(?:cvt|convert)\|([\d.,]+)\|(\w+)[^}]*\}\}', r'\1 \2', body)
        body = re.sub(r"\{\{[^}]*\}\}|'{2,}|<ref.*?</ref>", '', body)
        title = clean_text(body, 260)
        if len(title) < 30:
            continue
        out.append({'title': title, 'url': links[0][0], 'publisher': clean_text(links[0][1].replace("''", ''), 60),
                    'published': f'{day.isoformat()}T12:00:00Z', 'summary': ''})
    return out


def fetch(url: str, retried: bool = False) -> tuple[int, bytes]:
    if not url.startswith('https://'):
        raise FeedError('HTTPS_REQUIRED')
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*', 'Accept-Encoding': 'identity'})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            if not resp.geturl().startswith('https://'):
                raise FeedError('REDIRECT_NOT_HTTPS')
            body = resp.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise FeedError('PAYLOAD_TOO_LARGE')
            if body[:2] == b'\x1f\x8b':  # some servers compress even when asked not to
                try:
                    body = zlib.decompressobj(31).decompress(body, MAX_BYTES + 1)
                except zlib.error as exc:
                    raise FeedError('PARSE_FAILED gzip') from exc
                if len(body) > MAX_BYTES:
                    raise FeedError('PAYLOAD_TOO_LARGE')
            return resp.status, body
    except urllib.error.HTTPError as exc:
        if exc.code in (429, 503) and not retried:  # busy: one polite second try
            time.sleep(6)
            return fetch(url, retried=True)
        raise FeedError(f'HTTP_{exc.code}') from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise FeedError('NETWORK_' + type(exc).__name__.upper()) from None


def normalize(feed: dict, rows: list[dict], seen_at: str) -> list[dict]:
    out = []
    limit = int(feed.get('max_items', DEFAULT_MAX_ITEMS))
    for position, row in enumerate(rows, 1):
        url = canonical_url(row.get('url') or '')
        title = row.get('title')
        if not url or not title:
            continue
        publisher = (row.get('publisher') if feed.get('format') == 'wiki' else feed.get('publisher')) or row.get('publisher') or feed.get('publisher') or feed['id']
        if title.endswith(' - ' + publisher):
            title = title[:-len(publisher) - 3]
        if len(title.split()) < feed.get('min_words', 0) or feed.get('min_words') and ' | ' in title or feed.get('skip') and re.search(feed['skip'], title):  # tag and team pages, sport
            continue
        published = row.get('published')
        if published and published > seen_at:  # a future date must not pin an item to the top
            published = seen_at
        item = {
            'id': hashlib.sha256(url.encode()).hexdigest()[:16],
            'source_id': feed['id'], 'domain': feed['domain'], 'lang': feed['lang'],
            'source_kind': feed['kind'], 'publisher': publisher, 'title': title, 'url': url,
            'summary': row.get('summary', ''),
            'source_published_at': published,
            'first_seen_at': seen_at, 'last_seen_at': seen_at,
        }
        if feed['kind'] == 'editor' and feed.get('format') != 'wiki':
            item['position'] = position
        if row.get('related'):
            item['related'] = row['related']
        out.append(item)
        if len(out) >= limit:
            break
    return out


def collect_one(feed: dict, seen_at: str, fetcher=fetch) -> tuple[dict, list[dict]]:
    started = time.monotonic()
    health = {'id': feed['id'], 'domain': feed['domain'], 'url': feed['url'], 'checked_at': seen_at}
    try:
        if feed.get('format') == 'wiki':
            rows, status = [], 200
            today = dt.date.fromisoformat(seen_at[:10])
            for day in (today, today - dt.timedelta(days=1)):
                status, raw = fetcher(feed['url'].format(day=f"{day.year}_{day.strftime('%B')}_{day.day}"))
                rows += parse_wiki(raw, day)
            for row in rows:  # noon today may still lie ahead
                row['published'] = min(row['published'], seen_at)
        else:
            status, raw = fetcher(feed['url'])
            rows = parse_geojson(raw) if feed.get('format') == 'geojson' else parse_xml(raw)
        items = normalize(feed, rows, seen_at)
        if not items and feed.get('may_be_empty') and status == 200:  # arXiv prints nothing at weekends
            health.update(status='ok', http=status, items=0, newest=None, undated=0)
            return health, []
        if not items:
            raise FeedError('NO_ITEMS')
        dates = sorted(i['source_published_at'] for i in items if i['source_published_at'])
        newest = dates[-1] if dates else None
        stale = bool(newest) and newest < utc_iso(dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=STALE_DAYS))
        health.update(status='stale' if stale else 'ok', http=status, items=len(items), newest=newest,
                      undated=sum(1 for i in items if not i['source_published_at']))
        return health, items
    except FeedError as exc:
        health.update(status='error', error=str(exc))
        return health, []
    finally:
        health['ms'] = int((time.monotonic() - started) * 1000)


def merge(previous: list[dict], fresh: list[dict], now: dt.datetime, known_sources: set | None = None) -> list[dict]:
    """Keep the earliest first_seen_at per URL.

    Undated items stay while their feed still lists them. Dropping them by age
    would let the next run add them back as brand new. An undated item met on a
    feed's first ever run has an unknown age and is marked age_unknown.
    """
    if known_sources is None:
        known_sources = {i['source_id'] for i in previous}
    by_url = {i['url']: i for i in previous}
    for item in fresh:
        old = by_url.get(item['url'])
        if old:
            item = {**item, 'first_seen_at': old['first_seen_at']}
            # An edited article often gets a new date. The first one is when it came out.
            if old['source_published_at'] and item['source_published_at']:
                item['source_published_at'] = min(old['source_published_at'], item['source_published_at'])
            if old.get('age_unknown') and not item['source_published_at']:
                item['age_unknown'] = True
            others = (set(old.get('also_in', [])) | {old['source_id']}) - {item['source_id']}
            if others:
                item['also_in'] = sorted(others)
        elif not item['source_published_at'] and item['source_id'] not in known_sources:
            item = {**item, 'age_unknown': True}
        by_url[item['url']] = item
    cutoff = utc_iso(now - dt.timedelta(days=RETAIN_DAYS))
    # An older item stays while its feed still lists it: dropping it would let the
    # next run add it back with a new first_seen_at.
    listed = utc_iso(now - dt.timedelta(hours=6))
    kept = [i for i in by_url.values()
            if i.get('last_seen_at', '') >= listed or (i.get('source_published_at') or i.get('last_seen_at') or i['first_seen_at']) >= cutoff]
    kept.sort(key=lambda i: (not i.get('age_unknown'), i.get('source_published_at') or i['first_seen_at']), reverse=True)
    return kept[:MAX_RETAINED]


def run(feeds_path: Path, out_dir: Path, fetcher=fetch, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    seen_at = utc_iso(now)
    feeds = [f for f in json.loads(feeds_path.read_text())['feeds'] if f.get('enabled', True)]
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda f: collect_one(f, seen_at, fetcher), feeds))
    out_dir.mkdir(parents=True, exist_ok=True)
    latest = out_dir / 'latest.json'
    state = json.loads(latest.read_text()) if latest.exists() else {}
    previous = state.get('items', [])
    if state.get('schema_version') == 1:  # v1 stamped undated items of unknown age as new
        previous = [i for i in previous if i.get('source_published_at')]
    known = set(state.get('known_sources', [])) or {i['source_id'] for i in previous}
    enabled = {f['id'] for f in feeds}
    previous = [i for i in previous if i['source_id'] in enabled]
    old_health = {h['id']: h for h in json.loads((out_dir / 'health.json').read_text())['feeds']} \
        if (out_dir / 'health.json').exists() else {}
    fresh = [item for _, items in results for item in items]
    items = merge(previous, fresh, now, known)
    health = [h for h, _ in results]
    for h in health:
        failed = h['status'] == 'error'
        h['failures_in_a_row'] = old_health.get(h['id'], {}).get('failures_in_a_row', 0) + 1 if failed else 0
        if not failed:
            known.add(h['id'])
    ok = sum(1 for h in health if h['status'] in ('ok', 'stale'))
    latest.write_text(json.dumps({'schema_version': 2, 'generated_at': seen_at, 'item_count': len(items),
                                  'known_sources': sorted(known),
                                  'items': items}, ensure_ascii=False, indent=1) + '\n')
    report = {'schema_version': 1, 'checked_at': seen_at, 'feeds_total': len(health), 'feeds_ok': ok,
              'feeds': sorted(health, key=lambda h: (h['status'] != 'error', h['domain'], h['id']))}
    (out_dir / 'health.json').write_text(json.dumps(report, ensure_ascii=False, indent=1) + '\n')
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--feeds', type=Path, default=Path('packages/radar/feeds.json'))
    ap.add_argument('--out', type=Path, default=Path('data/radar'))
    args = ap.parse_args(argv)
    report = run(args.feeds, args.out)
    print(f"feeds ok {report['feeds_ok']}/{report['feeds_total']}")
    for h in report['feeds']:
        print(h['status'], h['id'], h.get('items', h.get('error')))
    return 0 if report['feeds_ok'] * 2 >= report['feeds_total'] else 1  # half the feeds down = visible failure


if __name__ == '__main__':
    sys.exit(main())
