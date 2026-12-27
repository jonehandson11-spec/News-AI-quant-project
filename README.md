# News–AI–Quant

News-driven quantitative forecasting research · 新闻驱动量化预测研究

## Start here

| What | Open |
|---|---|
| **Historical training dataset (V4)** | [Canonical data repository](https://github.com/jonehandson11-spec/News-AI-quant-training-data) · [Release files](https://github.com/jonehandson11-spec/News-AI-quant-training-data/releases) — GitHub binary attachment pending; a verified team-only backup is linked from the data repository |
| **Backtest** | [Forecast & Backtest Monitor](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/?view=magnitude) |
| **Predict** | [Forward forecast monitor](https://jonehandson11-spec.github.io/News-AI-quant-project/predict/) |
| **Price Query** | [Price and market-state query](https://news-price-query-en.onrender.com/) |

The real project flow lives in the existing desktop Workflow Studio shared document. There is no separate public Workflow entry. Research PDFs are in Drive, not this execution repository.

## V4 historical reference

Frozen 27 December 2026: 28,262 source article/document IDs, **28,676 unique readable text versions**: Sina 12,779; BBC 6,635; FT 7,766; official 1,496. No encrypted-only active versions. 27,663 time-aligned candidates. V4 is unscored and has not been used for new training. The raw corpus has a verified restricted team backup; GitHub binary attachment is pending. No public full-text release.

唯一正式历史训练底库为 V4，已锁定。历史与实时严格分开；旧评分不得冒充 V4 数据。V4 团队云端备份已核验（数据仓库 README 有入口），GitHub Release 二进制附件待上传。停止 FT 及历史自动爬虫，继续独立的新浪/BBC 实时采集。现有历史数据与预测不重写。

## What is actually in this repository

| Directory | Purpose |
|---|---|
| `crawler/`, `scripts/`, `.github/workflows/` | Live news collection, scoring handoff, model/board execution and checks |
| `news_price_query/` | Price Query service, market-state calculation and price store |
| `web/`, `deploy/` | User-facing website and deployment |
| `docs/` | Technical interface and source documentation |
| `data/`, `historical_news/` | Legacy verification inputs and archived sources, **not V4 training** |
| `research-archive/` | Reproducible earlier contributor research, not execution |
| `tests/`, `price_query_tests/` | Regression and validation |

## Operational reference

- [Live collection](docs/news-collection.md) · [GitHub schedule](.github/workflows/crawl.yml)
- [Prices and market-state](docs/price-store.md) · [Company driver registry](docs/issuer-drivers.md)
- [Model history and evidence](docs/research-progress.md) · [Web and API](web/README.md)
- [Legacy research archive](research-archive/README.md)

Historical backtests are not live returns. The frozen GVS04 research remains historical evidence and is not promoted by this data release. No orders are placed.
