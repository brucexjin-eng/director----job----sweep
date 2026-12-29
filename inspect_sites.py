"""Read public career pages once per URL. Never infer complete coverage."""
import re,json,csv,time,threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit,urljoin
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser
from datetime import datetime,timezone
from pathlib import Path
import boards
UA='PublicJobSweep'
locks=defaultdict(threading.Lock)
rules={}
last={}
def read(url,limit):
    with urlopen(Request(url,headers={'User-Agent':UA+'/1.0'}),timeout=10) as r:
        data=r.read(limit+1)
        if len(data)>limit: raise ValueError('page exceeds size limit')
        if data.startswith(b'\x1f\x8b'):
            import gzip,io
            with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
                data=stream.read(limit+1)
            if len(data)>limit:
                raise ValueError('expanded page exceeds size limit')
        return r.url,data.decode('utf8','replace')
def get(url):
    u=urlsplit(url)
    if u.scheme!='https' or u.username: raise ValueError('unsupported URL')
    root='https://'+u.netloc
    with locks[root]:
        if root not in rules:
            rp=RobotFileParser()
            try:
                _,body=read(root+'/robots.txt',512000)
                rp.parse(body.splitlines())
            except HTTPError as e:
                if e.code not in (404,410): raise
                rp.parse([])
            rules[root]=rp
            last[root]=time.monotonic()
        rp=rules[root]
        if not rp.can_fetch(UA,url): raise ValueError('robots disallow')
        delay=max(1,rp.crawl_delay(UA) or 0)
        if delay>15: raise ValueError('long crawl delay')
        time.sleep(max(0,last[root]+delay-time.monotonic()))
        last[root]=time.monotonic()
        return read(url,3500000)
ATS=re.compile(r'(?:^|\.)(?:myworkdayjobs\.com|greenhouse\.io|lever\.co|ashbyhq\.com|smartrecruiters\.com|workable\.com|dayforcehcm\.com|icims\.com|oraclecloud\.com|bamboohr\.com|applytojob\.com|ultipro\.com|taleo\.net|successfactors\.(?:com|eu))$',re.I)
def parse(base,html):
    page=boards.soup(html)
    title=page.title.get_text(' ',strip=True) if page.title else ''
    if re.search('access denied|just a moment|captcha|request rejected|attention required|not found|forbidden',title,re.I):
        raise ValueError('blocked or error page')
    ats,links,jobs,contacts=set(),set(),set(),set()
    for a in page.select('a[href],iframe[src]'):
        url=urljoin(base,a.get('href') or a.get('src') or '').split('#')[0]
        label=a.get_text(' ',strip=True)
        if url.startswith('mailto:') and re.search('career|recruit|jobs|hr@|talent',url,re.I):
            contacts.add(url.split('?')[0])
        u=urlsplit(url)
        if u.scheme!='https' or not u.hostname or u.username: continue
        if ATS.search(u.hostname): ats.add(url)
        if re.search(r'/(?:jobs?|positions?|postings?)/[^/?]+',u.path,re.I) and label:
            jobs.add((label[:180],url))
        elif re.search('careers?|join us|join our team|emplois?|vacanc|job openings|view.*jobs|open positions|job opportunit|employment opportunit|search.*jobs|apply now|postes disponibles|offres d.emploi|/search/jobs|/jobs/?$',label+' '+u.path,re.I):
            links.add(url)
    state='job_links' if jobs else 'ats_link' if ats else 'navigation' if links else 'contact' if contacts else 'page_only'
    return [state,title[:160],*[' | '.join(sorted(x)[:15]) for x in (ats,links,contacts)],len(jobs),json.dumps(sorted(jobs),ensure_ascii=False)]
def check(url):
    now=datetime.now(timezone.utc).isoformat()
    final=''
    try:
        final,body=get(url)
        return [now,final,*parse(final,body),'']
    except Exception as e:
        return [now,final,'failed','','','','',0,'[]',str(e)[:250]]
def run(cache=None):
    from sweep import roster,write,read as csvread
    audit = Path('audit/all.csv')
    homes = {r['employer_id']:r['website'] for r in csvread(audit)
             if r['status']=='home_only' and r['website']} if audit.exists() else {}
    leads = {r['employer_id']:r['url'] for r in csvread('entry_review.csv')
             if r['status']=='website_lead' and r['url'].startswith('https://')} if Path('entry_review.csv').exists() else {}
    groups=defaultdict(list)
    for r in roster():
        kind,url=boards.board(r['adapter'],r['verified_endpoint'])
        if kind in ('manual','adp','cornerstone','dayforce'):
            groups[url].append((r,'portal'))
        elif not url and r['employer_id'] in homes:
            groups[homes[r['employer_id']]].append((r,'homepage'))
        elif not url and r['employer_id'] in leads:
            groups[leads[r['employer_id']]].append((r,'unverified_website'))
    Path('out').mkdir(exist_ok=True)
    rows=[]
    def lookup(url):
        return cache[url] if cache and url in cache else check(url)
    with ThreadPoolExecutor(12) as pool:
        for url,result in zip(groups,pool.map(lookup,groups)):
            for r,source in groups[url]:
                rows.append([r['employer_id'],r['employer_name'],url,source,*result])
            if len(rows)%25==0: print(len(rows),flush=True)
    write('site_checks','employer_id name endpoint source checked_utc final_url status title ats_links navigation contacts job_links_count job_links error',rows)
if __name__=='__main__':
    import manual_review
    cache={}
    manual_review.run(cache=cache)
    run(cache)
