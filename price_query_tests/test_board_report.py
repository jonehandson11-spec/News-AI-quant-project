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

    def issuer_state(self):
        x=dict(asset="XOM",contract="XOM",t="2026-12-01T14:30:00Z",target="2026-12-01T15:30:00Z",
               actual=1.,price=-1.,rule=0.,full=.5,ridge_price=1.,ridge_rule=2.,ridge_full=0.,n=2)
        at="2026-12-01T17:00:00Z"
        arms=[dict(asset=x["asset"],contract=x["contract"],t=x["t"],target=x["target"],actual=1.,
                   version="test",study="issuer_gvs04",mask="sina",issued="2026-12-01T14:20:00Z",
                   cutoff="2026-12-01T14:15:00Z",known=at,arm=a,pooled_xgb=p,shared_heads=r)
              for a,p,r in (("price",-1.,1.),("rule",0.,2.),("news",.5,0.))]
        meta=dict(version="test",checked=at,backtestAt=at,model="reader",nWalk=2,hits=1,
                  scored=2,eligible=3,missing=1,unscored=1,noMatches=1,settled=3,newsSettled=1,
                  pending=3,newsPending=1,quarantined=0)
        coverage={"XOM":dict(candidate=2,noMatches=0,unscored=1,hits=1,nWalk=1),
                  "BP":dict(candidate=1,noMatches=1,unscored=0,hits=0,nWalk=1)}
        replay=dict(at=at,version="test",walk=[x,dict(x,asset="BP",contract="BP",n=0,actual=0.)],
                    coverage=dict(byAsset=coverage))
        return dict(current=dict(issuer=meta,gvs=dict(meta,lastIssue=None),checked=at,version="old",
                                 sources=[],backtestAt=at,nAssets=2),sources=[],replay=replay,
                    gvs_replay=dict(walk=[]),gvs_settled=[],gvs_news=[],issuer_replay=replay,
                    issuer_settled=arms,issuer_news=[dict(history=True,review=dict(actual=0.,decision="neutral",evidence="private"))])

    def test_company_metrics_same_sample_and_no_text(self):
        state=self.issuer_state()
        report=br.render(state)
        self.assertIn("有新闻 · XGBoost | 1/1 | 2.00000 / 1.00000 / 0.50000 | +75.00% | +50.00%",report)
        self.assertIn("已结前向 · Ridge | 1/1 | 0.00000 / 1.00000 / 1.00000 | — | +0.00%",report)
        self.assertIn("全部回放 · XGBoost | 2/1",report)
        self.assertIn("BP | 1/1 | 1 | 1 | 0 | 0 | 1/1 | 0/0 | — | 0/0",report)
        self.assertIn("有实际数值 1 份",report)
        self.assertIn("原版公司规则对照",report)
        self.assertNotIn("private",report)
        del state["current"]["issuer"]
        self.assertNotIn("公司 GVS 04",br.render(state))

    def test_company_day_sensitivity(self):
        x=dict(actual=0.,rule=1.,full=0.5,ridge_rule=2.,ridge_full=2.,t="2026-12-01T10:00:00Z")
        y=dict(x,t="2026-12-02T10:00:00Z",full=1.5)
        self.assertIn("不足两个",br.leave_one_day([x]))
        text=br.leave_one_day([x,x,y])
        self.assertIn("最低 -50.00%（去掉 2026-12-01）",text)
        self.assertIn("最高 +50.00%（去掉 2026-12-02）",text)
        self.assertIn("Ridge 最低 +0.00%",text)

    def test_company_no_mixed_or_missing_controls(self):
        state=self.issuer_state()
        p,r,n=state["issuer_settled"]
        for rows in ([p,n],[r,n],[p,r],[p,dict(r,mask="bbc"),n],[p,r,dict(n,issued="2026-12-01T14:21:00Z")]):
            self.assertEqual(br.matched(rows,issuer=True),[])
        for bad in (dict(r,actual=2.),dict(r,study="cloud"),dict(r,issued=p["t"])):
            with self.assertRaises(ValueError):
                br.matched([p,bad,n],issuer=True)
        state["issuer_settled"]=[]
        state["issuer_replay"]["walk"].pop(0)
        state["current"]["issuer"].update(nWalk=1,hits=0,settled=0,newsSettled=0)
        report=br.render(state)
        self.assertIn("不能判断新闻增益",report)
        self.assertIn("暂无三组可比的公司前向结果",report)

    def test_company_cold_start_and_future_settlement(self):
        state=self.issuer_state()
        state["issuer_replay"]["coverage"]["byAsset"]["EQNR"]=dict(
            candidate=5,noMatches=0,unscored=0,hits=0,nWalk=0,cold=5)
        self.assertIn("训练不足排除 5 个",br.render(state))
        state["issuer_settled"][0]["known"]="2026-12-01T18:00:00Z"
        with self.assertRaises(ValueError):
            br.render(state)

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
