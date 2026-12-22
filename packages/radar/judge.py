#!/usr/bin/env python3
"""Rate events with a small open model running on this machine (llama.cpp).

No account, no key, no cost. Each headline is rated once and remembered in
judge.json. If the model fails, ranking falls back to rules and still publishes.

Three questions, all answered by reading token probabilities, not free text:
  importance 1-5, kind of statement A-E, and "same event?" for likely pairs.
Chinese headlines are also translated, for matching only; the page never shows it.
"""
from __future__ import annotations

import argparse
import json
import math
import time
import urllib.request
from pathlib import Path

import rank

HERE = Path(__file__).resolve().parent
KEEP_DAYS = 9
SKIP_SOURCES = {'arxiv_cs_ai', 'hkg_zh', 'usgs_quakes', 'nhc_atlantic'}


class Model:
    def __init__(self, url: str):
        self.url = url
        self.slots: dict[str, int] = {}
        self.read = self.cached = 0

    def chat(self, system: str, user: str, tokens: int, probs: bool) -> dict:
        body = {'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
                'max_tokens': tokens, 'temperature': 0, 'cache_prompt': True,
                'chat_template_kwargs': {'enable_thinking': False}}
        # One slot per question, so its fixed instructions stay in the cache.
        body['id_slot'] = self.slots.setdefault(system, len(self.slots) % 4)
        if probs:
            body.update(logprobs=True, top_logprobs=20)
        request = urllib.request.Request(self.url + '/v1/chat/completions', json.dumps(body).encode(),
                                         {'Content-Type': 'application/json'})
        reply = json.loads(urllib.request.urlopen(request, timeout=120).read())
        timing = reply.get('timings', {})
        self.read += timing.get('prompt_n', 0)
        self.cached += timing.get('cache_n', 0)
        return reply['choices'][0]

    def choose(self, system: str, user: str, allowed: str) -> dict:
        found: dict[str, float] = {}
        for token in self.chat(system, user, 1, True)['logprobs']['content'][0]['top_logprobs']:
            letter = token['token'].strip()
            if len(letter) == 1 and letter in allowed:
                found[letter] = found.get(letter, 0) + math.exp(token['logprob'])
        total = sum(found.values())
        if total < 0.5:  # the model did not answer the question
            raise ValueError('no usable answer')
        return {k: v / total for k, v in found.items()}

    def text(self, system: str, user: str) -> str:
        return self.chat(system, user, 60, False)['message']['content'].strip()


def pair_key(a: str, b: str) -> str:
    return '|'.join(sorted((a, b)))


def likely_pairs(events: list[dict], lead: dict) -> list[tuple[float, dict, dict]]:
    """Events that share words but not enough for the word-based grouping."""
    sets = [(e, rank.tokens(lead[e['id']])) for e in events]
    count: dict[str, int] = {}
    for _, s in sets:
        for t in s:
            count[t] = count.get(t, 0) + 1
    idf = {t: math.log(1 + len(sets) / n) for t, n in count.items()}
    out = []
    for i, (a, sa) in enumerate(sets):
        for b, sb in sets[i + 1:]:
            if abs(rank.hours(a['time']) - rank.hours(b['time'])) > 48 or not sa & sb:
                continue
            weight = sum(idf[t] for t in sa & sb)
            score = weight / math.sqrt(sum(idf[t] for t in sa) * sum(idf[t] for t in sb))
            if len(sa & sb) >= 2 and score >= 0.14:
                out.append((score, a, b))
    return sorted(out, key=lambda x: -x[0])


def run(data: Path, model, budget: float, clock=time.monotonic) -> dict:
    start = clock()
    left = lambda: budget - (clock() - start)
    state = json.loads((data / 'latest.json').read_text())
    weights = json.loads((HERE / 'weights.json').read_text())
    ask = json.loads((HERE / 'prompts.json').read_text())
    path = data / 'judge.json'
    book = json.loads(path.read_text()) if path.exists() else {}
    marks, en, pairs = book.setdefault('marks', {}), book.setdefault('en', {}), book.setdefault('pairs', {})
    today = state['generated_at'][:10]
    now_h = rank.hours(state['generated_at'])
    source = {i['id']: i for i in state['items']}
    done = {'rated': 0, 'translated': 0, 'compared': 0, 'failed': 0}

    def events() -> list[dict]:
        return rank.build(state['items'], weights, state['generated_at'], book)

    def save():
        book['same'] = [k.split('|') for k, v in pairs.items() if v['p'] >= 0.8]
        path.write_text(json.dumps(book, ensure_ascii=False) + '\n')

    def rate(event) -> None:
        key = rank.title_key(event['title'])
        user = f"Headline: {event['title']}\nSummary: {(event['summary'] or '-')[:200]}\nReported by: {', '.join(event['publishers'][:5]) or '-'}"
        try:
            imp = model.choose(ask['importance'], user, '12345')
            value = sum(int(k) * p for k, p in imp.items())
            kind = model.choose(ask['kind'], user, 'ABCDE') if value >= 2.3 else {}
        except (ValueError, KeyError, OSError):
            done['failed'] += 1
            return
        marks[key] = {'imp': round(value, 2),
                      'kind': {k: round(p, 2) for k, p in kind.items() if p >= 0.05}, 'day': today}
        done['rated'] += 1

    current = events()
    waiting = [e for e in current if rank.title_key(e['title']) not in marks and e['domain'] != 'factcheck'
               and not all(source[m]['source_id'] in SKIP_SOURCES for m in e['members'] if m in source)]
    # Unknown events first, then new headlines of known events. Alternate between
    # the best by rules and the newest, so quiet but serious news is not left last.
    fresh = [e for e in waiting if not e['ai']]
    newest = sorted(fresh, key=lambda e: e['time'], reverse=True)
    order, seen = [], set()
    for pair in zip(fresh, newest):
        for e in pair:
            if e['id'] not in seen:
                seen.add(e['id'])
                order.append(e)
    order += [e for e in waiting if e['ai']]
    for e in order:
        if left() < budget * 0.25:
            break
        rate(e)
    current = events()
    score = lambda e: rank.final_score(e, weights, now_h)
    serious = [e for e in current if e['ai'] and e['points'] >= weights['ai']['per_step'] * 1.9]
    for e in serious:
        key = rank.title_key(e['title'])
        if e['lang'] == 'zh' and key not in en and left() > budget * 0.15:
            try:
                en[key] = model.text(ask['translate'], e['title'])[:250]
                done['translated'] += 1
            except (KeyError, OSError):
                done['failed'] += 1
    serious = sorted((e for e in events() if e['ai'] and e['points'] >= weights['ai']['per_step'] * 1.9), key=score, reverse=True)[:150]
    lead = {e['id']: en.get(rank.title_key(e['title']), e['title']) for e in serious}
    for _, a, b in likely_pairs(serious, lead):
        if left() < 5 or done['compared'] >= 200:
            break
        key = pair_key(rank.title_key(a['title']), rank.title_key(b['title']))
        if key in pairs:
            continue
        try:
            answer = model.choose(ask['same'], f"1: {lead[a['id']]}\n2: {lead[b['id']]}", 'YN')
        except (ValueError, KeyError, OSError):
            done['failed'] += 1
            continue
        pairs[key] = {'p': round(answer.get('Y', 0), 2), 'day': today, 't': [a['title'][:90], b['title'][:90]]}
        done['compared'] += 1

    day_number = lambda d: int(rank.hours(d + 'T00:00:00Z') / 24)
    for table in (marks, pairs):
        for key in [k for k, v in table.items() if day_number(today) - day_number(v['day']) > KEEP_DAYS]:
            del table[key]
    for key in [k for k in en if k not in marks]:
        del en[key]
    save()
    done['unrated'] = sum(1 for e in events() if not e['ai'])
    done['seconds'] = round(clock() - start)
    return done


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data', type=Path, required=True)
    ap.add_argument('--url', default='http://127.0.0.1:8080')
    ap.add_argument('--budget', type=float, default=240)
    args = ap.parse_args()
    model = Model(args.url)
    print(json.dumps(run(args.data, model, args.budget)), 'tokens read', model.read, 'from cache', model.cached)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
