#!/usr/bin/env python3
"""Rate events with a small open model running on this machine (llama.cpp).

No account, no key, no cost. Each headline is rated once and remembered in
judge.json. If the model fails, ranking falls back to rules and still publishes.

Five questions, all answered by reading token probabilities, not free text:
  importance 1-5, kind of statement A-E, news or feature, newspaper desk, and "same event?" for likely pairs.
A second, smaller model turns each headline into a vector, so meaning.py can group
reports of one event in any language.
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
FOLLOW_UP = 3.0  # below this an event cannot reach 值得看, so its kind does not matter
ENOUGH = 4       # rated headlines per event; a fifth hardly changes the result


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
        body['id_slot'] = self.slots.setdefault(system, len(self.slots) % 5)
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



def embedder(url: str):
    def embed(texts: list[str]) -> list[str]:
        from meaning import pack
        request = urllib.request.Request(url + '/v1/embeddings', json.dumps({'input': texts}).encode(), {'Content-Type': 'application/json'})
        rows = json.loads(urllib.request.urlopen(request, timeout=120).read())['data']
        return [pack(r['embedding']) for r in sorted(rows, key=lambda r: r['index'])]
    return embed


def untold(data: Path) -> list[str]:
    """Headlines of the day pages that have no Chinese line yet, newest day first."""
    path = data / 'daily.json'
    days = json.loads(path.read_text()) if path.exists() else {}
    return [r['title'] for d in sorted(days, reverse=True) for r in days[d] if not r.get('zh')]


def both_ways(model, prompt: str, a: dict, b: dict) -> tuple[float, bool]:
    """How sure the model is that two headlines are one event. A yes is asked again in
    the other order: "farm bill signed" and "coal tariff signed" gave 0.87 and 0.00."""
    part = lambda n, e: f"{n}: {e['title']}\n   {(e['summary'] or '')[:220]}"
    p = model.choose(prompt, part(1, a) + '\n' + part(2, b), 'YN').get('Y', 0)
    if p < rank.SAME_P:
        return p, False
    return (p + model.choose(prompt, part(1, b) + '\n' + part(2, a), 'YN').get('Y', 0)) / 2, True


def pair_key(a: str, b: str) -> str:
    return '|'.join(sorted((a, b)))


def run(data: Path, model, budget: float, clock=time.monotonic, embed=None) -> dict:
    start = clock()
    left = lambda: budget - (clock() - start)
    state = json.loads((data / 'latest.json').read_text())
    weights = json.loads((HERE / 'weights.json').read_text())
    ask = json.loads((HERE / 'prompts.json').read_text())
    path = data / 'judge.json'
    book = json.loads(path.read_text()) if path.exists() else {}
    book.pop('pairs', None), book.pop('en', None)  # from an older version
    marks, same = book.setdefault('marks', {}), book.setdefault('same', {})
    items = rank.fresh_items(state['items'], weights, state['generated_at'])
    vector_path = data / 'vectors.json'
    vectors = json.loads(vector_path.read_text()) if vector_path.exists() else {}
    today = state['generated_at'][:10]
    now_h = rank.hours(state['generated_at'])
    done = {'rated': 0, 'embedded': 0, 'parts': 0, 'again': 0, 'compared': 0, 'failed': 0}

    def events() -> list[dict]:
        return rank.build(state['items'], weights, state['generated_at'], book)

    def covered() -> bool:
        return all(i['key'] in vectors for i in items)

    def save():
        path.write_text(json.dumps({k: v for k, v in book.items() if k != 'vectors'}, ensure_ascii=False) + '\n')
        vector_path.write_text(json.dumps(vectors) + '\n')

    if embed:  # newest first; grouping by meaning starts once nearly all are done
        todo = {}
        for i in sorted(items, key=lambda i: i['time'], reverse=True):
            key = i['key']
            if key not in vectors:
                todo.setdefault(key, f"{i['title']}. {(i['summary'] or '')[:200]}")
        keys = list(todo)
        size, misses = 8, 0
        while keys and misses < 5 and left() > budget * 0.35:
            part, keys = keys[:size], keys[size:]
            try:
                for key, vector in zip(part, embed([todo[k] for k in part])):
                    vectors[key] = vector
                    done['embedded'] += 1
            except (ImportError, KeyError, OSError, ValueError) as exc:
                detail = exc.read()[:300] if hasattr(exc, 'read') else ''
                print('embedding failed:', len(part), type(exc).__name__, exc, detail, flush=True)
                done['failed'] += 1
                misses += 1
    book['vectors'] = vectors

    tried = set()

    def rate(event) -> None:
        key = rank.title_key(event['title'])
        if key in tried:
            return
        tried.add(key)
        user = f"Headline: {event['title']}\nSummary: {(event['summary'] or '-')[:200]}\nReported by: {', '.join(event['publishers'][:5]) or '-'}"
        try:
            imp = model.choose(ask['importance'], user, '12345')
            value = sum(int(k) * p for k, p in imp.items())
            kind = model.choose(ask['kind'], user, 'ABCDE') if value >= FOLLOW_UP else {}
            feature = model.choose(ask['feature'], user, 'NF').get('F', 0) if value >= FOLLOW_UP else 0
            topic = model.choose(ask['topic'], user, ''.join(rank.TOPICS)) if value >= FOLLOW_UP else {}
            # A single accident or crime? The second question clears war and politics the first
            # one takes for it: 170 headlines labelled by hand, 18 of 22 found, 1 of 148 wrong.
            local = model.choose(ask['local'], user, 'YN').get('Y', 0) if value >= FOLLOW_UP else 0
            local = (local + model.choose(ask['matters'], user, 'YN').get('N', 0)) / 2 if local >= 0.3 else 0
        except (ValueError, KeyError, OSError):
            done['failed'] += 1
            return
        marks[key] = {'imp': round(value, 2),
                      'kind': {k: round(p, 2) for k, p in kind.items() if p >= 0.05}, 'feature': round(feature, 2), 'local': round(local, 2), 'topic': {k: round(p, 2) for k, p in topic.items() if p >= 0.1}, 'day': today}
        done['rated'] += 1

    current = events()

    def finished(mark) -> bool:  # marks from an older version lack 'feature'; it only matters for serious news
        return bool(mark) and ('feature' in mark or mark['imp'] < FOLLOW_UP)

    def topicless(e) -> bool:  # marks from an older version
        mark = marks.get(rank.title_key(e['title']))
        return e['id'] in shown and bool(mark) and mark['imp'] >= FOLLOW_UP and ('topic' not in mark or 'local' not in mark)

    shown = {e['id'] for e in sorted(current, key=lambda e: -rank.final_score(e, weights, now_h))[:40]}  # their headline must be rated
    waiting = [e for e in current if e['rate'] and (e['rated'] < ENOUGH or e['id'] in shown) and (not finished(marks.get(rank.title_key(e['title']))) or topicless(e))]
    # Unknown events first, then new headlines of known events. Alternate between
    # the best by rules and the newest, so quiet but serious news is not left last.
    # 'raw' is the rule score before the cap for unrated events; age counts too.
    age = lambda e: 0.5 ** (max(0.0, now_h - rank.hours(e['time'])) / weights['half_life_hours'])
    fresh = sorted((e for e in waiting if not e['ai']), key=lambda e: -e['raw'] * age(e))
    newest = sorted(fresh, key=lambda e: e['time'], reverse=True)
    order, seen = [], set()
    for pair in zip(fresh, newest):
        for e in pair:
            if e['id'] not in seen:
                seen.add(e['id'])
                order.append(e)
    order += sorted((e for e in waiting if e['ai']), key=lambda e: -rank.final_score(e, weights, now_h))
    for e in order:
        if left() < budget * 0.25:
            break
        rate(e)
    # A rating can move another headline to the top of its event. Rate that one too.
    for _ in range(3):
        lead = [e for e in sorted((e for e in events() if e['rate']), key=lambda e: -rank.final_score(e, weights, now_h))[:25]
                if not finished(marks.get(rank.title_key(e['title'])))]
        if not lead or done['failed'] > 20:
            break
        for e in lead:
            if left() > budget * 0.15:
                rate(e)
    if embed and covered():
        import meaning
        live = {}
        for e in events():
            for m in e['members']:
                live[m] = e
        floor = weights['ai']['per_step'] * 1.9
        top = {e['id'] for e in sorted(events(), key=lambda e: -rank.final_score(e, weights, now_h))[:45]}
        # Strangers inside wide events of the front page: ask about each part once.
        by_id = {i['id']: i for i in items}
        order = {e['id']: n for n, e in enumerate(sorted(events(), key=lambda e: -rank.final_score(e, weights, now_h))[:60])}
        ask_about = [(order[live[a]['id']], a, b) for a, b in meaning.doubts(items, book['vectors'], same) if a in live and live[a]['id'] in order]
        tell = lambda n, i: f"{n}: {i['title']}\n   {(i['summary'] or '')[:220]}"
        for _, a, b in sorted(ask_about):
            if left() < budget * 0.1 or done['parts'] >= budget / 6:
                break
            a, b = by_id[a], by_id[b]
            try:
                p = model.choose(ask['same'], tell(1, a) + '\n' + tell(2, b), 'YN').get('Y', 0)
            except (ValueError, KeyError, OSError):
                done['failed'] += 1
                continue
            same[pair_key(a['key'], b['key'])] = {'p': round(p, 2), 'day': today, 't': [a['title'][:90], b['title'][:90]]}
            done['parts'] += 1
        if done['parts']:
            live = {m: e for e in events() for m in e['members']}
        # Yes answers from the time when only one order was asked: ask the other one now.
        words = {i['key']: i for i in items}
        for key, answer in sorted(same.items(), key=lambda x: min(order.get(live[words[k]['id']]['id'], 99) if k in words and words[k]['id'] in live else 99 for k in x[0].split('|'))):
            a, b = (words.get(k) for k in key.split('|'))
            if answer['p'] < rank.SAME_P or answer.get('both') or not a or not b:
                continue
            if left() < budget * 0.3 or done['again'] >= budget / 5:
                break
            try:
                p, both = both_ways(model, ask['same'], a, b)
            except (ValueError, KeyError, OSError):
                done['failed'] += 1
                continue
            answer.update(p=round(p, 2), both=both)
            done['again'] += 1
        if done['again']:
            live = {m: e for e in events() for m in e['members']}
        for alike, a, b in meaning.unsure(items, book['vectors'], same):
            if left() < 5 or done['compared'] >= 80:
                break
            a, b = live.get(a), live.get(b)
            if not a or not b or a is b or min(a['points'], b['points']) < floor or not (a['ai'] and b['ai']):
                continue
            if alike < meaning.ASK and not (a['id'] in top and b['id'] in top):
                continue
            key = pair_key(rank.title_key(a['title']), rank.title_key(b['title']))
            if key in same:
                continue
            try:
                p, both = both_ways(model, ask['same'], a, b)
            except (ValueError, KeyError, OSError):
                done['failed'] += 1
                continue
            same[key] = {'p': round(p, 2), 'both': both, 'day': today, 't': [a['title'][:90], b['title'][:90]]}
            done['compared'] += 1

    # Last, with what time is left: Chinese lines for what the page shows first.
    if hasattr(model, 'chat') and not done['failed'] > 20:
        import translate
        begun, share = clock(), budget * 0.35
        done.update(translate.fill(translate.Translator(model, ask), sorted(events(), key=lambda e: -rank.final_score(e, weights, now_h)), book, rank.title_key, today,
                                   lambda: min(left() - 5, share - (clock() - begun)), untold(data)))

    day_number = lambda d: int(rank.hours(d + 'T00:00:00Z') / 24)
    for table in (marks, same, book.get('zh', {})):
        for key in [k for k, v in table.items() if day_number(today) - day_number(v['day']) > KEEP_DAYS]:
            del table[key]
    present = {i['key'] for i in items}
    for key in [k for k in vectors if k not in present]:
        del vectors[key]
    save()
    done['unrated'] = sum(e['rate'] and not e['ai'] for e in events())
    done['seconds'] = round(clock() - start)
    return done


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data', type=Path, required=True)
    ap.add_argument('--url', default='http://127.0.0.1:8080')
    ap.add_argument('--embed-url', default='http://127.0.0.1:8081')
    ap.add_argument('--budget', type=float, default=240)
    args = ap.parse_args()
    model = Model(args.url)
    print(json.dumps(run(args.data, model, args.budget, embed=embedder(args.embed_url))), 'tokens read', model.read, 'from cache', model.cached)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
