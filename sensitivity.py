"""Exploratory quantity diagnostic added AFTER seeing the baseline miss."""
from statistics import fmean,stdev
from evidence import holdout,stats,returns
from market import simulate,signals_for,SEEDS
from signals import arm_text

def investigate(px,scale,prior,db,sigma):
    train=[r for r in px if r['date']<'2025-01-01']
    target=stats(returns(train),[r['volume'] for r in train[1:]])['vol_corr']
    sigmas=[stdev(returns(train))]*(len(train)-1)
    grid=[]
    f=signals_for('rule','')
    for a in [0,.1,.2,.4,.8,1.6]:
        vals=[]
        for seed in range(100,105):
            sim,_=simulate(seed,sigmas,scale,f,activity=a)
            vals.append(stats([r['ret'] for r in sim],[r['volume'] for r in sim])['vol_corr'])
        grid.append(dict(activity=a,corr=fmean(vals)))
    best=min(grid,key=lambda r:abs(r['corr']-target))['activity']
    trial=holdout(px,scale,best) if best else prior
    contrast={}
    for method in ['llm','reword']:
        funcs={a:signals_for(method,arm_text(a),db) for a in 'CD'}
        vals=[]
        for seed in SEEDS:
            y={}
            for arm in 'CD':
                for flag in (False,True):
                    path,_=simulate(seed,[sigma]*5,scale,funcs[arm],flag,activity=best)
                    y[arm,flag]=fmean(r['buy'] for r in path[1:])
            vals.append((y['D',True]-y['C',True])-(y['D',False]-y['C',False]))
        contrast[method]=fmean(vals)
    return dict(exploratory=True,train_target=target,grid=grid,best=best,comparison=trial,
                buy_interaction=contrast)
