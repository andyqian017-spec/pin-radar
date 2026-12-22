import json,sys,time; sys.path.insert(0,'packages/radar'); import judge
m=judge.Model('http://127.0.0.1:8080'); ask=json.load(open('packages/radar/prompts.json'))
F={'f1':"""Is this item news or background?

N = News: reports a specific event, decision, statement, attack, release or figure that is new today or yesterday.
F = Background: a feature, analysis, explainer, trend piece, profile, forecast, interview, data story, how-to, list, or a story about how something has been going for months.

Answer N or F only.""",
'f2':"""A news desk sorts items. Ask: did one specific thing happen in the last two days that this item reports?

N = Yes. Examples: "Central bank cuts rate to 3%", "Bus crash kills 12", "Senate passes budget", "Minister resigns", "Firm says it will close two plants".
F = No, it is a feature, analysis, trend, explainer, profile, outlook or question. Examples: "How a small town lives with its volcano", "Bank stocks face risks next year", "Is the car industry in trouble?", "Doctors rely more and more on tablets", "Inside the race to build a better battery".

Answer N or F only."""}
S={'s1':ask['same'],'s2':"""Two news items. Would an editor put them together as one story on the front page?

Y = They report the same incident, decision, release, statement or death, or one is a direct follow-up of the other. Different numbers, names spelled differently or another angle do not matter.
N = They only share a topic, a country, a company or a person, or they are two separate incidents.

Answer Y or N only."""}
out={'f1':[],'f2':[],'s1':[],'s2':[]}; t=time.time()
for x in json.load(open('lab/feat.json')):
    u=f"Headline: {x['title']}\nSummary: {x['summary'][:200] or '-'}\nReported by: {x['pub'] or '-'}"
    for k in F: out[k].append(round(m.choose(F[k],u,'NF').get('F',0),2))
print('feat',time.time()-t,flush=True); t=time.time()
for a,b in json.load(open('lab/graypairs.json')):
    out['s1'].append(round(m.choose(S['s1'],f"1: {a['title']}\n2: {b['title']}",'YN').get('Y',0),2))
    f=lambda n,q:f"{n}: {q['title']}\n   {(q['summary'] or '')[:220]}"
    out['s2'].append(round(m.choose(S['s2'],f(1,a)+'\n'+f(2,b),'YN').get('Y',0),2))
print('pairs',time.time()-t); json.dump(out,open('lab/ask.json','w'))
