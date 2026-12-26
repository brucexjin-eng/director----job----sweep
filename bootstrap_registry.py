"""One-off free directory bootstrap; no guessed domains or paid services."""
import csv, json, re, time, socket, ipaddress
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urljoin
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.robotparser import RobotFileParser
from urllib.error import HTTPError
from bs4 import BeautifulSoup
from sweep import roster

UA = 'PublicJobSweep/1.0'
CIRO = 'https://www.ciro.ca/office-investor/dealers-we-regulate'
CDIC = 'https://www.cdic.ca/depositors/list-of-members/'
DIRS = [
    'https://www.capp.ca/en/membership/producer-members/',
    'https://soycanada.ca/about-us/our-members/',
    'https://canadapork.com/our-members/',
    'https://hardwoodscanada.ca/current-members/',
    'https://www.cemassociation.ca/membership/full-membership/',
    'https://fertilizercanada.ca/membership/our-members/',
    'https://www.electricity.ca/membership/list-of-members/',
    'https://www.transgas.com/services-facilities/connect-our-system/working-gas-marketers',
    'https://www.sagen.ca/approved-lender-list/',
    'https://www.canadaguaranty.ca/approved-lenders-en/',
    CDIC,
]
CAREER = re.compile(r'\b(careers?|jobs?|employment|join our team|work with us|job opportunities|recruitment|carrières?|emplois?)\b', re.I)

def norm(s):
    return re.sub(r'[^a-z0-9]', '', s.casefold())

def host(u):
    return (urlsplit(u).hostname or '').lower().removeprefix('www.')

def public(u):
    p=urlsplit(u)
    if p.scheme not in ('https','http') or p.username or p.password or p.port not in (None,80,443) or not p.hostname:
        return False
    if p.hostname.endswith(('.local','.internal','.localhost')) or '.' not in p.hostname:
        return False
    return all(ipaddress.ip_address(x[4][0]).is_global for x in socket.getaddrinfo(p.hostname,p.port or 443,type=socket.SOCK_STREAM))

class SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not public(newurl):
            raise ValueError('nonpublic redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

opener=build_opener(SafeRedirect)
def raw(u):
    if not public(u):
        raise ValueError('nonpublic URL')
    with opener.open(Request(u,headers={'User-Agent':UA}),timeout=12) as r:
        if 'html' not in r.headers.get('Content-Type','').lower() and not u.endswith('/robots.txt'):
            raise ValueError('not HTML')
        b=r.read(2500001)
        if len(b)>2500000: raise ValueError('response size cap')
        return b.decode('utf-8','replace'),r.geturl()

def read_page(u):
    p=urlsplit(u); rp=RobotFileParser()
    try:
        rules,_=raw(p.scheme+'://'+p.netloc+'/robots.txt')
        rp.parse(rules.splitlines())
        if not rp.can_fetch(UA,u): raise ValueError('robots disallows')
        wait=rp.crawl_delay(UA) or rp.crawl_delay('*') or 0
        if wait>10: raise ValueError('crawl delay exceeds bootstrap policy')
        time.sleep(max(.4,wait))
    except HTTPError as e:
        if e.code not in (404,410): raise
    body,final=raw(u)
    return BeautifulSoup(body,'html.parser'),final

def source_links(page, source, names):
    # Exact text on linked name, or a heading in a single member card.
    # Never treat an unrelated footer link or a name-derived domain as evidence.
    def external(a):
        try:
            u=urljoin(source,a['href'])
            if urlsplit(u).scheme in ('https','http') and host(u) and host(u)!=host(source) and not any(x in host(u) for x in ('facebook.com','linkedin.com','instagram.com','twitter.com','youtube.com','google.com','x.com')):
                return u
        except (KeyError,ValueError): pass
    found=defaultdict(set)
    for a in page.select('a[href]'):
        k=norm(a.get_text(' ',strip=True))
        u=external(a)
        if k in names and u: found[k].add(u)
    for h in page.select('h2,h3,h4,h5,h6,strong,b'):
        k=norm(h.get_text(' ',strip=True))
        if k not in names: continue
        for block in [h,*list(h.parents)[:4]]:
            if block.name in ('html','body','main'): break
            if len(block.get_text(' ',strip=True))>1400: break
            other={norm(x.get_text(' ',strip=True)) for x in block.select('h2,h3,h4,h5,h6,strong,b')} & names
            if other-{k}: break
            links={u for a in block.select('a[href]') if (u:=external(a))}
            if len({host(u) for u in links})==1:
                found[k].update(links); break
            if len(links)>1: break
    return found

def classify(u):
    p=urlsplit(u); h=host(u); parts=p.path.strip('/').split('/')
    if h in ('job-boards.greenhouse.io','boards.greenhouse.io') and len(parts)==1 and parts[0]:
        return 'greenhouse_html',u
    if h=='jobs.lever.co' and len(parts)==1 and parts[0]:
        return 'lever','https://api.lever.co/v0/postings/'+parts[0]
    if h.endswith('.myworkdayjobs.com') and len(parts)==1 and parts[0]:
        return 'workday',u.split('?')[0]
    if p.path.rstrip('/')=='/search': return 'manual',u
    return 'manual',u

def probe(task):
    r,source,u=task
    try:
        page,final=read_page(u)
        # If the directory link redirected to a different domain, leave it for review.
        if host(final)!=host(u): return (r,source,u,'redirect_review','','',final)
        title=page.title.get_text(' ',strip=True) if page.title else ''
        if re.search(r'domain for sale|buy this domain|parking page|parked domain',title,re.I):
            return (r,source,u,'parked_review','','',title)
        links=set()
        for a in page.select('a[href]'):
            label=a.get_text(' ',strip=True)
            href=urljoin(final,a['href'])
            if CAREER.search(label) and urlsplit(href).scheme in ('http','https') and not re.search(r'\.(pdf|docx?)(?:$|\?)',href,re.I):
                links.add(href.split('#')[0])
        if len(links)==1:
            dest=next(iter(links)); kind,endpoint=classify(dest)
            # Website-linked career URL is a route, not proof of a complete job list.
            return (r,source,u,'official_career_link',kind,endpoint,title)
        return (r,source,u,'official_homepage_manual','manual',final,'Directory-linked website accessible; inspect career navigation manually')
    except Exception as e:
        return (r,source,u,'access_failed','','',str(e)[:180])

def main():
    rows=roster(); pending=[r for r in rows if not r['verified_endpoint']]
    look=defaultdict(list)
    for r in pending: look[norm(r['employer_name'])].append(r)
    source_audit=[]; leads=defaultdict(list)
    pages=[CIRO+'?field_registration_category_target_id=All&page='+str(i)+'&sort_bef_combine_regulated_dealers=title_ASC&sort_by=title&sort_order=ASC' for i in range(30)]+DIRS
    for src in pages:
        try:
            page,_=read_page(src)
            hits=source_links(page,src,set(look))
            for k,urls in hits.items():
                for r in look[k]:
                    # Require category or roster directory source evidence.
                    if src.startswith(CIRO) and 'CIRO' not in r['category']: continue
                    if src==CDIC and 'CDIC' not in r['directory_source']: continue
                    if not src.startswith(CIRO) and src!=CDIC and src not in r.get('source_url',''): continue
                    if len({host(u) for u in urls})==1:
                        leads[r['employer_id']].append((src,sorted(urls)[0]))
            source_audit.append([src,'read',len(hits),''])
        except Exception as e: source_audit.append([src,'failed',0,str(e)[:180]])
    tasks=[]; ambiguous=set()
    for r in pending:
        ls=leads.get(r['employer_id'],[])
        if len({host(u) for _,u in ls})==1:
            source,u=ls[0]; tasks.append((r,source,u))
        elif ls: ambiguous.add(r['employer_id'])
    # Serialize per host by using unique host groups; modest concurrency.
    groups=defaultdict(list)
    for t in tasks: groups[host(t[2])].append(t)
    with ThreadPoolExecutor(max_workers=5) as pool:
        results=[x for group in pool.map(lambda ts:[probe(t) for t in ts],groups.values()) for x in group]
    stamp=datetime.now(timezone.utc).isoformat()
    byid={r['employer_id']:(src,u,status,kind,ep,note) for r,src,u,status,kind,ep,note in results}
    out=Path('bootstrap_out');out.mkdir(exist_ok=True)
    def write(name,header,data):
        with (out/name).open('w',newline='',encoding='utf8') as f:
            w=csv.writer(f);w.writerow(header);w.writerows(data)
    evidence=[]; additions=[]
    for r in rows:
        k=r['employer_id']
        if r['verified_endpoint']: detail=('', '', 'already_mapped',r['adapter'],r['verified_endpoint'],'')
        else: detail=byid.get(k,('','','ambiguous_directory' if k in ambiguous else 'unresolved','','','No verified path from scanned directories'))
        evidence.append([k,r['employer_name'],*detail,stamp])
        if not r['verified_endpoint'] and detail[4]: additions.append([k,detail[3],detail[4]])
    write('bootstrap_audit.csv',['employer_id','employer_name','source','directory_website','status','adapter','endpoint','note','checked_at'],evidence)
    write('source_audit.csv',['source','status','matched_names','note'],source_audit)
    write('bootstrap_mappings.csv',['employer_id','adapter','verified_endpoint'],additions)
    summary={'employers':len(rows),'already_mapped':len(rows)-len(pending),'directory_leads':len(tasks),'new_routes':len(additions),'unresolved':len(pending)-len(additions)}
    print(json.dumps(summary),flush=True)
    # Output only verified source-linked routes for subsequent safe merge.
    for r,src,u,status,kind,ep,note in results:
        if ep: print(json.dumps({'id':r['employer_id'],'adapter':kind,'endpoint':ep,'source':src,'status':status},ensure_ascii=False),flush=True)
    (out/'summary.json').write_text(json.dumps(summary,indent=2))

if __name__=='__main__': main()
