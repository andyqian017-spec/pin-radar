import json,sys
sys.path.insert(0,'packages/radar')
import judge
q=json.load(open('packages/radar/prompts.json'))['same'];m=judge.Model('http://127.0.0.1:8080');out=[]
f=lambda n,t,s:f"{n}: {t}\n   {s}"
for k,a,sa,b,sb,l in json.load(open('lab/parts_in.json')):
    out.append([k,l,round(m.choose(q,f(1,b,sb)+'\n'+f(2,a,sa),'YN').get('Y',0),3)])
json.dump(out,open('lab/swap2_out.json','w'))
