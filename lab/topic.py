import json,sys,time; sys.path.insert(0,'packages/radar'); import judge
m=judge.Model('http://127.0.0.1:8080');t=time.time()
Q="""Which desk of a newspaper should handle this news? Go by the subject of the story, not by the country or the outlet.

A = Artificial intelligence and computing: AI models and labs, chips, chip export rules, cyberattacks, software for developers.
E = Economy and markets: inflation, central banks, stocks, bonds, currencies, commodities, trade, taxes, household money.
P = Politics and world affairs: governments, elections, laws, diplomacy, war, protest, migration, civil rights.
N = Natural science and nature: research, climate, earthquakes, floods, storms, animals.
S = Space and engineering: rockets, satellites, spacecraft, large construction, energy technology.
B = Companies: deals, earnings, layoffs, bosses, products on sale, outside technology.
T = Transport and racing: aviation, rail, road, ships as transport, motorsport.
M = Medicine and health: diseases, drugs, hospitals, health policy.
C = Consumer technology: phones, games, apps, gadgets, hobby software.
G = Society: crime, courts, accidents, sport, film, music, famous people, lifestyle, education.

Answer with one letter only."""
json.dump(Q,open('lab/topicq.json','w'))
out=[]
S={}
for i in json.load(open('lab/live/latest.json'))['items']: S.setdefault(i['title'],(i['summary'],i['publisher']))
for k,title,d in json.load(open('lab/dom.json')):
    s,p=S.get(title,('',''));o=m.choose(Q,f"Headline: {title}\nSummary: {(s or '-')[:200]}\nReported by: {p or '-'}",'AEPNSBTMCG');out.append({a:round(b,2) for a,b in o.items() if b>=.05})
print('topic',len(out),(time.time()-t)/len(out)); json.dump(out,open('lab/topic.json','w'))
