"""Data, temporal splits and comparisons with observed prices."""
import csv
import json
import math
import re
import statistics as st
from pathlib import Path
from signals import ROOT, EVENT, Cache, read_case, arm_text
from market import SEEDS, simulate, signals_for
from data import fetch

mean=st.fmean
def quotes():
    blob=(ROOT/'data/source_rows.json').read_bytes()
    raw,report=fetch.build(json.loads(blob))
    if (fetch.sha(blob)!=report['sha256']['source_rows.json']
        or (ROOT/'data/daily.csv').read_bytes()!=raw
        or json.loads((ROOT/'data/validation.json').read_text())!=report):
        raise ValueError('行情核验失败')
    return [dict(date=r['date'],close=float(r['close']),volume=int(r['volume']))
            for r in csv.DictReader(raw.decode().splitlines())]

def returns(px):
    return [b['close']/a['close']-1 for a,b in zip(px,px[1:])]

def pre_sigma(px,date):
    past=[row for row in px if row['date']<=date][-61:]
    if len(past)<21: raise ValueError('事前行情不足')
    return st.stdev(returns(past))

def window(px,date):
    i=next(i for i,x in enumerate(px) if x['date']>date)
    obs=px[i:i+5]
    if len(obs)!=5 or not i: raise ValueError('缺少五日窗口或基期')
    return [d['date'] for d in obs],[100*(d['close']/px[i-1]['close']-1) for d in obs]

def corr(x,y):
    ax,ay=mean(x),mean(y)
    den=math.sqrt(sum((i-ax)**2 for i in x)*sum((j-ay)**2 for j in y))
    if len(x)!=len(y) or den==0: raise ValueError('相关系数无定义')
    return sum((i-ax)*(j-ay) for i,j in zip(x,y))/den

def stats(r,v):
    a=list(map(abs,r))
    vol=st.stdev(r)
    return dict(vol=100*vol,ac1=corr(r[:-1],r[1:]),abs_ac1=corr(a[:-1],a[1:]),
                tail=mean(x>2*vol for x in a)*100,vol_corr=corr(a,v))

def calibration(px):
    train=[d for d in px if d['date']<'2025-01-01']
    target=st.stdev(returns(train))
    grid=[]
    for scale in [.65,.75,.85,.95,1.05,1.15]:
        sims=[simulate(seed,[target]*(len(train)-1),scale,signals_for('rule',''))[0]
              for seed in range(100,105)]
        vol=mean(st.stdev(d['ret'] for d in s) for s in sims)
        grid.append(dict(scale=scale,vol=vol*100))
    best=min(grid,key=lambda x:abs(x['vol']-target*100))
    return dict(n=len(train),target=target*100,grid=grid,scale=best['scale'])

def holdout(px,scale,activity=0.):
    split=next(i for i,d in enumerate(px) if d['date']>='2025-01-01')
    # Conditional volatility updated nightly. Never include the current session.
    sigmas=[pre_sigma(px,px[i-1]['date']) for i in range(split,len(px))]
    ref=stats(returns(px[split-1:]),[x['volume'] for x in px[split:]])
    sample=[]
    for seed in SEEDS:
        sim,_=simulate(seed,sigmas,scale,signals_for('rule',''),activity=activity)
        sample.append(stats([d['ret'] for d in sim],[d['volume'] for d in sim]))
    avg={k:mean(d[k] for d in sample) for k in ref}
    checks={'vol':.75<=avg['vol']/ref['vol']<=1.25,
            **{k:abs(avg[k]-ref[k])<=.15 for k in ('ac1','abs_ac1')}}
    return dict(n=len(sigmas),real=ref,sim=avg,checks=checks,
                passed=all(checks.values()),by_seed=sample)

def history():
    return json.loads((ROOT/'inputs/history.json').read_text())

def keyword(text):
    # Transparent, fixed regex baseline. Searches complete statements, not sentiment.
    return (bool(re.search(r'已.{0,8}(增持|增加.{0,4}股票持仓)',text)),
            bool(re.search(r'(继续|今后|拟|近期还将).{0,24}增持',text)))

def reading(cache,hcache):
    examples=[]
    for i,c in enumerate(EVENT['reading_test']['cases']):
        t=''.join(EVENT['texts'][k] for k in c['input'])
        examples.append((cache,'card',str(i+1),t,(c['completed']=='有明确披露',c['planned']=='有明确披露')))
    for e in history():
        split='repeat' if e['date']=='2025-04-08' else 'other'
        examples.append((hcache,split,e['date'],e['text'],(e['completed'],e['planned'])))
    rows=[]
    for db,group,case,t,y in examples:
        preds={'regex':keyword(t)}
        for v,name in enumerate(['llm','reword']):
            a=read_case(db,t,v)
            preds[name]=tuple(a[q]=='有明确披露' for q in ('completed','planned'))
        for name,p in preds.items():
            rows.append(dict(group=group,case=case,method=name,completed=y[0],planned=y[1],
                             got_completed=p[0],got_planned=p[1],correct=sum(a==b for a,b in zip(y,p))))
    return rows

def event_replay(px,scale,hcache):
    out=[]
    for event in history():
        date=event['date']
        sigma=pre_sigma(px,date)
        is_test=date>='2025-01-01'
        days,actual=window(px,date)
        for method in ['zero','rule','sentiment','llm']:
            if method=='zero':
                path=[0.]*5
            else:
                f=signals_for(method,event['text'],hcache,history=True)
                # For 2024 development diagnostics use a constant, never a future fit.
                sims=[simulate(k,[sigma]*5,scale if is_test else 1.0,f)[0] for k in SEEDS]
                path=[100*mean(s[i]['cum_return'] for s in sims) for i in range(5)]
            err=[abs(x-y) for x,y in zip(path,actual)]
            out.append(dict(date=date,first=days[0],last=days[-1],test=is_test,method=method,
                            sigma_pct=sigma*100,real5=actual[-1],sim5=path[-1],
                            error5=err[-1],path_mae=mean(err),real=actual,sim=path))
    scores={}
    for m in ['zero','rule','sentiment','llm']:
        subset=[r for r in out if r['method']==m and r['test']]
        scores[m]={k:mean(x[k] for x in subset) for k in ['error5','path_mae']}
    passed=all(scores['llm'][k]<scores[m][k] for m in ['zero','rule'] for k in scores['llm'])
    return dict(rows=out,scores=scores,passed=passed)
