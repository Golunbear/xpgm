"""One seed of dynamic LLM decisions with actual simulated state, independent of the grid."""
import argparse
from evidence import quotes,pre_sigma,calibration
from signals import Cache,ROOT,EVENT
from market import simulate,situated,SEEDS

def direct_runs(db,sigma,scale):
    records=[]
    for arm in 'ABCD':
        for feedback in [False,True]:
            sim,audit=simulate(SEEDS[0],[sigma]*5,scale,situated(db,arm),feedback,trace=True)
            for d,a in zip(sim,audit):
                records.append(dict(arm=arm,feedback=feedback,**d,signals=a['signals']))
    return records

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--live',action='store_true')
    a.add_argument('--port',type=int,default=12471)
    a.add_argument('--cache',default=ROOT/'inputs/direct.jsonl')
    opts=a.parse_args()
    px=quotes()
    db=Cache(opts.cache,opts.live,opts.port)
    print('direct days',len(direct_runs(db,pre_sigma(px,EVENT['timeline']['policy_public']),
                                       calibration(px)['scale'])), 'calls',len(db.used))
