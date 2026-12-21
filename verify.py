"""Audit frozen inputs, estimates, individual matching, and optional second run."""
import argparse
from collections import defaultdict
import csv
import json
from statistics import fmean
from pathlib import Path
from auction import Order,clear
from market import initial
from signals import ROOT,Cache
from study import sha,require
from evidence import quotes,window

def verify(out):
    manifest=json.loads((out/'manifest.json').read_text())
    for group,parent in [('inputs',ROOT),('outputs',out)]:
        for name,digest in manifest[group].items():
            require(sha(parent/name)==digest,'校验值变化 '+name)
    s=json.loads((out/'summary.json').read_text())
    q=quotes()
    require(window(q,'2026-12-07')==(s['dates'],s['observed']),'实际行情不同')
    for k,n in [('core',392),('history',100),('direct',288)]:
        rows=Cache(ROOT/'inputs'/(k+'.jsonl')).rows
        require(len(rows)==n==s['calls'][k]['n'],'模型记录量不符')
        for row in rows.values():
            Cache.validate(row,row['request']['format']['properties'])
    groups=defaultdict(list)
    with (out/'panel.csv').open() as fp:
        for r in csv.DictReader(fp):
            groups[r['method'],int(r['seed']),r['arm'],r['feedback']=='True',r['extra']=='True'].append(r)
    require(len(groups)==1600 and len(groups)*5==s['days'],'面板大小')
    for (m,k,a,b,x),g in groups.items():
        require([int(d['day']) for d in g]==[1,2,3,4,5],'时间不完整')
        require(g[0]['seen']=='','首日民调泄漏')
        for t,r in enumerate(g):
            require(int(r['buy'])+int(r['sell'])+int(r['hold'])==100,'账户丢失')
            require(r['seen']==(g[t-1]['poll'] if b and t else ''),'投票顺序')
            require(0<=int(r['inst_fill'])<=int(r['inst_order'])==(60 if x and t>=2 else 0),'机构买单')
            if (b and not t) or (x and t<2):
                base=groups[m,k,a,False if not t else b,False][t]
                require(all(r[i]==base[i] for i in r if i not in ['feedback','extra']),'配对失败')
    for m in s['estimates']:
        vals=[]
        for k in range(11700,11740):
            def buy(a,b):
                return sum(int(t['buy']) for t in groups[m,k,a,b,False][1:])/4
            vals.append(buy('D',True)-buy('C',True)-buy('D',False)+buy('C',False))
        require(fmean(vals)==s['estimates'][m]['buy_interaction']['mean'],'主效应不同')
    trace=(out/'trace.jsonl').read_text().splitlines()
    require(len(trace)==80,'逐笔路径不完整')
    for line in trace:
        x=json.loads(line)
        if x['market']['day']==1: c,h,_=initial(x['seed'])
        require([a['cash'] for a in x['accounts']]==c[:-1] and
                [a['shares'] for a in x['accounts']]==h[:-1],'开盘持仓不同')
        y=clear(x['prev'],[Order(**o) for o in x['orders']],c,h)
        require(c==x['end_cash'] and h==x['end_shares'] and y['fills']==x['fills'],'成交对账失败')
        require(all(y[i]==x['market'][i] for i in ['price','volume','fees','imbalance']),'撮合记录不同')
        row=groups[x['method'],x['seed'],x['arm'],x['feedback'],x['extra']][x['market']['day']-1]
        require(all(row[k]==('' if v is None else str(v)) for k,v in x['market'].items()),'明细与主表不符')
    print('通过 · 780 条模型记录 · 1,600 条五日路径 · 80 个逐账户交易日 · 四组主效应')
    return manifest

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('folder',nargs='?',type=Path,default=ROOT/'results')
    p.add_argument('--compare',type=Path)
    args=p.parse_args()
    first=verify(args.folder)
    if args.compare:
        require(first==verify(args.compare),'重跑清单不一致')
        print('重跑文件逐项 SHA-256 一致')
