# 新闻与行情预测研究

我们研究新闻在多大程度上能改善收益方向与波动幅度预测。覆盖 Brent、WTI、黄金期货、黄金 ETF 和 24 家公司。

| 研究看板 | 可以查看 |
| --- | --- |
| [**Backtest · 历史回测**](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/#studies) | 查看 21,811 个新闻版本的同样本对照、R1 方向与幅度、R2 黄金研究。切回滚动回测可查逐小时误差。 |
| [**Predict · 前向预测**](https://jonehandson11-spec.github.io/News-AI-quant-project/predict/) | 对照事前封存的预测与实际收益，按结算日、合约和模型版本查误差。待结算只显示数量。 |
| [**Workflow · 流程状态**](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/#workflow) | 核对采集、评分、签发、结算时钟与自动任务。合成示例单列。 |

三个视图支持中英文和 UTC 时间。滚动结果按云端批次更新，封存研究按版本发布，R1 和 R2 尚未部署。平均绝对误差（MAE）以百分点计，越低越好。

[最新研究简报](https://github.com/jonehandson11-spec/News-AI-quant-project/blob/codex/board-data/report.md) · [查询历史行情](https://news-price-query-en.onrender.com/) · [运行流程](docs/cloud-boards.md) · [研究记录](docs/research-progress.md)

## 从新闻到预测

1. [采集新闻](docs/news-collection.md)并去重，分别记录发布时间和实际收到时间。前向模拟只使用预测截止前可用的信息。
2. 按交易时间对齐行情和新闻。分月期货研究用同一交割月计算窗口收益，保留无新闻时段。
3. [云端研究流程](docs/cloud-boards.md)用共享岭回归和池化 XGBoost 评估新闻。两油、黄金期货和 GLD 比较纯行情与加入 GVS 04 判读的预测。
4. [24 家公司](docs/issuer-drivers.md)按各自的经营指标做 GVS 04 + LLM 判读。同一批公司小时分别测试纯行情、行情加原双源规则、行情加公司判读。晨报分列有新闻、无匹配新闻和缺评的样本数。回放允许历史补评，有稿缺评时三组共同排除该小时。
5. 前向模拟先封存预测，待实际行情到齐后配对计算误差。公司前向只比较截止前判读已可用、同次签发且三组均已结算的样本。监控展示研究结果，不执行交易。

原版[三源新闻对照](docs/research/three-source-replay.md)和[事件聚类与时间衰减](docs/research/event-decay.md)单独存档。

## 新闻采集、两套数据库与代码包

历史训练和实时预测分开计时。新浪与 BBC 在云端采集。新增 GVS 判读由研究电脑上的专用 Codex 任务完成，云端接收经验证的脱敏数值。电脑离线时新稿待评，云端继续检查行情、回测和结算。历史补采和迟到评分不会改写已经封存的预测。

| 链路 | 数据库 | 入库和使用规则 |
| --- | --- | --- |
| **历史 / Past** | `tri_history.sqlite3`，私有研究库 · [核心表结构](docs/collector-labs/past-core.schema.sql) | 历史采集按来源和时间窗翻页，保存原始发布时间、版本、采集凭据及去重键。用于按时间切分的训练和回测；回补时间不是过去的实际可用时间。 |
| **实时 / Live** | `stream.sqlite3`，私有研究库 · [核心表结构](docs/collector-labs/live-core.schema.sql) | 实时采集只滚动抓新稿，记录实际收件和完成评分的时间，区分新稿、修订、重复与来源不可用。两项实际时间都不晚于预测截止才可用于当期预测；缺来源时降级，不把缺数当零。 |

[数据库与采集说明](docs/news-collection.md) · [公开采集调度](.github/workflows/crawl.yml) · [公开中转状态索引（不含明文正文）](https://github.com/jonehandson11-spec/News-AI-quant-project/blob/codex/news-relay/relay/index.json)

两个库的原始数据保存在研究环境，不在公开仓库提供下载。表结构文件可以创建空库，便于核对字段，不包含任何真实记录。仓库已有的旧数据库快照不代表这两个库，也不用于实时预测。

| 来源 | 历史采集入口 | 实时采集入口 | 状态 |
| --- | --- | --- | --- |
| 新浪财经 | [历史回溯与分页](scripts/relay_history.py) · [新浪解析器](crawler/sina_impl/) | [实时采集与加密中转](scripts/cloud_relay.py) · [新浪采集器](crawler/sina.py) | 现行 |
| BBC | [历史回溯与分页](scripts/relay_history.py) · [BBC 解析器](crawler/bbc_impl/) | [实时采集与加密中转](scripts/cloud_relay.py) · [BBC 采集器](crawler/bbc.py) | 现行 |
| EIA 官方库存发布 | [Past：按各期原始公告回溯](docs/collector-labs/README.md#eia-weekly-petroleum-status-report) | [Live：官方发布收件](docs/collector-labs/eia_wpsr.py) · [测试](docs/collector-labs/test_eia_wpsr.py) | 两条官方入口实跑通过；本次实时读到的为已发布旧报告，不计作当时可用，未上线 |
| GOV.UK 能源制裁公告 | [Past：按公开 API 日期窗口回溯](docs/collector-labs/README.md#govuk-oil-policy-announcements) | [Live：按实际响应时间记收件](docs/collector-labs/govuk_oil_press.py) · [测试](docs/collector-labs/test_govuk_oil_press.py) | 两条采集入口已验收；实时样本尚无命中，未上线 |
| 欧盟理事会官方公告 | 官方历史索引测试未通过 | [RSS 探针代码](docs/collector-labs/council_eu_rss.py) | 仅保留试验包；不计为双链路或启用来源 |
| Financial Times | 暂停新增 | 暂停新增 | 保留历史研究记录，不再自动采集 |

## 本地核验与预览

在仓库根目录用 Python 3.10 或更高版本运行。以下命令使用[汇总数据](docs/research/metrics.json)和仓库快照，无需下载行情或配置账号。

```sh
python docs/research/check_metrics.py
python web/build_site.py --output _site
python -m http.server 4187 --bind 127.0.0.1 --directory _site
```

本地预览地址为 `http://127.0.0.1:4187/`，两个看板的路径分别为 `/gvs04/` 和 `/predict/`。联网时读取云端结果，连接失败时使用随站快照。

[行情建库](docs/price-store.md) · [网页与 API](web/README.md) · [新闻事件查询](docs/news-price-query.md) · [部署说明](deploy/README.md)
