import urllib.request,re,html,sys
sys.path.insert(0,'packages/radar')
import collect
b=urllib.request.urlopen(urllib.request.Request('https://news.google.com/rss/search?q=site%3Aapnews.com%2Farticle+when%3A1d+-NBA+-NFL+-NHL+-MLB+-touchdown+-playoff+-cricket+-coach+-quarterback+-yards+-season+-%22Sports+on+TV%22&hl=en-US&gl=US&ceid=US:en',headers={'User-Agent':collect.UA}),timeout=25).read().decode()
T=[html.unescape(x) for x in re.findall(r'<item>.*?<title>(.*?)</title>',b,re.S)]
print('AP',len(T));[print('AP ',t[:110]) for t in T]
