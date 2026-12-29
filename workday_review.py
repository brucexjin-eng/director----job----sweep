"""Supplement an incomplete daily scan in an authorized, no-cost environment.

Run after the primary job finishes and its cooldown has expired. Pass an
optional coverage.csv to omit listed boards. Avoid concurrent scans.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import boards
from sweep import TZ, linked_portals, read, roster, workday_batch, write


def pending(rows, prior):
    linked = linked_portals(rows)
    groups = defaultdict(list)
    complete = {r['effective_endpoint'] for r in prior
                if r['status']=='listed' and r['effective_adapter']=='workday'}
    for r in rows:
        key = linked.get(r['employer_id'],boards.board(r['adapter'],r['verified_endpoint']))
        if key[0]=='workday' and key[1] not in complete:
            groups[key].append(r['employer_id'])
    return groups


def run(coverage=None,minutes=39):
    today = datetime.now(TZ).date().isoformat()
    prior = read(coverage) if coverage else []
    if coverage:
        import json
        summary = json.loads(Path(coverage).with_name('summary.json').read_text())
        if summary['day']!=today or len({r['employer_id'] for r in prior})!=1549:
            raise ValueError('Expected today’s complete coverage audit')
    groups = pending(roster(),prior)
    Path('out').mkdir(exist_ok=True)
    boards.start_budget(minutes*60)
    print(today,len(groups),sum(map(len,groups.values())),flush=True)
    results = workday_batch(sorted(groups),rotation=datetime.now(TZ).date().toordinal(),today=datetime.now(TZ).date())
    audit, matches = [], []
    for key,(state,items,errors) in results.items():
        for eid in groups[key]:
            audit.append([today,eid,key[1],state,len(items),' | '.join(errors[:2])])
        for link,item in items.items():
            if item:
                matches.append([today,' | '.join(groups[key]),link,*item])
    write('workday_coverage','day employer_id endpoint state listings error',audit)
    write('workday_candidates','day ids link title location posted evidence',matches)
    print(boards.workday_metrics(),Counter(a[3] for a in audit),len(matches),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--coverage')
    parser.add_argument('--minutes',type=int,choices=range(1,40),default=39)
    args=parser.parse_args()
    run(args.coverage,args.minutes)
