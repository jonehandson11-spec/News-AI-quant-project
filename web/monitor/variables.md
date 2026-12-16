# 28 个资产的模型变量表

[搜索与导出](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#assets) · [两油前向预测](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#oil) · [公司回测](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#companies) · [黄金回测](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#gold)

**新增实验**　[28 个资产逐项回测](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#drivers) · [逐项结果和方法](impact.md) · [公司和黄金新闻前向追踪](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#news)

下表保留原始对照模型的输入，便于复核旧结果。最后一列指该对照没有使用的变量，部分已在逐项回测中单独检验。字段数按完整模型的输入列计算，缺失标志、截距和资产身份没有重复计数。公司与黄金另设开盘时段的新闻实验，按事前保存的预测结算。

## 原油与黄金

| 资产 | 预测目标 | 基准输入 | 对照新增 | 字段数 | 待验证，未入模 |
|---|---|---|---|---:|---|
| Brent · BZ=F | 小时收盘到下一小时收盘收益率 | 自身行情与时间 6 项、WTI 1 小时收益率 | 16 项新闻变量，地区词含北海、Forties、Ekofisk | 23 | 北海装船量、近远月价差、盘口深度 |
| WTI · CL=F | 小时收盘到下一小时收盘收益率 | 自身行情与时间 6 项、Brent 1 小时收益率 | 16 项新闻变量，地区词含库欣、二叠纪盆地、美国原油及 EIA | 23 | 库欣库存意外值、仓位变化、盘口深度 |
| COMEX 黄金期货 · GC=F | 当日收盘至下个联合交易日收盘收益率 | 自身 1 日、5 日收益率和 5 日波动率 | UUP、TLT、SPY、Brent、WTI 的前一日收益率，DFII10 变化 | 9 | 黄金期货持仓、央行购金公告 |
| SPDR 黄金基金 · GLD | 当日收盘至下个联合交易日收盘收益率 | 自身 1 日、5 日收益率和 5 日波动率 | UUP、TLT、SPY、Brent、WTI 的前一日收益率，DFII10 变化 | 9 | 基金申赎、折溢价 |

**黄金用日频历史回测。** 纽约时间 09:00 模拟决策，只取之前已结束的行情。UUP、TLT、SPY 分别代表美元、长期美债和美国股票的市场表现。DFII10 是美国 10 年期实际收益率，取至少滞后 7 个自然日的最近两条观测之差，单位为基点。未还原宏观数据首次发布版本，未调整连续期货换月及基金分红。两个标的均未加入新闻。

## 24 家公司

每家公司分别训练扩展窗口岭回归，按月留出测试。预测目标是一个完整交易小时的开盘到收盘收益率。基准先看个股和可用的当地市场代理。**两油**表示增加 Brent 和 WTI 的小时收益率，**油品**表示在两油之上再加 RB=F 汽油、HO=F 超低硫柴油的小时收益率。网页两项变化都相对同一个基准。

| 代码 · 公司 | 基准输入 | 对照新增 | 完整字段数 | 待验证，未入模 |
|---|---|---|---:|---|
| XOM · 埃克森美孚 | XOM、SPY | 两油 → 油品 | 6 | 分部产量、套期保值、经营指引 |
| SHEL · 壳牌 | SHEL、SPY | 两油 → 油品 | 6 | LNG 销售量、分部产量、经营指引 |
| EOG · EOG Resources | EOG、SPY | 两油 → 油品 | 6 | 产量指引、地区价差、意外停产 |
| PAA · Plains All American Pipeline | PAA、SPY | 两油 → 油品 | 6 | 实际输送量、管输费率、运输瓶颈 |
| DHT · DHT Holdings | DHT、SPY | 两油 → 油品 | 6 | 原油轮运价、吨海里、港口拥堵 |
| STNG · Scorpio Tankers | STNG、SPY | 两油 → 油品 | 6 | 成品油轮运价、吨海里、港口拥堵 |
| VLO · Valero Energy | VLO、SPY | 两油 → 油品 | 6 | 炼厂进料结构、开工率、检修 |
| MPC · Marathon Petroleum | MPC、SPY | 两油 → 油品 | 6 | 炼油利润、开工率、检修 |
| SLB · SLB | SLB、SPY | 两油 → 油品 | 6 | 钻机数、客户资本支出、订单 |
| CVX · 雪佛龙 | CVX、SPY | 两油 → 油品 | 6 | 分部产量、炼油利润、经营指引 |
| COP · 康菲石油 | COP、SPY | 两油 → 油品 | 6 | 实现售价、产量指引、资本开支 |
| OXY · 西方石油 | OXY、SPY | 两油 → 油品 | 6 | 产量指引、地区价差、套期保值 |
| PSX · Phillips 66 | PSX、SPY | 两油 → 油品 | 6 | 裂解价差、开工率、检修 |
| KMI · Kinder Morgan | KMI、SPY | 两油 → 油品 | 6 | 管道输送量、费率、合同期限 |
| HAL · Halliburton | HAL、SPY | 两油 → 油品 | 6 | 油服订单、完井活动、客户资本支出 |
| EQNR · Equinor | EQNR、SPY | 两油 → 油品 | 6 | 北海产量、天然气售价、计划检修 |
| TTE · TotalEnergies | TTE、SPY | 两油 → 油品 | 6 | LNG 销量、上游产量、炼化利润 |
| BP · BP | BP、SPY | 两油 → 油品 | 6 | 上游产量、炼化利润、经营指引 |
| CNQ.TO · 加拿大自然资源 | CNQ.TO、XIU.TO | 两油 → 油品 | 6 | 加拿大重油价差、产量指引、停产 |
| ATD.TO · Alimentation Couche-Tard | ATD.TO、XIU.TO | 两油 → 油品 | 6 | 单位燃油毛利、销量、同店收入 |
| 0883.HK · 中国海洋石油 | 0883.HK、恒生指数 | 两油 → 油品 | 6 | 产量目标、实现售价、项目投产 |
| 0386.HK · 中国石化 | 0386.HK、恒生指数 | 两油 → 油品 | 6 | 进料成本、开工率、成品油定价 |
| 0857.HK · 中国石油 | 0857.HK、恒生指数 | 两油 → 油品 | 6 | 分部产量、炼油利润、天然气售价 |
| 2222.SR · 沙特阿美 | 仅 2222.SR | 两油 → 油品 | 5 | 本地股指、产量配额、地区售价 |

在目标小时起点 t 前 15 分钟截断信息。美股、加股和沙特市场取 t−2 小时至 t−1 小时的个股及可用指数代理收益。港股用香港时间 10:30–11:30 的个股和恒生指数收益，分别预测 13:30–14:30 和 14:30–15:30。原油和油品取截止前最近一个完整小时。标题匹配只查新闻覆盖，不参与公司回归。成交量预测波动幅度等独立实验也未并入这个方向模型。

## 两油的 23 个原始输入字段

两油模型比较 Shared Heads 和 Pooled XGBoost。时间 t 之前 15 分钟截止，价格取 t−1 小时已完成的收盘。两油都提前存下预测且事前对照齐全，实际价格到齐才计入页面误差。

| 类型 | 字段 | 计算含义 |
|---|---|---|
| 行情 | `ret_1h_pp`、`ret_3h_pp` | 自身 1 小时、3 小时收盘收益率 |
| 行情 | `range_1h_pp`、`vol_6h_pp` | 高低价差除以前收盘、6 个小时收益率的样本标准差 |
| 行情 | `peer_ret_1h_pp` | 另一种原油最近 1 小时的收益率 |
| 时间 | `ny_hour_sin`、`ny_hour_cos` | 纽约时刻的正弦和余弦 |
| 数量 | `events_1h`、`events_6h` | 过去 1、6 小时内可用的去重标题数 |
| 供需 | `supply_tight`、`supply_ease`、`demand_up`、`demand_down` | 供应收紧、供应放松、需求增强、需求减弱的标签均值 |
| 风险 | `risk_up`、`risk_down` | 风险升级和缓和的标签均值 |
| 语境 | `local_exposure`、`immediate`、`outlook` | 本地市场提及、即时事件、未来预期的标签均值 |
| 时效 | `age_minutes`、`fresh_1h`、`fresh_6h` | 截止时平均稿龄，发表未满 1 小时、6 小时的比例 |
| 方向 | `pressure_1h`、`pressure_6h` | 在有效时限内，先算每篇有效方向净票占比，再取均值 |

新闻由中英关键词规则提取。无入选新闻时两项数量为零，其他字段保留缺失。**本地敞口只统计地区相关的文字证据**，没有接入持仓、真实头寸或盘口深度。新闻方向票与实际价格涨跌分开计算。
