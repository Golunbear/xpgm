# 上证综指日线与核验

[daily.csv](daily.csv) 包含 **718 个交易日**，从 2024 年 1 月 2 日到 2026 年 12 月 18 日。行情于北京时间 2026 年 12 月 21 日下载。使用本地快照即可复核，无须联网。

上证综合指数代码为 000001，反映符合条件的沪市上市证券的整体表现。[中证指数编制方案](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/000001_Index_Methodology_cn.pdf) 说明了样本和算法。此处用它衡量同期大盘的走势。实际指数无法像模拟市场中的单个资产那样直接买卖。

| CSV 字段 | 单位与口径 |
|---|---|
| `date` | 上海交易日，YYYY-MM-DD，升序 |
| `open,high,low,close` | 开盘、最高、最低、收盘指数点位，保留新浪返回的三位小数 |
| `volume` | 该指数行情的日成交股数，整数。它是市场总量，无法标识投资者或交易方向 |

## 来源与检查

1. [新浪财经 sh000001 日线](https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol=sh000001&scale=240&ma=no&datalen=1023) 提供主表六列。仅截取上述区间，保留原始数值。精确查询见下方和 [fetch.py](fetch.py) 的 `SINA`。
2. [中证指数公司同区间行情](https://www.csindex.com.cn/csindex-home/perf/index-perf?indexCode=000001&startDate=20240102&endDate=20261218) 逐日核对指数代码、日期、四个点位和 `tradingVol`。[腾讯证券 2026 年示例](https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param=sh000001,day,2026-01-01,2026-12-18,320,) 按年取日线。腾讯数组次序为日期、开、收、高、低、量，手数乘以 100 后换算为股。三路行情可能共用上游，交叉核对可发现错列、缺日与单位偏差，无法排除共同数据错误。
3. 按上交所 [2024 年](https://www.sse.com.cn/disclosure/announcement/general/c/c_20231226_5733939.shtml)、[2025 年](https://www.sse.com.cn/disclosure/announcement/general/c/c_20241223_10767108.shtml)、[2026 年](https://www.sse.com.cn/disclosure/announcement/general/c/c_20251222_10802507.shtml) 休市通知排除节假日及周末，逐日核验日期序列。2024 年 242 日、2025 年 243 日、2026 年至 12 月 18 日 233 日。三路均无缺日、重复或倒序。所有开盘和收盘位于当日最低与最高点之间。
4. 逐日比较 718 组记录。新浪与中证、腾讯各自开高低收的最大绝对差均为 **0.005 点**，成交量换算后全部相同。2026 年 12 月 8 日，新浪收盘 3639.595 点，中证与腾讯均报 3639.59 点。实际计算统一使用新浪值，避免二次舍入。2025 年 4 月 8 日与 2026 年 12 月 8 日的单日涨幅也可查 [中国证券报](https://www.cs.com.cn/gppd/gsyj/2025/04/09/detail_202504096484189.html) 与 [同花顺收盘报道](https://news.10jqka.com.cn/20261208/c682650986.shtml)。

[source_rows.json](source_rows.json) 存放下载时间、准确请求地址和日线记录摘录，去除了与本项目无关的响应字段。[validation.json](validation.json) 存放核验结果、主表和摘录的 SHA-256。脚本对任一缺日、价格差越界、量不一致或文件不符报错，未补值。

## 事件窗口如何读

下表用前一交易日收盘为基期，简单累计收益率等于当日收盘除以基期收盘再减一。两段均为实际大盘走势的描述性对照，未剔除同期其他消息。全表包含事件后行情，建模时须在当时可见的末日截断，不能把后续收益或成交量交给交易者。

| 观察起日 | 基期收盘 | 起日收盘 | 单日涨幅 | 第 5 个交易日收盘 | 5 日累计涨幅 |
|---|---:|---:|---:|---:|---:|
| 2025-04-08 | 4 月 7 日 3096.576 | 3145.549 | 1.5815% | 4 月 14 日 3262.808 | 5.3683% |
| 2026-12-08 | 12 月 7 日 3600.621 | 3639.595 | 1.0824% | 12 月 14 日 3632.585 | 0.8877% |

4 月 8 日为[基金会增持公告](https://www.ssf.gov.cn/portal/hndt/hndt/webinfo/2025/04/1745825603471701.htm)所标注日期，未据此假定公告在该日开盘前发出。12 月 8 日是[前一晚评论报道](https://stock.jrj.com.cn/2026/12/07201359399711.shtml)后的首个交易日。12 月 7 日盘中还发布了[政治局会议通稿](https://www.news.cn/politics/20261207/926182fb39e54137b7fe30bed5f37653/c.html)。用上述指数数据无法识别社保基金净买入金额、具体持仓、投资者信念或某条政策的净影响。

## 复现

在 `xpgm` 目录使用 Python 3.9 或以上版本，仅需标准库。第一条命令从快照在内存重建主表，逐字节核对。其余命令向新目录下载和核验同一固定窗口，默认保护已存在文件。

```sh
python3 data/fetch.py
python3 data/fetch.py --download --directory data/recheck
python3 data/fetch.py --directory data/recheck
cmp data/daily.csv data/recheck/daily.csv
```

[新浪完整查询](https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData?symbol=sh000001&scale=240&ma=no&datalen=1023) 仅返回最近 1023 根日线，未来可能无法回溯至 2024 年初。行情商也可能修改接口或历史值。复查原实验请优先使用离线命令。新抓取的时间会变，摘录哈希因此会更新。
