import json,re,time,subprocess,urllib.request,datetime as dt,sys
UA={'User-Agent':'PIN-Radar-lab/0.1 (personal research)'}
def get(u,t=60):
    return urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=t).read()
out={}
open('lab/latest.json','wb').write(get('https://andyqian017-spec.github.io/pin-radar/latest.json'))
open('lab/health.json','wb').write(get('https://andyqian017-spec.github.io/pin-radar/health.json'))
wiki={}
for d in range(4):
    day=dt.date.today()-dt.timedelta(days=d)
    t=f"Portal:Current_events/{day.year}_{day.strftime('%B')}_{day.day}"
    try: wiki[str(day)]=json.loads(get('https://en.wikipedia.org/w/api.php?action=parse&prop=wikitext&format=json&page='+t))['parse']['wikitext']['*']
    except Exception as e: wiki[str(day)]='ERR '+repr(e)
json.dump(wiki,open('lab/wiki.json','w'),ensure_ascii=False,indent=1)
feeds={'wiki_itn':'https://en.wikipedia.org/w/api.php?action=featuredfeed&feed=onthisday&feedformat=atom','snopes':'https://www.snopes.com/feed/','politifact':'https://www.politifact.com/rss/factchecks/','factcheck':'https://www.factcheck.org/feed/','fullfact':'https://fullfact.org/feed/all/','afp':'https://factcheck.afp.com/rss.xml','leadstories':'https://leadstories.com/atom.xml',
 'gdacs':'https://www.gdacs.org/xml/rss.xml','reliefweb':'https://reliefweb.int/disasters/rss.xml','gnews_nation':'https://news.google.com/rss/headlines/section/topic/NATION?hl=en-US&gl=US&ceid=US:en','dw':'https://rss.dw.com/rdf/rss-en-top','france24':'https://www.france24.com/en/rss','sky':'https://feeds.skynews.com/feeds/rss/world.xml','abc':'https://abcnews.go.com/abcnews/topstories','cbs':'https://www.cbsnews.com/latest/rss/main','nyt':'https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml','wsj':'https://feeds.content.dowjones.io/public/rss/RSSWorldNews','ft':'https://www.ft.com/rss/home','bloomberg':'https://feeds.bloomberg.com/markets/news.rss','cisa_kev':'https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json','memeorandum':'https://www.memeorandum.com/feed.xml','who_don':'https://www.who.int/api/news/diseaseoutbreaknews?$top=3&$orderby=PublicationDate%20desc','nih':'https://www.nih.gov/news-releases/feed.xml','deepmind':'https://deepmind.google/blog/rss.xml'}
fr={}
for k,u in feeds.items():
    try:
        b=get(u,25); s=b.decode('utf8','replace'); fr[k]={'ok':True,'bytes':len(b),'items':len(re.findall(r'<(item|entry)[ >]',s)),'head':s[:160],'titles':[re.sub(r'<!\[CDATA\[|\]\]>','',x).strip()[:110] for x in re.findall(r'<title[^>]*>(.*?)</title>',s,re.S)[1:6]]}
    except Exception as e: fr[k]={'ok':False,'err':repr(e)[:120]}
json.dump(fr,open('lab/feeds.json','w'),ensure_ascii=False,indent=1)
hf={}
for q in ('Qwen3-4B-GGUF','Qwen3.5-4B-GGUF','Qwen4-4B-GGUF','gemma-4 it GGUF','gemma-3-4b-it-GGUF','multilingual-e5-small onnx'):
    try: hf[q]=[(m['id'],m.get('downloads')) for m in json.loads(get('https://huggingface.co/api/models?limit=8&sort=downloads&search='+urllib.request.quote(q)))]
    except Exception as e: hf[q]=repr(e)
r=json.loads(get('https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=3'))
hf['llama_assets']=[(x['tag_name'],[a['name'] for a in x['assets'] if 'ubuntu' in a['name']]) for x in r]
hf['machine']=subprocess.run('nproc; free -g; df -h /; lscpu | grep Model',shell=True,capture_output=True,text=True).stdout
json.dump(hf,open('lab/hf.json','w'),indent=1)
