import sys,urllib.request,re,json
sys.path.insert(0,'packages/radar'); import collect
U={'bleeping':'https://www.bleepingcomputer.com/feed/','therecord':'https://therecord.media/feed/','hackernews_sec':'https://feeds.feedburner.com/TheHackersNews','krebs':'https://krebsonsecurity.com/feed/',
'scmp_tech':'https://www.scmp.com/rss/36/feed','scmp_china':'https://www.scmp.com/rss/4/feed','scmp_news':'https://www.scmp.com/rss/91/feed','nikkei':'https://asia.nikkei.com/rss/feed/nar','caixin':'https://gateway.caixin.com/api/data/global/feedlyRss.xml','technode':'https://technode.com/feed/',
'nature_a':'https://www.nature.com/nature.rss','nature_b':'https://www.nature.com/nature/articles?type=news&format=rss','science_x':'https://phys.org/rss-feed/breaking/','the_decoder':'https://the-decoder.com/feed/','cisa_adv':'https://www.cisa.gov/cybersecurity-advisories/all.xml','kr36':'https://36kr.com/feed','semafor':'https://www.semafor.com/rss.xml','axios':'https://api.axios.com/feed/'}
out={}
for k,u in U.items():
    try:
        q=urllib.request.Request(u,headers={'User-Agent':collect.UA,'Accept':'application/rss+xml, application/xml, text/xml, */*'})
        b=urllib.request.urlopen(q,timeout=20).read().decode('utf8','replace')
        t=re.findall(r'<(?:item|entry)[ >].*?</(?:item|entry)>',b,re.S)
        ti=[re.sub(r'<!\[CDATA\[|\]\]>|<[^>]+>','',re.search(r'<title[^>]*>(.*?)</title>',x,re.S)[1]).strip() for x in t]
        da=[(re.search(r'<(?:pubDate|dc:date|updated|published)>(.*?)<',x) or [0,''])[1] for x in t]
        out[k]=[len(t),da[:1]+da[-1:],ti[:12]]
    except Exception as e: out[k]=str(e)[:100]
json.dump(out,open('lab/feeds_try.json','w'),ensure_ascii=False,indent=1)
print(json.dumps(out,ensure_ascii=False)[:6000])
