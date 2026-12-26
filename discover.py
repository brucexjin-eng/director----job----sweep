"""Collect unverified leads separately. Never assign jobs on a name match."""
import json
import re
import sqlite3
from datetime import datetime
from urllib.error import HTTPError

from boards import get
from sweep import TZ, roster, write


def slug(name):
    core = re.sub(r'(?:[, .]+(?:inc|ltd|corp|limited|corporation|llc|ulc)\.?)+$', '', name, flags=re.I)
    return re.sub('[^a-z0-9]', '', core.lower())


def discover(today):
    db = sqlite3.connect('history.sqlite')
    with db:
        db.execute('CREATE TABLE IF NOT EXISTS candidates(id TEXT PRIMARY KEY, day TEXT, status TEXT, name TEXT, endpoint TEXT)')
        known = {x[0]:x[1:] for x in db.execute('SELECT * FROM candidates')}
        remaining = {r['employer_id']:r['employer_name'] for r in roster() if not r['verified_endpoint']}
        queue = sorted(remaining, key=lambda k: known.get(k,('',))[0])
        checked = 0
        for k in queue:
            if checked >= 40:
                break
            if k in known and (known[k][0] == today or known[k][1] == 'needs_review'):
                continue
            token = slug(remaining[k])
            name = endpoint = ''
            status = 'skip_short'
            if len(token) >= 5:
                url = 'https://boards-api.greenhouse.io/v1/boards/' + token
                checked += 1
                try:
                    name = json.loads(get(url))['name']
                    if slug(name) == token:
                        endpoint = url + '/jobs'
                        status = 'needs_review'
                    else:
                        status = 'different_name'
                except HTTPError as e:
                    if e.code in (403,429):
                        break
                    status = 'http_' + str(e.code)
                except (ValueError, OSError, KeyError, TypeError):
                    status = 'lookup_failed'
            db.execute('REPLACE INTO candidates VALUES(?,?,?,?,?)',(k,today,status,name,endpoint))
        write('discovery','employer_id employer_name checked status board_name candidate_endpoint',
              [[k,remaining[k],*rest] for k,*rest in db.execute('SELECT * FROM candidates ORDER BY status,id') if k in remaining])
    db.close()


if __name__ == '__main__':
    discover(datetime.now(TZ).date().isoformat())
