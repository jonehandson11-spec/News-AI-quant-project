# News–AI–Quant

News and market forecasts — research project. 新闻驱动量化预测研究。

## Start here | 四个入口

| | Open |
|---|---|
| **1. Historical training database · V4** | [Canonical data repository](https://github.com/jonehandson11-spec/News-AI-quant-training-data) · [Data release](https://github.com/jonehandson11-spec/News-AI-quant-training-data/releases) |
| **2. Backtest** | [Forecast & Backtest Monitor](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/?view=magnitude) |
| **3. Predict** | [Forward forecast monitor](https://jonehandson11-spec.github.io/News-AI-quant-project/predict/) |
| **4. Workflow** | [Live workflow](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/#workflow) |

### V4 — Frozen historical training reference · 27 December 2026

**28,676 unique readable text versions / 28,262 source article or document IDs.** Sina 12,779 · BBC 6,635 · FT 7,766 · official records 1,496. No encrypted-only active versions. 27,663 time-aligned candidates; precise clock and receipt restrictions still apply. The SQLite database is frozen; GitHub release upload is pending verification.

V4 是唯一指定的历史训练底库，已锁定。原始新闻和评分分开，目前未重新评分或训练。实时数据链路、历史回测及前向预测仍独立。此前版本不再是正式训练入口。数据库所在 GitHub 仓库限制访问，公开项目仅提供清单和入口。

<details>
<summary>Project guide and technical documentation | 项目资料与目录</summary>

Can news improve forecasts of **direction** and **move size** beyond what prices already tell us? The core research universe is Brent, WTI, gold futures and 19 companies. GLD and the 24-company historical experiments are exploratory, not the formal asset universe.

我们用相同的预测时点和行情，分别检验新闻能否提高涨跌判断、降低波动幅度误差。历史回放和事前预测分开计分。

[**Forecast & Backtest Monitor →**](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/) · [Workflow](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/#workflow)

In **Backtest**, switch between **1 hour** and [**1 day**](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/?horizon=1d). Each daily point uses the original forecast from one session to the next. Select a point to see both UTC times, the returns and the forecast minus actual in percentage points. **Forward** shows settled hourly forecasts issued before the window.

历史回测可切换 1 小时和 1 个交易日。日频共 3,078 个资产日，取自原版分层 GVS 04 回测。滚轮或双指缩放，左右拖动，点击时点后用方向键逐日核对。偏差为预测减实际，正数表示预测偏高。真实前向目前仅有小时结算。

<details>
<summary>Research and operations · 研究与运行记录</summary>

[Research brief](docs/research-progress.md) · [Cloud operations log](https://github.com/jonehandson11-spec/News-AI-quant-project/blob/codex/board-data/report.md) · [Price lookup](https://news-price-query-en.onrender.com/) · [Methods and maintenance](docs/cloud-boards.md)

</details>

## Technical project map

| Need | Canonical location |
| --- | --- |
| **View results** | [Forecast & Backtest Monitor](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/) · [Workflow](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/#workflow) |
| **Latest research and evidence** | [Research progress](docs/research-progress.md) · [Frozen research release](web/gvs04/research-manifest.json) · [Metrics verification](docs/research/check_metrics.py) |
| **Data and collectors** | [Collection architecture](docs/news-collection.md) · [Historical schema](docs/collector-labs/past-core.schema.sql) · [Live schema](docs/collector-labs/live-core.schema.sql) · [Collector labs](docs/collector-labs/README.md) |
| **Prices, models, and front end** | [Price-store guide](docs/price-store.md) · [Cloud forecast operations](docs/cloud-boards.md) · [Web and API](web/README.md) · [Price-query tests](price_query_tests/) |
| **Research archive (not production)** | [Research archive: William and Liu](research-archive/README.md) · [Original frozen paths](https://github.com/jonehandson11-spec/News-AI-quant-project/tree/7ec09340013f41dfb8c6b12d58da416f8392ab58) · [Three-source replay](docs/research/three-source-replay.md) · [Event clustering](docs/research/event-decay.md) |

**Current architecture:** news → reusable economic event facts → asset-specific price drivers → traditional factors + event features → direction and magnitude forecasts. The multi-fact interface is a research candidate, not an already validated forecasting upgrade.

**使用说明：** 日常只从上面的入口进入。早期个人研究、回测、脚本及冻结样本属于研究档案，不应直接覆盖当前模型。公开库不包含新的私有评分库；FT 新采集仍暂停。预测效果以同一测试时点、同口径对照和独立样本为准。

## Repository layout

| Directory | Role |
| --- | --- |
| `crawler/`, `scripts/`, `.github/workflows/` | Collection, scoring handoff and scheduled operations |
| `news_price_query/` | Canonical price lookup and market-state functions |
| `web/` | User-facing monitor and price-query site |
| `docs/` | Architecture, research methods and evidence index |
| `data/`, `historical_news/`, `ftnews_update/` | Legacy input artifacts and validation snapshots — not the canonical training dataset |
| `research-archive/` | Earlier contributor studies, preserved unchanged; use frozen commit for old paths |
| `price_query_tests/`, `tests/`, `deploy/` | Verification and deployment |

中文：历史贡献者资料已合并到 research-archive，不再散落在根目录。历史数据正式入口为 V4；旧版只用于必要的验证或来源追溯，重复副本待云端校验后清理。

## What the archive shows

On **3,078 matched asset-days**, layered GVS lowered XGBoost return MAE from 1.545289 to 1.543575 percentage points. Shared Ridge moved the other way, from 1.575628 to 1.609920. These are historical results from [release 2026-12-26.1](web/gvs04/research-manifest.json). R1 and R2 remain research candidates. No trades are placed.

MAE 是平均绝对误差，单位为收益率百分点，越低越好。同一批日频样本中，XGBoost 的误差小幅下降，Shared Ridge 反而上升。这个结果尚不能证明新闻带来稳定的前向增益。

## How a forecast is evaluated

1. **Collect.** [The collectors](docs/news-collection.md) deduplicate articles, track revisions and preserve publication and receipt times separately.
2. **Review.** A dedicated Codex task on the research computer scores eligible text. The cloud accepts verified numerical features. If the reader is offline, reviews wait while cloud checks and settlement continue.
3. **Align.** Use the same delivery contract at both ends of a futures window. Keep no-news controls separate from missing reviews. [Company drivers](docs/issuer-drivers.md) determine which company events qualify.
4. **Compare.** Shared Ridge and pooled XGBoost use the same test keys within a comparison. Company forecasts need all three arms, matching issue times and settled outcomes.
5. **Seal.** Inputs must be available by cutoff. Prices observed later settle the forecast. Late reviews never change it.

新闻发布时间用于历史研究。前向预测还要求实际收件和评分都赶在截止前。无相关新闻、缺评和来源不可用是三种不同状态。

## Data and coverage

| Data | Clock and use |
| --- | --- |
| [Past database schema](docs/collector-labs/past-core.schema.sql) · `tri_history.sqlite3` | Historical publication, revision and collection times. Backfilled research only. |
| [Live database schema](docs/collector-labs/live-core.schema.sql) · `stream.sqlite3` | Actual receipt and scoring availability. No retrospective issuance. |

The schemas create empty databases. V4 is the canonical historical reference. Older snapshots are not current training inputs and do not power live forecasts.

| Source | Historical | Live | Status |
| --- | --- | --- | --- |
| Sina Finance | [Archive](scripts/relay_history.py) · [Parser](crawler/sina_impl/) | [Relay](scripts/cloud_relay.py) · [Collector](crawler/sina.py) | Active |
| BBC | [Archive](scripts/relay_history.py) · [Parser](crawler/bbc_impl/) | [Relay](scripts/cloud_relay.py) · [Collector](crawler/bbc.py) | Active |
| EIA | [Weekly releases](docs/collector-labs/README.md#eia-weekly-petroleum-status-report) | [Reader](docs/collector-labs/eia_wpsr.py) · [Tests](docs/collector-labs/test_eia_wpsr.py) | Research only. A late retrieval cannot establish advance availability. |
| GOV.UK | [Policy archive](docs/collector-labs/README.md#govuk-oil-policy-announcements) | [Reader](docs/collector-labs/govuk_oil_press.py) · [Tests](docs/collector-labs/test_govuk_oil_press.py) | Research only. No qualifying live event yet. |
| EU Council | Historical index unverified | [RSS probe](docs/collector-labs/council_eu_rss.py) | Experimental |
| Financial Times | Existing archive only | Paused | No new collection |

新浪与 BBC 在云端采集。FT 暂停新增，官方发布源仍处于研究阶段。各环节时间统一显示为 UTC。

[Schedule](.github/workflows/crawl.yml) · [Relay index](https://github.com/jonehandson11-spec/News-AI-quant-project/blob/codex/news-relay/relay/index.json) · [Three-source replay](docs/research/three-source-replay.md) · [Event clustering and decay](docs/research/event-decay.md)

## Local verification

From the repository root, use Python 3.10 or later. These steps check [archived metrics](docs/research/metrics.json) and build the local site without credentials.

```sh
python docs/research/check_metrics.py
python web/build_site.py --output _site
python -m http.server 4187 --bind 127.0.0.1 --directory _site
```

Open the [Monitor](http://127.0.0.1:4187/gvs04/) or [Workflow](http://127.0.0.1:4187/gvs04/#workflow). The online feed refreshes while the page is visible. Offline views label saved data.

[Price storage](docs/price-store.md) · [Web and API](web/README.md) · [News event queries](docs/news-price-query.md) · [Deployment](deploy/README.md)

</details>
