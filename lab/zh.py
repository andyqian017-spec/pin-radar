import json,sys,time,re
sys.path.insert(0,'packages/radar')
import judge
d=json.loads(open('/tmp/index.html').read().split('const D=',1)[1].split(';\nconst NAMES')[0]) if 0 else None
s=open('/tmp/index.html').read();D=json.JSONDecoder().raw_decode(s[s.index('const D=')+8:])[0]
G=json.load(open('lab/glossary.json'));m=judge.Model('http://127.0.0.1:8080')
rows=json.load(open('lab/zh_in.json'));have={t for t,_ in rows}
clean=lambda s:'' if len(s or '')<20 else re.sub(r'[\u2060\u200b]','',s)[:320]
rows+=[[e['title'],clean(e['summary'])] for e in D['events'][:70] if e['title'] not in have and e['lang']=='en'][:35]
def terms(t): return ''.join(f'{k} = {v}\n' for k,v in G.items() if re.search(r'(?<!\w)'+re.escape(k)+r'(?!\w)',t))
BASE="""You translate English news into Simplified Chinese for a Chinese newspaper.
Translate exactly what is written. Keep who did what to whom, and who says so. Keep every number, including words such as two, three, dozens. Add nothing, drop nothing, explain nothing.
Use the usual Chinese name of a person, place or organisation. If you are not sure of one, leave it in English.
"""
HEAD=BASE+"""You get a headline and sometimes the first lines of the article. Use those lines only to understand the headline. Output the Chinese headline only, on one line.

Examples:
Headline: Three hikers found dead after search near volcano in Chile
-> 智利火山附近展开搜寻后，三名登山者被发现遇难
Headline: Judge blocks plan to close 40 clinics, for now
-> 法官暂时叫停关闭40家诊所的计划
Headline: Army says it repelled rebel attack from country B
-> 军方称击退了叛军从B国发动的袭击"""
TEXT=BASE+"Output the Chinese translation only, on one line."
CHECK="""You check translations of news. Compare the English text with the Chinese one.

Y = The Chinese says the same: same people, same action, same direction, same numbers, same certainty.
N = Something is wrong: who did it to whom, dead instead of injured, a wrong place, number or cause, a claim turned into a fact, or something added or missing.

Answer Y or N only."""
def say(p,u): return m.chat(p,u,300,False)['message']['content'].strip()
out=[];T=[0,0,0]
for t,s in rows:
    g=terms(t);a=time.time();z=say(HEAD,(('Names:\n'+g+'\n') if g else '')+f'Headline: {t}'+(f'\nFirst lines: {s}' if s else ''));b=time.time()
    g=terms(s);zs=say(TEXT,(('Names:\n'+g+'\n') if g else '')+f'Text: {s}') if s else '';c=time.time()
    ok=[m.choose(CHECK,f'English: {t}\nChinese: {z}','YN').get('Y',0), m.choose(CHECK,f'English: {s}\nChinese: {zs}','YN').get('Y',0) if s else None];e=time.time()
    T[0]+=b-a;T[1]+=c-b;T[2]+=e-c;out.append([t,s,z,zs,ok])
print('seconds',[round(x) for x in T],len(rows))
json.dump(out,open('lab/zh_out.json','w'),ensure_ascii=False)
