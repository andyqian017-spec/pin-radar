import json,sys,time,re,urllib.request,subprocess,os
sys.path.insert(0,'packages/radar')
import judge
rows=json.load(open('lab/zh_in.json'))
G=json.load(open('lab/glossary.json'))
def terms(t): return [(k,v) for k,v in G.items() if re.search(r'(?<!\w)'+re.escape(k)+r'(?!\w)',t)]
def call(url,msgs,n=300,**k):
    b={'messages':msgs,'max_tokens':n,'temperature':0,'cache_prompt':True,**k}
    r=json.loads(urllib.request.urlopen(urllib.request.Request(url+'/v1/chat/completions',json.dumps(b).encode(),{'Content-Type':'application/json'}),timeout=300).read());return r['choices'][0]['message']['content'].strip()
SYS="""You translate English news into Simplified Chinese for a Chinese newspaper.
Translate exactly what is written. Keep who did what to whom. Keep every number, including words such as two, three, dozens. Add nothing, drop nothing, explain nothing.
Use the usual Chinese name of a person, place or organisation. If you are not sure of one, leave it in English.
Output the Chinese translation only, on one line.

Examples:
Three hikers found dead after search near volcano in Chile -> 智利火山附近搜寻后，三名登山者被发现遇难
Judge blocks plan to close 40 clinics, for now -> 法官暂时叫停关闭40家诊所的计划
Bank X shares slide 6% as CFO quits -> 首席财务官辞职，Bank X股价下跌6%"""
def qwen(t,ctx=''):
    g=terms(t);u=(''.join(f'{a} = {b}\n' for a,b in g)+'\n' if g else '')+t
    return call('http://127.0.0.1:8080',[{'role':'system','content':SYS},{'role':'user','content':u}],chat_template_kwargs={'enable_thinking':False})
def hy(port):
    def f(t,ctx=''):
        g=terms(t);u=('参考下面的翻译：\n'+'\n'.join(f'{a} 翻译成 {b}' for a,b in g)+'\n\n' if g else '')+'将以下文本翻译为中文，注意只需要输出翻译后的结果，不要额外解释：\n\n'+t
        return call(f'http://127.0.0.1:{port}',[{'role':'user','content':u}])
    return f
out=[]
E={'qwen':qwen,'hy18':hy(8082),'hy7':hy(8083)}
res={}
for name,f in E.items():
    t0=time.time();r=[]
    for t,s in rows:
        try:r.append([f(t),f(s) if s else ''])
        except Exception as x:r.append(['ERR '+repr(x)[:80],''])
    res[name]=r;print(name,round(time.time()-t0),'s',len(rows),flush=True)
json.dump({'rows':rows,**res},open('lab/zh_out.json','w'),ensure_ascii=False)
