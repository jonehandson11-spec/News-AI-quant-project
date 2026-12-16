# Oil, company and gold model monitor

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
