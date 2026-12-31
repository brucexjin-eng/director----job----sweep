import csv
import json
import re
import sqlite3
from collections import defaultdict, Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import boards

TZ = ZoneInfo('America/Toronto')
GTA = re.compile(r'\b(Toronto|GTA|Mississauga|Brampton|Markham|Vaughan|Oakville|Burlington|Milton|Halton Hills|Caledon|Richmond Hill|Aurora|Newmarket|Georgina|King City|Stouffville|East Gwillimbury|Pickering|Ajax|Whitby|Oshawa|Clarington|Uxbridge|Scugog|Brock Township|Etobicoke|Scarborough|North York|Concord, ON|Woodbridge, ON)\b', re.I)
FOCUS = re.compile(r'\b(trading|traders?|liquidity|treasury|funding|financing|mid-market lending|commercial lending|pricing|originations?|originators?|capital allocation|commercial (?:decisions?|strategy|underwriting)|deal desk)\b', re.I)
ACTION = re.compile(r'\b(approv(?:e|es|ing)|execut(?:e|es|ing)|negotiat(?:e|es|ing)|recommend(?:s|ing|ations?)?|decid(?:e|es|ing)|allocat(?:e|es|ing)|set(?:s|ting)?|manag(?:e|es|ing)|own(?:s|ing)?|lead(?:s|ing)?|develop(?:s|ing)?|support(?:s|ing)?|inform(?:s|ing)?|driv(?:e|es|ing)|advis(?:e|es|ing))\b', re.I)
OBJECT = re.compile(r'\b(trades?|transactions?|hedg(?:es?|ing)|positions?|mandates?|deals?|loans?|investments?|limits?|rates?|prices?|decisions?|strateg(?:y|ies)|capital|cash flows?|portfolios?|credit facilities|bids?)\b', re.I)


def target(loc):
    return bool(GTA.search(loc) or (re.search(r'\bremote\b', loc, re.I) and
                re.search(r'\b(Canada|Ontario|British Columbia|Alberta|Quebec|CA-Remote)\b', loc, re.I)))


def evidence(title, body):
    for s in re.split(r'[.!?;•\n]', body):
        for a in ACTION.finditer(s):
            tail = s[a.end():a.end()+105]
            if a[0].lower().startswith(('support','inform','advis')):
                if not re.search(r'decision|approval|executi|committee|recommendation', tail, re.I):
                    continue
            if (FOCUS.search(title) or FOCUS.search(s[max(0,a.start()-75):a.end()+120])) and (OBJECT.search(tail) or FOCUS.search(tail)):
                return s[max(0,a.start()-55):a.end()+140].strip()
    return ''


def qualified(title, proof):
    if proof.startswith('CHECK DEADLINE:'):
        return False
    if re.search(r'technolog|engineering|software|data strategy|drive-by|trading applications',title+' '+proof,re.I):
        return False
    return bool(re.search(
        r'\b(?:support\w*|inform\w*|advise\w*)\b.{0,90}\b(?:decision|investment committee|approval)'
        r'|\b(?:execut\w*|approv\w*|negotiat\w*|recommend\w*|manag\w*|set|setting|allocat\w*|own)\b'
        r'.{0,42}\b(?:trades?|trading|hedges?|liquidity|cash balances?|funding|pricing|prices?|origination|capital allocation|deal flow|bids?|rates?)\b'
        r'|\blead\w*\b.{0,110}\b(?:pricing discussions|funding recommendations|commercial negotiations|capital allocation)\b',
        proof,re.I))


def read(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))


def roster():
    rows = read('employers_public_v4.csv')
    ids = {r['employer_id']:r for r in rows}
    if len(rows) != 1549 or len(ids) != 1549 or '' in ids:
        raise ValueError('invalid employer list')
    for r in read('mappings.csv'):
        ids[r['employer_id']].update(r)
    # The original mappings and audit remain a reproducible snapshot.
    if Path('verified_routes.csv').exists():
        used = set()
        for ref in read('verified_routes.csv'):
            eid = ref['employer_id']
            row = ids[eid]
            if eid in used or not ref['verified_endpoint'].startswith('https://'):
                raise ValueError('invalid supplemental route: '+eid)
            used.add(eid)
            if row['verified_endpoint'] == ref['previous_endpoint'] and row['adapter'] in ('','manual'):
                row.update(adapter=ref['adapter'],verified_endpoint=ref['verified_endpoint'])
    return rows


def linked_portals(rows):
    # Retain the original source and ignore stale mappings when the source changes.
    if not Path('portal_links.csv').exists():
        return {}
    by_id = {r['employer_id']: r for r in rows}
    result = {}
    for ref in read('portal_links.csv'):
        eid = ref['employer_id']
        r = by_id.get(eid)
        if not r or r['adapter'] != 'manual' or r['verified_endpoint'] != ref['source']:
            continue
        key = boards.board('manual',ref['linked_board'])
        if key[0] != 'manual':
            result[eid] = key
    if Path('additional_boards.csv').exists():
        for ref in read('additional_boards.csv'):
            eid = ref['employer_id']
            r = by_id.get(eid)
            if not r or eid in result or r['verified_endpoint'] != ref['source']:
                continue
            if boards.board(r['adapter'],r['verified_endpoint'])[0] not in ('manual','adp','cornerstone','dayforce'):
                continue
            if ref['endpoint'].startswith('https://') and ref['kind'] in {
                    'oracle','bamboo','public_html','visible','successfactors','workday','greenhouse_json','lever','smartrecruiters'}:
                result[eid] = ref['kind'],ref['endpoint']
    return result


def day(raw):
    for fmt in ('%Y-%m-%d', '%b %d, %Y', '%B %d, %Y'):
        try:
            return datetime.strptime(raw.split('T',1)[0] if raw[:1].isdigit() else raw, fmt).date().isoformat()
        except ValueError:
            pass
    return ''


def deadline_warning(body, posted, today):
    match = re.search(r'application deadline\s*:\s*([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(20\d\d)',body,re.I)
    if not match:
        return ''
    end = day('{} {}, {}'.format(*match.groups()))
    if end and posted and end < posted:
        return 'CHECK DEADLINE: '+end+' before posting. '
    if end and end < today:
        return 'CHECK DEADLINE: '+end+' elapsed. '
    return ''


def in_window(posted, today):
    return bool(posted and (today-timedelta(days=29)).isoformat() <= posted <= today.isoformat())


def scan(key, today=None):
    # Standalone probes sample one board. Scheduled runs pass their Toronto date.
    from itertools import islice
    kind, url = key
    if kind == 'manual':
        return key, ('manual_required', {}, [])
    items, errors = {}, []
    checked = sampled = 0
    try:
        feed = boards.listings(kind, url, target)
        if today is None:
            feed = islice(feed, 100)
        sampled = 0
        for link, title, loc, body, raw in feed:
            sampled += 1
            items[link] = None
            if today and day(raw) and not in_window(day(raw), today):
                continue
            if loc and not target(loc) and not (kind == 'workday' and re.search('locations|remote',loc,re.I)):
                continue
            if kind in ('successfactors','workday','oracle','visible') and not re.search(r'trad|treasur|liquid|fund|pric|originat|capital|commercial|deal|market|credit|financ|procure|sourcing|cash|lending|commodity|commodities|securiti|balance sheet|payments|investment|portfolio|hedg|risk|quant|structur|ALM', title, re.I):
                continue
            try:
                if kind == 'workday':
                    j = json.loads(boards.get(boards.cxs(url)+link[len(url):]))['jobPostingInfo']
                    body = boards.plain(j['jobDescription'])
                    loc = ' / '.join([j.get('location') or loc] + (j.get('additionalLocations') or []))
                    if 'remote' in loc.lower() and 'Canada' in str(j.get('country')):
                        loc += ' Canada'
                    raw = j.get('startDate') or ''
                if kind in ('bamboo','oracle'):
                    from public_lists import description
                    body,pub=description(kind,url,link,boards.get)
                    raw=raw or pub
                if body is None:
                    if kind=='visible' and ('.myworkdayjobs.com/' in link or re.search(r'\.(pdf|docx?)(?:$|[?#])',link,re.I)):
                        raise ValueError('review external document or Workday JD separately')
                    page = boards.soup(boards.get(link))
                    node = page.select_one('.jobdescription, [itemprop=description], main, #SITE_PAGES')
                    if kind in ('public_html','visible') and not node:
                        node=page.select_one('#job-description, .job-description, .job-posting, .job-details, #job_description, .posting-description, .rich-text-doc, #desktop-content-container, article')
                    if not node:
                        raise ValueError('JD missing')
                    body = node.get_text(' ', strip=True)
                    if not loc:
                        loc = body[:450]
                if not body.strip():
                    raise ValueError('empty description')
                if today and not in_window(day(raw), today):
                    continue
                checked += 1
                if target(loc):
                    proof = evidence(title, body)
                    warning = deadline_warning(body,day(raw),datetime.now(TZ).date().isoformat())
                    if proof or (warning and FOCUS.search(title)):
                        items[link] = [title, loc, day(raw), warning+proof]
            except Exception as e:
                errors.append(f'{link} {e}')
    except Exception as e:
        errors.append(str(e))
    if today is None and sampled == 100:
        errors.append('100-record test sample')
    state = ('partial' if items else 'failed') if errors else 'listed'
    if not items and any(e.startswith(('Run budget exhausted','Workday cooldown exceeds')) for e in errors):
        state = 'deferred'
    if kind in ('adp','cornerstone','dayforce'):
        state = 'unsupported'
    print(url, state, len(items), 'descriptions_read', checked, errors[:1], flush=True)
    return key, (state, items, errors)


def write(name, header, rows):
    with open('out/'+name+'.csv','w',encoding='utf-8-sig',newline='') as f:
        w = csv.writer(f)
        w.writerow(header.split())
        for row in rows:
            w.writerow(["'"+v if isinstance(v,str) and v.lstrip().startswith(('=', '+', '-', '@')) else v for v in row])


def detail_order(ready, rotation=None):
    ordered=sorted(ready)
    if rotation is None:
        return ordered
    # Reserve every third slot for a rotating large board.
    small=[entry for entry in ordered if entry[0]<=150]
    large=[entry for entry in ordered if entry[0]>150]
    if not large:
        return small
    start=rotation%len(large)
    large=large[start:]+large[:start]
    result=[]
    while small or large:
        result.extend(small[:2])
        del small[:2]
        if large:
            result.append(large.pop(0))
    return result


def workday_batch(keys, rotation=None, today=None):
    # Visit each first page before spending the budget on large-board paging.
    results = {}
    ready = []
    for k in keys:
        try:
            page,facets=boards.first_page(k[1])
            size=page['total']
            if type(size) is not int or size<0:
                raise ValueError('invalid Workday total')
            boards._workday_cache[k[1]]=(page,facets)
            ready.append((size,k))
        except Exception as exc:
            msg=str(exc)
            state='deferred' if msg.startswith(('Run budget exhausted','Workday cooldown exceeds')) else 'failed'
            results[k]=(state,{},[msg])
            if state=='failed':
                print(k[1],state,msg,flush=True)
    for size,k in detail_order(ready,rotation):
        results[k]=scan(k,today)[1]
    return results


def run(today):
    Path('out').mkdir(exist_ok=True)
    rows = roster()
    groups = defaultdict(list)
    linked = linked_portals(rows)
    for r in rows:
        if r['verified_endpoint']:
            key = boards.board(r['adapter'], r['verified_endpoint'])
            # Keep the original URL and adapter in the employer registry.
            groups[linked.get(r['employer_id'],key)].append(r)
    db = sqlite3.connect('history.sqlite')
    with db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS seen(url TEXT PRIMARY KEY, first_day TEXT, last_day TEXT);
        CREATE TABLE IF NOT EXISTS snapshots(day TEXT, endpoint TEXT, state TEXT, urls TEXT, PRIMARY KEY(day,endpoint));
        CREATE TABLE IF NOT EXISTS employers(employer_id TEXT PRIMARY KEY, record TEXT);
        """)
        db.executemany('REPLACE INTO employers VALUES(?,?)', [(r['employer_id'],json.dumps(r,ensure_ascii=False)) for r in rows])
        cutoff = (today-timedelta(days=29)).isoformat()
        now = today.isoformat()
        db.execute('DELETE FROM snapshots WHERE day < ?', (cutoff,))
        # Avoid spending the whole run on the same large boards each day.
        last_ok = dict(db.execute("SELECT endpoint, MAX(day) FROM snapshots WHERE state='listed' GROUP BY endpoint"))
        # Count only attempts, never pure budget deferrals. A denied board
        # should not consume the first slot again every morning.
        last_try = dict(db.execute("SELECT endpoint,MAX(day) FROM snapshots WHERE state NOT IN ('deferred','manual_required','unsupported','scheduled_skip') GROUP BY endpoint"))
        order = sorted(groups, key=lambda k: (last_try.get(k[1], ''), last_ok.get(k[1], ''), k[0]=='workday'))
        # Workday has a shared cooldown. Keep other providers moving.
        db.execute('CREATE TABLE IF NOT EXISTS cooldown(provider TEXT PRIMARY KEY, until_epoch REAL)')
        pause=db.execute("SELECT until_epoch FROM cooldown WHERE provider='workday'").fetchone()
        if pause and pause[0]>boards.time.time():
            boards._next_allowed=max(boards._next_allowed,boards.time.monotonic()+pause[0]-boards.time.time())
        with ThreadPoolExecutor(5) as pool:
            futures = [pool.submit(scan,k,today) for k in order if k[0]!='workday']
            workday_keys = [k for k in order if k[0]=='workday']
            workday_due = (today - datetime(2026,12,31).date()).days % 3 == 0
            results = workday_batch(workday_keys,today=today) if workday_due else {k: ('scheduled_skip', {}, ['Workday runs every third Toronto calendar day']) for k in workday_keys}
            results.update(dict(f.result() for f in futures))
        metrics=boards.workday_metrics()
        if metrics['limited']:
            db.execute("REPLACE INTO cooldown VALUES('workday',?)",(boards.time.time()+metrics['retry_after_seconds'],))
        print('Workday requests',metrics,flush=True)
        routes = {r['employer_id']:k for k,group in groups.items() for r in group}
        older, changes = {}, []
        db.execute("CREATE TABLE IF NOT EXISTS last_complete(endpoint TEXT PRIMARY KEY, day TEXT, urls TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS candidate_history(url TEXT PRIMARY KEY, details TEXT, day TEXT)")
        audit, jobs = {}, {}
        for key, members in groups.items():
            state, items, errors = results[key]
            db.execute('REPLACE INTO snapshots VALUES(?,?,?,?)',(now,key[1],state,json.dumps(list(items))))
            if state == 'listed':
                prev = db.execute('SELECT urls FROM last_complete WHERE endpoint=?',(key[1],)).fetchone()
                if prev:
                    for gone in sorted(set(json.loads(prev[0])) - items.keys()):
                        changes.append([now,'not_listed_on_board',key[1],gone])
                db.execute('REPLACE INTO last_complete VALUES(?,?,?)',(key[1],now,json.dumps(list(items))))
            count = 0
            for link, item in items.items():
                db.execute('INSERT INTO seen VALUES(?,?,?) ON CONFLICT(url) DO UPDATE SET last_day=excluded.last_day',(link,now,now))
                if not item:
                    continue
                title, loc, posted, proof = item
                if not in_window(posted,today):
                    continue
                details = json.dumps(item,ensure_ascii=False)
                old = db.execute('SELECT details FROM candidate_history WHERE url=?',(link,)).fetchone()
                if not old or old[0] != details:
                    changes.append([now,'first_candidate' if not old else 'candidate_fields_changed',key[1],link])
                db.execute('REPLACE INTO candidate_history VALUES(?,?,?)',(link,details,now))
                count += int(qualified(title, proof))
                job = jobs.setdefault(link,[set(),set(),title,loc,posted,'posted',proof,link])
                for r in members:
                    job[0].add(r['employer_id'])
                    job[1].add(r['employer_name'])
            for r in members:
                audit[r['employer_id']] = [state,len(members),len(items),count,len(errors),' | '.join(errors[:3])]
        db.execute('DELETE FROM seen WHERE last_day < ?', (cutoff,))
        report = [[r[k] for k in 'employer_id employer_name category directory_source adapter verified_endpoint'.split()] +
                  audit.get(r['employer_id'],['unmapped',0,0,0,0,'']) +
                  list(routes.get(r['employer_id'], ('',''))) for r in rows]
        write('coverage','employer_id employer_name category directory_source adapter endpoint status board_members listings matches errors sample_error effective_adapter effective_endpoint',report)
        write('changes','day event board url',changes)
        write('older_listed','board_employer_ids board_names title location date basis evidence official_jd',
              [[' | '.join(sorted(ids)), ' | '.join(sorted(names)), *rest] for ids,names,*rest in older.values()])
        selected = []
        review = []
        for ids,names,*rest in sorted(jobs.values(),key=lambda j:j[4],reverse=True):
            dest = selected if qualified(rest[0],rest[4]) else review
            dest.append([' | '.join(sorted(ids)), ' | '.join(sorted(names)), *rest])
        for name, data in [('jobs',selected),('review',review)]:
            write(name,'board_employer_ids board_names title location date basis evidence official_jd',data)
        # Every unscanned or partly scanned legal employer remains in the fallback queue.
        # source_url is a directory lead only, never a verified career endpoint.
        reasons = {
            'unmapped': 'Locate official employer site and careers or recruitment contact; verify identity',
            'manual_required': 'Inspect official site or unsupported recruitment portal directly; follow all relevant pages',
            'unsupported': 'Inspect official ATS with manual web review; develop adapter when permitted',
            'failed': 'Retry permitted access or manually inspect official website; do not infer no vacancies',
            'deferred': 'Budget or cooldown prevented listing. Prioritize next run; no vacancy inference',
            'partial': 'Finish missing pages and relevant JD review manually',
            'scheduled_skip': 'Workday scheduled off-day; do not retry or infer no vacancies'
        }
        pending = []
        for r in rows:
            status = audit.get(r['employer_id'], ['unmapped'])[0]
            if status != 'listed':
                pending.append([r['employer_id'], r['employer_name'], r['category'],
                                r['verified_endpoint'], r.get('source_url', ''), status,
                                reasons.get(status, 'Verify official source manually'), now])
        write('manual_queue', 'employer_id employer_name category official_endpoint directory_lead auto_status next_action queue_date', pending)
        stats = Counter(row[6] for row in report)
        summary = dict(day=now, employers=len(rows), statuses=stats, listed_pct=round(stats['listed']*100/len(rows),3), jobs=len(selected), review=len(review), manual_queue=len(pending))
        stats_by_board = Counter(result[0] for result in results.values())
        summary.update(workday_due=workday_due,workday=metrics,older_listed=len(older),change_events=len(changes),unique_board_statuses=dict(stats_by_board), unique_candidates=len(jobs))
        write('board_audit','adapter endpoint status employer_count listings errors',
              [[k[0],k[1],v[0],len(groups[k]),len(v[1]),len(v[2])] for k,v in results.items()])
        Path('out/summary.json').write_text(json.dumps(summary,indent=2))
        print(summary)
    db.close()


if __name__ == '__main__':
    import subprocess
    import sys
    boards.start_budget(39 * 60)
    start = boards.time.monotonic()
    pages = subprocess.Popen([sys.executable, 'inspect_sites.py'])
    try:
        run(datetime.now(TZ).date())
        try:
            code = pages.wait(timeout=max(0,40*60-(boards.time.monotonic()-start)))
        except subprocess.TimeoutExpired:
            code = 'timeout'
        path = Path('out/summary.json')
        summary = json.loads(path.read_text())
        summary['site_checks_exit'] = code
        if code == 0:
            checks = read('out/site_checks.csv')
            summary['site_checks_by_id'] = dict(Counter(r['status'] for r in checks))
            summary['distinct_site_checks'] = len({r['endpoint'] for r in checks})
        path.write_text(json.dumps(summary,indent=2))
        print('Supplemental page checks (excluded from listed):',summary.get('site_checks_by_id',code))
    finally:
        if pages.poll() is None:
            pages.kill()
            pages.wait()
