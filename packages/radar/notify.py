#!/usr/bin/env python3
"""Tell the owner's phone about truly major news, through ntfy.sh (free, no account).

Does nothing unless the NTFY_TOPIC secret is set. Anyone who knows the topic name can
read it, so it must be long and random, and it is never printed.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo('America/Los_Angeles')
POINTS, OUTLETS, FRESH_H, A_DAY = 90, 5, 6, 3
QUIET = (22, 7)  # from 10 pm to 7 am nothing is sent; it stays on the page


def chosen(events: list[dict], sent: list[dict], now: dt.datetime) -> list[dict]:
    local = now.astimezone(ZONE)
    if local.hour >= QUIET[0] or local.hour < QUIET[1]:
        return []
    today = [s for s in sent if s['day'] == local.strftime('%Y-%m-%d')]
    told = {m for s in sent for m in s['m']}
    out = []
    for e in sorted(events, key=lambda e: -e['points']):
        age = (now - dt.datetime.fromisoformat(e['first_seen'].replace('Z', '+00:00'))).total_seconds() / 3600
        if e['points'] < POINTS or e['hold'] or e['trust'] != '较高' or len(e['publishers']) < OUTLETS or age > FRESH_H:
            continue
        if any(m[0] in told for m in e['m']) or any(n[0] in {s['id'] for s in sent} for n in e.get('near', []) if n[1] >= 0.72):
            continue
        out.append(e)
    return out[:max(0, A_DAY - len(today))]


def send(topic: str, message: str, **more) -> bool:
    body = json.dumps({'topic': topic, 'message': message, **more}, ensure_ascii=False).encode()
    try:
        urllib.request.urlopen(urllib.request.Request('https://ntfy.sh/', body, {'Content-Type': 'application/json'}), timeout=20).read()
        return True
    except (OSError, ValueError) as exc:
        print('phone: failed', type(exc).__name__, getattr(exc, 'code', ''))
        return False


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data', type=Path, required=True)
    ap.add_argument('--page', type=Path, required=True)
    args = ap.parse_args()
    topic = os.environ.get('NTFY_TOPIC', '').strip()
    path = args.data / 'sent.json'
    sent = json.loads(path.read_text()) if path.exists() else []
    if not topic:
        print('phone: off')
        return 0
    text = args.page.read_text()
    page = json.JSONDecoder().raw_decode(text[text.index('const D=') + 8:])[0]
    now = dt.datetime.fromisoformat(page['generated_at'].replace('Z', '+00:00'))
    if not path.exists() and not send(topic, '推送已接通。以后只在有特别重大的新闻时响。', title='情报雷达'):
        return 0  # tried again next time
    for e in chosen(page['events'], sent, now):
        chinese = page.get('zh', {}).get(e['title'], [''])[0]
        if not send(topic, (chinese + '\n' if chinese else '') + f"{e['title']}\n{len(e['publishers'])} 家在报", title='重大新闻', click=e['links'][0][1], priority=4):
            break
        sent.append({'id': e['id'], 'day': now.astimezone(ZONE).strftime('%Y-%m-%d'), 'm': [m[0] for m in e['m']]})
    path.write_text(json.dumps(sent[-60:]) + '\n')
    print('phone: sent today', sum(s['day'] == now.astimezone(ZONE).strftime('%Y-%m-%d') for s in sent))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
