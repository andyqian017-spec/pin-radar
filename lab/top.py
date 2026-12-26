import json,sys
sys.path.insert(0,'/home/claude/pin-radar/packages/radar');import rank as rk
s=open(sys.argv[1]).read();D,_=json.JSONDecoder().raw_decode(s[s.index('const D=')+8:])
w=json.load(open('/home/claude/pin-radar/packages/radar/weights.json'));n=rk.hours(D['generated_at']);N=int(sys.argv[2])
print(D['generated_at'],len(D['events']),D['check'])
for k,e in enumerate(sorted(D['events'],key=lambda e:-rk.final_score(e,w,n))[:N]):
    z=D['zh'].get(e['title']);print(k+1,round(rk.final_score(e,w,n)),e['points'],'H' if e['hold'] else ' ',e['trust'],e['domain'][:8],len(e['m']),e['middle'][5:16],e['title'][:170],'\n       ',z[0] if z else '-- 无中文')
