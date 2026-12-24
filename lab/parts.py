import json,sys,time
sys.path.insert(0,'packages/radar')
import judge
Q={'same':json.load(open('packages/radar/prompts.json'))['same'],
'thread':"A news page shows one main story and lists related reports under it. Does report 2 belong under main story 1?\n\nY = It reports the same event, or something that directly caused it, resulted from it, answers it or reacts to it.\nN = It is a different event. Sharing a country, a company, a person, a war or a theme is not enough.\n\nExamples:\n1: Quake kills 40 in Chile / 2: Chile's president visits quake zone -> Y\n1: Quake kills 40 in Chile / 2: Quake shakes Japan, no damage -> N\n1: Bank X cuts 5,000 jobs / 2: Bank X shares fall after job cuts -> Y\n1: Bank X cuts 5,000 jobs / 2: Bank X opens office in Dubai -> N\n1: Army strikes port in country A / 2: Militia strikes base in country B -> N\n\nAnswer Y or N only.",
'apart':"Two news items. Must a news page show them as two separate stories?\n\nY = Yes, separate: two different incidents, decisions or announcements, even if the same country, company, person or war is involved.\nN = No, together: the same incident or decision, or its direct consequence, or a reaction to it.\n\nAnswer Y or N only."}
rows=json.load(open('lab/parts_in.json'));m=judge.Model('http://127.0.0.1:8080');out={}
for q,p in Q.items():
    t=time.time()
    def one(r):
        try:return r[0],round(m.choose(p,f'1: {r[1]}\n   {r[2]}\n2: {r[3]}\n   {r[4]}','YN').get('Y',0),3)
        except Exception as e:return r[0],None
    out[q]=[one(r) for r in rows];print(q,round(time.time()-t),'s',len(rows),flush=True)
json.dump(out,open('lab/parts_out.json','w'))
