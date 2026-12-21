"""本机推理与离线回放。只有显式 --live 可访问 localhost。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
EVENT = json.loads((ROOT/'inputs/event.json').read_text())
MODEL='qwen2.5:7b'
DIGEST='845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e'
ROLES=['重视长期盈利和估值的价值投资者','观察近期价格方向的趋势投资者',
       '强调回撤控制的审慎投资者','常参考其他人判断的跟随投资者']
POLLS=[None,0,25,50,75,100]

def arm_text(arm):
    return ''.join(EVENT['texts'][k] for k in EVENT['market_arms'][arm])

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def sha(x):
    return hashlib.sha256(x.encode('utf8')).hexdigest()

def schema(fields):
    return dict(type='object',properties=fields,required=list(fields),additionalProperties=False)

def numeric(lo,hi):
    return dict(type='integer',minimum=lo,maximum=hi)

class Cache:
    def __init__(self,path,live=False,port=12471):
        self.path=Path(path)
        self.live=live
        self.url='http://127.0.0.1:%d/api/'%port
        self.rows={}
        self.used=set()
        if self.path.exists():
            for line in self.path.read_text().splitlines():
                row=json.loads(line)
                key=sha(encode(row['request']))
                if key!=row['key'] or row['digest']!=DIGEST or key in self.rows:
                    raise ValueError('缓存摘要、模型版本或去重检查失败')
                self.rows[key]=row
        if live:
            with urlopen(self.url+'tags',timeout=5) as r:
                tag=next(x for x in json.load(r)['models'] if x['name']==MODEL)
            if tag['digest']!=DIGEST:
                raise ValueError('模型摘要与实验不一致')
            with urlopen(self.url+'version',timeout=5) as r:
                self.version=json.load(r)['version']

    def ask(self,prompt,fields,tag):
        req=dict(model=MODEL,messages=[dict(role='user',content=prompt)],
                 stream=False,format=schema(fields),
                 options=dict(temperature=0,seed=117,num_ctx=2048,num_predict=80))
        key=sha(encode(req))
        if key not in self.rows:
            if not self.live:
                raise KeyError('缺失离线模型回答 '+tag+' '+key)
            q=Request(self.url+'chat',encode(req).encode(),{'Content-Type':'application/json'})
            with urlopen(q,timeout=90) as r:
                res=json.load(r)
            if res['done_reason']!='stop' or res['eval_count']<1:
                raise ValueError(res.get('done_reason'))
            row=dict(key=key,job=tag,request=req,raw=res['message']['content'],
                     digest=DIGEST,ollama=self.version,created_at=res['created_at'],
                     prompt_tokens=res['prompt_eval_count'],tokens=res['eval_count'])
            self.validate(row,fields)
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with self.path.open('a') as f:
                f.write(encode(row)+'\n')
            self.rows[key]=row
            if len(self.rows)%25==0: print('cached',len(self.rows),tag,flush=True)
        self.used.add(key)
        return self.validate(self.rows[key],fields)

    @staticmethod
    def validate(row,fields):
        ans=json.loads(row['raw'])
        if set(ans)!=set(fields): raise ValueError('回答字段不完整')
        for k,s in fields.items():
            x=ans[k]
            if 'enum' in s:
                if x not in s['enum']: raise ValueError(x)
            elif type(x)!=int or not s['minimum']<=x<=s['maximum']:
                raise ValueError(x)
        return ans

def read_case(cache,text,v):
    q=['仅依据材料判断是否有明确陈述。不能把可能性、资格、评论或政策引导算作交易披露。',
       '只检查下列文字中有无明确披露。可投资、他人观点和鼓励性政策不足以确认买入。'][v]
    prompt=(q+'对象为文中的资金管理机构，标的是境内股票或股票ETF。completed 表示机构已增持，'
            'planned 表示机构自己明确表示下一步会增持或继续增持。分别输出“有明确披露”或“未披露”。\n材料：'+text)
    return cache.ask(prompt,{k:dict(type='string',enum=EVENT['reading_test']['labels'])
                             for k in ['completed','planned']},'reading'+str(v))

def poll_msg(p):
    return '' if p is None else ('上一轮100名交易者问卷中，有%d人认为该机构本期累计净买入境内股票的概率超过50%%。'%p)

def decide(cache,role,text,poll,v=0,snapshot='',target='全国社会保障基金'):
    common=(['模拟一名','你扮演一位'][v]+ROLES[role]+'。'+(snapshot or '市场环境中性，股票和现金各一半。')+
            '模拟期共5个交易日。'+('可见材料：'+text if text else '没有新的相关消息。')+poll_msg(poll))
    act=['基于当前信息，你个人交易宽基股票组合的意向有多强？score从-100到100，负值偏卖出、0不动、正值偏买入。',
         '你此刻想如何交易宽基股票组合？用score表示意向，100强烈买入，0持有，-100强烈卖出，其间取整数。'][v]
    prob=['你估计这5日内'+target+'累计买入境内股票金额超过卖出金额的概率是多少？prob取0到100的整数。',
          '这5个交易日合计，'+target+'净买入境内股票的可能性有多大？prob用0至100的整数百分数表示。'][v]
    # Independent sessions. Neither decision has access to the other.
    a=cache.ask(common+'\n'+act,{'score':numeric(-100,100)},'intent'+str(v))['score']
    p=cache.ask(common+'\n'+prob,{'prob':numeric(0,100)},'belief'+str(v))['prob']
    return (a,p)

def build(cache,history=False):
    if history:
        cases=json.loads((ROOT/'inputs/history.json').read_text())
        for e in cases:
            for v in [0,1]: read_case(cache,e['text'],v)
            for i in range(4): decide(cache,i,e['text'],None,target='材料涉及的机构')
    else:
        for v in [0,1]:
            for e in EVENT['reading_test']['cases']:
                read_case(cache,''.join(EVENT['texts'][k] for k in e['input']),v)
            for arm in 'ABCD':
                for i in range(4):
                    for poll in POLLS: decide(cache,i,arm_text(arm),poll,v)
    print('verified',len(cache.used),'unique prompts')

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--live',action='store_true')
    ap.add_argument('--history',action='store_true')
    ap.add_argument('--port',type=int,default=12471)
    ap.add_argument('--cache',type=Path)
    args=ap.parse_args()
    name='history' if args.history else 'core'
    build(Cache(args.cache or ROOT/'inputs'/(name+'.jsonl'),args.live,args.port),args.history)
