"""Chinese versions of the headlines on top, made by the same small free model.

The English stays on the page. A translation is dropped if a number of the English
text is missing in it, or if the model, asked again, doubts that both say the same.
A headline is translated alone first; if the model is not sure of it, once more with the
first lines of the article, and the surer one is kept. Read by eye on 78 headlines of
2026-12-26: a limit of 0.6 threw away about 20 good ones and stopped three or four wrong
ones; between 0.4 and 0.6 there was no plainly wrong one. Some errors still get through.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

GLOSSARY = json.loads((Path(__file__).resolve().parent / 'glossary.json').read_text())
SURE, CLEAR = 0.4, 0.7
ROUND = 3  # raise it to try again what an older version dropped
EN = {'thousand': 1e3, 'k': 1e3, 'million': 1e6, 'm': 1e6, 'mn': 1e6, 'billion': 1e9, 'bn': 1e9, 'b': 1e9, 'trillion': 1e12, 'tn': 1e12}
ZH = {'百': 1e2, '千': 1e3, '万': 1e4, '十万': 1e5, '百万': 1e6, '千万': 1e7, '亿': 1e8, '十亿': 1e9, '百亿': 1e10, '千亿': 1e11, '万亿': 1e12}
WORDS = {'two': '[两二2双俩]', 'three': '[三3]', 'four': '[四4]', 'five': '[五5]', 'six': '[六6]', 'seven': '[七7]', 'eight': '[八8]', 'nine': '[九9]', 'ten': '[十]|10', 'dozens': '数十|几十|多'}
DIGITS = '一二三四五六七八九十'


def numbers_en(text: str) -> list[float]:
    found = re.finditer(r'(?<![A-Za-z\d.\-/])(\d[\d,]*(?:\.\d+)?)(?![\d/-]*/)(?:[\s-]?(thousand|million|billion|trillion|bn|mn|tn|[kmb])\b)?', text, re.I)
    return [float(m[1].replace(',', '')) * EN.get((m[2] or '').lower(), 1) for m in found]


def spelled(text: str) -> float:
    """六十 = 60, 两百三十 = 230"""
    total, digit = 0, 0
    for c in text:
        if c in '十百千':
            total, digit = total + (digit or 1) * {'十': 10, '百': 100, '千': 1000}[c], 0
        else:
            digit = 2 if c == '两' else DIGITS.index(c) + 1
    return float(total + digit)


def numbers_zh(text: str) -> list[float]:
    found = re.finditer(r'(\d[\d,]*(?:\.\d+)?)\s*多?\s*(万亿|千亿|百亿|十亿|千万|百万|十万|亿|万|千|百)?', text)
    out = [float(m[1].replace(',', '')) * ZH.get(m[2] or '', 1) for m in found]
    out += [spelled(m[0]) for m in re.finditer(r'[一二两三四五六七八九十百千]*[十百千][一二两三四五六七八九十百千]*', text)]
    return out + [float(DIGITS.index(c) + 1) for c in text if c in DIGITS] + ([2.0] if '两' in text else [])


def faithful(en: str, zh: str) -> bool:
    """The same numbers, really Chinese, one line, neither far too short nor too long."""
    if not re.search(r'[\u4e00-\u9fff]', zh) or not len(en) * 0.1 <= len(zh) <= len(en) * 1.1 + 12 or re.search(r'[（(]注[:：]|原文', zh):
        return False
    have = numbers_zh(zh)
    if not all(any(abs(n - h) <= max(0.005 * n, 1e-9) for h in have) for n in numbers_en(en)):
        return False
    return all(re.search(p, zh) for word, p in WORDS.items() if re.search(rf'\b{word}\b', en, re.I))


def names(text: str) -> str:
    rows = [f'{k} = {v}' for k, v in GLOSSARY.items() if re.search(r'(?<!\w)' + re.escape(k) + r'(?!\w)', text)]
    return 'Names:\n' + '\n'.join(rows) + '\n' if rows else ''


def whole(text: str) -> str:
    """Without a last sentence that the feed cut off, if something is left."""
    text = re.sub(r'[\u2060\u200b]', '', text or '').strip()
    if re.search(r'(…|\.\.\.)$', text):
        full = re.match(r'(.*[.!?]["”’)]?)\s', text, re.S)
        text = full[1] if full and len(full[1]) >= 40 else ''
    return text if len(text) >= 20 else ''


class Translator:
    def __init__(self, model, ask: dict):
        self.model, self.ask = model, ask

    def one(self, prompt: str, user: str, english: str) -> tuple[float, str]:
        text = self.model.chat(self.ask[prompt], user, 300, False)['message']['content'].strip()
        text = re.sub(r'^(->|标题[:：]|Headline:)\s*', '', text).replace(' - ', '-')
        if '\n' in text or not faithful(english, text):
            return 0, ''
        sure = self.model.choose(self.ask['zh_check'], f'English: {english}\nChinese: {text}', 'YN').get('Y', 0)
        return (sure, text) if sure >= SURE else (sure, '')

    def headline(self, title: str, summary: str = '') -> str:
        lines = whole(summary)[:320]
        ask = names(title) + f'Headline: {title}'
        best = self.one('zh_headline', ask, title)
        if best[0] < CLEAR and lines:
            best = max(best, self.one('zh_headline', f'{ask}\nFirst lines: {lines}', title))
        return best[1]

    def summary(self, summary: str) -> str:
        text = whole(summary)
        return self.one('zh_text', names(text) + f'Text: {text}', text)[1] if text else ''


def fill(translator: Translator, events: list[dict], book: dict, key_of, today: str, left, archive: list[str] = ()) -> dict:
    """Translate what the page shows first and is not yet known. Events: best first."""
    zh, done = book.setdefault('zh', {}), {'zh': 0, 'zh_dropped': 0}
    wanted = [(e['title'], e['summary'], True) for e in events[:25]]
    wanted += [(p[0], '', False) for e in events[:15] for p in e['parts']]
    wanted += [(e['title'], e['summary'], False) for e in events[25:70]] + [(t, '', False) for t in archive]
    for title, summary, full in wanted:
        if re.search(r'[\u4e00-\u9fff]{2}', title):  # already Chinese
            continue
        key = key_of(title)
        row = known = zh.get(key)
        if row and row.get('v') != ROUND and (not row['t'] or full and 'v' not in row):
            row = None
        if row and (not full or 's' in row):
            row['day'] = today
            continue
        if left() <= 0:
            break
        try:
            if not row:
                row = {'t': translator.headline(title, summary), 'v': ROUND}
                done['zh' if row['t'] else 'zh_dropped'] += 1
                if not row['t'] and known and known['t']:  # a line that passed before is better than none
                    row['t'] = known['t']
            if full:
                row['s'] = translator.summary(summary)
        except (ValueError, KeyError, OSError):
            done['zh_dropped'] += 1
            continue
        zh[key] = {**row, 'day': today}
    return done
