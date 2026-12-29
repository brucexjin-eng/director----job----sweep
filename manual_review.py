"""Public page triage. A lead is never proof of complete coverage."""
import json,re,sys
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin,urlsplit
from inspect_sites import check,get,parse,ATS
from sweep import roster,linked_portals,boards,TZ,day,in_window,target,evidence,write

def groups():
    rows=roster()
    links=linked_portals(rows)
    out=defaultdict(list)
    for r in rows:
        eid=r['employer_id']
        kind,url=links.get(eid,boards.board(r['adapter'],r['verified_endpoint']))
        if kind=='manual':
            out[url].append((eid,r['employer_name']))
    return out

def safe(url):
    p=urlsplit(url)
    return p.scheme=='https' and p.hostname and not p.username and not p.hostname.endswith('.myworkdayjobs.com')

def inspect(url,test=False,cache=None):
    primary=check(url)
    if cache is not None:cache[url]=primary
    pages={url:primary}
    jobs={}
    issues=[]
    def collect(row):
        if row[2]=='failed':issues.append(row[-1]);return
        for title,link in json.loads(row[8]):
            if safe(link) and not re.search(r'/jobs?/(search|intro|login|categories)/?$',link,re.I):
                jobs.setdefault(link,title)
    collect(primary)
    links=list(dict.fromkeys(v for field in primary[4:6] for v in field.split(' | ') if v and v not in (url,primary[1]) and safe(v) and v not in jobs and not re.search(r'login|apply/|\.pdf|signup|register',v,re.I)))
    links.sort(key=lambda v:not bool(re.search(r'openings|search|vacanc|jobs|positions|opportunit',v,re.I)))
    for v in links[:2]:
        pages[v]=check(v)
        collect(pages[v])
    today=datetime.now(TZ).date()
    found=[]
    for link,title in list(jobs.items())[:100 if test else None]:
        if not re.search('treasur|funding|liquid|trad|pric|capital|credit|originat|commercial|financ|commodity|director|lending|portfolio|market|procure',title,re.I):continue
        try:
            final,body=get(link)
            doc=boards.soup(body)
            dates={day(x.get('content') or x.get('datetime') or x.get_text(strip=True)) for x in doc.select('[itemprop=datePosted]')}
            for script in doc.select('script[type="application/ld+json"]'):
                try:data=json.loads(script.string or '')
                except ValueError:continue
                for j in data if isinstance(data,list) else [data]:
                    if isinstance(j,dict) and j.get('@type')=='JobPosting':dates.add(day(str(j.get('datePosted') or '')))
            dates.discard('')
            if len(dates)!=1:issues.append('unverified date '+link);continue
            posted=dates.pop()
            if not in_window(posted,today):continue
            text=(doc.select_one('main,article') or doc).get_text(' ',strip=True)
            if target(text[:600]) and evidence(title,text):
                found.append([posted,title,final,evidence(title,text)])
        except Exception as e:issues.append(str(e)[:160])
    state='failed' if primary[2]=='failed' else 'candidate_review' if found else 'job_links' if jobs else primary[2]
    return [primary[0],state,len(pages),len(jobs),json.dumps(found,ensure_ascii=False),json.dumps({v:[r[2],r[3],r[-1]] for v,r in pages.items()},ensure_ascii=False),' | '.join(issues)[:1500]]

def run(test=False,cache=None):
    g=groups()
    Path('out').mkdir(exist_ok=True)
    data={}
    def save():
        write('manual_review','employer_id name endpoint checked_utc status pages links candidates page_evidence issues',
              [[eid,name,u,*data.get(u,['','unchecked',0,0,'[]','{}',''])] for u in g for eid,name in g[u]])
    save()
    from concurrent.futures import as_completed
    with ThreadPoolExecutor(12) as pool:
        futures={pool.submit(inspect,u,test,cache):u for u in g}
        for f in as_completed(futures):
            u=futures[f]
            try:data[u]=f.result()
            except Exception as e:data[u]=['','failed',0,0,'[]','{}',str(e)]
            if len(data)%10==0:save()
    save()
    print('Manual queue',sum(map(len,g.values())),len(data),flush=True)
if __name__=='__main__':run('--test' in sys.argv)
