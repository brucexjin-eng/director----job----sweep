import unittest,json
from unittest.mock import patch
import manual_review as m

class Review(unittest.TestCase):
    def test_sample(self):
        jobs=[['Trader','https://example.org/job/'+str(i)] for i in range(110)]
        row=['now','','job_links','','','','',110,json.dumps(jobs),'']
        with patch.object(m,'check',return_value=row),patch.object(m,'get',return_value=('https://example.org','<main>Toronto</main>')) as get:
            cache={}
            result=m.inspect('https://example.org',True,cache)
            self.assertEqual(get.call_count,100)
            self.assertEqual(result[4],'[]')
            self.assertEqual(len(cache),1)
    def test_groups(self):
        rows=[dict(employer_id=str(i),employer_name='Name',adapter='manual',verified_endpoint='https://example.org') for i in range(3)]
        with patch.object(m,'roster',return_value=rows),patch.object(m,'linked_portals',return_value={'0':('oracle','https://example.org')}):
            self.assertEqual(len(m.groups()['https://example.org']),2)
