"""One-time public careers research. Host names are unverified search leads."""
import csv, concurrent.futures, html, ipaddress, json, re, socket, urllib.request, urllib.parse
from functools import lru_cache

def public(url):
    parts=urllib.parse.urlsplit(url)
    if parts.scheme not in ('http','https') or parts.port not in (None,80,443) or not re.fullmatch('[a-zA-Z0-9.-]+', parts.hostname or ''):
        raise ValueError()
    if not all(ipaddress.ip_address(v[4][0]).is_global for v in socket.getaddrinfo(parts.hostname,443)):
        raise ValueError()
    return url

class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return super().redirect_request(req,fp,code,msg,headers,public(newurl))

def plain(text):
    return ' '.join(html.unescape(re.sub('<[^>]*>',' ',text)).split())

@lru_cache(None)
def inspect_page(url):
    try:
        with urllib.request.build_opener(Redirect()).open(public(url),timeout=8) as response:
            if 'html' not in response.headers.get_content_type():return None
            page=response.read(1800000).decode(errors='replace')
            final=response.url
        title=plain(' '.join(re.findall('(?is)<title[^>]*>(.*?)</title>',page)))[:100]
        anchors=re.findall(r'''(?is)<a\b[^>]*?href=["']([^"'<> ]+)["'][^>]*>(.*?)</a>''',page)
        links=[]
        for href,body in anchors:
            if not re.search(r'(?i)career|carri[èe]re|emplois?|jobs?|join our team|work (for|with) us|recrutement|open positions|we.re hiring|myworkdayjobs|greenhouse.io|dayforcehcm|lever.co',href+' '+plain(body)):continue
            target=urllib.parse.urljoin(final,html.unescape(href))
            if target.startswith(('https://','http://')) and len(target)<230 and target not in links:links.append(target)
        return [final[:240],title,links[:3]]
    except Exception:return None

def check(host):
    site=inspect_page('https://'+host+'/')
    if site:
        entries=[]
        for link in site[2]:
            item=inspect_page(link)
            if item:
                entries.append([link,item[1]])
                if item[1]:break
        print('EVIDENCE '+json.dumps([host,*site[:2],entries]),flush=True)

if __name__=='__main__':
    rows={r['employer_id'] for r in csv.DictReader(open('audit/all.csv')) if not r['endpoint']}
    leads={k:v for k,*v in csv.reader(open('unconfirmed_domains.tsv'),delimiter='\t')}
    assert set(leads)==rows
    with concurrent.futures.ThreadPoolExecutor(10) as pool:
        list(pool.map(check,sorted({x for v in leads.values() for x in v})))
    print('CHECKED',len(leads))
