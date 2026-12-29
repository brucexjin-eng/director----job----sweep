import os
import tempfile
import unittest
from unittest.mock import patch
from datetime import date
from urllib.error import HTTPError

import boards
import sweep


class Tests(unittest.TestCase):
    def test_roster(self):
        rows = sweep.roster()
        self.assertEqual(len({r['employer_id'] for r in rows}),1549)
        self.assertEqual([r['employer_id'] for r in rows],
                         [r['employer_id'] for r in sweep.read('employers_public_v4.csv')])

    def test_region(self):
        for v in ['Toronto, ON', 'Canada - Remote','Whitby','Remote, Ontario']:
            self.assertTrue(sweep.target(v))
        for v in ['Vancouver, Canada', 'Remote US','Remote, CA','Montreal']:
            self.assertFalse(sweep.target(v))

    def test_authority(self):
        for v in ['Execute trades','Recommend pricing decisions','Support investment committee decisions']:
            self.assertTrue(sweep.evidence('Treasury',v))
        for v in ['Prepare reports','Support treasury systems','Attend trading seminars']:
            self.assertFalse(sweep.evidence('Treasury',v))
        self.assertFalse(sweep.evidence('IT','Lead systems migration'))

    @patch('boards.time.sleep')
    @patch('boards.urlopen')
    def test_retry(self, fetch, sleep):
        fetch.side_effect = HTTPError('https://example.org',503,'busy',{},None)
        with self.assertRaises(HTTPError):
            boards.get('https://example.org')
        self.assertEqual(fetch.call_count,3)

    @patch('boards.get')
    def test_pages(self, get):
        get.side_effect = [f'<span class="paginationLabel">Results {n} – {n} of 2</span>'
                           f'<tr class="data-row"><a class="jobTitle-link" href="/{n}">Trader</a></tr>'
                           for n in [1,2]]
        self.assertEqual(len(list(boards.listings('successfactors','https://example.org/'))),2)
        self.assertIn('startrow=1',get.call_args.args[0])

    @patch('boards.listings')
    def test_probe_limit(self, listings):
        def records():
            for i in range(101):
                yield str(i),'Trader','Toronto','Execute trades','2025-01-01'
        listings.side_effect=lambda *args:records()
        key=('lever','https://example.org')
        state,items,_=sweep.scan(key)[1]
        self.assertEqual((state,len(items)),('partial',100))
        self.assertEqual(len(sweep.scan(key,date(2025,1,30))[1][1]),101)
        self.assertFalse(sweep.in_window('2025-01-31',date(2025,1,30)))

    @patch('sweep.scan')
    def test_snapshot(self, scan):
        original = os.getcwd()
        rows = sweep.roster()
        for i,r in enumerate(rows):
            r.update(adapter='lever',verified_endpoint='https://example.org' if i<2 else '')
        scan.side_effect = lambda k,*args:(k,('listed',{'https://example.org/a':['Trader','Toronto','','Execute trades'],
                                                'https://example.org/b':['Trader','Toronto','2025-01-01','Execute trades']},[]))
        with tempfile.TemporaryDirectory() as tmp, patch('sweep.roster',return_value=rows):
            try:
                os.chdir(tmp)
                for d,n in [(1,1),(30,1),(31,0)]:
                    sweep.run(date(2025,1,d))
                    self.assertEqual(len(sweep.read('out/jobs.csv')),n)
                    self.assertEqual(len(sweep.read('out/coverage.csv')),1549)
                    self.assertEqual(len(sweep.read('out/older_listed.csv')),0)
                    self.assertEqual(len(sweep.read('out/changes.csv')),1 if d==1 else 0)
                self.assertEqual(scan.call_count,3)
                for d,state,size in [(1,'failed',0),(2,'partial',0),(3,'listed',2),(4,'listed',0)]:
                    scan.side_effect=lambda k,*args:(k,(state,{},[]))
                    sweep.run(date(2025,2,d))
                    self.assertEqual(len(sweep.read('out/changes.csv')),size)
            finally:
                os.chdir(original)

    @patch('boards.get')
    def test_workday(self, get):
        get.side_effect = ['{"total":2,"jobPostings":[{"externalPath":"/job/a","title":"Trader","locationsText":"Toronto"}]}',
                           '{"jobPostings":[{"externalPath":"/job/b","title":"Trader"}]}']
        jobs = list(boards.workday('https://td.wd3.myworkdayjobs.com/TD_Bank_Careers'))
        self.assertEqual(len(jobs),2)
        self.assertEqual(jobs[1][2],"")
        self.assertEqual(get.call_args.args[1]['offset'],1)

    def test_strict(self):
        self.assertTrue(sweep.qualified('Trader','Executing trading strategies'))
        self.assertFalse(sweep.qualified('Developer','Lead trading technology initiatives'))
        self.assertTrue(sweep.qualified('FP&A','Support executive decisions on funding'))

    def test_discovery(self):
        from discover import slug
        self.assertEqual(slug('Shakepay Inc.'),'shakepay')

    @patch('boards._rate_events',0)
    @patch('boards._next_allowed',0)
    @patch('boards._blocked',set())
    @patch('boards.time.sleep')
    @patch('boards.urlopen')
    def test_throttle(self, fetch, sleep):
        fetch.side_effect = HTTPError('https://example.org',429,'busy',{'Retry-After':'10'},None)
        with self.assertRaises(HTTPError):
            boards.get('https://td.wd3.myworkdayjobs.com/jobs')
        with self.assertRaises(RuntimeError):
            boards.get('https://td.wd3.myworkdayjobs.com/jobs')
        self.assertEqual(fetch.call_count,1)
        self.assertGreater(boards._next_allowed, boards.time.monotonic()+55)
        boards.pace_workday()
        self.assertGreater(sleep.call_args.args[0],55)

        with patch('boards.request', return_value='ok') as request:
            self.assertEqual(boards.get('https://bmo.wd3.myworkdayjobs.com/jobs'), 'ok')
            request.assert_called_once()

    def test_routes(self):
        base = 'https://tcenergy.wd3.myworkdayjobs.com'
        self.assertEqual(boards.board('manual',base+'/en-US/Jobs?filter=x'), ('workday',base+'/Jobs'))
        for u in (base+'/Jobs/job/1','https://example.org/Jobs'):
            self.assertEqual(boards.board('manual',u),('manual',u))
        self.assertEqual(boards.board('manual','https://job-boards.greenhouse.io/pine'),
                         ('greenhouse_json','https://boards-api.greenhouse.io/v1/boards/pine/jobs'))

    @patch('boards.get', return_value='{"total":0,"jobPostings":[{"externalPath":"/job/a","title":"Trader","locationsText":"Toronto"}]}')
    def test_bad_total(self, get):
        with self.assertRaises(ValueError):
            list(boards.workday('https://td.wd3.myworkdayjobs.com/Jobs'))

    @patch('boards.get')
    def test_workday_unknown_country_filter(self, get):
        url = 'https://example.wd1.myworkdayjobs.com/Jobs'
        for first in (HTTPError(url,400,'invalid filter',{},None), '{"total":0,"jobPostings":[]}'):
            get.reset_mock()
            get.side_effect = [first,'{"total":0,"jobPostings":[]}']
            self.assertEqual(list(boards.workday(url)),[])
            self.assertEqual(get.call_count,2)
            self.assertEqual(get.call_args.args[1]['appliedFacets'],{})
        get.side_effect = HTTPError(url,429,'busy',{},None)
        with self.assertRaises(HTTPError):
            list(boards.workday(url))
