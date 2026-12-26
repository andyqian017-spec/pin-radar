import json,sys
sys.path.insert(0,'packages/radar')
import judge
q=json.load(open('packages/radar/prompts.json'))['same'];m=judge.Model('http://127.0.0.1:8080');out=[]
f=lambda n,t,s:f"{n}: {t}\n   {s}"
for p,a,sa,b,sb in json.load(open('lab/swap_in.json')):
    out.append([p,round(m.choose(q,f(1,a,sa)+'\n'+f(2,b,sb),'YN').get('Y',0),2),round(m.choose(q,f(1,b,sb)+'\n'+f(2,a,sa),'YN').get('Y',0),2),a,b])
json.dump(out,open('lab/swap_out.json','w'),ensure_ascii=False)
