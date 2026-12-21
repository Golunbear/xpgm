# xpgm · 公告之后的五个交易日

**LLM 金融市场模拟研究**　·　v1.0.0　·　2026 年 12 月 21 日

全国社会保障基金获准投资更多品种后，如果机构没有增加买单，看多评论能否通过公开投票改变其他投资者的买入意向？我们将政策文本、评论、群体反馈和机构订单分开控制，用 Qwen2.5 7B 生成四类投资者的信号，由代码管理 100 个个人账户和 1 个机构账户并撮合交易。

**已完成的实验**　在 40 个配对市场种子中，公开投票使看多评论相对中性评论的买入意向差在主提示下增加 0.25625 个百分点，换一种问法则减少 0.125 个百分点。放大效应未通过跨提示稳健性检验。五个留出事件中，关键词情绪模型的平均轨迹误差更小。项目没有采集真实投资者行为和机构净买入数据，模拟结果不能用于推断政策的真实因果效应。

[Agent 工作说明](AGENTS.md) · [研究交接与下一步](HANDOFF.md) · [运行前方案](PROTOCOL.md) · [方法](DESIGN.md) · [实跑报告](results/RESULTS.md) · [数据来源](data/README.md)

## 下载与运行

私有仓库需要读权限。已获授权的账号可执行以下命令克隆固定版本。收到完整 ZIP 时，解压并进入包含本文件的目录即可，跳过前两行。需要修改时可从标签创建新分支。

```sh
git clone --branch v1.0.0 https://github.com/Golunbear/xpgm.git xpgm
cd xpgm
python3 -X utf8 -B tools/check.py
python3 -X utf8 -B tools/check.py --replay
```

仅需 Python 3.9 或更高版本的标准库。已在 macOS 的 Python 3.9.6 和 3.12.16 测试。Windows 建议在 WSL 下运行。下载后两项检查均可离线完成，无须安装第三方包、下载模型、提供密钥或启动 Ollama。

- **快速检查**　运行 17 个测试，核验冻结文件、780 条推理记录、1,600 条五日路径和主指标。成功时显示 `PASS  v1 baseline` 和 `robust=False`。后者是研究结果。
- **完整回放**　加 `--replay` 会先完成快速检查，再从归档回答和行情重新校准、撮合、统计并生成报告。临时结果自动清理。输出允许绝对或相对误差不超过 1e-12 的浮点差异，其余文本、整数与输入文件仍要匹配。在原环境要求逐文件 SHA-256 相同可用 `--replay --strict`。
- **查看结果**　解压后用浏览器打开 [results/index.html](results/index.html)。GitHub 网页显示 HTML 源码，可直接阅读 [Markdown 报告](results/RESULTS.md)。页面文字和报告解读针对 v1，扩展研究需要另写结论。

## 可直接交给下一位 AI Agent 的任务

> 先读 AGENTS.md、HANDOFF.md 和 results/RESULTS.md，执行 python3 -X utf8 -B tools/check.py --replay，说明实测结果和研究局限。按 HANDOFF.md 的 P0 在独立目录设计交易问题措辞和量表端点顺序的 2×2 实验，离线生成请求清单，报告可复用和缺失的请求数，写测试确认仅改变指定因素。保留 v1 数据及结果，未运行的新推理明确标记为待完成。

## 三分钟查看

1. 在本机浏览器打开 [results/index.html](results/index.html)，无网络依赖。先在 Qwen 主提示下开关投票，观察 C、D 两条曲线，再切换同义提示。第一天投票尚未发布，同一消息组首日结果应完全一样。
2. 选择“累计收益率”，虚线为上证综指，实线为配对市场的平均路径。保持主提示，勾选第 3 日起机构额外下单。前两天应不变。切换到“机构成交份数”核对成交。
3. 阅读[实跑报告](results/RESULTS.md)中四个层面的证据。市场统计门槛、历史预测误差、语言理解和真人行为需分别判断。第 7 节是后加的委托量敏感性检查，不替换原实验。
4. [预演问卷](survey/index.html)只在本机运行，不会主动上传。预演记录不得当作真实人类样本。

## 分步复核与保留输出

运行目录为本 README 所在目录。仅需 Python 标准库。参考运行环境是 macOS arm64、Python 3.9.6。可直接检查现有输出，不需要 Ollama、密钥或互联网。

```sh
python3 -B data/fetch.py
python3 -B -m unittest discover -v
python3 -B verify.py
```

完整重跑使用新目录，保留初次结果。下方的 `--compare` 执行严格的哈希比较。其他 Python 版本可能改变随机生成或浮点汇总的末位，应检查实际差异。生成的结果页可单独浏览，若需使用相对链接，请把输出放在本项目的直接子目录。

```sh
python3 -B study.py --out replay
python3 -B verify.py --compare replay
```

`verify.py` 检查输入及输出哈希、真实时间窗、模型请求格式与覆盖数、完整面板、首轮信息、机构下单时点、80 个交易日的逐笔交收及四个模型的主效应。完整重跑还会从原始回答重新算出结果，防止只核验文件存在。运行前内部方案及原事件卡的摘要见 [design.sha256](design.sha256)。版本迭代请另存，勿将新结果与冻结输出混合。

## 模型来源及重新推理

[signals.py](signals.py) 默认只读取已归档的独立请求与回答。采用 Ollama 0.40.18 的 qwen2.5:7b，Q4_K_M，模型清单 SHA-256 为 `845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e`。完整模型权重未打包。所有 780 条记录均为本机真实推理，分为 392 条主试验、100 条历史对照和 288 条动态复核。前期服务探测及修复随机流之前中断的试跑不在这 780 条内。

如要重新推理，请在已配置该权重的机器上运行本机 Ollama，并将回答放到独立目录。服务默认端口为 11434，原实验用 12471。以下命令假设已经启动 11434 端口的同版本服务，使用本地算力。

`--live` 会复用匹配的已有回答。需要全部重新推理时请从空的 `fresh/` 目录开始，若中断可沿用同一缓存继续。模型版本不匹配或回答无效时程序报错。

```sh
python3 -B signals.py --live --port 11434 --cache fresh/core.jsonl
python3 -B signals.py --live --port 11434 --history --cache fresh/history.jsonl
python3 -B direct.py --live --port 11434 --cache fresh/direct.jsonl
```

研究新输出时复制项目到单独目录，将副本的 inputs 下三个同名 JSONL 换成 fresh 的记录，再在副本用新的输出目录执行 study.py。即使温度为零，不同硬件仍可能改变回答，逐轮路径也可能变化。原版 verify.py 的请求数与主结果相匹配，不能据此要求新模型必然生成相同数量的唯一上下文。请不要上传敏感资料。

## 从记录查回结果

| 文件 | 单位与定位 |
|---|---|
| [PROTOCOL.md](PROTOCOL.md) · [DESIGN.md](DESIGN.md) | 事前判据、角色参数、实验消融、公式和数据限制 |
| [inputs/event.json](inputs/event.json) | 原始事件卡。文件状态描述制作时点，运行状态见结果清单 |
| [inputs/history.md](inputs/history.md) · [data/README.md](data/README.md) | 10 项历史对照、718 个交易日、三路核验与原始链接 |
| [results/reading.csv](results/reading.csv) · [results/signals.csv](results/signals.csv) | 阅读两字段判定、角色 × 投票节点的意向与主观概率。角色 0 至 3 依次为价值、趋势、审慎、跟随 |
| [results/panel.csv](results/panel.csv) | 每行一个市场日。seed 为配对种子，feedback 控制公开投票，extra 控制额外委托。buy/sell/hold 为人数，poll 为超过 50% 的人数，seen 为上一轮可见人数，空值代表未公开 |
| [results/paths.csv](results/paths.csv) | 40 个种子的分组平均。ret 为从基期起的累计收益百分数，q05、q95 是第 2、38 个有序样本 |
| [results/paired.csv](results/paired.csv) | 每模型每种子的组间差异。buy、belief 和 ret5 差异均以百分点计 |
| [results/trace.jsonl](results/trace.jsonl) | 主提示首个种子全部 16 条路径的个体交易、限价、成交和账户。who 0–99 为个人，100 为机构 |
| [results/direct.csv](results/direct.csv) | 逐轮上下文独立复核，共 8 条路径 × 5 天 |
| [results/historical.csv](results/historical.csv) | 公告日划分的开发与留出样本，五日真实和模拟累计收益百分数 |
| [results/summary.json](results/summary.json) · [results/manifest.json](results/manifest.json) | 全部估计、重抽区间、诊断、灵敏度和文件摘要 |

panel、trace 和 direct 中价格和金额按分记录，volume 和 inst_fill 是单边份数，ret 与 cum_return 是小数收益率，imbalance 是委托量差除以买卖委托量之和。路径汇总及报告将收益乘 100。模拟份数不可与真实沪市成交股数直接比较。

## 代码入口

[signals.py](signals.py) 管理模型输入与结构化回答。[market.py](market.py) 生成账户、信号和订单。[auction.py](auction.py) 清算成交。[evidence.py](evidence.py) 做时间切分、校准和历史对照。[direct.py](direct.py) 复核逐轮行为。[sensitivity.py](sensitivity.py) 检查事后数量设定。[study.py](study.py) 组织配对重跑。[report.py](report.py) 和 [view.html](view.html) 生成结果页。
