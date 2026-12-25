import json,sys,time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,'packages/radar')
import judge,translate as tr
s=open('/tmp/index.html').read();D=json.JSONDecoder().raw_decode(s[s.index('const D=')+8:])[0]
p=json.load(open('packages/radar/prompts.json'))['zh'];m=judge.Model('http://127.0.0.1:8080');out=[]
E=[e for e in D['events'] if e['lang']!='zh'][:48]
def one(e):
    t=time.time()
    try: raw=m.chat(p,e['title']+'\n'+(e['summary'] or '')[:400],420,False)['message']['content']
    except Exception as x: return [e['title'],e['summary'],'ERR '+repr(x),0,0]
    L=[x for x in raw.splitlines() if x.strip()]
    return [e['title'],e['summary'],raw,round(time.time()-t,1),[tr.faithful(e['title'],L[0]),tr.faithful((e['summary'] or '')[:400],''.join(L[1:]))]]
t=time.time();a=[one(e) for e in E[:24]];print('one by one',time.time()-t)
m.chat=(lambda f: lambda s,u,n,q: f(s,u,n,q))(m.chat)
import threading;loc=iter(range(10**6));orig=m.slots
t=time.time()
def par(e): return one(e)
with ThreadPoolExecutor(3) as ex: b=list(ex.map(par,E[24:]))
print('three at once, same slot',time.time()-t)
json.dump(a+b,open('lab/zh_out.json','w'),ensure_ascii=False,indent=0)
