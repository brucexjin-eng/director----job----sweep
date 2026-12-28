import json
import unittest
from unittest.mock import patch
import inspect_sites as sites
import boards

class SiteTests(unittest.TestCase):
    def test_page(self):
        x=sites.parse('https://example.org/','<a href="/job/127">Trader</a><iframe src="https://a.wd1.myworkdayjobs.com/Jobs"></iframe>')
        self.assertEqual(x[0],'job_links')
        self.assertIn('workday',x[2])
        self.assertIn('https://example.org/job/127',x[6])
        self.assertEqual(sites.parse('https://example.org','<div>careers</div>')[0],'page_only')
        with self.assertRaises(ValueError):
            sites.parse('https://example.org','<title>Access denied</title>')

    @patch('boards.get')
    def test_workable(self,get):
        key=boards.board('manual','https://apply.workable.com/edc/?lng=en')
        self.assertEqual(key[0],'workable')
        j=dict(shortcode='a',url='https://example.org',title='Trader',city='Ottawa',locations=[dict(city='Toronto')],description='<p>test</p>')
        get.return_value=json.dumps(dict(jobs=[j]))
        self.assertIn('Toronto',list(boards.listings(*key))[0][2])
        get.return_value=json.dumps(dict(jobs=[j,dict(j,city='Vaughan')]))
        rows=list(boards.listings(*key))
        self.assertEqual(len(rows),1)
        self.assertIn('Vaughan',rows[0][2])

    @patch('boards.get')
    def test_smart(self,get):
        key=boards.board('manual','https://careers.smartrecruiters.com/Test')
        self.assertEqual(key[0],'smartrecruiters')
        detail=dict(location=dict(city='Toronto'),jobAd=dict(sections=dict(jobDescription=dict(text='test'))),postingUrl='https://example.org')
        page=dict(totalFound=2,offset=0,content=[dict(id='1',name='Trader')])
        get.side_effect=map(json.dumps,[page,detail,dict(page,offset=1,content=[])])
        it=boards.listings(*key)
        self.assertEqual(next(it)[3],'test')
        with self.assertRaises(ValueError):
            next(it)

    def test_deadline(self):
        import sweep
        flag=sweep.deadline_warning('Application Deadline: January 6th, 2026','2026-12-16','2026-12-27')
        self.assertIn('before posting',flag)
        self.assertFalse(sweep.qualified('Trader',flag+'Executing trades'))
        self.assertFalse(sweep.deadline_warning('Application Deadline: January 12th, 2027','2026-12-15','2026-12-27'))

    def test_check_queue(self):
        from sweep import roster
        from unittest.mock import patch
        import os,tempfile
        from pathlib import Path
        original=os.getcwd()
        with tempfile.TemporaryDirectory() as tmp:
            try:
                os.chdir(tmp)
                Path('audit').mkdir()
                Path('audit/all.csv').write_text('employer_id,status,website\n2,home_only,https://b.org/\n')
                rows=[dict(employer_id=str(i),employer_name='Name',adapter=k,verified_endpoint=u)
                      for i,k,u in [(1,'manual','https://a.org/'),(2,'',''),(3,'manual','https://a.org/'),(4,'','')]]
                with patch('sweep.roster',return_value=rows),patch('inspect_sites.check',return_value=[]) as check:
                    sites.run()
                    self.assertEqual(check.call_count,2)
                    self.assertIn('homepage',Path('out/site_checks.csv').read_text())
            finally:
                os.chdir(original)

    def test_portal_source_change(self):
        import sweep
        rows=sweep.roster()
        links=sweep.linked_portals(rows)
        if not links:
            self.skipTest('No supplemental portals')
        row=next(r for r in rows if r['employer_id'] in links)
        row['verified_endpoint']='https://example.org/new'
        self.assertNotIn(row['employer_id'],sweep.linked_portals(rows))

    @patch('boards.get')
    def test_smart_location(self,get):
        get.return_value=json.dumps(dict(offset=0,totalFound=1,content=[
            dict(id='2',name='Trader',location=dict(city='London',fullLocation='London UK'))]))
        jobs=list(boards.listings('smartrecruiters','https://example.org',lambda loc: 'Toronto' in loc))
        self.assertEqual(len(jobs),1)
        self.assertEqual(get.call_count,1)

    @patch('boards.get')
    def test_category_pages(self,get):
        base='https://example.org/go/View-All/100/'
        pages=[f'<span class="paginationLabel">Results {n} – {n} of 2</span>'
               f'<tr class="data-row"><a class="jobTitle-link" href="/{n}">Trader</a></tr>'
               for n in (1,2)]
        nav='<div class="pagination"><a href="/go/View-All/100/1/?sort=desc">2</a></div>'
        get.side_effect=[pages[0]+nav,pages[1]]
        self.assertEqual(len(list(boards.listings('successfactors',base))),2)
        self.assertEqual(get.call_args.args[0],base+'1/?sort=desc')
        get.side_effect=[pages[0]+nav.replace('href="/','href="https://elsewhere.example/')]
        with self.assertRaisesRegex(ValueError,'missing next'):
            list(boards.listings('successfactors',base))

    def test_deferral_is_not_network_failure(self):
        import sweep
        key=('workday','https://example.wd1.myworkdayjobs.com/Jobs')
        with patch('boards.listings',side_effect=TimeoutError('Workday cooldown exceeds remaining run budget')):
            self.assertEqual(sweep.scan(key)[1][0],'deferred')
        with patch('boards.listings',side_effect=TimeoutError('socket timed out')):
            self.assertEqual(sweep.scan(key)[1][0],'failed')
        def interrupted(*args):
            yield 'https://example.org/job','Trader','London UK',None,''
            raise TimeoutError('Run budget exhausted; retain for retry')
        with patch('boards.listings',interrupted):
            self.assertEqual(sweep.scan(key)[1][0],'partial')

    @patch('boards._consecutive_limits',0)
    @patch('boards._next_allowed',0)
    @patch('boards._blocked',set())
    @patch('boards._rate_events',0)
    @patch('boards.time.sleep')
    @patch('boards.urlopen')
    def test_workday_pause(self,fetch,sleep):
        import sweep
        from urllib.error import HTTPError
        fetch.side_effect=HTTPError('https://example.org',429,'busy',{'Retry-After':'180'},None)
        keys=[('workday',f'https://org{i}.wd1.myworkdayjobs.com/Jobs') for i in range(8)]
        states=sweep.workday_batch(keys)
        self.assertEqual(fetch.call_count,2)
        self.assertEqual(sum(v[0]=='deferred' for v in states.values()),6)
        self.assertGreaterEqual(boards.workday_metrics()['retry_after_seconds'],179)

    @patch('boards.get')
    def test_workday_first_page_once(self,get):
        import sweep
        get.return_value='{"total":1,"jobPostings":[{"externalPath":"/job/a","title":"Trader","locationsText":"London UK"}]}'
        keys=[('workday',f'https://org{i}.wd1.myworkdayjobs.com/Jobs') for i in range(4)]
        self.assertTrue(all(v[0]=='listed' for v in sweep.workday_batch(keys).values()))
        self.assertEqual(get.call_count,4)

    def test_entry_review(self):
        from pathlib import Path
        import sweep
        if not Path('entry_review.csv').exists():
            self.skipTest('Review file not installed')
        records=sweep.read('entry_review.csv')
        self.assertEqual(len(records),639)
        self.assertEqual(len({r['employer_id'] for r in records}),639)
        ids={r['employer_id'] for r in sweep.roster()}
        for r in records:
            self.assertIn(r['employer_id'],ids)
            self.assertEqual(r['url'].startswith('https://'),r['status'] in ('career_page','website_lead'))

    @patch('inspect_sites.urlopen')
    def test_compressed_site(self,opener):
        import gzip
        response=opener.return_value.__enter__.return_value
        response.read.return_value=gzip.compress(b'Careers'*100)
        self.assertEqual(sites.read('https://example.org',900)[1],'Careers'*100)
        with self.assertRaises(ValueError):
            sites.read('https://example.org',50)

    def test_supplement(self):
        from workday_review import pending
        import sweep
        rows=sweep.roster()
        groups=pending(rows,[])
        key=next(k for k,v in groups.items() if len(v)>1)
        prior=[dict(status='listed',effective_adapter='workday',effective_endpoint=key[1])]
        self.assertNotIn(key,pending(rows,prior))
        prior[0]['status']='partial'
        self.assertEqual(groups,pending(rows,prior))

    def test_large_boards_rotate(self):
        import sweep
        data=[(2,'A'),(15,'B'),(19,'C'),(900,'D'),(1200,'E')]
        self.assertEqual(sweep.detail_order(data,0)[2][1],'D')
        self.assertEqual(sweep.detail_order(data,1)[2][1],'E')
        self.assertCountEqual(sweep.detail_order(data,1),data)
