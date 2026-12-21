# GVS 04 公司新闻判读与驱动因素

`issuer-gvs04-v1` 以一篇稿件的一个版本与一家上市公司为判读单位。下表沿用 `basic-gvs-drivers.20261220.v1` 的 24 家公司、主行情代理和预登记经营指标。代理列是待检验的行情输入。候选筛选和判读不读取这些行情，也不读取旧方向、预测结果或实现收益。

## 逐股口径

| 代码 | 公司 | 市场 | 行业 | 行情代理 | 经营指标 | 原始单位 | 比较 | 可定性审阅的直接事项 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| XOM | Exxon Mobil Corporation | XNYS | integrated | `CL` | 全球上游净油气日产量 | kboe/d | 同比 | 净产量、现金资本开支 |
| SHEL | Shell plc | XNYS | integrated | `TTF=F` | 权益 LNG 液化产量 | Mt/q | 同比 | 液化气销量、液化装置停产 |
| BP | BP | XNYS | integrated | `BZ` | 上游报告产量 | kboe/d | 同比 | 上游产量、炼厂检修 |
| CVX | Chevron | XNYS | integrated | `CL` | 权益液体净产量 | kb/d | 同比 | 净油气产量、资本开支指引 |
| EQNR | Equinor | XNYS | integrated | `TTF=F` | 欧洲管道天然气实现价 | USD/MMBtu | 同比 | 北海检修、权益油气产量 |
| TTE | TotalEnergies | XNYS | integrated | `BZ` | 自有项目 LNG 销售量 | Mt/q | 同比 | LNG 销量、上游项目投产 |
| 0857.HK | PetroChina Company Limited | XHKG | integrated | `BZ` | 原油平均实现价 | USD/bbl | 同比 | 自产油气量、天然气销售价 |
| EOG | EOG Resources | XNYS | upstream | `CL` | 美国原油及凝析油净日产量 | kb/d | 同比 | 分品种净销量、完井活动 |
| OXY | Occidental Petroleum | XNYS | upstream | `CL` | 套保后原油实现价 | USD/bbl | 同比 | 净油气产量、套保头寸 |
| COP | ConocoPhillips | XNYS | upstream | `BZ` | 每桶油当量实现价 | USD/boe | 同比 | 分区实现售价、总产量 |
| CNQ.TO | Canadian Natural Resources | XTSE | upstream | `CL` | 油砂实际非计划净停产量 | kb/d | 单次 | 油砂装置停产、重油折价 |
| 0883.HK | CNOOC Limited | XHKG | upstream | `BZ` | 权益油气净日产量 | kboe/d | 同比 | 权益净产量、新项目首次投产 |
| 2222.SR | Saudi Arabian Oil Company | XSAU | upstream | `BZ` | 月均实际原油产量 | kb/d | 月环比 | 实际产量、分地区官价 |
| PSX | Phillips 66 | XNYS | refining | `crack` | 炼化分部实现利润率 | USD/bbl | 环比差 | 炼油吞吐、检修安排 |
| VLO | Valero Energy | XNYS | refining | `crack` | 炼厂实际开工率 | pp | 环比差 | 进料结构、开工率 |
| MPC | Marathon Petroleum | XNYS | refining | `crack` | 炼化和销售分部每桶利润 | USD/bbl | 环比差 | 分部实现利润、装置停运 |
| 0386.HK | China Petroleum & Chemical Corporation | XHKG | refining | `brentcrack` | 炼油实现毛利 | CNY/t | 环比差 | 炼油加工量、成品油售价 |
| KMI | Kinder Morgan | XNYS | midstream | `industry` | 天然气日均收费输送量 | Bcf/d | 同比 | 天然气管输量、合同费率 |
| PAA | Plains All American Pipeline | XNYS | midstream | `basis` | 原油管道收费运输量 | kb/d | 同比 | 分管道输量、收费标准 |
| HAL | Halliburton | XNYS | services | `industry` | 北美完井业务已确认收入 | USD_m/q | 同比 | 北美订单、完井活动 |
| SLB | SLB (Schlumberger) | XNYS | services | `industry` | 国际业务已签新增订单额 | USD_m/q | 同比 | 国际新签订单、项目执行 |
| STNG | Scorpio Tankers | XNYS | product_tanker | `diesel` | 成品油轮日均等价期租租金 | USD/day | 环比差 | 成品油轮租金、锁定船期 |
| DHT | DHT Holdings | XNYS | crude_tanker | `BWET` | 超大型油轮实际即期等价期租租金 | USD/day | 环比差 | 已锁定运价、停航天数 |
| ATD.TO | Alimentation Couche-Tard | XTSE | retail | `RB` | 美国零售单位燃油毛利 | UScent/gal | 同比差 | 单位燃油毛利、同店销量 |

- 同比对照上年同一财季，环比差对照相邻财季，月环比对照相邻自然月。仅有本期值时保留该值，前值和比较结果留空。停产事件限定已发生的非计划净损失，扣除已证实的同步替代量。修订和复述单列。
- `CL`、`BZ`、`RB` 对应 WTI、Brent、汽油分月行情。设 `d` 为同一合约同一已完成时段的收盘减开盘，`HO` 为馏分油。美油和布油炼化代理分别为 `42 × (2 × dRB + dHO) / 3 − dCL` 与 `42 × (2 × dRB + dHO) / 3 − dBZ`。跨区价差 `basis` 为 `dBZ − dCL`，馏分油代理 `diesel` 为 `42 × dHO − dBZ`。缺腿时留空。
- `industry` 为同市场同行业、剔除自身后的收益中位数。`TTF=F`、`BWET` 为气价与运价相关的历史代理。未核实交割月的连续价格不进入严格分月对照。行情代理的入模与覆盖需由独立实验验证。
- [公司注册表](../scripts/board_issuer.py) 中的 `scope` 逐股限定指标口径。沙特阿美只认公司实际产量，国家配额无法证明实际生产。DHT 只认 VLCC 已实现即期租金，未来锁定租约另记。SLB 的新增订单额需要已签订及金额证据，投标项目或项目个数不能替代金额。

## 四层约束

1. **事实与对象**　沿用[新闻筛选](../scripts/board_news.py)的公司候选。私有任务仅给目标公司、该版标题正文、时间和口径。模型需独立填写主体、观察事件、金额、实物数量、否定限制、理由及可唯一定位的原文。原稿和回答均留在私有环境。公开记录包含原稿版本、模型及提示词版本、证据位置和摘要。
2. **经济含义**　`metric` 对应表中的指定经营指标，`operations` 对应公司直接事项。只有初版新披露且证据同句明确指向该公司和经营变化时，才接受 `up` 或 `down`。方向表达经营改善或恶化。一般业绩、资本、政策、风险和其他渠道单列。明确排除的记 `neutral`，信息不足或互相冲突的记 `abstain`，未评记空。
3. **新增信息**　实值、前值、报道所引共识和修订值分别记录。只接收证据中带有期别、角色标记和登记原始单位的数值。其他单位可私下描述，不能强行换算或补零。四项数字各自保留缺失标志。实值稿内提到的共识只供审计，不能倒推事前共识。
4. **时间与传播**　发表、修订、采集、项目接收、评分完成及服务端可用时间逐项保留。实收使用方还应检查上游就绪时间，按预测截止时可见的最新版本去重。历史补评保持 `historical_only=true`，不应回填已封存预测。来源缺档与有来源但无命中分开处理。

公开特征顺序见 `COLUMNS`。判读向量不控制原稿数量、年龄、热度或首见时间。待评记录不产生有效向量。证据格式与局部措辞可由程序核验，地区、会计合并范围和可比性仍需逐条语义判读。严格门槛可能排除有用的跨句说明或非标准单位。

### 跨稿预期代理

[训练程序](../scripts/board_issuerfit.py) 在判读向量之外另算前值比较和跨稿预期代理。后一项只对同一公司、同一指标、同一统计期和单位的首份实值稿开放。另一篇独立预期稿须在首份实值稿发表前已收到、评分且可用。两稿均需为真实接收的初版，历史补评、修订、同稿引用及后续复述均不能配对。

比较量为 `(实值 − 参照值) / (|实值| + |参照值|)`，参照值分别为前值或合格预期。油砂净停产量按经营影响反向。缺少任一数字或分母为零时留空。首份实值稿时间可能晚于公司实际披露，**跨稿预期代理无法证明市场披露前已知的预期差**。无有效配对时不应将绩效变化归因于预期差。

## 验证

项目根目录运行 `python -m unittest price_query_tests.test_board_issuer`，使用合成文本检查全部 24 家公司的候选、版本、时间、证据、数值和脱敏边界。测试不会调用评分服务。
