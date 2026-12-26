import json,sys
sys.path.insert(0,'packages/radar')
import judge,translate as tr,meaning
P=json.load(open('packages/radar/prompts.json'));m=judge.Model('http://127.0.0.1:8080');D=json.load(open('lab/zh_in.json'));out=[]
BACK="You compare two news headlines, one Chinese and one English. Y = they report the same thing. N = they differ in who, what, where, how many or how certain. Answer Y or N only."
def ask(p,u): return round(m.choose(p,u,'YN').get('Y',0),2)
for g,rows in D.items():
    for t,s in rows:
        L=tr.whole(s)[:320];r=[]
        for u in (tr.names(t)+f'Headline: {t}'+(f'\nFirst lines: {L}' if L else ''), tr.names(t)+f'Headline: {t}'):
            z=m.chat(P['zh_headline'],u,300,False)['message']['content'].strip().replace(' - ','-')
            r.append([z,tr.faithful(t,z),ask(P['zh_check'],f'English: {t}\nChinese: {z}'),ask(BACK,f'Chinese: {z}\nEnglish: {t}')])
        out.append([g,t,r])
E=judge.embed_all if hasattr(judge,'embed_all') else None
json.dump(out,open('lab/zhcheck_out.json','w'),ensure_ascii=False)
