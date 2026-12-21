"""Runs the frozen study entirely from verified local captures."""
import argparse
import csv
import hashlib
import json
import random
from pathlib import Path
from statistics import fmean as mean
from direct import direct_runs
from evidence import (calibration, event_replay, holdout, pre_sigma, quotes, reading,
                      window)
from market import SEEDS, simulate, signals_for, POLLS
from signals import Cache, EVENT, ROOT, arm_text, encode

METHODS=['rule','sentiment','llm','reword']
ARMS='ABCD'
DATE=EVENT['timeline']['policy_public']

def require(ok,msg):
    if not ok: raise ValueError(msg)

def dump(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+'\n')

def table(path,rows):
    if not rows: raise ValueError(path)
    with path.open('w',newline='') as fp:
        w=csv.DictWriter(fp,fieldnames=rows[0].keys(),lineterminator='\n')
        w.writeheader()
        for row in rows:
            w.writerow({k:encode(x) if isinstance(x,(tuple,dict,list)) else x for k,x in row.items()})

def distribution(values):
    g=random.Random(27017)
    boot=sorted(mean(g.choices(values,k=len(values))) for i in range(2000))
    return dict(mean=mean(values),low=boot[49],high=boot[1949],n=len(values))

def outcomes(paths):
    # Each comparison is within one replica including common demand & liquidity shocks.
    def val(arm,fb,metric,extra=False):
        path=paths[arm,fb,extra]
        if metric=='ret5': return 100*path[-1]['cum_return']
        if metric=='fills': return sum(d['inst_fill'] for d in path)
        return mean(d[metric] for d in path[1:])
    results={}
    for k in ['buy','ret5','belief']:
        a,b,c,d=[val(x,False,k) for x in ARMS]
        on=val('D',True,k)-val('C',True,k)
        results.update({k+'_policy':b-a,k+'_comment_off':d-c,k+'_comment_on':on,
                        k+'_interaction':on-(d-c)})
    if ('A',False,True) in paths:
        y=lambda a,x:val(a,False,'ret5',x)
        results.update(order_only=y('A',True)-y('A',False),
                       news_only=y('D',False)-y('A',False),
                       joint=y('D',True)-y('A',False),
                       cross=(y('D',True)-y('D',False))-(y('A',True)-y('A',False)),
                       filled_A=val('A',False,'fills',True),filled_D=val('D',False,'fills',True))
    return results

def main_panel(cache,sigma,scale):
    results=[]; pairs=[]; traces=[]; estimates={}; signals=[]
    for method in METHODS:
        resp={a:signals_for(method,arm_text(a),cache) for a in ARMS}
        for a in ARMS:
            for p in POLLS:
                for k,(score,belief) in enumerate(resp[a](p)):
                    signals.append(dict(method=method,arm=a,poll=p,role=k,score=score,belief=belief))
        byseed=[]
        for seed in SEEDS:
            paths={}
            for extra in ([False,True] if method=='llm' else [False]):
                for a in ARMS:
                    for fb in [False,True]:
                        spec=dict(method=method,seed=seed,arm=a,feedback=fb,extra=extra)
                        trace=seed==SEEDS[0] and method=='llm'
                        ds,log=simulate(seed,[sigma]*5,scale,resp[a],fb,extra,trace)
                        if fb: require(ds[0]==paths[a,False,extra][0],'首轮泄漏')
                        if extra: require(ds[:2]==paths[a,fb,False][:2],'提前感知机构订单')
                        for t,d in enumerate(ds):
                            require(d['seen']==(ds[t-1]['poll'] if fb and t else None),'反馈未滞后')
                            require(d['buy']+d['sell']+d['hold']==100,'交易者数量变化')
                            require(extra or d['inst_fill']==d['inst_order']==0,'额外机构买入')
                        results.extend([{**spec,**d} for d in ds])
                        traces.extend([{**spec,**d} for d in log])
                        paths[a,fb,extra]=ds
            if method=='rule':
                require(all(q==paths['A',False,False] for (a,fb,e),q in paths.items() if not fb),
                        '规则负对照组有变化')
            diff=outcomes(paths)
            pairs.append(dict(seed=seed,method=method,**diff))
            byseed.append(diff)
        estimates[method]={k:distribution([row[k] for row in byseed]) for k in byseed[0]}
    # Some columns exist only for the institution extension.
    pairs=[{k:r.get(k) for k in dict.fromkeys(key for x in pairs for key in x)} for r in pairs]
    return results,pairs,traces,estimates,signals

def trajectories(panel):
    groups={}
    for r in panel:
        key=tuple(r[k] for k in ['method','arm','feedback','extra','day'])
        groups.setdefault(key,[]).append(r)
    out=[]
    for (m,a,b,x,t),rows in groups.items():
        sample=sorted(100*r['cum_return'] for r in rows)
        require(len(sample)==len(SEEDS),'种子缺失')
        y=dict(method=m,arm=a,feedback=b,extra=x,day=t,ret=mean(sample),q05=sample[1],q95=sample[37])
        for k in ['buy','sell','hold','poll','belief','imbalance','amount','volume','inst_fill']:
            valid=[r[k] for r in rows if r[k] is not None]
            y[k]=mean(valid) if valid else None
        out.append(y)
    return out

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def run(folder):
    for line in (ROOT/'design.sha256').read_text().splitlines():
        expect,path=line.split()
        require(sha(ROOT/path)==expect,'实验方案或事件卡已变动')
    db,hdb=[Cache(ROOT/'inputs'/(x+'.jsonl')) for x in ['core','history']]
    print('检查行情，使用开发期校准',flush=True)
    px=quotes()
    fit=calibration(px)
    sigma=pre_sigma(px,DATE)
    scale=fit['scale']
    print('波动尺度',scale,'滚动统计检验',flush=True)
    external=holdout(px,scale)
    hist=event_replay(px,scale,hdb)
    from sensitivity import investigate
    print('独立的事后数量敏感性试验',flush=True)
    sensitivity=investigate(px,scale,external,db,sigma)
    read=reading(db,hdb)
    print('执行配对实验与逐轮复核',flush=True)
    panel,pairs,traces,estimates,signals=main_panel(db,sigma,scale)
    ddb=Cache(ROOT/'inputs/direct.jsonl')
    direct=direct_runs(ddb,sigma,scale)
    dr={(a,b,False):[d for d in direct if d['arm']==a and d['feedback']==b] for a in ARMS for b in (False,True)}
    for a in ARMS:
        x,y=dr[a,False,False],dr[a,True,False]
        require({**x[0],'feedback':True}==y[0],'逐轮首日不配对')
    calls={}
    for name,cache in zip(['core','history','direct'],[db,hdb,ddb]):
        require(set(cache.rows)==cache.used,'存在与当前方案无关的调用 '+name)
        calls[name]=dict(n=len(cache.used),tokens=sum(r['tokens'] for r in cache.rows.values()),
                         prompt_tokens=sum(r['prompt_tokens'] for r in cache.rows.values()))
    di=[estimates[m]['buy_interaction'] for m in ['llm','reword']]
    robust=all(x['low']>0 for x in di) or all(x['high']<0 for x in di)
    days,observed=window(px,DATE)
    summary=dict(sensitivity=sensitivity,fit=fit,sigma=sigma,dates=days,observed=observed,external=external,
                 history=hist,estimates=estimates,calls=calls,robust=robust,
                 direct=outcomes(dr),paths=len(panel)//5,days=len(panel))
    folder.mkdir(parents=True,exist_ok=True)
    for name,rows in [('panel',panel),('paired',pairs),('paths',trajectories(panel)),
                      ('signals',signals),('reading',read),('historical',hist['rows']),('direct',direct)]:
        table(folder/(name+'.csv'),rows)
    (folder/'trace.jsonl').write_text(''.join(encode(r)+'\n' for r in traces))
    dump(folder/'summary.json',summary)
    from report import render
    render(folder,summary,trajectories(panel),read,pairs,direct)
    src=[ROOT/'design.sha256',ROOT/'PROTOCOL.md',ROOT/'data/fetch.py',
         ROOT/'data/source_rows.json',ROOT/'data/daily.csv',ROOT/'data/validation.json']
    src+=list(ROOT.glob('*.py'))+list((ROOT/'inputs').glob('*.json*'))+[ROOT/'view.html',ROOT/'DESIGN.md',ROOT/'data/README.md',ROOT/'inputs/history.md',ROOT/'survey/index.html',ROOT/'survey/README.md']
    dump(folder/'manifest.json',dict(inputs={str(p.relative_to(ROOT)):sha(p) for p in sorted(src)},
         outputs={p.name:sha(p) for p in sorted(folder.iterdir()) if p.is_file() and p.name!='manifest.json'}))
    print(folder,'核验完成',calls)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    args=p.parse_args()
    if args.out.exists() and any(args.out.iterdir()): p.error('请指定新的空目录')
    run(args.out)
