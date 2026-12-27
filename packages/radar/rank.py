#!/usr/bin/env python3
"""PIN Radar ranking: items -> events -> explainable score. No network.

Importance comes mainly from judge.json, the ratings of a small open model that
runs on the same free machine (judge.py). Without a rating the older rules apply,
but such an event cannot reach the top levels.

Every point carries a reason that the page shows. Weights live in weights.json.
Domain points and age decay are applied last, on the page, so the owner can
change domain priority without a new run and old pages keep ageing correctly.

Usage: python3 packages/radar/rank.py --data data/radar --page packages/radar/page.html --out data/radar/index.html
"""
from __future__ import annotations

import argparse
import hashlib
import datetime as dt
import json
import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
WINDOW_H = 72
SIMILAR = 0.36
STOP = set('a an the of to in on for and or with by from at as is are was were be been it its this that these those after before over under into amid '
           'about against how why what when who will would could should may can has have had not no new says say said more than up out off you your his her '
           'their they he she we our us s t re report reports first just now year years day days week live update updates latest news'.split())
# Different words for the same thing. Applied after plural endings are removed.
SAME = {alias: main for main, aliases in {
    'russia': 'russian', 'ukraine': 'ukrainian', 'serbia': 'serbian', 'israel': 'israeli', 'lebanon': 'lebanese', 'china': 'chinese',
    'iran': 'iranian', 'syria': 'syrian', 'japan': 'japanese', 'france': 'french', 'germany': 'german', 'britain': 'british uk u.k',
    'europe': 'european eu', 'cuba': 'cuban', 'venezuela': 'venezuelan', 'ecuador': 'ecuadorean ecuadorian', 'canada': 'canadian',
    'mexico': 'mexican', 'poland': 'polish', 'turkey': 'turkish', 'india': 'indian', 'taiwan': 'taiwanese', 'korea': 'korean',
    'blast': 'explosion exploded explode', 'dead': 'killed dies died death', 'pass': 'approve approved passed', 'earthquake': 'quake',
    'investigate': 'investigator investigation probe', 'buy': 'acquire acquisition', 'cut': 'slash slashes', 'arrest': 'arrested detained',
    'flood': 'flooding', 'launch': 'launched launches', 'release': 'released unveil unveiled',
}.items() for alias in aliases.split()}
TECHMEME_CREDIT = re.compile(r'\s*\((?:[^()]*/)?([^()/]+)\)\s*$')
MODEL = re.compile(r'\b(gpt|opus|sonnet|haiku|fable|gemini|llama|grok|qwen|deepseek|mistral|kimi|muse|lyria|sora|veo)[ -]?v?(\d+(?:\.\d+)?)\b', re.I)
OUTBREAK = re.compile(r'\b(mers|sars|ebola|marburg|mpox|nipah|h5n1|h7n9)\b', re.I)  # rare enough to name one event
MIXED = {'gnews_technology', 'gnews_business', 'gnews_top', 'techmeme', 'hn_front', 'verge', 'techcrunch', 'arstechnica', 'npr_news', 'cnbc_top', 'axios', 'scmp_tech', 'bleeping', 'the_decoder'}
CJK = re.compile(r'[\u4e00-\u9fff]')


SAME_P, DIFFERENT_P = 0.5, 0.4  # model certainty that two headlines are one event, mean of both orders


EXPLAINER = re.compile(r'^(latest (on|:)|moment|key takeaways|takeaways|what|why|how|who|opinion|analysis|explainer|watch|column|op-?ed|editorial|live)\b|live updates|\bwhat (to know|it means|to expect)\b|\b(key takeaways|news brief|morning rundown|live blog)\b|\blive:|\?$', re.I)
DAY_ONLY = {'wiki_current', 'un_news_en', 'un_news_zh', 'ftc_press', 'nist_news', 'nature_news'}  # date without a real time
DENIAL = re.compile(r'\b(denies|refut\w+|retract\w*|debunk\w*|hoax|no evidence|walks? back|corrects? (story|report))\b|否认|否認|辟谣|澄清', re.I)
TOPICS = {'A': 'ai_cs', 'E': 'economy_finance', 'P': 'world_politics', 'N': 'natural_science', 'S': 'engineering',
          'B': 'business', 'T': 'transport_racing', 'M': 'medicine', 'C': 'tech', 'G': 'general'}
SPECIALIST = {'transport_racing', 'natural_science', 'engineering', 'medicine'}  # feeds of these fields are right about their field
AI_NAME = re.compile(r"\b(OpenAI|Anthropic|Claude|ChatGPT|GPT|Gemini|DeepMind|Mistral|Nvidia|METR|A\.?I\.?|chips?|chipmak\w+|LLMs?|cyber\w*|hack\w*)\b")
MARKET = re.compile(r'\b(stocks?|shares|futures|Nasdaq|S&P|markets?|investors?|investment)\b', re.I)
# The author of News Minimalist found that models reward stories about what might
# happen as if it had happened. 'may' only in lower case, because of the month.
POSSIBLE = re.compile(r'\b((?i:weigh(?:s|ing)|consider(?:s|ing)|mull(?:s|ing)|could|might|poised to|likely|expected to|predicts?|forecasts?)|may)\b')
UNRATED = {'arxiv_cs_ai', 'hkg_zh', 'usgs_quakes', 'nhc_atlantic'}  # rules are enough for these
ROUNDUP = re.compile(r'\b(news in brief|morning briefing|evening briefing|week in (review|pictures|photos)|top stories|markets? wrap|market news and analysis|war briefing|news now|images that|\d+ (things to know|stories (to|you|we))|latest news bulletin|while you were sleeping|(and|in) other \w+ news)\b|^podcast:|^[\w ]{2,24} daily:|\bnewsletter:|\bmarket news,', re.I)


def title_key(title: str) -> str:
    return hashlib.sha256(title.encode()).hexdigest()[:12]


def hours(ts: str) -> float:
    return dt.datetime.fromisoformat(ts.replace('Z', '+00:00')).timestamp() / 3600


def tokens(title: str) -> set:
    title = re.sub(r'\b(South|North) (Sudan|Korea)', r'\1\2', title)  # different countries
    text = title.lower().replace('’', "'")
    out = set()
    for word in re.findall(r"[a-z0-9][a-z0-9.]*[a-z0-9]|[a-z0-9]", re.sub(r"'s\b", '', text)):
        if word in STOP:
            continue
        if len(word) > 5 and word.endswith('sses'):
            word = word[:-2]
        elif len(word) > 4 and word.endswith('s') and not word.endswith('ss'):
            word = word[:-1]
        out.add(SAME.get(word, word))
    chinese = ''.join(CJK.findall(text))
    out |= {chinese[i:i + 2] for i in range(len(chinese) - 1)}
    return out


def similarity(a: set, b: set, idf: dict) -> float:
    shared = a & b
    if len(shared) < 2:
        return 0.0
    weight = lambda s: sum(idf.get(t, 1.0) for t in s)
    cosine = weight(shared) / math.sqrt(weight(a) * weight(b))
    if len(shared) < 3 or any(CJK.match(t) for t in shared):  # Chinese pairs overlap too easily
        return cosine
    # A long headline can contain nearly all of a short one and still score low.
    return max(cosine, 0.75 * weight(shared) / min(weight(a), weight(b)))


def when(item: dict) -> tuple[str, bool | str]:
    """When the report came out, and whether that is known to the minute.

    Some sites stamp an old article with a new time whenever they edit it, so a
    report can never be newer than the moment it was first collected. Others give
    only a date; then the first sighting on that day is the best estimate."""
    stamp, seen = item['source_published_at'], item['first_seen_at']
    if not stamp:
        return seen, False
    if item['source_id'] in DAY_ONLY or stamp[11:19] == '00:00:00':
        return (seen if seen[:10] == stamp[:10] else min(stamp[:10] + 'T12:00:00Z', seen)), False
    # The first stamp was lost to an edit: the first sighting is up to a quarter hour late.
    return (seen, 'about') if stamp > seen else (stamp, True)


def prepare(item: dict, words: list | None = None) -> dict:
    item = dict(item)
    if item['source_id'] == 'techmeme':
        credit = TECHMEME_CREDIT.search(item['title'])
        if credit:
            item['publisher'] = credit.group(1).strip()
            item['title'] = item['title'][:credit.start()].strip()
        item['summary'] = item['summary'].partition(' — ')[2]  # the part before the dash repeats the headline
    item['title'] = re.sub(r'^(WATCH|VIDEO|LISTEN|PHOTOS|BREAKING): ', '', item['title'])
    item['publisher'] = {'New York Times': 'The New York Times', 'Washington Post': 'The Washington Post', 'Wall Street Journal': 'The Wall Street Journal'}.get(item['publisher'], item['publisher'])
    item['summary'] = BOILERPLATE.sub(' ', item['summary']).strip()
    if 'Google News' in item['summary'] or item['summary'].rstrip('.') in ('Comments', item['title'].rstrip('.')):
        item['summary'] = ''
    if item['summary'].startswith(item['title'][:80]) and len(item['summary']) <= len(item['title']) + 30:  # the headline once more, and the outlet
        item['summary'] = ''
    if item['source_id'] in MIXED:  # mixed feeds: the headline decides the domain
        hit = next((d['domain'] for d in words or [] if re.search(d['match'], item['title'], re.I)), None)
        item['domain'] = hit or ('tech' if item['domain'] == 'ai_cs' else item['domain'])
    item['time'], item['exact'] = when(item)
    item['models'] = {f'{a.lower()} {b}' for a, b in MODEL.findall(item['title'])} | {m.lower() for m in OUTBREAK.findall(item['title'])}
    # Each quake is its own event, and a page of many stories belongs to none of them.
    item['alone'] = item['source_id'] == 'usgs_quakes' or bool(ROUNDUP.search(item['title']))
    item['key'] = title_key(item['title'])
    item['titles'] = [tokens(item['title'])] + [tokens(r['title']) for r in item.get('related', [])]
    return item


def cluster(items: list[dict]) -> list[list[dict]]:
    """Greedy grouping. Compares with every headline in a group, and needs the
    match to hold for the group's lead headline or for two headlines, so one
    loose match cannot chain unrelated stories together."""
    df = Counter(t for i in items for t in set().union(*i['titles']))
    idf = {t: math.log(1 + len(items) / n) for t, n in df.items()}
    groups: list[dict] = []
    index: dict[str, set] = {}
    order = sorted(items, key=lambda i: (-len(i.get('related', [])), i['time']))
    for item in order:
        if item['alone']:
            groups.append({'items': [item], 'titles': [], 'models': set(), 'time': item['time'], 'lang': item['lang']})
            continue
        candidates = set().union(*(index.get(t, set()) for t in item['titles'][0] | item['models']))
        best, best_score = None, 0.0
        for g in candidates:
            group = groups[g]
            if group['lang'] != item['lang'] or abs(hours(group['time']) - hours(item['time'])) > WINDOW_H:
                continue
            scores = sorted((similarity(item['titles'][0], t, idf) for t in group['titles']), reverse=True)
            lead = similarity(item['titles'][0], group['titles'][0], idf)
            if item['models'] & group['models']:  # same named model or same rare outbreak
                lead = 1.0
            score = max(lead, scores[1] if len(scores) > 1 else 0, scores[0] - 0.12)
            if score > best_score:
                best, best_score = g, score
        if best is None or best_score < SIMILAR:
            groups.append({'items': [], 'titles': [], 'models': set(), 'time': item['time'], 'lang': item['lang']})
            best = len(groups) - 1
        groups[best]['items'].append(item)
        groups[best]['titles'] += item['titles']
        groups[best]['models'] |= item['models']
        for title in item['titles'] + [item['models']]:
            for t in title:
                index.setdefault(t, set()).add(best)
    return [g['items'] for g in join_groups(groups, idf)]


def join_groups(groups: list[dict], idf: dict) -> list[dict]:
    """Second pass: the first depends on reading order, so one story can end up
    in two groups. Join two groups when their own headlines match at least twice,
    or once very closely."""
    own = [[i['titles'][0] for i in g['items']] for g in groups]
    parent = list(range(len(groups)))

    def root(n):
        while parent[n] != n:
            n = parent[n]
        return n

    index: dict[str, set] = {}
    for n, titles in enumerate(own):
        for t in set().union(*titles):
            index.setdefault(t, set()).add(n)
    for n, titles in enumerate(own):
        if groups[n]['items'][0]['alone']:
            continue
        for m in {m for t in set().union(*titles) for m in index[t] if m > n}:
            a, b = groups[n], groups[m]
            if a['lang'] != b['lang'] or b['items'][0]['alone'] or abs(hours(a['time']) - hours(b['time'])) > WINDOW_H:
                continue
            scores = sorted((similarity(x, y, idf) for x in titles for y in own[m]), reverse=True)
            if scores[0] >= SIMILAR + 0.14 or (len(scores) > 1 and scores[1] >= SIMILAR):
                parent[root(m)] = root(n)
    joined: dict[int, dict] = {}
    for n, g in enumerate(groups):
        target = joined.setdefault(root(n), {'items': []})
        target['items'] += g['items']
    return list(joined.values())


def tier(position: int) -> int:
    return 0 if position <= 3 else 1 if position <= 10 else 2


DEATHS = re.compile(r'\b(\d{1,3}(?:,\d{3})+|\d{1,6})\s+(?:people\s+)?(?:are\s+|were\s+)?(?:dead|killed|die\b|died|deaths)', re.I)
MONEY = re.compile(r'\$(\d+(?:\.\d+)?)\s?(million|billion|m|bn|b)\b', re.I)


@lru_cache(maxsize=20000)
def established(name: str, known_outlets: tuple) -> str | None:
    for known in known_outlets:
        if re.match(re.escape(known) + r'(\.\w+| News| - .*)?$', name, re.I):
            return re.sub(r'^the ', '', known.lower())
    return None


def strict_outlets(publishers: set, w: dict) -> set:
    known = tuple(w['strict_outlets'])
    return {found for name in publishers if (found := established(name, known))}


def independent(items: list[dict], w: dict) -> set:
    """Established outlets, counting copies of one text once. Outlets that run an
    agency story usually keep its headline, so equal headlines mean one source."""
    texts: list[set] = []
    out = set()
    pairs = [(i['publisher'], i['title']) for i in items if i['source_kind'] != 'factcheck']
    pairs += [(r['publisher'], r['title']) for i in items for r in i.get('related', [])]
    for publisher, title in pairs:
        name = strict_outlets({publisher}, w)
        if not name or name <= out:
            continue
        words = tokens(title)
        if any(len(words & t) >= 0.85 * max(len(words | t), 1) for t in texts):
            continue
        texts.append(words)
        out |= name
    return out


ONE_SIDE = re.compile(r'\b(officials?|military|ministry|army|police|governor|state media|spokes\w+|kremlin|pentagon|company)\s+(says?|claims?)\b', re.I)


def credibility(items: list[dict], publishers: set, strict: set, w: dict, claim: float | None = None) -> tuple[str, list[str]]:
    """How well supported the report is, not whether it is true.

    Counts independent outlets with editorial standards, first-hand sources and
    wording that marks a claim. Copies of one agency story count once.
    """
    why = []
    first_hand = any(i['source_kind'] in ('official', 'company') for i in items)
    checked = [i for i in items if i['source_kind'] == 'factcheck']
    items = [i for i in items if i['source_kind'] != 'factcheck'] or items
    titles = [i['title'] for i in items]
    hedged = claim >= 0.5 if claim is not None else sum(bool(re.search(w['hedge'], t, re.I)) for t in titles) * 2 > len(titles)
    if len(strict) >= 3:
        level = 2
        why.append(f'{len(strict)} 家主流媒体各自在报')
    elif first_hand:
        level = 2 if strict else 1
        why.append('当事方自己发布' + ('，有媒体跟进' if strict else '，没有独立报道'))
    elif strict:
        level = 1
        why.append(f'只有 {len(strict)} 家主流媒体在报')
    else:
        level = 0
        why.append('没有主流媒体或官方来源')
    if hedged:
        level = max(0, level - 1)
        why.append('标题是指控、传闻或推测')
    elif sum(bool(ONE_SIDE.search(t)) for t in titles) * 2 > len(titles):
        level = min(level, 1)
        why.append('单方说法')
    if checked:
        level = min(level, 1)
        why.append('有相关的事实核查，先看它')
    amounts: dict[str, set] = {}
    for t in titles:
        for number, unit in MONEY.findall(t):
            amounts.setdefault(unit[0].lower(), set()).add(float(number))
    tolls = {m.group(1) for t in titles for m in DEATHS.finditer(t)}
    if len(tolls) > 1 or any(len(v) > 1 for v in amounts.values()):
        why.append('各家数字不一致')
    return ('待证实', '一般', '较高')[level], why


def central(items: list[dict]) -> list[dict]:
    """In a big event, side stories must not supply the headline: keep the
    reports whose wording is close enough to the others."""
    if len(items) < 4:
        return items
    words = [i['titles'][0] for i in items]
    near = [sum(len(a & b) / math.sqrt(len(a) * len(b)) for m, b in enumerate(words) if m != n and a and b) for n, a in enumerate(words)]
    middle = sorted(near)[len(near) // 2]
    return [i for i, x in zip(items, near) if x >= 0.7 * middle]


BOILERPLATE = re.compile(r'arXiv:\S+ Announce Type: \S+ Abstract: |Get our breaking news email ?, free app or daily news podcast|This is a breaking news story\.', re.I)
ALONE_H = 4
RELEASED = re.compile(r'\b(releas|launch|introduc|unveil|open[- ]?(weight|source)|weights)', re.I)
PROGRAMME = re.compile(r'^\d{1,2}/\d{1,2}: ')  # "12/26: CBS Saturday Morning": a broadcast, not news
SAME_STORY = 0.82   # likeness of two headlines that say the same thing
UNREAD = -0.4      # a headline the model has not seen yet may be a feature
HEAD_FADE_H = 28.0  # hours a headline may be older before one doubling of outlets no longer saves it


def feature_of(item: dict, marks: dict) -> float:
    """The language model's doubt plus the headline classifier's; 0.6 and up is a feature."""
    asked = marks.get(item['key'], {}).get('feature')
    guess = item.get('feature', 0.0)
    return guess + asked if asked is not None else guess * 1.25


def rating(items: list[dict], lead: dict, judge: dict | None) -> dict | None:
    marks = (judge or {}).get('marks', {})
    found = [marks[i['key']] for i in items if i['key'] in marks]
    if not found:
        return None
    own = marks.get(lead['key'])
    # One side story must not drag a big event down: the weightiest reports count.
    best = sorted((m['imp'] for m in found), reverse=True)[:2]
    average = sum(best) / len(best)
    kinds = (own or found[0])['kind'] or {}  # low ratings are not classified
    local = [m['local'] for m in found if 'local' in m and m['imp'] >= best[-1] - 0.5]
    return {'imp': max(average, (own['imp'] + average) / 2) if own else average, 'kind': max(kinds, key=kinds.get) if kinds else 'A', 'claim': kinds.get('B', 0) if kinds else None, 'feature': feature_of(lead, marks), 'kinds': kinds,
            'local': (own or {}).get('local', sum(local) / len(local) if local else 0)}


def links_of(items: list[dict], lead_id: str) -> list[list]:
    links, seen = [], set()
    for i in sorted(items, key=lambda i: (i['id'] != lead_id, i['source_kind'] == 'editor', i['time'])):
        if i['publisher'] not in seen:
            seen.add(i['publisher'])
            links.append([i['publisher'], i['url'], i['time'], i['exact']])
    return links[:6]


def clock(items: list[dict]) -> dict:
    """First and latest report, and the middle one, which decides how fast an event sinks:
    one late follow-up must not make an old story look new."""
    own = [i for i in items if i['source_id'] != 'hn_front' and i['source_kind'] != 'factcheck'] or items
    order = sorted(own, key=lambda i: i['time'])
    first = next((i for i in order if i['exact']), order[0])
    # 'last' is the latest report shown; 'time' covers the whole event and decides the time window.
    # A date-only report from an earlier day means the story began before 'first'.
    return {'first': first['time'], 'first_exact': first['exact'], 'earlier': order[0]['time'][:10] < first['time'][:10],
            'last': order[-1]['time'], 'last_exact': order[-1]['exact'], 'middle': order[len(order) // 2]['time']}


def desk(items: list[dict], marks: dict) -> str | None:
    """The field of an event: a specialist feed's own field, else the model's answer,
    with one correction, because the model files AI labs and chip rules under companies."""
    votes = Counter()
    for i in items:
        for letter, p in (marks.get(i['key'], {}).get('topic') or {}).items():
            votes[letter] += p
    if not votes:
        return None
    field, n = Counter(i['domain'] for i in items).most_common(1)[0]
    if field in SPECIALIST and n * 2 > len(items):
        return field
    best = votes.most_common(1)[0][0]
    if best in 'BCEG' and sum(bool(AI_NAME.search(i['title'])) for i in items) * 2 > len(items):
        return 'economy_finance' if sum(bool(MARKET.search(i['title'])) for i in items) * 2 > len(items) else 'ai_cs'
    return TOPICS[best]


def headline(items: list[dict], marks: dict, vectors: dict, w: dict, bad) -> dict | None:
    """The headline of a larger event: what most outlets say, in its newest wording.

    Choosing by time alone put 'found paradise in Carmel' above the news of a death."""
    from meaning import np, unpack
    rows = [i for i in items if i['key'] in vectors and i['source_kind'] != 'factcheck' and i['source_id'] != 'hn_front' and not bad(i)]
    rows = [i for i in rows if i['lang'] == 'en'] or rows
    if len(rows) < 3:
        return None
    v = np.stack([unpack(vectors[i['key']]) for i in rows])
    near = v @ v.T >= SAME_STORY
    own = [strict_outlets({i['publisher']}, w) for i in rows]
    count = [len({rows[j]['publisher'] for j in np.where(near[n])[0]}) for n in range(len(rows))]
    last = max(i['hour'] for i in rows)

    def worth(n):
        i = rows[n]
        clean = i['source_kind'] != 'editor' or i['source_id'] in ('techmeme', 'gnews_top')
        return (math.log2(1 + count[n]) - min(last - i['hour'], 48) / HEAD_FADE_H + 0.5 * bool(own[n]) + 0.4 * (i['source_kind'] in ('official', 'company'))
                + 0.4 * (i['source_id'] == 'techmeme') + 0.3 * clean + (min(marks[i['key']]['imp'], 5) * 0.15 if 'imp' in marks.get(i['key'], {}) else UNREAD))

    return rows[max(range(len(rows)), key=worth)]


def score_event(items: list[dict], w: dict, judge: dict | None = None, now_h: float | None = None) -> dict:
    kind_points = {**w['source'], 'factcheck': 0}
    # First-hand source, then Techmeme's edited headline, then the newest report,
    # so a developing story never shows an outdated headline.
    marks = (judge or {}).get('marks', {})
    top = max((marks[i['key']]['imp'] for i in items if i['key'] in marks), default=0)

    def weak(i):  # known to be a side story or an opinion
        m = marks.get(i['key'])
        return bool(m) and (m['imp'] < top - 0.5 or (m['kind'] or {}).get('C', 0) >= 0.4)

    lead = max(central(items), key=lambda i: (not EXPLAINER.search(i['title']), not weak(i), feature_of(i, marks) < 0.6, i['source_kind'] in ('official', 'company'), i['source_id'] == 'techmeme',
                                     i['source_kind'] != 'factcheck', i['source_id'] not in ('hn_front', 'wiki_current'), i['lang'] == 'en',
                                     i['source_id'] == 'techmeme' and bool(re.search(w['rules'][0]['match'], i['title'], re.I)) + bool(re.search(r'\b(releas|launch|introduc|unveil)', i['title'], re.I)),
                                     hours(i['time'])))
    if len(items) >= 4 and (judge or {}).get('vectors'):
        try:
            lead = headline(items, marks, judge['vectors'], w, lambda i: weak(i) or bool(EXPLAINER.search(i['title'])) or bool(ROUNDUP.search(i['title'])) or feature_of(i, marks) >= 0.6) or lead
        except ImportError:
            pass
    domains = Counter(i['domain'] for i in items if i['domain'] not in ('general', 'tech')) or Counter(i['domain'] for i in items)
    domain = desk(items, marks) or (domains.most_common(1)[0][0] if domains else 'general')
    reasons = []
    if all(i['source_kind'] == 'factcheck' for i in items):
        domain = 'factcheck'

    def add(label, points):
        if points:
            reasons.append([label, points])

    best_kind = max((i['source_kind'] for i in items), key=lambda k: kind_points[k])
    add({'official': '官方来源', 'company': '公司一手', 'media': '媒体', 'research': '研究', 'editor': '头版收录', 'factcheck': '事实核查'}[best_kind], kind_points[best_kind])

    # Google lists five outlets for nearly every story, so that list is worth one
    # flat bonus. Only outlets this collector reads itself count as coverage.
    publishers = {i['publisher'] for i in items if i['publisher'] != 'Hacker News' and i['source_kind'] != 'factcheck'}
    grouped = {r['publisher'] for i in items for r in i.get('related', []) if r['publisher']}
    steps = [int(k) for k in w['coverage'] if int(k) <= len(publishers)]
    if steps:
        add(f'{len(publishers)} 个来源都在报', w['coverage'][str(max(steps))])
    publishers |= grouped
    strict = independent(items, w)
    steps = [int(k) for k in w['strict_points'] if int(k) <= len(strict)]
    if steps:
        add(f'{len(strict)} 家主流媒体', w['strict_points'][str(max(steps))])

    names = {'techmeme': 'Techmeme 头版', 'gnews_top': 'Google 要闻', 'hn_front': 'Hacker News 热门', 'gnews_section': 'Google 分类要闻'}
    placed = {}
    for i in items:
        if i['source_kind'] == 'editor' and i.get('position') and i.get('current'):
            key = i['source_id'] if i['source_id'] in names else 'gnews_section'
            placed[key] = min(placed.get(key, 99), i['position'])
    if 'gnews_top' in placed:
        placed.pop('gnews_section', None)
    for key, position in placed.items():
        add(names[key], w['front_page'][key][tier(position)])

    # Rules look at real headlines of the event, not summaries, to limit false hits.
    heads = [i['title'] for i in items] + [r['title'] for i in items for r in i.get('related', [])[:3]]
    for rule in w['rules']:
        if domain in rule['domains'] and any(re.search(rule['match'], h, re.I) for h in heads):
            add(rule['label'], rule['points'])
    toll = max([int(m.group(1).replace(',', '')) for h in heads for m in DEATHS.finditer(h)] or [0])
    steps = [int(k) for k in w['casualties'] if int(k) <= toll]
    if steps:
        add('重大伤亡', w['casualties'][str(max(steps))])
    magnitudes = [float(m.group(1)) for i in items if i['source_id'] == 'usgs_quakes' for m in [re.match(r'M ?(\d+(?:\.\d+)?)', i['title'])] if m]
    if magnitudes:
        steps = [int(k) for k in w['quake'] if int(k) <= max(magnitudes)]
        if steps:
            add('强震', w['quake'][str(max(steps))])
    if all(ROUNDUP.search(i['title']) for i in items):
        add('多条合集', -14)
    for noise in w['noise']:
        if domain in noise.get('except_domains', []):
            continue
        hit = (all(i['source_id'] in noise['sources'] for i in items) if 'sources' in noise
               else 2 * sum(bool(re.search(noise['match'], i['title'], re.I)) for i in items) >= len(items))
        if hit:
            add(noise['label'], noise['points'])

    ai = rating(items, lead, judge)
    if ai:
        a = w['ai']
        support = [r for r in reasons if '来源都在报' in r[0] or '主流媒体' in r[0] or r[0] in names.values()]
        fixed = [r for r in reasons if r[0] in ('例行论文', '本地例行通告', '多条合集')]
        reasons = [[f"AI 判断重要度 {ai['imp']:.1f}/5", round(a['per_step'] * (ai['imp'] - 1))]]
        off = {k: a['kind'][k] * p for k, p in ai['kinds'].items() if k in a['kind']}  # weighted by how sure the model is
        if off and round(sum(off.values())) <= -3:
            reasons.append([{'C': '评论或盘点', 'D': '自我宣传', 'E': '例行信息'}[min(off, key=off.get)], round(sum(off.values()))])
        # What three established outlets report is news, however the headline reads.
        if len(strict) >= 3:
            ai['feature'] = 0
        if ai['feature'] >= 0.5:
            reasons.append(['像深度报道，不是新事件', -round(min(a['feature'] * (ai['feature'] - 0.35), 15))])
        # Sad for those hit, but it ends there. Fifty dead shake a whole country.
        if ai['local'] >= 0.5 and toll < 50:
            reasons.append(['孤立的事故或案件', -round(a['local_event'] * ai['local'])])
        reasons += [[label, round(points * a['support_factor'])] for label, points in support]
        reasons += [[label, points * 2] for label, points in fixed]
    # Wikipedia editors list much that no feed here carries: five injured in one town. Without
    # a second outlet their line says little about weight.
    listed = any(i['source_id'] == 'wiki_current' for i in items)
    carried = {i['publisher'] for i in items if i['source_id'] != 'wiki_current' and i['source_kind'] != 'factcheck'}
    if listed:
        reasons.append(['维基百科时事收录', w['ai']['wikipedia']] if carried else ['只有维基百科收录', w['ai']['wikipedia_alone']])
    reasons = [] if domain == 'factcheck' else [x for x in reasons if x[1]]
    trust, trust_why = credibility(items, publishers, strict, w, ai['claim'] if ai else None)
    # Coverage is no measure of weight, but what a dozen established outlets all report
    # should not be hidden: the page says at least that it happened.
    total = sum(p for _, p in reasons)
    if ai and len(strict) >= 12 and total < w['levels']['worth'] + 4:
        reasons.append(['12 家以上主流媒体在报，保底', w['levels']['worth'] + 4 - total])
    # Not 必看 yet: an unconfirmed claim, a feature, or a story only one outlet has.
    backed = len(strict) >= 2 or any(i['source_kind'] == 'official' for i in items) or (listed and bool(carried))
    if not backed and trust != '待证实':
        trust_why.append('等第二家证实')
    if ai and domain != 'factcheck' and (trust == '待证实' or not backed):
        # In 3.5 days of December 2026 a second outlet followed 8 of 9 big stories within
        # four hours, half of them within two. What nobody follows is rarely big.
        waited = (now_h or 0) - min(i['hour'] for i in items) if now_h and 'hour' in items[0] else 0
        reasons.append(['还没证实', -8] if trust == '待证实' else ['只有一家在报', -3])
        if len(strict) < 2 and waited >= ALONE_H and not any(i['source_kind'] in ('official', 'company') for i in items):
            reasons.append([f'{ALONE_H} 小时没有第二家跟进', -7])
        shipped = re.search(w['rules'][0]['match'], lead['title'], re.I) and (len(lead['title'].split()) <= 5 or RELEASED.search(lead['title']))
        if not strict and not shipped and all(i['source_id'] == 'hn_front' for i in items):
            over = sum(p for _, p in reasons) - (w['levels']['worth'] - 6)  # the page adds up to 4 for the field
            reasons.append(['只在 Hacker News 上，不进“值得看”', -max(over, 0)])  # also keeps "重点关注" from lifting it
    possible = bool(POSSIBLE.search(lead['title'])) and domain != 'factcheck'
    if ai and possible:
        reasons.append(['还没发生，只是可能', -6])
    talk = all(EXPLAINER.search(i['title']) or ROUNDUP.search(i['title']) for i in items)
    if ai and talk:
        reasons.append(['只有直播页或解读', -10])
    hold = trust == '待证实' or not backed or possible or talk or bool(ai and ai['feature'] >= 0.7)
    denial = next((i for i in sorted(items, key=lambda i: i['time'], reverse=True) if DENIAL.search(i['title']) and i is not lead), None)
    return {'id': lead['id'], 'members': [i['id'] for i in items], 'title': lead['title'], 'summary': lead['summary'], 'domain': domain,
            'time': max([i['time'] for i in items if i['source_id'] != 'hn_front'] or [i['time'] for i in items]), 'first_seen': min(i['first_seen_at'] for i in items),
            **clock(items), 'denial': [denial['title'], denial['url'], denial['publisher']] if denial else None,
            'publishers': sorted(publishers), 'links': links_of(items, lead['id']), 'trust': trust, 'trust_why': trust_why, 'lang': lead['lang'],
            'rated': sum(i['key'] in marks for i in items), 'hold': hold, 'ai': bool(ai), 'raw': sum(p for _, p in reasons), 'rate': domain != 'factcheck' and not all(i['source_id'] in UNRATED for i in items), 'points': sum(p for _, p in reasons) if ai else min(sum(p for _, p in reasons), w['levels']['worth'] - 15), 'reasons': reasons}


def level(event: dict, w: dict) -> str:
    """Importance ignores age: a big event stays big, it only moves down the list."""
    total = event['points'] + w['domain_default'].get(event['domain'], 0)
    must = total >= w['levels']['must'] and not event['hold']
    return '必看' if must else '值得看' if total >= w['levels']['worth'] else '可略过'


def final_score(event: dict, w: dict, now_h: float, domain_points: dict | None = None) -> float:
    total = event['points'] + (domain_points or w['domain_default']).get(event['domain'], 0)
    age = max(0.0, now_h - hours(event['middle']))
    return total * 0.5 ** (age / w['half_life_hours']) if total > 0 else total


def grouped(live: list[dict], judge: dict | None) -> list[list[dict]]:
    """By meaning when nearly every headline has a vector, else by shared words."""
    vectors = (judge or {}).get('vectors') or {}
    if live and sum(i['key'] in vectors for i in live) >= 0.95 * len(live):
        try:
            import meaning
        except ImportError:
            return cluster(live)
        return meaning.group(live, vectors, judge.get('same', {}), SAME_P, DIFFERENT_P)
    return cluster(live)


def fresh_items(items: list[dict], w: dict, generated_at: str) -> list[dict]:
    now_h = hours(generated_at)
    live = []
    for raw in items:
        if raw.get('age_unknown'):
            continue
        if PROGRAMME.search(raw['title']):
            continue
        item = prepare(raw, w['domain_words'])
        item['current'] = raw.get('last_seen_at') == generated_at
        if now_h - hours(item['time']) <= WINDOW_H:
            live.append(item)
    # Google can stamp a repost of an old article with a new time. The same
    # headline keeps its earliest time, so it cannot pass a newer report.
    earliest: dict[str, str] = {}
    for item in live:
        key = item['title'].lower()
        earliest[key] = min(earliest.get(key, item['time']), item['time'])
    for item in live:
        item['time'] = earliest[item['title'].lower()]
    for item in live:
        item['hour'] = hours(item['time'])
    return live


TOLL = re.compile(r'(?:death toll (?:\w+ ){0,3}?(?:to|at|passes|nears|tops)|kill(?:s|ed|ing)?(?: at least| more than| over| nearly)?) (\d{1,3}(?:,\d{3})*|\d+)\b(?!-)'
                  r'|\b(\d{1,3}(?:,\d{3})*|\d+)(?: \w+){0,2} (?:dead|killed|die)\b', re.I)


def tolls(items: list[dict]) -> list[list]:
    """When the reported number of deaths at least doubled, by ten or more, or first reached ten."""
    out, best = [], 0
    for earlier, i in enumerate(sorted(items, key=lambda i: i['time'])):
        found = TOLL.search(i['title'])
        n = int((found.group(1) or found.group(2)).replace(',', '')) if found else 0
        if n > 100000 or 1900 <= n <= 2100:  # a year or a war total, not this event
            continue
        if n >= 2 * best and n >= best + 10 and (best or earlier >= 3):
            out.append([i['first_seen_at'], i['title'], i['url'], i['publisher'], i['exact'], i['time']])
        best = max(best, n)
    return out


def turns(group: list[dict], groups: list[list[int]], alike, marks: dict) -> list[list]:
    """Developments that would be news to someone who read the event earlier.

    A single follow-up is usually a recap. A turn needs three outlets, or two and
    a high rating, and must differ from every larger development before it."""
    from meaning import APART
    rows = [[group[i] for i in g if group[i]['source_kind'] != 'factcheck'] for g in groups]
    names = [len({i['publisher'] for i in r}) for r in rows]
    start = [min((i['first_seen_at'] for i in r), default='') for r in rows]  # when this page could first show it
    out = []
    for n, r in enumerate(rows):
        weighty = names[n] >= 3 or (names[n] == 2 and max(marks.get(i['key'], {}).get('imp', 0) for i in r) >= 4)
        if not weighty or any(names[m] >= 3 and start[m] < start[n] and alike[n, m] >= APART for m in range(len(rows)) if m != n):
            continue
        plain = [i for i in r if not EXPLAINER.search(i['title']) and not ROUNDUP.search(i['title'])]
        if plain:
            best = max(plain, key=lambda i: (i['lang'] == 'en', feature_of(i, marks) < 0.6, i['time']))
            out.append([start[n], best['title'], best['url'], best['publisher'], best['exact'], best['time']])
    return out


def trust_of_headline(event: dict, current: list[dict], group: list[dict], marks: dict, w: dict) -> None:
    """A dozen outlets on a wave of attacks do not confirm the one figure in the
    headline. In a wide event only the reports of that development count for trust."""
    checks = [i for i in group if i['source_kind'] == 'factcheck' and i not in current]
    whole, own = independent(group, w), independent(current, w)
    lead = next(i for i in current if i['id'] == event['id'])
    names = {i['publisher'] for i in current} | {r['publisher'] for i in current for r in i.get('related', []) if r['publisher']}
    trust, why = credibility(current + checks, names, own, w, ((marks.get(lead['key']) or {}).get('kind') or {}).get('B') if lead['key'] in marks else None)
    if len(whole) > len(own):
        why = [f'标题这条只有 {len(own)} 家主流媒体在报，整件事有 {len(whole)} 家' if len(own) < 3 and '主流媒体在报' in x else x for x in why]
    elif '等第二家证实' in event['trust_why']:
        why.append('等第二家证实')
    event.update(trust=trust, trust_why=why, hold=event['hold'] or trust == '待证实')


def developments(group: list[dict], event: dict, vectors: dict, marks: dict, w: dict | None = None) -> list[list]:
    """Up to four other developments inside a wide event, newest first, so that
    joining the news of one war or one storm hides nothing."""
    try:
        import meaning
    except ImportError:
        return []
    groups, alike = meaning.parts(group, vectors)
    event['turns'] = event.get('turns', []) + turns(group, groups, alike, marks)
    chosen = [n for n, g in enumerate(groups) if any(group[i]['id'] == event['id'] for i in g)]
    # The event is as fresh as the development in its headline, not as the whole war.
    current = [group[i] for n in chosen for i in groups[n]]
    whole = event['middle']
    event.update(clock(current), links=links_of(current, event['id']))
    event['middle'] = max(whole, event['middle'])
    if w:
        trust_of_headline(event, current, group, marks, w)
    found = []

    def weight(n):
        rows = [group[i] for i in groups[n]]
        return len({i['publisher'] for i in rows}) + 2 * max((marks.get(i['key'], {}).get('imp', 0) for i in rows), default=0)

    for n in sorted(range(len(groups)), key=weight, reverse=True):
        rows = [group[i] for i in groups[n] if group[i]['source_kind'] != 'factcheck']
        if n in chosen or not rows or len(found) >= 4 or any(alike[n, c] >= meaning.APART for c in chosen):
            continue
        plain = [i for i in rows if not EXPLAINER.search(i['title']) and not ROUNDUP.search(i['title']) and feature_of(i, marks) < 0.6]
        if not plain or (len({i['publisher'] for i in rows}) < 2 and not any(marks.get(i['key'], {}).get('imp', 0) >= 4 for i in plain)):
            continue
        best = max(plain, key=lambda i: (i['lang'] == 'en', i['time']))
        chosen.append(n)
        if len({i['publisher'] for i in rows}) >= 3:  # a new turn that several outlets report revives the event
            event['middle'] = max(event['middle'], clock(rows)['middle'])
        found.append([best['title'], best['url'], best['publisher'], best['time'], best['exact'], len({i['publisher'] for i in rows})])
    return sorted(found, key=lambda x: x[3], reverse=True)


def build(items: list[dict], w: dict, generated_at: str, judge: dict | None = None) -> list[dict]:
    now_h = hours(generated_at)
    live = fresh_items(items, w, generated_at)
    vectors = (judge or {}).get('vectors') or {}
    if vectors:
        try:
            import meaning
            for item, value in zip(live, meaning.feature_scores(live, vectors, json.loads((HERE / 'feature_model.json').read_text()))):
                item['feature'] = value
        except ImportError:
            pass
    events = []
    for group in grouped(live, judge):
        event = score_event(group, w, judge, now_h)
        event['turns'] = tolls(group)
        # Lets the page recognise an event it has shown, though its headline or id changed.
        event['m'] = [[i['id'][:8], int(hours(i['first_seen_at']) * 60)] for i in group]
        event['parts'] = developments(group, event, vectors, (judge or {}).get('marks', {}), w) if len(group) >= 6 and vectors else []
        events.append(event)
    events.sort(key=lambda e: -final_score(e, w, now_h))
    return events


def shortlist(events: list[dict], w: dict, now_h: float, size: int = 15, per_domain: int = 5) -> list[dict]:
    """Best first, at most five from one domain, eight if they are 必看. The page also stops at the
    first five once only skippable events are left."""
    out, used = [], Counter()
    for e in sorted(events, key=lambda e: -final_score(e, w, now_h)):
        if used[e['domain']] < per_domain or (level(e, w) == '必看' and used[e['domain']] < 8):
            used[e['domain']] += 1
            out.append(e)
        if len(out) == size:
            break
    return out


def related(events: list[dict], vectors: dict, w: dict, now_h: float, live: list[dict], count: int = 120) -> None:
    """For the leading events, note which others are about the same affair. The page
    then moves the second and third of them down, so one war does not fill the top."""
    try:
        import meaning
    except ImportError:
        return
    key = {i['id']: i['key'] for i in live}
    top = sorted(events, key=lambda e: -final_score(e, w, now_h))[:count]
    for e, near in zip(top, meaning.neighbours([[key[m] for m in e['members'] if m in key] for e in top], vectors)):
        e['near'] = [[top[n]['id'], round(p, 2)] for n, p in near]


def remember(days: dict, events: list[dict], w: dict, generated_at: str, zone: str = 'America/Los_Angeles', zh: dict | None = None) -> dict:
    """The ten weightiest events of each day, so a missed day can be caught up.
    Today and yesterday are still being written; older days are closed."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    local = lambda t: datetime.fromisoformat(t.replace('Z', '+00:00')).astimezone(ZoneInfo(zone))
    now = local(generated_at)
    for back in (1, 0):
        day = (now - timedelta(days=back)).strftime('%Y-%m-%d')
        told = {m for d, rows in days.items() if d < day for r in rows for m in r['m']}
        rows = []
        for e in sorted(events, key=lambda e: -(e['points'] + w['domain_default'].get(e['domain'], 0))):
            ids = [m[:8] for m in e['members']]
            if not e['ai'] or level(e, w) == '可略过' or local(e['middle']).strftime('%Y-%m-%d') != day:
                continue
            if len(told & set(ids)) * 2 > len(ids):  # the page of an earlier day has it
                continue
            rows.append({'title': e['title'], 'zh': (zh or {}).get(title_key(e['title']), {}).get('t', ''), 'url': e['links'][0][1], 'from': e['links'][0][0], 'domain': e['domain'], 'level': level(e, w), 'm': ids[:60]})
            if len(rows) == 10:
                break
        if rows:
            days[day] = rows
    for rows in days.values():
        for r in rows:
            r['zh'] = r.get('zh') or (zh or {}).get(title_key(r['title']), {}).get('t', '')
    return {d: days[d] for d in sorted(days)[-30:]}


def chinese(events: list[dict], zh: dict) -> dict:
    """Translations by headline, for the headlines the page can show."""
    titles = {e['title'] for e in events} | {p[0] for e in events for p in e['parts']} | {t[1] for e in events for t in e.get('turns', [])}
    return {t: [zh[k]['t'], zh[k].get('s', '')] for t in sorted(titles) if (k := title_key(t)) in zh and zh[k]['t']}


def self_check(state: dict, events: list[dict], w: dict, now_h: float) -> dict:
    """Wikipedia's editors list the events of each day by hand. How many of them does
    this ranking put at 值得看 or higher?"""
    home = {m: e for e in events for m in e['members']}
    rows = [i for i in state['items'] if i['source_id'] == 'wiki_current' and now_h - hours(i['source_published_at'] or i['first_seen_at']) <= 48 and i['id'] in home]
    low = [i for i in rows if level(home[i['id']], w) == '可略过']
    return {'listed': len(rows), 'shown': len(rows) - len(low), 'low': [[i['title'], i['url']] for i in low][:12]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data', type=Path, default=Path('data/radar'))
    ap.add_argument('--weights', type=Path, default=HERE / 'weights.json')
    ap.add_argument('--page', type=Path, default=HERE / 'page.html')
    ap.add_argument('--out', type=Path)
    ap.add_argument('--top', type=int, default=0)
    args = ap.parse_args(argv)
    state = json.loads((args.data / 'latest.json').read_text())
    health = json.loads((args.data / 'health.json').read_text())
    w = json.loads(args.weights.read_text())
    judge_path = args.data / 'judge.json'
    judge = json.loads(judge_path.read_text()) if judge_path.exists() else {}
    vector_path = args.data / 'vectors.json'
    judge['vectors'] = json.loads(vector_path.read_text()) if vector_path.exists() else {}
    events = build(state['items'], w, state['generated_at'], judge)
    now_h = hours(state['generated_at'])
    for n, e in enumerate(shortlist(events, w, now_h, args.top) if args.top else [], 1):
        print(f"{n:2} {final_score(e, w, now_h):5.1f} {e['domain'][:9]:9} {e['trust']} {level(e, w)} {e['id']} {e['title']} || {e['summary'][:200]}\n      {e['reasons']} {now_h - hours(e['time']):.0f}h")
    # Run history, so the page itself shows how reliable the free schedule is.
    runs_path = args.data / 'runs.json'
    runs = json.loads(runs_path.read_text()) if runs_path.exists() else []
    if not runs or runs[-1][0] != state['generated_at']:
        runs.append([state['generated_at'], health['feeds_ok'], health['feeds_total']])
    runs = [r for r in runs if now_h - hours(r[0]) <= 24 * 14]
    runs_path.write_text(json.dumps(runs) + '\n')
    days_path = args.data / 'daily.json'
    days = remember(json.loads(days_path.read_text()) if days_path.exists() else {}, events, w, state['generated_at'], zh=judge.get('zh'))
    days_path.write_text(json.dumps(days, ensure_ascii=False) + '\n')
    check = self_check(state, events, w, now_h)
    print('wikipedia check', check['shown'], 'of', check['listed'])
    if judge['vectors']:
        related(events, judge['vectors'], w, now_h, fresh_items(state['items'], w, state['generated_at']))
    if args.out:
        for e in events:
            e.pop('members')
        payload = {'generated_at': state['generated_at'], 'half_life_hours': w['half_life_hours'], 'domain_default': w['domain_default'], 'levels': w['levels'],
                   'feeds_ok': health['feeds_ok'], 'feeds_total': health['feeds_total'],
                   'runs': [r[0] for r in runs if now_h - hours(r[0]) <= 24 * 7],
                   'down': [f['id'] for f in health['feeds'] if f['status'] == 'error'], 'unrated': sum(e['rate'] and not e['ai'] for e in events), 'check': check,
                   'zh': chinese(events[:400], judge.get('zh', {})), 'days': [[d, [{k: v for k, v in r.items() if k != 'm'} for r in rows]] for d, rows in reversed(days.items())], 'events': events[:400]}
        text = json.dumps(payload, ensure_ascii=False).replace('<', '\\u003c').replace('\u2028', ' ').replace('\u2029', ' ')
        args.out.write_text(args.page.read_text().replace('/*DATA*/null', text))
    print(f'{len(state["items"])} items -> {len(events)} events')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
