"""Merge verified public routes without replacing existing mappings."""
import csv, sys, re, shutil
from pathlib import Path
from urllib.parse import urlsplit

def read(path):
    with open(path, newline='', encoding='utf-8-sig') as f:
        return list(csv.DictReader(f))
def write(path, fields, rows):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)

def main(root):
    root=Path(root)
    employers=read('employers_public_v4.csv')
    ids={r['employer_id'] for r in employers}
    if len(employers)!=1549 or len(ids)!=1549: raise ValueError('roster mismatch')
    base=read('mappings.csv')
    byid={r['employer_id']:r for r in base}
    if len(byid)!=len(base) or not set(byid)<=ids: raise ValueError('invalid existing registry')
    original={r['employer_id'] for r in employers if r['verified_endpoint']}
    audit=read(root/'bootstrap_audit.csv')
    audit_map={r['employer_id']:r for r in audit}
    if len(audit)!=1549 or set(audit_map)!=ids: raise ValueError('audit mismatch')
    added=0
    for row in read(root/'bootstrap_mappings.csv'):
        k=row['employer_id']; a=audit_map[k]
        if k in original or k in byid: continue
        if a['status'] not in ('official_career_link','official_homepage_manual') or a['endpoint']!=row['verified_endpoint'] or a['adapter']!=row['adapter'] or not a['source'] or not a['directory_website']:
            raise ValueError('route lacks source evidence')
        p=urlsplit(row['verified_endpoint'])
        if p.scheme not in ('https','http') or not p.hostname or p.username or p.password or any(c in row['verified_endpoint'] for c in ('\n','\r')):
            raise ValueError('invalid URL')
        if row['adapter'] not in ('manual','greenhouse_html','lever','workday'): raise ValueError('invalid adapter')
        byid[k]=row; added+=1
    write('mappings.csv',['employer_id','adapter','verified_endpoint'],list(byid.values()))
    dest=Path('registry_audit'); dest.mkdir(exist_ok=True)
    for n in ('bootstrap_audit.csv','source_audit.csv','summary.json'):
        shutil.copyfile(root/n,dest/n)
    print(f'Added {added} new paths. Total mapped or initial paths: {len(original|set(byid))}/{len(ids)}.')
if __name__=='__main__': main(sys.argv[1])
