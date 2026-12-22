import json,sys,time,urllib.request,array
m=sys.argv[1]; items=json.load(open('lab/live/latest.json'))['items']
def go(texts):
    out=[]
    for i in range(0,len(texts),16):
        q=urllib.request.Request('http://127.0.0.1:8090/v1/embeddings',json.dumps({'input':texts[i:i+16]}).encode(),{'Content-Type':'application/json'})
        out+=[d['embedding'] for d in sorted(json.loads(urllib.request.urlopen(q,timeout=300).read())['data'],key=lambda d:d['index'])]
    return out
for name,f in (('title',lambda i:i['title']),('full',lambda i:i['title']+'. '+(i['summary'] or '')[:200])):
    t=time.time(); v=go([f(i)+('<|endoftext|>' if m=='qwen' else '') for i in items]); print(m,name,len(v),len(v[0]),round(time.time()-t),'s',flush=True)
    with open(f'lab/emb/{m}_{name}.f32','wb') as h: array.array('f',[x for r in v for x in r]).tofile(h)
json.dump([i['id'] for i in items],open('lab/emb/ids.json','w'))
