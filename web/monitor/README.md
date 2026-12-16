# Oil model monitor

[Open the monitor on GitHub Pages](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/) · [Open the same view on the price service](https://news-price-query-en.onrender.com/monitor/) · [Research log](../../docs/research-progress.md)

The monitor compares two inputs to the same model for a one-hour crude oil return. Select WTI or Brent, then Shared Heads or Pooled XGBoost. The hourly plot uses one slot per settled observation. A break in the line marks a missing hour. Select a point to inspect both forecasts. **Biggest setback** and **Best gain** select the largest increase and decrease in absolute error from including news. **Latest** follows new settlements.

## Reading the comparison

- **Training error** comes from one fit reconstructed at the last settled target. The publisher checks the training digest and reproduces both sets of saved predictions. Historical replay and eligible earlier observations are included. The training scatter groups returns in 0.05 percentage point bins. Dot size increases with frequency.
- **Forward error** uses rolling forecasts saved before each target began. The forward sample selector affects the hourly chart, error summaries, forward scatter and CSV. It leaves the training fit fixed. Each hour requires both oils, the sealed paired control and verified outcomes. A missing control never becomes a retrospective prediction. Pending counts apply only to sealed controls.
- **Change in MAE** is the relative change in mean absolute error when the model includes news. A negative value means lower error. The baseline is the market-only MAE for that sample. A zero baseline yields N/A. Error per hour is reported in percentage points. The export and forward calculations use the same four-decimal return series. Training MAEs are calculated before binning and rounded for publication.
- **Match chart scales** uses the same range for both scatter plots. Otherwise each uses its own range, with identical horizontal and vertical units. The two samples differ in size, date and construction. A difference alone cannot establish overfitting or a causal news effect. Partial news coverage and hours with no selected news remain in the comparison.

## Data flow

The research machine checks for changes every 15 minutes while running. Only verified, paired results are sent to the price service. The browser checks the [current feed](https://news-price-query-en.onrender.com/api/training-monitor) once a minute while the page is visible. The feed timestamp records a publisher check. The latest settled hour is displayed separately. Price and source delays can leave the chart unchanged even when the feed is current.

The receiving service verifies a signed, size-limited document. New data stays in memory. A restart temporarily restores the repository snapshot until the next successful update. The browser keeps the most recent valid copy and marks stale or unavailable data. GitHub Pages serves only the allowlisted UI and a fallback snapshot. The research database, raw prices, articles, model parameters and pending forecast values stay off the public feed.

From the repository root, build a clean preview with `python web/build_site.py --output _site` and serve it with `python -m http.server 4187 --bind 127.0.0.1 --directory _site`. Open `http://127.0.0.1:4187/monitor/`. A static local preview uses the packaged snapshot. Live cross-origin reads are enabled for the project's GitHub Pages origin. Run `python -m unittest discover -s price_query_tests` and `node --test web/core.test.mjs` to check the build and service. Install the deployment requirements for signed-update tests.
