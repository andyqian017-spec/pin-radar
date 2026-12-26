import urllib.request,urllib.parse,re,html,sys,time
sys.path.insert(0,'packages/radar')
import collect
for q in ('site:apnews.com/article when:1d -NBA -NFL','site:apnews.com/article when:1d -NBA -NFL -NHL -touchdown -playoff -cricket -coach -season','site:apnews.com/article/world when:1d'):
    u='https://news.google.com/rss/search?q='+urllib.parse.quote_plus(q)+'&hl=en-US&gl=US&ceid=US:en'
    try:
        b=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':collect.UA}),timeout=25).read().decode()
        T=[html.unescape(x) for x in re.findall(r'<item>.*?<title>(.*?)</title>',b,re.S)];print('##AP',len(T),q);[print('AP ',t[:100]) for t in T[:70]]
    except Exception as e: print('##AP FAIL',repr(e),q)
    time.sleep(12)
