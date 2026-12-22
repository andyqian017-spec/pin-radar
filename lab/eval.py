import json,glob
S={s['id']:s for s in json.load(open('lab/sample.json'))}
def rankdata(x):
    o=sorted(range(len(x)),key=lambda i:x[i]);r=[0]*len(x);i=0
    while i<len(o):
        j=i
        while j+1<len(o) and x[o[j+1]]==x[o[i]]: j+=1
        for k in range(i,j+1): r[o[k]]=(i+j)/2
        i=j+1
    return r
def spear(a,b):
    a,b=rankdata(a),rankdata(b);n=len(a);ma,mb=sum(a)/n,sum(b)/n
    return sum((x-ma)*(y-mb) for x,y in zip(a,b))/(sum((x-ma)**2 for x in a)*sum((y-mb)**2 for y in b))**.5
def rep(name,score):
    ids=list(S);g=[S[i]['gold'] for i in ids];v=[score.get(i) or 0 for i in ids]
    o=sorted(ids,key=lambda i:-(score.get(i) or 0));big=[i for i in ids if S[i]['gold']>=4]
    k=len(big);hit=sum(S[i]['gold']>=4 for i in o[:k]);junk=sum(S[i]['gold']<=1 for i in o[:k]);r30=sum(S[i]['gold']>=4 for i in o[:30])
    print(f"{name:16} spearman={spear(g,v):.2f} big={k} top{k}: big={hit} skip={junk} | big in top30={r30}/{k}")
if __name__=='__main__':
    rep('rules',{i:s['rule'] for i,s in S.items()})
    for f in sorted(glob.glob('lab/out_*.json')):
        d=json.load(open(f)); rep(f[8:-5],{o['id']:o['imp'] for o in d['out']}); print('   sec/event',round(d['seconds']/d['n'],2),'min mass',min(o['mass'] for o in d['out']),'none',sum(o['imp'] is None for o in d['out']))
