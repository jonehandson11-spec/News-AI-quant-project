# 研究看板与指标

| [Backtest · 历史回测](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/) | [Predict · 前向预测](https://jonehandson11-spec.github.io/News-AI-quant-project/predict/) |
| --- | --- |
| 滚动回测按资产和小时展示。运行记录从 2026-12-17 16:44:32 UTC 后的完整报告提取，重复运行不增加样本。历史新闻按发布时间回放，FT 只用已有档案。GVS 固定样本单独保留原实验范围。 | 先封存再结算。按实际获知结果的 UTC 日期归档，一条记录对应一个资产、起点、研究版本和输入组合。两个预测模型共用该条实际结果。待结算记录只公开数量。 |

页首时间是本次结果导出时间。数据源页单列采集与接收时间。不同版本的起止日期和标的可能不同，比较时先选同一资产、时段和合约。MAE 越小越好。误差变化为正表示变差，改善率为正表示变好。

[云端研究流程](../../docs/cloud-boards.md)由 GitHub Actions 执行。页面在前台时每分钟检查更新，切回页面时也会检查。若显示“备用快照”，页面沿用上次成功读取的数据或 GitHub Pages 随站版本，可能缺少最近的结算。请核对导出时间和最后一个样本时间。

两油与黄金默认展示 GVS 04。[24 家公司](../../docs/issuer-drivers.md)按各自经营指标做 GVS 04 + LLM 判读。[晨报](https://github.com/jonehandson11-spec/News-AI-quant-project/blob/codex/board-data/report.md)按同一公司、同一小时比较纯行情、行情加原双源规则、行情加公司判读。回放允许历史补评，无匹配稿件的小时单列，有稿缺评的小时排除。前向只比较截止前判读已可用、同次签发且三组均已结算的样本。下列专项分析保留原版研究口径。

## 专项分析与早期实验

[Driver impact](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#drivers) · [News forward](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#news) · [逐项结果和方法](impact.md)

**Driver impact** shows a fixed historical release for 28 assets. Choose an asset or export all 257 additions. Step gain compares with the previous model, alone gain with a single addition to baseline, and total gain with all inputs added so far. The displayed intervals resample paired test months. Positive gain means lower error on this tab and on News forward. Original charts show changes in error, with the opposite sign.

**News forward** reads a [signed aggregate feed](https://news-price-query-en.onrender.com/api/news-forward) checked hourly by the research machine. It separates pending forecasts from scored pairs, and reports paired errors for all observations and for matched headlines. There is one opportunity per eligible day. Forecast issuance uses a fixed headline adjustment. Settlement requires a completed, received price bar and can lag until the daily refresh. The checked-in news file is a fallback. Only summary statistics and target times are public.

[Open the monitor on GitHub Pages](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/) · [Open the same view on the price service](https://news-price-query-en.onrender.com/monitor/) · [Research log](../../docs/research-progress.md)

[Companies](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#companies) · [Gold](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#gold) · [Variable map](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#assets) · [中文变量表](variables.md)

The oil view compares market-only and news models for one-hour returns. Select WTI or Brent and either Shared Heads or Pooled XGBoost. Click a point to see both forecast errors. **Biggest setback** and **Best gain** find the largest increase and decrease in absolute error. **Latest** follows new settlements.

The [historical feed](https://news-price-query-en.onrender.com/api/asset-replay) keeps company and gold tests separate. Company regressions use hourly stock and benchmark returns and test the addition of crude, then crude plus refined products. Gold regressions add macro and crude variables to daily price features. Each test uses previously available training months, without issuer or gold news. The last 48 scored observations are shown alongside full test MAEs and the latest fit. Historical data may contain revisions. The dashboard reports the last outcome date separately from the publication time.

## Reading the comparison

- **Training error** comes from one fit reconstructed at the last settled target. The publisher checks the training digest and reproduces both sets of saved predictions. Historical replay and eligible earlier observations are included. The training scatter groups returns in 0.05 percentage point bins. Dot size increases with frequency.
- **Forward error** uses rolling forecasts saved before each target began. The forward sample selector affects the hourly chart, error summaries, forward scatter and CSV. It leaves the training fit fixed. Each hour requires both oils, the sealed paired control and verified outcomes. A missing control never becomes a retrospective prediction. Pending counts apply only to sealed controls.
- **Change in MAE** is the relative change in mean absolute error when the model includes news. A negative value means lower error. The baseline is the market-only MAE for that sample. A zero baseline yields N/A. Error per hour is reported in percentage points. The export and forward calculations use the same four-decimal return series. Training MAEs are calculated before binning and rounded for publication.
- **Match chart scales** uses the same range for both scatter plots. Otherwise each uses its own range, with identical horizontal and vertical units. The two samples differ in size, date and construction. A difference alone cannot establish overfitting or a causal news effect. Partial news coverage and hours with no selected news remain in the comparison.

## Data flow

The research machine checks for changes every 15 minutes while running. Only verified, paired results are sent to the price service. The browser checks the [current feed](https://news-price-query-en.onrender.com/api/training-monitor) once a minute while the page is visible. The feed timestamp records a publisher check. The latest settled hour is displayed separately. Price and source delays can leave the chart unchanged even when the feed is current.

The receiving service verifies a signed, size-limited document. New data stays in memory. A restart temporarily restores the repository snapshot until the next successful update. The browser keeps the most recent valid copy and marks stale or unavailable data. GitHub Pages serves only the allowlisted UI and a fallback snapshot. The research database, raw prices, articles, model parameters and pending forecast values stay off the public feed.

From the repository root, build a clean preview with `python web/build_site.py --output _site` and serve it with `python -m http.server 4187 --bind 127.0.0.1 --directory _site`. Open `http://127.0.0.1:4187/monitor/`. A static local preview uses the packaged snapshot. Live cross-origin reads are enabled for the project's GitHub Pages origin. Run `python -m unittest discover -s price_query_tests` and `node --test web/core.test.mjs` to check the build and service. Install the deployment requirements for signed-update tests.
