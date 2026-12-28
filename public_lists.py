"""Additional public recruitment lists. Totals are checked per board."""
import json,re
from urllib.parse import urlsplit,urljoin
import boards

def route(url):
    u=urlsplit(url)
    if u.scheme!='https':return
    if re.fullmatch(r'[a-zA-Z0-9.-]+\.oraclecloud\.com',u.netloc):
        m=re.match(r'(/hcmUI/CandidateExperience/[a-zA-Z_-]+/sites/[A-Za-z0-9_-]+)(?:/|$)',u.path)
        if m:return ('oracle','https://'+u.netloc+m[1])
    if re.fullmatch(r'[\w-]+\.bamboohr\.com',u.netloc) and u.path.startswith('/careers'):
        return ('bamboo','https://'+u.netloc+'/careers')
    if u.netloc=='job-boards.eu.greenhouse.io' and re.fullmatch('/[a-zA-Z0-9_-]+/?',u.path):
        return 'greenhouse_json','https://boards-api.greenhouse.io/v1/boards/'+u.path.strip('/')+'/jobs'

def oracle_page(url,index):
    return ('https://'+urlsplit(url).netloc+'/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&finder=findReqs;siteNumber='+
            url.split('/')[-1]+',limit=100,offset='+str(index)+',sortBy=POSTING_DATES_DESC&expand=requisitionList.secondaryLocations')

def oracle_detail(url,ident):
    return 'https://'+urlsplit(url).netloc+'/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?onlyData=true&finder=ById;Id='+ident

def unique(ids,item):
    if not re.fullmatch('[a-zA-Z0-9_-]+',item) or item in ids:
        raise ValueError('invalid or repeated recruitment ID')
    ids.add(item)

def vacancies(kind,url,get):
    seen=set()
    if kind=='bamboo':
        data=json.loads(get(url+'/list'))
        rows=data['result']
        if not isinstance(rows,list) or data['meta']['totalCount']!=len(rows):
            raise ValueError('BambooHR listing count mismatch')
        for j in rows:
            ident=str(j['id'])
            unique(seen,ident)
            loc=j.get('location') or {}
            label=', '.join(str(loc[k]) for k in ('city','state','country') if loc.get(k))
            if 'remote' in str(j.get('locationType','')).lower():label+=' Remote'
            yield url+'/'+ident,j['jobOpeningName'],label,None,''
        return
    total=None
    while total is None or len(seen)<total:
        x=json.loads(get(oracle_page(url,len(seen))))['items'][0]
        if total is None:total=x['TotalJobsCount']
        rows=x['requisitionList']
        if (type(total)!=int or total<0 or x['TotalJobsCount']!=total or x['Offset']!=len(seen)
            or not isinstance(rows,list) or (not rows and len(seen)<total) or len(seen)+len(rows)>total):
            raise ValueError('Oracle list changed or truncated')
        for j in rows:
            ident=str(j['Id'])
            unique(seen,ident)
            labels=[j.get('PrimaryLocation')]+[p.get('Name') for p in j.get('secondaryLocations') or []]
            label=' / '.join(filter(None,labels))
            if 'remote' in str(j.get('WorkplaceType')).lower():
                label+=' Remote'
                if j.get('PrimaryLocationCountry')=='CA':label+=' Canada'
            yield url+'/job/'+ident,j['Title'],label,None,j.get('PostedDate') or ''

def description(kind,url,link,get):
    if kind=='bamboo':
        d=json.loads(get(link+'/detail'))['result']['jobOpening']
        if d.get('jobOpeningStatus')!='Open':raise ValueError('BambooHR posting not open')
        return boards.plain(d['description']),d.get('datePosted') or ''
    ident=link.rsplit('/',1)[1]
    d=json.loads(get(oracle_detail(url,ident)))['items'][0]
    if str(d['Id'])!=ident or not d.get('ExternalDescriptionStr'):raise ValueError('invalid Oracle JD')
    return boards.plain(' '.join(d.get(k) or '' for k in ('ExternalDescriptionStr','ExternalResponsibilitiesStr','ExternalQualificationsStr'))),d.get('ExternalPostedStartDate') or ''

def static_jobs(url,get):
    host=urlsplit(url).hostname
    doc=boards.soup(get(url))
    rows={}
    if host.endswith('.easyapply.co'):
        for a in doc.select('a.job_apply_link[href*="/job/"]'):
            link=urljoin(url,a['href'])
            if urlsplit(link).netloc!='easyapply.co':raise ValueError('unrecognized posting host')
            if a.select_one('.font_18'):
                title=a.select_one('.font_18').get_text(strip=True)
                loc=a.select_one('p').get_text(' ',strip=True)
            elif a.parent.name=='h5':
                title=a.get_text(' ',strip=True)
                loc=a.parent.parent.get_text(' ',strip=True).replace(title,'').strip()
            else:continue
            rows[link]=(title,loc)
        if not doc.select_one('.pagination li.disabled:last-child') or len(doc.select('.pagination li.active'))!=1:
            raise ValueError('unverified EasyApply pagination')
    elif host=='duca.talentnest.com':
        for row in doc.select('.job-row[data-job-row-url]'):
            a=row.select_one('a.job-link')
            rows[urljoin(url,a['href'])]=(a.get_text(strip=True),row.select_one('.loc-container').get_text(' ',strip=True))
    elif host=='accelerant.ai':
        for a in doc.select('.department-listings a[href*="ats.rippling.com/accelerant/jobs/"]'):
            rows[a['href']]=(a.select_one('h4').get_text(strip=True),a.select_one('.location').get_text(' ',strip=True))
    elif host=='hensallco-op.ca':
        for row in doc.select('tr.career-table-row'):
            a=row.select_one('a[href]')
            rows[urljoin(url,a['href'])]=(a.get_text(strip=True),' '.join(x.get_text(' ',strip=True) for x in row.select('td')[2:4]))
    else:raise ValueError('unknown template')
    if not rows:raise ValueError('no verifiable public postings')
    for link,(title,loc) in rows.items():
        if not title or not loc: raise ValueError('empty job fields')
        yield link,title,loc,None,''
    if doc.select_one('a[rel=next],.pagination li:not(.disabled) a[aria-label=Next],a.load-more'):
        raise ValueError('additional pages need verification')

# These sources expose real posting URLs but do not guarantee that all pages
# or all jobs are public in the initial response. Never infer removals.
VISIBLE = {
    'tre.tbe.taleo.net','fortrade.recruitee.com','ratehubinc.applytojob.com','spark-power.breezy.hr',
    'ats.rippling.com','bloomberg.avature.net','blackearth.com','www.atb.com','innudev.com','www.twpec.ca',
    'www.uni.ca','clients.njoyn.com','careers.benefactgroup.com','jobs.citi.com',
    'jobs.chsinc.com','careers.equinix.com','careers.gerdau.com','search-careers.gm.com',
    'careers.hdi.group','nitorenergy.com','www.westfraser.com','rogersfoods.com',
    'sgceresco.com','carrieres.sollio.ag','www.webull.com','www.winoa.com',
    'www.agtfoods.com','www.bnpparibas.ca','centerragold.scouterecruit.net',
    'careers.chevron.com','exxonmobil.raiserecruiting.com','careers.loblaw.ca',
    'www.riverstoneinternational.com','www.westernharvestbean.com','snobelenfarms.com',
    'westmorlandfisheries.ca','www.brookfield.com','www.fnbc.ca',
    'www.highclere.ca','careers.societegenerale.com','www.pathwise.ca',
}
def visible(url,get):
    host=urlsplit(url).hostname
    if host not in VISIBLE:raise ValueError('unsupported list template')
    p=boards.soup(get(url))
    if host=='www.webull.com':url='https://ats.rippling.com/webull/jobs'
    seen=set()
    for a in p.select('a[href]'):
        link=urljoin(url,a['href']).split('#')[0]
        q=urlsplit(link)
        if q.scheme!='https' or q.username or link in seen:continue
        if q.hostname!=host and (host,q.hostname) not in {
            ('careers.hdi.group','job.hdi.group'),('www.atb.com','careers.atb.com'),
            ('blackearth.com','jobs.dayforcehcm.com'),('www.webull.com','ats.rippling.com'),('www.brookfield.com','brookfield.wd5.myworkdayjobs.com'),
            ('www.fnbc.ca','workforcenow.adp.com')}:continue
        document=host in {'innudev.com','www.twpec.ca','snobelenfarms.com','westmorlandfisheries.ca'} and re.search(r'(?:job|posting|position).*\.pdf$',q.path,re.I)
        ats_path={'tre.tbe.taleo.net':r'/viewRequisition$','fortrade.recruitee.com':r'^/o/[^/]+',
                  'ratehubinc.applytojob.com':r'^/apply/\w+/.+', 'spark-power.breezy.hr':r'^/p/[a-z0-9]+-'}
        posting=host in ats_path and re.search(ats_path[host],q.path)
        if not posting and not document and not re.search(r'/(?:JobDetail|jobs?|vacancies|postings?|emploi)/[^/?]+|[?&]jobid=|/job%20postings/',link,re.I):continue
        if not posting and re.search(r'/(?:page|search|categories|saved-jobs|intro|login|job-alerts)(?:/|$)|/SaveJob|/apply/|_trashed',link,re.I):continue
        title=' '.join(a.stripped_strings)
        if host=='www.atb.com':title=a.parent.parent.get_text(' ',strip=True)
        if host=='blackearth.com':title=a.parent.get_text(' ',strip=True)
        if document:title=q.path.split('/')[-1].replace('-',' ').replace('_',' ')
        if 'gerdau.com' in host:
            row=a.find_parent(class_='result-wrapper')
            if row:title=row.get_text(' ',strip=True)
        if host=='www.brookfield.com':
            row=a.find_parent('tr')
            if row:title=row.get_text(' ',strip=True)
        if host=='www.winoa.com':title=a.parent.get_text(' ',strip=True)
        if host=='careers.societegenerale.com' and not re.search(r'\d{3}',q.path):continue
        if not title or title.lower() in ('apply now','click here','view position','go to full listing','save'):
            title=q.path.rstrip('/').split('/')[-1].replace('-',' ')
        seen.add(link)
        yield link,title[:180],'',None,''
    if not seen: raise ValueError('no verifiable public postings')
    raise ValueError('visible jobs only: no verified list total')
