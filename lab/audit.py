import json,sys,collections,statistics as st
sys.path.insert(0,'packages/radar');import rank as rk, numpy as np
w=json.load(open('packages/radar/weights.json'));D=json.load(open('site/latest.json'));J=json.load(open('site/judge.json'));V=json.load(open('site/vectors.json'));V=V.get('vectors',V);J['vectors']=V
now=rk.hours(D['generated_at']);E=rk.build(D['items'],w,D['generated_at'],J);I={i['id']:i for i in rk.fresh_items(D['items'],w,D['generated_at'])}
o={'at':D['generated_at'],'events':len(E)}
F=collections.defaultdict(lambda:[0,0,0,0,[]])
for i in I.values():
    f=F[i['source_id']];f[0]+=1
    if i.get('exact') and i.get('first_seen_at'): f[4].append(rk.hours(i['first_seen_at'])-i['hour'])
for e in E:
    if e['points']<56: continue
    m=[I[x] for x in e['members'] if x in I]
    s={i['source_id'] for i in m}
    for x in s: F[x][1]+=1
    if len(s)==1: F[next(iter(s))][2]+=1
    x=[i for i in m if i.get('exact')]
    if x: F[min(x,key=lambda i:i['hour'])['source_id']][3]+=1
o['feeds']={k:[*v[:4],round(st.median(v[4]),2) if v[4] else None] for k,v in F.items()}
H=json.load(open('site/health.json'));o['bad']=[f for f in H['feeds'] if f['status']!='ok' or f.get('failures')]
T=sorted(E,key=lambda e:-rk.final_score(e,w,now))[:160]
import base64
def vec(e):
    for t in [e['title']]+[I[x]['title'] for x in e['members'] if x in I]:
        v=V.get(rk.title_key(t))
        if v is not None:
            if isinstance(v,str): v=np.frombuffer(base64.b64decode(v),dtype=np.int8).astype(float)
            a=np.array(v,float);return a/np.linalg.norm(a)
P=[(e,vec(e)) for e in T];pairs=[]
for a in range(len(P)):
    for b in range(a):
        if P[a][1] is not None and P[b][1] is not None and P[a][1].shape==P[b][1].shape:
            c=float(P[a][1]@P[b][1])
            if c>.56: pairs.append([round(c,3),P[b][0]['title'],P[a][0]['title'],round(rk.final_score(P[b][0],w,now)),round(rk.final_score(P[a][0],w,now))])
o['near']=sorted(pairs,reverse=True)[:70]
o['big']=[[len(e['members']),e['title'],[I[x]['title'] for x in e['members'] if x in I][:60]] for e in sorted(E,key=lambda e:-len(e['members']))[:6]]
json.dump(o,open('lab/audit.json','w'),ensure_ascii=False,indent=1)
