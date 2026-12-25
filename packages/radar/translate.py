"""Chinese versions of the headlines on top, made by the same small free model.

The English stays on the page. A translation is shown only if every number in the
English text is found again in the Chinese one; a small model gets those wrong first.
"""
from __future__ import annotations

import re

EN = {'thousand': 1e3, 'k': 1e3, 'million': 1e6, 'm': 1e6, 'mn': 1e6, 'billion': 1e9, 'bn': 1e9, 'b': 1e9, 'trillion': 1e12, 'tn': 1e12}
ZH = {'百': 1e2, '千': 1e3, '万': 1e4, '十万': 1e5, '百万': 1e6, '千万': 1e7, '亿': 1e8, '十亿': 1e9, '百亿': 1e10, '千亿': 1e11, '万亿': 1e12}
NUMBER = r'(?<![A-Za-z\d.-])(\d[\d,]*(?:\.\d+)?)'
MONTHS = 'January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec'


def numbers_en(text: str) -> list[float]:
    out = []
    for m in re.finditer(NUMBER + r'(?:[\s-]?(thousand|million|billion|trillion|bn|mn|tn|[kmb])\b)?', text, re.I):
        out.append(float(m[1].replace(',', '')) * EN.get((m[2] or '').lower(), 1))
    return out


def numbers_zh(text: str) -> list[float]:
    out = []
    for m in re.finditer(r'(\d[\d,]*(?:\.\d+)?)\s*(万亿|千亿|百亿|十亿|千万|百万|十万|亿|万|千|百)?', text):
        out += [float(m[1].replace(',', '')) * ZH.get(m[2] or '', 1)]
    return out


def faithful(en: str, zh: str) -> bool:
    """Same numbers, really Chinese, and not absurdly short or long."""
    if not zh or not re.search(r'[\u4e00-\u9fff]', zh) or not len(en) * 0.12 <= len(zh) <= len(en) * 1.3 + 12:
        return False
    have = numbers_zh(zh)
    return all(any(abs(n - h) <= max(0.005 * n, 1e-9) for h in have) for n in numbers_en(en))


def translate(model, prompt: str, title: str, summary: str) -> dict | None:
    summary = (summary or '')[:400]
    user = title + ('\n' + summary if summary else '')
    text = model.chat(prompt, user, 420, False)['message']['content'].strip()
    lines = [re.sub(r'^(标题|摘要)[:：]\s*', '', x.strip()) for x in text.splitlines() if x.strip()]
    if not lines or not faithful(title, lines[0]):
        return None
    rest = ''.join(lines[1:])
    return {'t': lines[0], 's': rest if summary and faithful(summary, rest) else ''}
