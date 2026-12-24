"""Group headlines that report one event, by meaning instead of shared words.

Each headline has a vector from a small multilingual model (bge-m3), so Chinese and
English reports meet directly. Groups grow by average likeness to the whole group,
never by a single link, so A~B and B~C cannot glue A to an unrelated C.
"""
from __future__ import annotations

import base64
import heapq
import math
from collections import Counter

import numpy as np

MEANING, WORDS = 0.6, 0.4   # shares of the likeness score
SMALL, LARGE = 0.52, 0.36   # likeness needed to join two single reports / a group of ten or more
ASK = 0.42                  # between ASK and SMALL the language model decides
ASK_TOP = 0.30              # asked from here on when both events are near the top of the page
OTHER_LANGUAGE = 0.18       # no shared words across languages, so meaning alone minus this
CHECK = 0.50                # a fact check must be this close to an event to warn about it
WINDOW_H = 60


def pack(vector: list[float]) -> str:
    v = np.asarray(vector, dtype=np.float32)
    return base64.b64encode(np.round(v * 127 / max(float(np.abs(v).max()), 1e-9)).astype(np.int8).tobytes()).decode()


def unpack(text: str) -> np.ndarray:
    v = np.frombuffer(base64.b64decode(text), dtype=np.int8).astype(np.float32)
    return v / max(float(np.linalg.norm(v)), 1e-9)


def likeness(items: list[dict], vectors: dict) -> np.ndarray:
    n = len(items)
    size = len(base64.b64decode(next(iter(vectors.values()))))
    meaning = np.zeros((n, size), np.float32)
    for i, item in enumerate(items):
        if item['key'] in vectors:
            meaning[i] = unpack(vectors[item['key']])
    words = [item['titles'][0] for item in items]
    count = Counter(t for w in words for t in w)
    column = {t: c for c, t in enumerate(count)}
    table = np.zeros((n, max(len(column), 1)), np.float32)
    for i, w in enumerate(words):
        for t in w:
            table[i, column[t]] = math.sqrt(math.log(1 + n / count[t]))
    table /= np.maximum(np.linalg.norm(table, axis=1, keepdims=True), 1e-6)
    close = meaning @ meaning.T
    score = MEANING * close + WORDS * (table @ table.T)
    chinese = np.array([item['lang'] == 'zh' for item in items])
    cross = chinese[:, None] != chinese[None]
    score[cross] = close[cross] - OTHER_LANGUAGE
    # The same headline is the same story, even when the feeds' summaries differ.
    same = Counter(item['title'].lower() for item in items)
    for title in [t for t, c in same.items() if c > 1]:
        at = [i for i, item in enumerate(items) if item['title'].lower() == title]
        score[np.ix_(at, at)] = 1.0
    time = np.array([item['hour'] for item in items])
    score[np.abs(time[:, None] - time[None]) > WINDOW_H] = -1
    # Wikipedia writes one line per event, so two lines of a day are two events.
    wiki: dict[str, list] = {}
    for i, item in enumerate(items):
        if item['source_id'] == 'wiki_current':
            wiki.setdefault((item.get('source_published_at') or '')[:10], []).append(i)
    for at in wiki.values():
        score[np.ix_(at, at)] = -0.5  # alone they stay apart; a large event may still hold both
    for i, item in enumerate(items):
        if item['alone'] or item['source_kind'] == 'factcheck':
            score[i] = score[:, i] = -50
    np.fill_diagonal(score, 0)
    return score


def link(score: np.ndarray, small: float | None = None, large: float | None = None) -> list[list[int]]:
    small, large = small or SMALL, large or LARGE
    n = len(score)
    total = score.astype(np.float64)
    size = np.ones(n)
    alive = np.ones(n, bool)
    groups = {i: [i] for i in range(n)}
    heap = [(-score[a, b], int(a), int(b), 1, 1) for a, b in zip(*np.where(np.triu(score, 1) >= small))]
    heapq.heapify(heap)
    while heap:
        _, a, b, size_a, size_b = heapq.heappop(heap)
        if not (alive[a] and alive[b]) or size[a] != size_a or size[b] != size_b:
            continue
        total[a] += total[b]
        total[:, a] = total[a]
        alive[b] = False
        size[a] += size[b]
        groups[a] += groups.pop(b)
        mean = total[a] / (size[a] * size)
        mean[~alive] = mean[a] = -50
        need = np.maximum(large, small - (size + size[a] - 2) * (small - large) / 8)
        for c in np.where(mean >= need)[0]:
            heapq.heappush(heap, (-mean[c], a, int(c), size[a], size[c]))
    return list(groups.values())


def between(score: np.ndarray, groups: list[list[int]]) -> np.ndarray:
    share = np.zeros((len(groups), len(score)), np.float32)
    for g, members in enumerate(groups):
        share[g, members] = 1 / len(members)
    mean = share @ score @ share.T
    np.fill_diagonal(mean, -50)
    return mean


_last: dict = {}
_parts: dict = {}   # one run builds the events several times


def base(items: list[dict], vectors: dict):
    """Groups before the language model's answers. One run asks for them several times."""
    key = (tuple((i['id'], i['key'], i['hour']) for i in items), len(vectors))
    if _last.get('key') != key:
        score = likeness(items, vectors)
        groups = link(score)
        _last.clear()
        _last.update(key=key, score=score, groups=groups, mean=between(score, groups))
    return _last['score'], _last['groups'], _last['mean']


WIDE = 6          # events of this size may hold strangers
STRANGER = 0.10   # the model's "same story?" below this takes a part out of a wide event


def wide(items: list[dict], vectors: dict) -> list[tuple[int, list[list[int]]]]:
    """Groups made of several parts, the part with the most outlets first."""
    _, groups, _ = base(items, vectors)
    if 'wide' not in _last:
        _last['wide'] = []
        for g, members in enumerate(groups):
            if len(members) < WIDE:
                continue
            found = [[members[i] for i in p] for p in parts([items[i] for i in members], vectors)[0]]
            if len(found) > 1:
                outlets = lambda p: len({items[i].get('publisher') for i in p})
                _last['wide'].append((g, sorted(found, key=lambda p: (-outlets(p), -len(p), items[p[0]]['id']))))
    return _last['wide']


def _answers(answers: dict) -> dict:
    out: dict[str, dict[str, float]] = {}
    for key, answer in answers.items():
        a, b = key.split('|')
        out.setdefault(a, {})[b] = answer['p']
        out.setdefault(b, {})[a] = answer['p']
    return out


def _between(items, known, one, two) -> list[float]:
    keys = {items[i]['key'] for i in two}
    return [p for i in one for k, p in known.get(items[i]['key'], {}).items() if k in keys]


def divided(items: list[dict], vectors: dict, answers: dict) -> tuple[np.ndarray, list[list[int]], np.ndarray]:
    """Groups after the parts that the model called another story are taken out.

    Likeness alone cannot do it: a stricter limit also tears real events apart."""
    score, groups, mean = base(items, vectors)
    known, out, extra = _answers(answers), list(groups), []
    for g, found in wide(items, vectors):
        stay = list(found[0])
        for part in found[1:]:
            told = _between(items, known, found[0], part)
            if told and min(told) < STRANGER and max(told) < 0.5:
                extra.append(part)
            else:
                stay += part
        out[g] = stay
    if not extra:
        return score, groups, mean
    out += extra
    key = tuple(sorted(items[p[0]]['id'] for p in extra))
    if _last.get('cut') != key:
        _last.update(cut=key, cut_mean=between(score, out))
    return score, out, _last['cut_mean']


def doubts(items: list[dict], vectors: dict, answers: dict) -> list[tuple[str, str]]:
    """Parts of wide events the model has not judged: ids of a typical headline of the main part and of the part."""
    known, out = _answers(answers), []

    def typical(part):
        rows = [i for i in part if items[i]['key'] in vectors] or part
        v = np.stack([unpack(vectors[items[i]['key']]) if items[i]['key'] in vectors else np.zeros(1) for i in rows]) if items[rows[0]]['key'] in vectors else None
        return items[rows[int((v @ v.mean(axis=0)).argmax())] if v is not None else rows[0]]['id']

    for _, found in wide(items, vectors):
        for part in found[1:]:
            if not _between(items, known, found[0], part):
                out.append((typical(found[0]), typical(part)))
    return out


def group(items: list[dict], vectors: dict, answers: dict, yes: float, no: float) -> list[list[dict]]:
    score, groups, mean = divided(items, vectors, answers)
    parent = list(range(len(groups)))

    def root(g):
        while parent[g] != g:
            g = parent[g]
        return g

    where = {items[i]['key']: g for g, members in enumerate(groups) for i in members}
    known = []
    for key, answer in answers.items():
        a, b = (where.get(k) for k in key.split('|'))
        if a is not None and b is not None and a != b:
            known.append((a, b, answer['p']))
    for a, b, p in sorted(known, key=lambda x: -x[2]):
        ra, rb = root(a), root(b)
        if p < yes or ra == rb or mean[a, b] < ASK_TOP:
            continue
        if not any(q < no and {root(x), root(y)} == {ra, rb} for x, y, q in known):
            parent[rb] = ra
    joined: dict[int, list] = {}
    for g, members in enumerate(groups):
        joined.setdefault(root(g), []).extend(members)
    # A fact check joins the one event it is about, if any. It must not form events.
    final = list(joined.values())
    checks = {m[0] for m in final if len(m) == 1 and items[m[0]]['source_kind'] == 'factcheck'}
    events = [m for m in final if m[0] not in checks]
    out = [[items[i] for i in m] for m in events]
    vec = {i: unpack(vectors[items[i]['key']]) for i in checks if items[i]['key'] in vectors}
    if vec and events:
        centre = np.stack([np.mean([unpack(vectors[items[i]['key']]) if items[i]['key'] in vectors else np.zeros_like(next(iter(vec.values()))) for i in m], axis=0) for m in events])
    for i in checks:
        if i in vec and events:
            near = centre @ vec[i]
            best = int(near.argmax())
            shared = max(len(items[i]['titles'][0] & items[j]['titles'][0]) for j in events[best])
            if near[best] >= CHECK + 0.12 and shared >= 3:
                out[best].append(items[i])
                continue
        out.append([items[i]])
    return out


def feature_scores(items: list[dict], vectors: dict, model: dict) -> list[float]:
    """How much each headline reads like a feature or opinion, 0 to 1."""
    weights = np.frombuffer(base64.b64decode(model['weights']), np.float16).astype(np.float32)
    out = []
    for item in items:
        if item['key'] in vectors and item['lang'] == 'en':
            v = unpack(vectors[item['key']])
            if len(v) == len(weights):
                out.append(1 / (1 + math.exp(-float(v @ weights) - model['bias'])))
                continue
        out.append(0.0)
    return out


def neighbours(groups: list[list[str]], vectors: dict, least: float = 0.66) -> list[list[tuple[int, float]]]:
    """Events about the same affair: likeness of the average vectors."""
    if not groups:
        return []
    size = len(unpack(next(iter(vectors.values()))))
    centre = np.stack([np.mean([unpack(vectors[k]) for k in g if k in vectors] or [np.zeros(size, np.float32)], axis=0) for g in groups])
    centre /= np.maximum(np.linalg.norm(centre, axis=1, keepdims=True), 1e-9)
    like = centre @ centre.T
    return [[(int(b), float(like[a, b])) for b in np.argsort(-like[a]) if b != a and like[a, b] >= least][:12] for a in range(len(groups))]


PART, PART_LARGE, APART = 0.50, 0.46, 0.42


def parts(items: list[dict], vectors: dict) -> tuple[list[list[int]], np.ndarray]:
    """The separate developments inside one wide event, and how alike they are."""
    key = tuple((i['id'], i['hour'], vectors.get(i['key'], '')[:16]) for i in items)
    if key not in _parts:
        if len(_parts) > 2000:
            _parts.clear()
        score = likeness(items, vectors)
        groups = link(score, PART, PART_LARGE)
        _parts[key] = (groups, between(score, groups))
    return _parts[key]


def unsure(items: list[dict], vectors: dict, answers: dict | None = None) -> list[tuple[float, str, str]]:
    """Pairs of groups that may be one event: likeness and one item id from each side."""
    _, groups, mean = divided(items, vectors, answers or {})
    a, b = np.where(np.triu(mean, 1) >= ASK_TOP)
    return sorted(((float(mean[x, y]), items[groups[x][0]]['id'], items[groups[y][0]]['id']) for x, y in zip(a, b)), reverse=True)
