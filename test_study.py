import json
import tempfile
import unittest
from pathlib import Path

from auction import Order,clear
from market import initial,signals_for,simulate,SEEDS
from signals import Cache,arm_text,ROOT,EVENT
from evidence import pre_sigma,window,quotes,history,reading,keyword
from study import outcomes,distribution

class StudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.q=quotes()

    def test_real_windows_and_future_isolation(self):
        px=self.q
        d='2026-12-07'
        days,r=window(px,d)
        self.assertEqual(days,['2026-12-08','2026-12-09','2026-12-10','2026-12-11','2026-12-14'])
        self.assertAlmostEqual(r[-1],100*(3632.585/3600.621-1))
        altered=[dict(x,close=9999.) if x['date']>d else x for x in px]
        self.assertEqual(pre_sigma(px,d),pre_sigma(altered,d))
        self.assertNotEqual(r,window(altered,d)[1])
        dates=[dt for e in history() for dt in window(px,e['date'])[0]]
        self.assertEqual(len(set(dates)),50)
        self.assertNotIn('2026-12-08',dates)
        self.assertEqual(window(px,'2025-04-08')[0][0],'2025-04-09')

    def test_arms(self):
        a,b,c,d=map(arm_text,'ABCD')
        self.assertFalse(a)
        self.assertTrue(c.startswith(b) and d.startswith(b))
        self.assertEqual(len(c),len(d))
        self.assertNotIn(EVENT['texts']['reported_purchase'],d)
        self.assertTrue(keyword(EVENT['texts']['reported_purchase'])==(True,True))

    def test_shocks_and_trading_priority_are_paired(self):
        f=signals_for('rule','')
        g=lambda p,**_: [(100,88)]*4
        _,a=simulate(117,[.01]*5,1,f,trace=True)
        _,b=simulate(117,[.01]*5,1,g,True,True,True)
        for x,y in zip(a,b):
            self.assertAlmostEqual(x['reference']/x['prev'],y['reference']/y['prev'],places=13)
            shared=set(o['who'] for o in x['orders'])&set(o['who'] for o in y['orders'])
            self.assertEqual(*[[o['who'] for o in z['orders'] if o['who'] in shared] for z in [x,y]])

    def test_replay_ledger(self):
        for m in ['sentiment','rule']:
            for seed in [1,5,99]:
                c,q,_=initial(seed)
                y,a=simulate(seed,[.02]*5,1,signals_for(m,arm_text('D')),True,True,True)
                for t,d in enumerate(a):
                    z=clear(d['prev'],[Order(**o) for o in d['orders']],c,q)
                    self.assertEqual((c,q),(d['end_cash'],d['end_shares']))
                    self.assertEqual(z['fills'],d['fills'])
                    self.assertEqual(y[t]['seen'],None if not t else y[t-1]['poll'])

    def test_feedback_and_institution_not_early(self):
        f=signals_for('sentiment',arm_text('D'))
        for seed in SEEDS[:4]:
            a,b,c=[simulate(seed,[.01]*5,1,f,fb,extra)[0]
                   for fb,extra in [(False,False),(True,False),(True,True)]]
            self.assertEqual(a[0],b[0])
            self.assertEqual(b[:2],c[:2])
            self.assertEqual([d['inst_order'] for d in c],[0,0,60,60,60])
            self.assertEqual(sum(d['inst_fill'] for d in b),0)

    def test_activity_preserves_intent_inputs_day_one(self):
        response=signals_for('rule','')
        a,x=simulate(11700,[.01],.95,response,trace=True)
        b,y=simulate(11700,[.01],.95,response,trace=True,activity=.4)
        self.assertEqual(x[0]['accounts'],y[0]['accounts'])
        self.assertEqual(x[0]['reference'],y[0]['reference'])
        self.assertGreaterEqual(b[0]['volume'],a[0]['volume'])

    def test_outcomes_ignore_first_and_preserve_sign(self):
        def row(y): return dict(buy=y,belief=y,inst_fill=0,cum_return=y/100)
        cases={(a,b,False):[row(1)]+4*[row(10)] for a in 'ABCD' for b in (True,False)}
        cases['D',True,False]=[row(0)]+4*[row(15)]
        cases['D',False,False]=[row(80)]+4*[row(12)]
        self.assertEqual(outcomes(cases)['buy_interaction'],3)
        self.assertEqual(distribution([0]*40),dict(low=0,high=0,mean=0,n=40))

    def test_offline_cache_rejects_missing_and_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test'
            with self.assertRaises(KeyError): Cache(p).ask('missing',{},'test')
            p.write_text(json.dumps(dict(request={},key='bad'))+'\n')
            with self.assertRaises(ValueError): Cache(p)
            with self.assertRaises(ValueError):
                Cache.validate(dict(raw='{"score":101}'),dict(score=dict(minimum=-100,maximum=100)))

    def test_interpolation_and_no_prompt_leakage(self):
        db=Cache(ROOT/'inputs/core.jsonl')
        for m in ['llm','reword']:
            for a in 'ABCD':
                f=signals_for(m,arm_text(a),db)
                for i,(intent,prob) in enumerate(f(60)):
                    self.assertAlmostEqual(intent,f(50)[i][0]*.6+f(75)[i][0]*.4)
                    self.assertAlmostEqual(prob,f(50)[i][1]*.6+f(75)[i][1]*.4)
        for k in db.used:
            text=db.rows[k]['request']['messages'][0]['content']
            self.assertNotIn('2026-',text)
            self.assertNotIn('已主动增持',text)
            self.assertNotIn('3639',text)
            if db.rows[k]['job'].startswith('intent'): self.assertNotIn('prob',text)

if __name__=='__main__':
    unittest.main()
