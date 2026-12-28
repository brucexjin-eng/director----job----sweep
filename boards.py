import html
import json
import re
import time
import threading
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit, unquote
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup


_workday_lock = threading.Lock()
_blocked = set()
_workday_gate = threading.Lock()
_next_allowed = 0.0
_rate_events = 0
_consecutive_limits = 0
_workday_calls = 0
_workday_cache = {}


def workday_metrics():
    return dict(requests=_workday_calls, limited=_rate_events,
                paused=_consecutive_limits >= 2,
                retry_after_seconds=int(max(0,_next_allowed-time.monotonic())+0.99) if _rate_events else 0)



def pace_workday():
    global _next_allowed
    with _workday_gate:
        pause = _next_allowed - time.monotonic()
        if pause > 0:
            if _deadline is not None and time.monotonic() + pause >= _deadline:
                raise TimeoutError('Workday cooldown exceeds remaining run budget')
            time.sleep(pause)
        check_budget()
        _next_allowed = time.monotonic() + 2.5


def cool_down(seconds):
    global _next_allowed, _rate_events, _consecutive_limits
    with _workday_gate:
        _rate_events += 1
        _consecutive_limits += 1
        _next_allowed = max(_next_allowed, time.monotonic() + max(seconds, min(600, 60 * 2 ** min(4, _consecutive_limits-1))))
_deadline = None


def start_budget(seconds):
    global _deadline
    _deadline = time.monotonic() + seconds


def check_budget():
    if _deadline is not None and time.monotonic() >= _deadline:
        raise TimeoutError('Run budget exhausted; retain for retry')



def delay(value):
    try:
        return max(0, int(value))
    except ValueError:
        return max(0, parsedate_to_datetime(value).timestamp() - time.time())


def get(url, payload=None):
    global _consecutive_limits
    check_budget()
    if urlsplit(url).netloc.endswith('.myworkdayjobs.com'):
        with _workday_lock:
            if _consecutive_limits >= 2:
                raise TimeoutError('Workday cooldown exceeds run policy after consecutive HTTP 429')
            if urlsplit(url).netloc in _blocked:
                raise RuntimeError('Workday paused after repeated HTTP 429')
            try:
                result = request(url, payload, 1.2)
                _consecutive_limits = 0
                return result
            except HTTPError as e:
                if e.code == 429:
                    _blocked.add(urlsplit(url).netloc)
                raise
    return request(url, payload, .35)


def request(url, payload, interval):
    global _workday_calls
    for attempt in range(3):
        try:
            check_budget()
            if urlsplit(url).netloc.endswith('.myworkdayjobs.com'):
                pace_workday()
                _workday_calls += 1
            else:
                time.sleep(interval)
            with urlopen(Request(url, data=json.dumps(payload).encode() if payload else None, headers={"Content-Type":"application/json"} | {'User-Agent': 'PublicJobSweep/1.0'}), timeout=18) as r:
                return r.read().decode('utf8', 'replace')
        except HTTPError as e:
            if e.code == 429 and urlsplit(url).netloc.endswith('.myworkdayjobs.com'):
                try:
                    seconds = delay(e.headers.get('Retry-After', '60'))
                except (ValueError,TypeError,OverflowError):
                    seconds = 60
                cool_down(seconds)
                raise
            if e.code not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                raise
            wait = delay(e.headers.get('Retry-After', '2'))
            if e.code == 429:
                wait = max(wait, 20 * (attempt + 1))
            if wait > 180:
                raise
            time.sleep(wait)
        except OSError:
            if attempt == 2:
                raise
        time.sleep(2 ** attempt)


def soup(s):
    return BeautifulSoup(s, 'html.parser')


def plain(s):
    return soup(html.unescape(s)).get_text(' ', strip=True)


def board(kind, url):
    parsed = urlsplit(url)
    if kind == 'manual' and parsed.scheme == 'https':
        slug = parsed.path.strip('/')
        if re.fullmatch('[A-Za-z0-9_-]+',slug):
            if parsed.netloc == 'apply.workable.com':
                return 'workable', 'https://www.workable.com/api/accounts/'+slug+'?details=true'
            if parsed.netloc == 'careers.smartrecruiters.com':
                return 'smartrecruiters', 'https://api.smartrecruiters.com/v1/companies/'+slug+'/postings'
        m = re.fullmatch(r'/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)(?:/jobs)?/?', parsed.path)
        if m and re.fullmatch(r'[a-z0-9-]+\.wd\d+\.myworkdayjobs\.com', parsed.netloc):
            return 'workday', 'https://' + parsed.netloc + '/' + m[1]
        if parsed.netloc in ('boards.greenhouse.io','job-boards.greenhouse.io') and re.fullmatch(r'/[\w-]+/?',parsed.path):
            kind, url = 'greenhouse_html', 'https://' + parsed.netloc + parsed.path
    if kind == 'greenhouse_html':
        url = 'https://boards-api.greenhouse.io/v1/boards/' + url.rstrip('/').split('/')[-1] + '/jobs'
        kind = 'greenhouse_json'
    if kind == 'manual' and urlsplit(url).netloc == 'jobs.ashbyhq.com' and len(urlsplit(url).path.strip('/').split('/')) == 1:
        return 'ashby', 'https://api.ashbyhq.com/posting-api/job-board/' + urlsplit(url).path.strip('/')
    return kind, url


def listings(kind, url, region=None):
    if kind=='visible':
        from public_lists import visible
        yield from visible(url,get)
        return
    if kind=='public_html':
        from public_lists import static_jobs
        yield from static_jobs(url,get)
        return
    if kind in ('oracle','bamboo'):
        from public_lists import vacancies
        yield from vacancies(kind,url,get)
        return
    if kind == 'workable':
        data = json.loads(get(url))
        if not isinstance(data.get('jobs'),list):
            raise ValueError('invalid Workable list')
        by_id = {}
        for j in data['jobs']:
            first,places = by_id.setdefault(j['shortcode'],(j,[]))
            if first['url']!=j['url'] or first['title']!=j['title']:
                raise ValueError('conflicting Workable posting')
            places.extend([j]+(j.get('locations') or []))
        for j,places in by_id.values():
            loc = ' / '.join(dict.fromkeys(', '.join(p[k] for k in ('city','state','country') if p.get(k)) for p in places))
            if j.get('telecommuting') is True:
                loc += ' Remote'
            yield j['url'],j['title'],loc,plain(j.get('description') or ''),j.get('published_on') or ''
        return
    if kind == 'smartrecruiters':
        seen = set()
        total = None
        while total is None or len(seen)<total:
            data = json.loads(get(url+'?limit=100&offset='+str(len(seen))))
            if total is None:
                total = data['totalFound']
            batch = data['content']
            if (type(total)!=int or total<0 or data['totalFound']!=total or
                    data['offset']!=len(seen) or not isinstance(batch,list) or
                    len(seen)+len(batch)>total or (not batch and total)):
                raise ValueError('invalid SmartRecruiters page')
            for j in batch:
                if j['id'] in seen or not re.fullmatch('[a-zA-Z0-9_-]+',j['id']):
                    raise ValueError('invalid or repeated posting')
                seen.add(j['id'])
                place = j.get('location') or {}
                label = place.get('fullLocation') or ''
                if region and label and place.get('city') and not place.get('remote') and not region(label):
                    yield url+'/'+j['id'],j['name'],label,None,j.get('releasedDate') or ''
                    continue
                post=json.loads(get(url+'/'+j['id']))
                sections=post['jobAd']['sections']
                body=plain(' '.join(v.get('text') or '' for v in sections.values() if isinstance(v,dict)))
                p=post['location']
                loc=', '.join(p[k] for k in ('city','region','country') if p.get(k))
                if p.get('remote'):
                    loc+=' Remote'
                    if p.get('country','').lower()=='ca':
                        loc+=' Canada'
                yield post['postingUrl'],j['name'],loc,body,j.get('releasedDate') or ''
        return
    if kind == 'workday':
        yield from workday(url)
        return
    if kind == 'greenhouse_json':
        data = json.loads(get(url + '?content=true'))
        if data.get('meta', {}).get('total', len(data['jobs'])) != len(data['jobs']):
            raise ValueError('truncated board')
        for j in data['jobs']:
            yield j['absolute_url'], j['title'], j['location']['name'], plain(j['content']), j.get('first_published') or ''
    elif kind == 'ashby':
        data = json.loads(get(url))
        if not isinstance(data.get('jobs'), list):
            raise ValueError('missing Ashby job list')
        for j in data['jobs']:
            if not j.get('isListed', True):
                continue
            loc = ' / '.join([j.get('location') or ''] + [x.get('location','') for x in j.get('secondaryLocations',[])])
            if j.get('isRemote'):
                loc += ' Remote'
            yield j['jobUrl'], j['title'], loc, j.get('descriptionPlain') or plain(j.get('descriptionHtml','')), j.get('publishedAt') or ''
    elif kind == 'lever':
        # No skip or limit requests the full public feed.
        for j in json.loads(get(url)):
            c = j['categories']
            loc = ' / '.join(c.get('allLocations') or [c['location']])
            if j.get('workplaceType') == 'remote':
                loc += ' Remote ' + ('Canada' if j.get('country') == 'ca' else '')
            body = j['descriptionPlain'] + ' ' + ' '.join(plain(x['content']) for x in j['lists'])
            yield j['hostedUrl'], j['text'], loc, body, ''
    elif kind == 'successfactors':
        offset = 0
        seen = set()
        page_url = url
        expected = None
        while True:
            page = soup(get(page_url))
            label = page.select_one('#tile-search-results-label') or page.select_one('.paginationLabel')
            rows = page.select('tr.data-row') or page.select('li.job-tile')
            if not rows or not label:
                raise ValueError('missing results or pagination')
            start, end, total = map(int, re.findall(r'\d+', label.get_text().replace(',', ''))[:3])
            # Tile labels report the page size instead of the ending row on some SAP sites.
            if offset and page.select_one('#tile-search-results-label') and end == len(rows) and end < start:
                end += offset
            if expected is None:
                expected = total
            if total!=expected or end>total or start != offset + 1 or end - offset != len(rows):
                raise ValueError('pagination mismatch')
            for row in rows:
                a = row.select_one('a.jobTitle-link')
                link = urljoin(url, a['href'])
                if link in seen:
                    raise ValueError('duplicate page or changing results')
                seen.add(link)
                loc = row.select_one('.jobLocation, .section-field.location, .section-field.multilocation')
                date = row.select_one('.jobDate')
                yield link, a.get_text(strip=True), loc.get_text(strip=True) if loc else '', None, date.get_text(strip=True) if date else ''
            if end >= total:
                break
            offset = end
            if '/go/' in urlsplit(url).path:
                target_path = urlsplit(url).path.rstrip('/') + '/' + str(offset)
                pages = [urljoin(url,a['href']) for a in page.select('.pagination a[href]')]
                page_url = next((link for link in pages
                                 if urlsplit(link).path.rstrip('/') == target_path
                                 and urlsplit(link).netloc == urlsplit(url).netloc
                                 and urlsplit(link).scheme == 'https'), None)
                if not page_url:
                    raise ValueError('missing next page link')
            else:
                page_url = url + '?q=&startrow=' + str(offset)
    elif kind == 'html':
        page = soup(get(url))
        links = {urljoin(url, a['href']) for a in page.select('a[href]') if
                 re.match(r'^/(careers-1|Careers)/[^/]+/?$', urlsplit(a['href']).path)
                 and urlsplit(urljoin(url, a['href'])).netloc == urlsplit(url).netloc}
        if not links:
            raise ValueError('no recognized JD links')
        for link in sorted(links):
            yield link, unquote(link.rstrip('/').split('/')[-1]).replace('-', ' '), '', None, ''
    else:
        raise NotImplementedError(kind)


def cxs(url):
    host = urlsplit(url).netloc
    return 'https://' + host + '/wday/cxs/' + host.split('.')[0] + urlsplit(url).path


def workday(url):
    # Cache only successful first pages in this run. No cross-day snapshots reused.
    if url in _workday_cache:
        data,facets = _workday_cache.pop(url)
    else:
        data,facets = first_page(url)
    seen = set()
    total = data['total']
    if type(total) is not int or total < 0:
        raise ValueError('invalid Workday total')
    while True:
        posts = data['jobPostings']
        if not isinstance(posts,list) or len(posts)+len(seen)>total:
            raise ValueError('Workday count mismatch')
        if total and not posts:
            raise ValueError('short Workday page')
        for j in posts:
            path = j['externalPath']
            if path in seen:
                raise ValueError('Workday page shifted')
            seen.add(path)
            yield url+path, j['title'], j.get('locationsText') or '', None, ''
        if len(seen)==total:
            return
        data=json.loads(get(cxs(url)+'/jobs',dict(appliedFacets=facets,limit=20,offset=len(seen),searchText='')))


def first_page(url):
    tenant = urlsplit(url).netloc.split('.')[0]
    field = {'td':'locationCountry','cibc':'Country','bmo':'Country'}.get(tenant,'Location_Country')
    facets = {} if tenant == 'rbc' else {field:['a30a87ed25634629aa6c3958aa2b91ea']}
    seen = set()
    total = None
    while total is None or len(seen) < total:
        try:
            data = json.loads(get(cxs(url)+'/jobs',dict(appliedFacets=facets, limit=20, offset=len(seen), searchText='')))
        except HTTPError as exc:
            if exc.code != 400 or not facets or total is not None:
                raise
            # Country facet names differ by tenant. Retry the public unfiltered list once.
            facets = {}
            continue
        if total is None and facets and data.get('total') == 0 and data.get('jobPostings') == []:
            facets = {}
            continue
        return data,facets
