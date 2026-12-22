import json,sys,time,math; sys.path.insert(0,'packages/radar'); import judge
A=json.load(open('packages/radar/prompts.json')); m=judge.Model('http://127.0.0.1:8080')
imp=A['importance'].replace('\n\nAnswer with one digit only.','');kind=A['kind'].replace('\n\nAnswer with one letter only.','');feat=A['feature'].replace('\n\nAnswer N or F only.','')
SYS="Answer three questions about a news item.\n\nQUESTION 1. "+imp+"\n\nQUESTION 2. "+kind+"\n\nQUESTION 3. "+feat+"\n\nAnswer with exactly three lines: the digit for question 1, the letter for question 2, N or F for question 3. Example:\n3\nA\nN"
json.dump(SYS,open('lab/combo_prompt.json','w'))
def ask(u):
    c=m.chat(SYS,u,8,True)['logprobs']['content'];out=[];want=['12345','ABCDE','NF']
    for tok in c:
        if len(out)==3: break
        t=tok['token'].strip()
        if len(t)==1 and t in want[len(out)]:
            d={}
            for x in tok['top_logprobs']:
                k=x['token'].strip()
                if len(k)==1 and k in want[len(out)]: d[k]=d.get(k,0)+math.exp(x['logprob'])
            s=sum(d.values());out.append({k:v/s for k,v in d.items()})
    return out,[t['token'] for t in c]
res={};t=time.time();n=0
for f in ('sample','feat'):
    for x in json.load(open(f'lab/{f}.json')):
        pub=x.get('pub') or x.get('publishers') or x.get('publisher') or '-';pub=', '.join(pub) if isinstance(pub,list) else pub
        o,raw=ask(f"Headline: {x['title']}\nSummary: {(x.get('summary') or '-')[:200]}\nReported by: {pub}");n+=1
        if n<4: print(raw)
        if len(o)==3: res[f+':'+str(x['id'])]=[round(sum(int(k)*p for k,p in o[0].items()),2),{k:round(p,2) for k,p in o[1].items()},round(o[2].get('F',0),2)]
        else: print('bad',raw)
print('combo',n,len(res),round((time.time()-t)/n,2),'s per item, read',m.read,'cached',m.cached)
json.dump(res,open('lab/combo.json','w'))
