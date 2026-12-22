import json,sys; sys.path.insert(0,'packages/radar'); import judge
m=judge.Model('http://127.0.0.1:8080'); ask=json.load(open('packages/radar/prompts.json')); out={}
for x in json.load(open('lab/sample.json')):
    u=f"Headline: {x['title']}\nSummary: {(x.get('summary') or '-')[:200]}\nReported by: {x.get('publishers') or x.get('publisher') or '-'}"
    out[x['id']]={k:round(v,2) for k,v in m.choose(ask['kind'],u,'ABCDE').items() if v>=.05}
json.dump(out,open('lab/kind2.json','w'))
