"""Hybrid event market. No historical post-event data are accepted by simulate."""
import math
import random
from statistics import fmean
from auction import Order, bounds, clear, fee
from signals import POLLS, arm_text, decide

N=100
P0=10000
THRESH=(.40,.35,.65,.45)
BETA=(.45,.32,.25,.65)
POLL_BETA=(.12,.35,.20,.70)
RULE=[(0,50)]*4
SEEDS=tuple(range(11700,11740))

def clip(x,lo,hi):
    return max(lo,min(x,hi))

def sentiment(text):
    plus=('增持','长期资金','扩大','允许','稳定','提升','支持','看好','加大','提高','入市')
    minus=('减持','下调','抛售','波动','下跌','风险','收紧')
    return clip(sum(s in text for s in plus)-sum(s in text for s in minus),-4,4)*15

def signals_for(method,text,cache=None,history=False):
    """Compile a response surface; historical events are only tested without a poll."""
    if method=='rule':
        return lambda p,**_: RULE
    if method=='sentiment':
        raw=sentiment(text)
        def simple(p,**_):
            return [(raw+(0 if p is None else POLL_BETA[k]*(p-50)),
                     50+raw*.40+(0 if p is None else POLL_BETA[k]*(p-50)*.50))
                    for k in range(4)]
        return simple
    if method not in ('llm','reword'): raise ValueError(method)
    target='材料涉及的机构' if history else '全国社会保障基金'
    table={p:[decide(cache,k,text,p,int(method=='reword'),target=target)
              for k in range(4)] for p in ([None] if history else POLLS)}
    def lookup(p,**_):
        if p in table: return table[p]
        if history or not 0<=p<=100: raise ValueError('民调越界')
        low=p//25*25
        w=(p-low)/25
        return [tuple(a*(1-w)+b*w for a,b in zip(x,y))
                for x,y in zip(table[low],table[low+25])]
    return lookup

def situated(cache,arm):
    """Direct calls. Each archetype observes only its own representative holdings."""
    def response(p,*,day,prev,ret,cash,shares):
        answers=[]
        for k in range(4):
            value=sum(shares[k:N:4])*prev
            weight=round(100*value/(value+sum(cash[k:N:4])))
            state=(f'第{day}日开盘前，上期收盘价{prev/100:.2f}元，'
                   f'上期涨跌{ret*100:.2f}%，你的股票市值占比{weight}%，其余为现金。')
            answers.append(decide(cache,k,arm_text(arm),p,snapshot=state))
        return answers
    return response

def initial(seed):
    g=random.Random(seed)
    cash=[]; shares=[]; offsets=[]
    for i in range(N):
        units=g.randint(240,600)
        n=g.randint(units//3,2*units//3)
        cash.append((units-n)*P0)
        shares.append(n)
        offsets.append(g.gauss(0,12))
    # The institution holds a fixed, separately financed inventory in every world.
    return cash+[6000*P0],shares+[3000],offsets

def simulate(seed,sigmas,scale,response,feedback=False,extra=False,trace=False,activity=0.):
    cash,shares,offsets=initial(seed)
    c0,q0=sum(cash),sum(shares)
    rng=random.Random(seed+900000)
    prev=P0; cumfee=0; ret=0.; volatility=0.; poll=None
    series=[]; audit=[]
    for day,sigma in enumerate(sigmas,1):
        if not (.0001<=sigma<=.15): raise ValueError('波动输入异常')
        seen=poll if feedback else None
        signals=response(seen,day=day,prev=prev,ret=ret,cash=cash,shares=shares)
        if len(signals)!=4: raise ValueError('缺少角色')
        # Student-t(5) with unit variance, plus independent persistent heteroscedasticity.
        volatility=.90*volatility+rng.gauss(0,.12)
        z=rng.gauss(0,1)*math.sqrt(3/rng.gammavariate(2.5,2))
        surprise=clip(scale*math.exp(volatility-.075)*z,-6,6)
        ref=prev*math.exp(sigma*surprise)
        trend=clip(ret/sigma,-3,3)
        decay=.82**(day-1)
        counts={'buy':0,'sell':0,'hold':0}
        opinions=[]; orders=[]; persons=[]
        lo,hi=bounds(prev)
        for i in range(N):
            k=i%4
            intent,belief=signals[k]
            # Survey noise never enters trading scores, except through the published lag.
            prob=clip(round(belief+offsets[i]+rng.gauss(0,4)),0,100)
            opinions.append(prob)
            exposure=shares[i]*prev/(cash[i]+shares[i]*prev)
            taste=(.35*surprise-.20*trend,.32*trend,.12*surprise-.10*abs(trend),.18*trend)[k]
            u=(rng.gauss(0,1)+taste+decay*BETA[k]*intent/100+.65*(.5-exposure))
            side='buy' if u>THRESH[k] else 'sell' if u < -THRESH[k] else 'hold'
            counts[side]+=1
            # Random draws taken even on holds, so treatment does not shift the noise stream.
            quote=rng.gauss(0,.50)
            multiplier=rng.uniform(4,10)
            limit=clip(round(ref*(1+sigma*(quote+.16*u))),lo,hi)
            # Optional post-hoc size sensitivity. The main study always uses zero.
            size_factor=1+activity*min(2,abs(surprise))
            qty=max(1,round(multiplier*min(3,abs(u))*size_factor))
            if side=='sell': qty=min(qty,shares[i])
            if side=='buy':
                qty=min(qty,cash[i]//limit)
                if limit*qty+fee(limit*qty)>cash[i]: qty-=1
            if side!='hold' and qty>0: orders.append(Order(i,side,limit,qty))
            if trace:
                persons.append(dict(who=i,role=k,prob=prob,score=u,action=side,
                                    cash=cash[i],shares=shares[i]))
        poll=sum(p>50 for p in opinions)
        # Priority must not consume the shock stream or depend on how many held.
        priority=list(range(N))
        random.Random(7000000+seed*10000+day).shuffle(priority)
        orders.sort(key=lambda o:priority[o.who])
        size=0
        if extra and day>=3:
            size=min(60,cash[N]//(hi+fee(hi)))
            if size: orders.append(Order(N,'buy',hi,size))
        out=clear(prev,orders,cash,shares)
        price=out['price']
        cumfee+=out['fees']
        if (sum(shares)!=q0 or sum(cash)+cumfee!=c0 or min(cash)<0 or min(shares)<0
            or not lo<=price<=hi or sum(out['fills'])!=0
            or sum(abs(v) for v in out['fills'])!=2*out['volume']):
            raise ArithmeticError('市场交收不守恒')
        ret=price/prev-1
        rec=dict(day=day,seen=seen,poll=poll,belief=fmean(opinions),price=price,
                 volume=out['volume'],amount=out['volume']*price,fees=out['fees'],
                 imbalance=out['imbalance'],inst_order=size,inst_fill=out['fills'][N],
                 ret=ret,cum_return=price/P0-1,**counts)
        series.append(rec)
        if trace:
            audit.append(dict(market=rec,prev=prev,sigma=sigma,reference=ref,
                              signals=signals,accounts=persons,orders=[vars(o) for o in orders],
                              fills=out['fills'],end_cash=cash[:],end_shares=shares[:]))
        prev=price
    return series,audit
