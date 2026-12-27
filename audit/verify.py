import csv,collections
def indexed(file):
 with open(file,encoding="utf-8-sig",newline="") as f:
  rows=list(csv.DictReader(f))
 d={r["employer_id"]:r for r in rows}
 assert len(d)==len(rows) and all(d), file
 return d
master=indexed("employers_public_v4.csv")
m=indexed("mappings.csv")
a=indexed("audit/all.csv")
e=indexed("audit/exceptions.csv")
assert len(master)==1549 and set(a)==set(master)
assert set(m)=={k for k,r in a.items() if r["endpoint"]}
http=indexed("audit/http.csv")
assert set(http)==set(m)
assert e=={k:r for k,r in a.items() if r["status"] in {"indexed","manual_nav","unresolved","home_only","legacy_home","legacy_failed"} or http[k]["http"]!="200"}
for k,r in a.items():
 assert r["employer_name"]==" ".join(master[k]["employer_name"].split())
 assert r["review_zh"]
 if k in m:
  assert (r["adapter"],r["endpoint"])==(m[k]["adapter"],m[k]["verified_endpoint"])
  assert r["endpoint"].startswith(("https://","http://"))
 if r["status"]=="group":assert a[r["evidence"]]["endpoint"]==r["endpoint"]
print(len(a),len(m),len(e),collections.Counter(r["status"] for r in a.values()))
sources=indexed('audit/sources.csv')
assert set(sources)=={k for k,r in a.items() if r['status']=='indexed'}
for k,r in sources.items():
 assert r['source'].startswith('https://') and r['screening_url']==m[k]['verified_endpoint']
 assert r['employer_name']==a[k]['employer_name']
 assert m[k]['adapter']=='manual'

q=indexed('audit/review859.csv')
assert len(q)==859 and set(q)<=set(a)
for k,r in q.items():
 assert (r['employer_name'],r['review_status'],r['screening_url'],r['review'])==(a[k]['employer_name'],a[k]['status'],a[k]['endpoint'],a[k]['review_zh'])
 assert r['http']==http.get(k,{}).get('http','')
for k,r in http.items():
 assert r['url']==a[k]['endpoint'] and r['http'] and r['http']!='unchecked'
for k,r in indexed('audit/retired.csv').items():
 assert a[k]['endpoint']!=r['screening_url']
print('859',collections.Counter(r['review_status'] for r in q.values()))
print('HTTP',collections.Counter(r['http'] for r in http.values()))
