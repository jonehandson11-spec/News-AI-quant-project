"""Report boundaries and slim encrypted relay."""
import tempfile
from importlib.util import find_spec
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts import board_report as br


class Reports(unittest.TestCase):
    def test_compare_on_common_hours_only(self):
        r=dict(asset='WTI',contract='CL',t='t1',target='t2',session='d',price=-1.,full=2.,actual=1.)
        s=dict(r,t='t2',target='t3',price=0.,full=1.,actual=0.)
        self.assertEqual(br.metrics([r,s]),(2,1,1.,1.,1,0,1))
        self.assertIsNone(br.metrics([]))
        self.assertIn("—",br.line("WTI",[s]))
        with self.assertRaises(ValueError):
            br.metrics([r,r])

    def test_no_mixed_or_retroactive_result(self):
        p=dict(asset='WTI',contract='CL',t='3',target='4',cutoff='1',issued='2',known='5',
               study='s',version='a',arm='price',mask='bbc',actual=1.,pooled_xgb=-1.)
        n=dict(p,arm='news',pooled_xgb=.5)
        self.assertEqual(br.matched([p]),[])
        for bad in (dict(n,version='b'),dict(n,mask='sina'),dict(n,contract='other')):
            self.assertEqual(br.matched([p,bad]),[])
        self.assertEqual(br.matched([p,n])[0]['full'],.5)
        for bad in (dict(n,actual=2.),dict(n,issued='3')):
            with self.assertRaises(ValueError):
                br.matched([p,bad])

    @unittest.skipUnless(find_spec('requests') and find_spec('bs4'), "crawler dependencies")
    def test_review_only_packet(self):
        from scripts import cloud_relay as relay
        with tempfile.TemporaryDirectory() as tmp, patch.object(relay,'seal',return_value=b'opaque') as seal:
            root=Path(tmp)
            for total,selection in [(3,[]),(1,[('live',{'id':1})])]:
                entry=dict(n=total,sha256='x')
                relay.review_batch(root,entry,selection)
                self.assertEqual(entry.get('review_sha256'),'x' if selection else None)
                seal.assert_not_called()
            b=dict(n=3,sha256='x')
            relay.review_batch(root,b,[('live',{'id':1}),('history',{'id':3})])
            seal.assert_called_once_with(dict(version=2,live=[{'id':1}],history=[{'id':3}]))
            self.assertEqual((root/(b['review_sha256']+'.bin')).read_bytes(),b'opaque')
            self.assertEqual(b['review_n'],2)
            self.assertNotIn('id',b)
