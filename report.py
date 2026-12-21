"""Compile the browsable and plain Markdown reports strictly from run outputs."""
import json
from statistics import fmean as mean
from signals import ROOT, EVENT

TITLES={'llm':'Qwen 主提示','reword':'Qwen 同义提示','rule':'无新闻规则','sentiment':'关键词情绪','zero':'零收益','regex':'关键词规则'}
LABELS={'vol':'日收益标准差（%）','ac1':'收益一阶自相关','abs_ac1':'绝对收益一阶自相关','tail':'超过两倍标准差的日占比（%）','vol_corr':'绝对收益与成交量相关系数'}

def ci(s):
    return f"{s['mean']:+.3f} [{s['low']:+.3f}, {s['high']:+.3f}]"

def summary_reading(read):
    res=[]
    for m in ['regex','llm','reword']:
        for g in ['card','other','repeat']:
            x=[r for r in read if r['group']==g and r['method']==m]
            tp=sum(r[k] and r['got_'+k] for r in x for k in ['completed','planned'])
            pos=sum(r[k] for r in x for k in ['completed','planned'])
            fp=sum(not r[k] and r['got_'+k] for r in x for k in ['completed','planned'])
            res.append(dict(group=g,method=m,right=sum(r['correct'] for r in x),
                            n=2*len(x),tp=tp,positive=pos,fp=fp))
    return res

def render(folder,s,paths,read,pairs,direct):
    est=s['estimates']; e=est['llm']; v=s['external']; h=s['history']
    qs=summary_reading(read)
    z=s['sensitivity']
    z2=z['comparison']['sim']
    same=next(r for r in pairs if r['method']=='llm')
    with (folder/'signals.csv').open() as f:
        import csv
        scores={(r['method'],r['arm']):int(float(r['score'])) for r in csv.DictReader(f)
                if r['role']=='1' and not r['poll']}
    lines=['# 政策预期与股市交易｜实跑结果','',
           f"固定机构额外订单为零时，主提示下，公开投票使积极评论相对中性评论的买入意向差改变了 **{ci(e['buy_interaction'])} 个百分点**。同义提示为 **{ci(est['reword']['buy_interaction'])} 个百分点**。",
           '','两次的配对区间均在零的同一侧。' if s['robust'] else '按方案未通过跨提示稳健性标准，无法据此认定存在稳定的放大或削弱效应。',
           '','每个方括号表示 40 个市场种子整体配对重抽的 95% 百分位区间。它只描述给定文本、模型和方程时的模拟不确定性，未包含人类差异、事件选择和模型训练误差。',
           '','[打开交互图表](index.html) · [研究方法与数据要求](../DESIGN.md) · [运行前方案](../PROTOCOL.md) · [原始证据摘要](summary.json)','',
           '## 1　可行性与验证边界','',
           f"- 工程通过。主面板有 {s['paths']:,} 条五日路径、{s['days']:,} 个交易日，所有交收均通过守恒与时序检查。另有 8 条逐轮推理路径。",
           f"- 语义表、历史材料、逐轮复核分别使用 {s['calls']['core']['n']}、{s['calls']['history']['n']}、{s['calls']['direct']['n']} 条实际本机推理记录。合计 {sum(r['n'] for r in s['calls'].values())} 个不同请求，温度为零。同一回答可用于多个市场。",
           f"- 2024 年 {s['fit']['n']} 日用于开发。日收益标准差 {s['fit']['target']:.3f}%，选定共同冲击系数 {s['fit']['scale']}。事前 60 日收益标准差为 {100*s['sigma']:.3f}%。",
           f"- 真实行情的三项条件统计门槛{'通过' if v['passed'] else '未通过'}。五个时间留出事件的两项误差对零收益与无新闻规则的比较{'通过' if h['passed'] else '未通过'}。其他基线及不一致见下表。",
           '- 尚未取得人类随机行为样本和逐日社保净买入记录。不能将这些数字解释成投资者真实反应、机构实际交易或该令造成的涨跌。','',
           '## 2　反馈给买入意向带来多大差异','',
           'A 无新增信息，B 政策摘要，C 摘要加等长中性评论，D 摘要加积极评论。下表单位为百分点。买入指标按第 2–5 日均值计算。','',
           '| 模型 | B−A 关 | D−C 关 | D−C 开 | 买入意向双差 [95% 区间] | 五日收益双差 [95% 区间] |',
           '|---|---:|---:|---:|---:|---:|']
    for m,y in est.items():
        lines.append(f"| {TITLES[m]} | {y['buy_policy']['mean']:+.3f} | {y['buy_comment_off']['mean']:+.3f} | {y['buy_comment_on']['mean']:+.3f} | {ci(y['buy_interaction'])} | {ci(y['ret5_interaction'])} |")
    lines+=['',f"主提示的问卷概率双差为 {ci(e['belief_interaction'])} 个百分点。主问题衡量发出订单前的意向。报价、现金、持仓和对手盘会改变实际成交。不同结果变量的符号可能不同。",
            '',f"**逐轮复核**　单独用首个种子，将盘前价格、昨日收益和各类人的汇总仓位加入模型输入。对应买入意向双差 {s['direct']['buy_interaction']:+.3f} 个百分点。相同种子使用响应表时为 {next(r['buy_interaction'] for r in pairs if r['method']=='llm'):+.3f} 个百分点。这个对照仅排查实现对动态上下文的敏感性。", '',
            f"同一个种子下，问卷概率双差从 {same['belief_interaction']:+.2f} 变为 {s['direct']['belief_interaction']:+.2f} 个百分点，五日收益双差从 {same['ret5_interaction']:+.3f} 变为 {s['direct']['ret5_interaction']:+.3f} 个百分点。主指标碰巧相同，仍不能据此认定两个实现等价。",'',
            '**为什么改写会影响结果**　将新闻相同、无公开投票、市场中性和半仓的趋势型代表固定，查看[模型原始分值表](signals.csv)。','',
            '| 指令版本 | 中性评论 C | 看多评论 D | D−C |','|---|---:|---:|---:|',
            *[f"| {TITLES[m]} | {scores[m,'C']} | {scores[m,'D']} | {scores[m,'D']-scores[m,'C']:+} |" for m in ('llm','reword')],'',
            '分值范围 −100 至 100。问题措辞和量表端点介绍顺序一起变动，趋势型代表的方向差已反转。这个例子显示敏感性在撮合前就存在，不能单独分辨是哪几个词或哪一个角色导致总体变化。','',
            '## 3　信息与机构委托的模型内分解','',
            '仅使用主提示，关闭投票。机构资金存量相同。设第 3–5 日每日额外提交 60 份买入委托，实际成交量由市场决定。收益差均以无信息、无额外买单为基准，单位为百分点。','',
            '| 实验对比 | 均值 [95% 区间] |','|---|---:|']
    for name,k in [('仅 D 信息','news_only'),('仅额外委托','order_only'),('两者共同出现','joint'),('共同变化减去两项单独变化','cross')]:
        lines.append(f'| {name} | {ci(e[k])} |')
    lines+=['',f"额外委托最多 180 份。无消息时平均成交 {e['filled_A']['mean']:.2f} 份，D 组平均成交 {e['filled_D']['mean']:.2f} 份。机构额外委托量是实验设定，没有使用真实社保买入金额。",'',
            '## 4　政策语义核验','',
            '| 模型 | 测试集 | 字段正确 | 正例检出 | 误报 |','|---|---|---:|---:|---:|']
    for r in qs:
        label={'card':'原卡四条','other':'另九项来源','repeat':'同源改写，单列'}[r['group']]
        lines.append(f"| {TITLES[r['method']]} | {label} | {r['right']}/{r['n']} | {r['tp']}/{r['positive']} | {r['fp']} |")
    lines+=['','原卡有三个同一政策的版本和一条明确增持公告。历史资料中的 2025-04-08 与后者同源。人工标签旨在区分已有、拟议和未披露。关键词表达式在看过材料后制定，分数偏乐观。2024-02-06 的“已扩大增持范围”按公告自述列为已增持，未掌握逐笔交易。','',
            '逐项失误如下。空缺表示无错误。','']
    for r in read:
        for k,name in [('completed','已增持'),('planned','拟增持')]:
            if r[k]!=r['got_'+k]:
                lines.append(f"- {r['case']} · {TITLES[r['method']]} · {name} · {'漏报' if r[k] else '误报'}")
    lines+=['','## 5　真实市场统计与独立事件','',
            f"2025 年起共 {v['n']} 日。每日用前 60 个实际收益率的标准差更新波动尺度。其他输入由市场生成。模拟列先分别算每个市场的统计量，再对 40 个市场平均。",'',
            '| 指标 | 上证综指 | 无新闻模拟 | 预设判断 |','|---|---:|---:|---|']
    for k,title in LABELS.items():
        result={True:'通过',False:'未通过',None:'仅诊断'}[v['checks'].get(k)]
        lines.append(f"| {title} | {v['real'][k]:.4f} | {v['sim'][k]:.4f} | {result} |")
    lines+=['','量价相关的方向不同。模型用单次竞价，数量与信号强度相关，单边需求可能找不到卖方。真实市场还存在连续交易和交易活跃度变化。这里未识别差异的唯一原因。不能用这组结果证明真实成交量已得到复现。','',
            '以公告日划分，2025 年起五个历史事件进入时间留出。以下误差为累计收益率之差的绝对值，单位为百分点。轨迹误差对第 1 至 5 日等权平均。','',
            '| 模型 | 五日末平均误差 | 五日轨迹平均误差 |','|---|---:|---:|']
    for m,d in h['scores'].items(): lines.append(f"| {TITLES[m]} | {d['error5']:.4f} | {d['path_mae']:.4f} |")
    lines+=['','| 公告日 | 起始交易日 | 真实五日 | 主提示 | 情绪规则 | 无新闻规则 |','|---|---|---:|---:|---:|---:|']
    for r in h['rows']:
        if r['test'] and r['method']=='llm':
            y={x['method']:x['sim5'] for x in h['rows'] if x['date']==r['date']}
            lines.append(f"| {r['date']} | {r['first']} | {r['real5']:+.3f}% | {y['llm']:+.3f}% | {y['sentiment']:+.3f}% | {y['rule']:+.3f}% |")
    lines+=['','这五个留出窗口实际都上涨。简单情绪规则在两项平均误差上均优于主提示，小样本无法支持 LLM 有增量预测优势。十个事件都未采集真实投票，历史比较仅覆盖关反馈条件。详情见[逐事件结果](historical.csv)及[来源与时点](../inputs/history.md)。','',
            '## 6　12 月公告窗口','',
            '以 12 月 7 日收盘为基准。主提示 D 组两列是各自 40 个种子的平均累计收益。最后一列是开反馈时的跨种子经验分位范围。','',
            '| 交易日 | 真实上证综指 | 模拟关反馈 | 模拟开反馈 | 开反馈 5% 至 95% |','|---|---:|---:|---:|---:|']
    for i,day in enumerate(s['dates']):
        p={r['feedback']:r for r in paths if r['method']=='llm' and r['arm']=='D' and not r['extra'] and r['day']==i+1}
        lines.append(f"| {day} | {s['observed'][i]:+.3f}% | {p[False]['ret']:+.3f}% | {p[True]['ret']:+.3f}% | {p[True]['q05']:+.3f}% 至 {p[True]['q95']:+.3f}% |")
    lines+=['','同期还有[12 月 7 日政治局会议消息](https://www.news.cn/politics/20261207/926182fb39e54137b7fe30bed5f37653/c.html)，且市场可能提前预期。价格走势接近也不能证明机制或归因正确。','']
    lines+=['## 7　事后检查　放大公共冲击下的委托数量','',
            '观察到原始量价方向不符后，保留主实验，另加一项数量敏感性检验。每人原先的连续订单数量在取整前乘以 1 + γ × min(2, |J|)，J 为撮合前公共估值冲击。只用 2024 年量价相关选取 γ。', '',
            f"开发样本的绝对收益与成交量相关系数为 {z['train_target']:.3f}。采用 γ={z['best']} 后，在已看过的 476 日对照样本中得到以下结果。",'',
            '| 统计量 | 实际 | 原模拟 | 数量调整后 |','|---|---:|---:|---:|',
            *[f"| {LABELS[k]} | {v['real'][k]:.4f} | {v['sim'][k]:.4f} | {z2[k]:.4f} |" for k in LABELS],'',
            f"主提示和同义提示的买入意向双差分别为 {z['buy_interaction']['llm']:+.3f}、{z['buy_interaction']['reword']:+.3f} 个百分点。这里没有替换正文中的主效应。",'',
            '该改动明确写入了大冲击时交易更活跃的假设。对照期已经用来发现原始问题，改动后的结果只能作为探索性证据。确认改进需要新的时间区间或独立市场。','']
    (folder/'RESULTS.md').write_text('\n'.join(lines))
    data=dict(paths=paths,dates=s['dates'],actual=s['observed'],est=est,
              direct=direct,external=v,activity=z2['vol_corr'],history=h['scores'],event=EVENT['texts'],reading=qs)
    page=(ROOT/'view.html').read_text().replace('__DATA__',json.dumps(data,ensure_ascii=False).replace('</','<\\/'))
    (folder/'index.html').write_text(page)
