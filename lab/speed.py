import json,sys,time; sys.path.insert(0,'packages/radar'); import judge,rank
A=json.load(open('packages/radar/prompts.json')); D='lab/live/'
s=json.load(open(D+'latest.json'));w=json.load(open('packages/radar/weights.json'));J=json.load(open(D+'judge.json'));J['vectors']=json.load(open(D+'vectors.json'))
t=time.time();E=rank.build(s['items'],w,s['generated_at'],J);print('build first',round(time.time()-t,1));t=time.time();rank.build(s['items'],w,s['generated_at'],J);print('build again',round(time.time()-t,1))
off=int(sys.argv[1])
for name,qs in (('2 questions',('importance','kind')),('3 questions',('importance','kind','feature'))):
    m=judge.Model('http://127.0.0.1:8080');t=time.time();split={q:0 for q in qs}
    for e in E[off:off+12]:
        for q in qs:
            u=f"Headline: {e['title']}\nSummary: {(e['summary'] or '-')[:200]}\nReported by: {', '.join(e['publishers'][:5]) or '-'}"
            t1=time.time();m.choose(A[q],u,{'importance':'12345','kind':'ABCDE','feature':'NF'}[q]);split[q]+=time.time()-t1
    print(sys.argv[2],name,round((time.time()-t)/12,2),'s per event',{k:round(v/12,2) for k,v in split.items()},'read',m.read,'cached',m.cached,flush=True); off+=12
