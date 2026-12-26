import json,sys,time
sys.path.insert(0,'packages/radar')
import judge,translate as tr
P=json.load(open('packages/radar/prompts.json'));m=judge.Model('http://127.0.0.1:8080');D=json.load(open('lab/scope_in.json'))
Q={'end':"""You sort news for a serious world briefing. Does the story end with the event itself, or does it change something bigger?

E = It ends there: a single accident, fire, crash, collapse, stampede, avalanche, local storm or flood, shooting, stabbing or other crime. Sad for the people hit, but nothing follows for the rest of the world.
B = Bigger: war or an attack by an army or armed group, politics, diplomacy, law, economy, companies, technology, science, health of many people, or a disaster so large that a whole country is shaken.

Answer E or B only.""",
'isolated':"""Is this news an isolated accident or crime?

Y = Yes: one fire, crash, collapse, stampede, avalanche, drowning, murder, stabbing, shooting or police case, with fewer than about 50 dead.
N = No: anything else, such as war, attacks by armies or armed groups, politics, law, economy, technology, science, an epidemic, or a disaster hitting a whole region.

Answer Y or N only.""",
'follow':"""An editor asks: will this event still matter to readers in other countries next month?

Y = Yes, it can change policy, a war, markets, technology, health or relations between countries.
N = No, it is a local accident, crime, weather event or human story that only matters to the people there.

Answer Y or N only."""}
out={'rows':[],'miss':[]}
for n,l,t,s,p in D['rows']:
    u=f"Headline: {t}\nSummary: {(s or '-')[:200]}";r={}
    for k,q in Q.items():
        a=m.choose(q,u,'EB' if k=='end' else 'YN');r[k]=round({'end':a.get('E',0),'isolated':a.get('Y',0),'follow':a.get('N',0)}[k],3)
    out['rows'].append([n,l,p,t,r])
for t,s in D['miss']:
    L=tr.whole(s)[:320];r=[]
    for u in (tr.names(t)+f'Headline: {t}', tr.names(t)+f'Headline: {t}\nFirst lines: {L}'):
        for q in ('zh_headline','zh_text'):
            z=m.chat(P[q],u if q=='zh_headline' else tr.names(t)+f'Text: {t}',300,False)['message']['content'].strip();r.append([q,z,tr.faithful(t,z),round(m.choose(P['zh_check'],f'English: {t}\nChinese: {z}','YN').get('Y',0),2)])
    out['miss'].append([t,r])
json.dump(out,open('lab/scope_out.json','w'),ensure_ascii=False)
