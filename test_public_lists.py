import unittest,json
from public_lists import vacancies,visible,route
import sweep
class ExtraBoards(unittest.TestCase):
    def test_oracle_pages(self):
        url='https://example.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX'
        self.assertEqual(route(url+'/jobs'),('oracle',url))
        def pull(u):
            n=int('offset=1' in u)
            return json.dumps(dict(items=[dict(TotalJobsCount=2,Offset=n,requisitionList=[dict(Id=n,Title='Trader')])]))
        self.assertEqual([j[0] for j in vacancies('oracle',url,pull)],[url+'/job/0',url+'/job/1'])
        with self.assertRaises(ValueError):
            list(vacancies('oracle',url,lambda _:pull('offset=0')))
    def test_bamboo(self):
        with self.assertRaises(ValueError):
            list(vacancies('bamboo','https://example.bamboohr.com/careers',lambda _: '{"meta":{"totalCount":1},"result":[]}'))
    def test_visible(self):
        it=visible('https://jobs.citi.com/',lambda _: '<a href="/job/search/">Search</a><a href="/job/123">Trader</a>')
        self.assertEqual(next(it)[1],'Trader')
        with self.assertRaisesRegex(ValueError,'no verified'):
            next(it)
    def test_sources(self):
        rows=sweep.roster()
        links=sweep.linked_portals(rows)
        if not sweep.Path('additional_boards.csv').exists():self.skipTest('no additional sources')
        ids=set()
        for r in sweep.read('additional_boards.csv'):
            eid=r['employer_id']
            self.assertNotIn(eid,ids)
            ids.add(eid)
            self.assertEqual(links[eid],(r['kind'],r['endpoint']))

    def test_tiles_page_size(self):
        from unittest.mock import patch
        import boards
        def page(x):
            return (f'<div id="tile-search-results-label">Showing {x} to 1 of 2 Jobs</div>'
                    f'<li class="job-tile"><a class="jobTitle-link" href="/job/{x}">Trader</a></li>')
        with patch('boards.get',side_effect=[page(1),page(2)]):
            self.assertEqual(len(list(boards.listings('successfactors','https://example.org/search/',None))),2)
        with patch('boards.get',side_effect=[page(1),page(1)]):
            with self.assertRaises(ValueError):
                list(boards.listings('successfactors','https://example.org/search/',None))
