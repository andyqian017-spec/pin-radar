import json,math,os,sys,time,urllib.request
P=json.load(open('lab/prompts.json'))
def ask(system,user,allowed,port=8080):
    body={'messages':[{'role':'system','content':system},{'role':'user','content':user}],'max_tokens':1,'temperature':0,'logprobs':True,'top_logprobs':20,'cache_prompt':True,'chat_template_kwargs':{'enable_thinking':False}}
    q=urllib.request.Request(f'http://127.0.0.1:{port}/v1/chat/completions',json.dumps(body).encode(),{'Content-Type':'application/json'})
    c=json.loads(urllib.request.urlopen(q,timeout=300).read())['choices'][0]
    p={}
    for t in c['logprobs']['content'][0]['top_logprobs']:
        k=t['token'].strip()
        if len(k)==1 and k in allowed: p[k]=p.get(k,0)+math.exp(t['logprob'])
    z=sum(p.values())
    return ({k:v/z for k,v in p.items()},z,c['message']['content'])
if __name__=='__main__':
    S=json.load(open('lab/sample.json'));out=[];t0=time.time()
    for s in S:
        u=f"Headline: {s['title']}\nSummary: {(s['summary'] or '-')[:200]}\nReported by: {', '.join(s['publishers'][:5]) or '-'}"
        a,za,ra=ask(P['importance'],u,'12345'); b,zb,rb=ask(P['kind'],u,'ABCDE')
        out.append({'id':s['id'],'imp':sum(int(k)*v for k,v in a.items()) if a else None,'mass':round(za,3),'raw':ra,'kind':{k:round(v,2) for k,v in b.items()},'zb':round(zb,3)})
    json.dump({'model':os.environ['REPO'],'seconds':time.time()-t0,'n':len(S),'out':out},open('lab/out_'+os.environ['NAME']+'.json','w'))
    print(time.time()-t0)
