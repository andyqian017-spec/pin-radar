import urllib.request,re,html,json,time,email.utils,datetime as d,sys
sys.path.insert(0,'packages/radar')
G='https://news.google.com/rss/search?q={}&hl=en-US&gl=US&ceid=US:en'
C={'gn_reuters_world':G.format('site:reuters.com/world+when:1d'),'gn_reuters':G.format('site:reuters.com+when:1d'),'gn_ap':G.format('site:apnews.com+when:1d'),
'euronews':'https://www.euronews.com/rss?level=theme&name=news','bbc_africa':'https://feeds.bbci.co.uk/news/world/africa/rss.xml','bbc_latam':'https://feeds.bbci.co.uk/news/world/latin_america/rss.xml','bbc_asia':'https://feeds.bbci.co.uk/news/world/asia/rss.xml','bbc_me':'https://feeds.bbci.co.uk/news/world/middle_east/rss.xml','bbc_europe':'https://feeds.bbci.co.uk/news/world/europe/rss.xml',
'allafrica':'https://allafrica.com/tools/headlines/rdf/latest/headlines.rdf','mercopress':'https://en.mercopress.com/rss/','cbc_world':'https://www.cbc.ca/webfeed/rss/rss-world','abc_au':'https://www.abc.net.au/news/feed/51120/rss.xml','hindu_intl':'https://www.thehindu.com/news/international/feeder/default.rss','cna':'https://www.channelnewsasia.com/api/v1/rss-outbound-feed?_format=xml&category=6311','kyivind':'https://kyivindependent.com/news-archive/rss/','yonhap':'https://en.yna.co.kr/RSS/news.xml','scmp':'https://www.scmp.com/rss/91/feed','nikkei':'https://asia.nikkei.com/rss/feed/nar','politico':'https://rss.politico.com/politics-news.xml','politico_eu':'https://www.politico.eu/feed/','axios':'https://api.axios.com/feed/','straits':'https://www.straitstimes.com/news/world/rss.xml','un_reliefweb':'https://reliefweb.int/updates/rss.xml'}
import collect
UA=getattr(collect,'USER_AGENT',None) or getattr(collect,'UA','pin-radar')
now=d.datetime.now(d.timezone.utc);out={}
P=r'ICRC|Uganda|Milei|Canada.*India|700 million|Macron|roller coaster'
for k,u in C.items():
    try:
        r=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':UA}),timeout=25);b=r.read().decode('utf8','replace')
        it=re.findall(r'<(?:item|entry)\b.*?</(?:item|entry)>',b,re.S);T=[]
        for x in it:
            t=html.unescape(re.sub(r'<!\[CDATA\[|\]\]>','',(re.search(r'<title[^>]*>(.*?)</title>',x,re.S) or [0,''])[1])).strip();p=re.search(r'<(?:pubDate|dc:date|published|updated)[^>]*>(.*?)</',x)
            try: a=email.utils.parsedate_to_datetime(p[1])
            except Exception:
                try: a=d.datetime.fromisoformat(p[1].replace('Z','+00:00'))
                except Exception: a=None
            if a and not a.tzinfo: a=a.replace(tzinfo=d.timezone.utc)
            T.append((round((now-a).total_seconds()/3600,1) if a else None,t))
        ag=[a for a,_ in T if a is not None]
        print(k,'OK',len(T),'newest h',min(ag) if ag else None,'in 24h',sum(a<24 for a in ag),'hits',[t[:90] for _,t in T if re.search(P,t)][:5]);out[k]=T
    except Exception as e: print(k,'FAIL',repr(e)[:120])
    time.sleep(1)
json.dump(out,open('lab/probe_out.json','w'),ensure_ascii=False)
