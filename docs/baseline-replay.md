# Price Baseline · Historical replay

**R155 · Read-only snapshot · 29 Dec 2026**  
[Hourly error](#hourly-error) · [Coverage](#coverage) · [Reading the results](#reading-the-results) · [Backtest chart](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/?view=magnitude)

**2,259 historical comparisons** across three panels. Average absolute error was lower for Mix in all three. For the first WTI panel the uncertainty interval includes zero.

这是 GitHub 只读摘要。数据来自封存的历史回放，没有实时预测。Fincept 桌面端的本地工作簿另行保管。

## Hourly error

2026 · absolute return · percentage points · smaller is better  
每个交易日等权，比较同一合约、同一时点的幅度误差。负差代表误差降低。

| Market | Dates | Hours / days | Reference MAE | Mix MAE | Difference (95% interval) |
|---|---|---:|---:|---:|---:|
| WTI | Jun 25 – Aug 20 | 590 / 40 | 0.1700 | 0.1679 | −0.0021 [−0.0065, +0.0020] |
| Gold futures | Jun 25 – Aug 20 | 572 / 40 | 0.1440 | 0.1375 | −0.0065 [−0.0092, −0.0036] |
| WTI | Sep 1 – Dec 16 | 1,097 / 74 | 0.1838 | 0.1771 | −0.0066 [−0.0107, −0.0032] |

<details>
<summary>Show magnitude hit rates · 展开幅度命中率</summary>

| Market | Reference | Mix |
|---|---:|---:|
| WTI · Jun–Aug | 21.15% | 23.00% |
| Gold · Jun–Aug | 19.42% | 23.64% |
| WTI · Sep–Dec | 20.63% | 21.37% |

A hit requires the absolute magnitude error to fall within the frozen tolerance. 这些百分比衡量幅度误差落入原定容差的比例，不表示方向准确率。

</details>

## Coverage

R151 v0.1.3 · private workbook checks, separate from the R150 performance sample.

| Instrument | Horizon | Verified cases |
|---|---|---:|
| WTI | 1 hour | 1 |
| Gold futures | 1 hour | 1 |
| Brent | 1 trading day | 2 |
| NVIDIA, Intel, Qualcomm | Regular session | 1 each |

这 7 个时点只验证数据与计算链路。没有用 7 条样本估算胜率。原始行情、逐条输入和私有参数均留在本地。

## Reading the results

R150 used the frozen v0.1.2 historical calculations. R151 added explanations. R155 checks the import format. The 95% intervals use paired five-session blocks. Markets share dates. The rows do not represent independent live trades.

计算权重用于拆解预测值。表中误差差值来自同样本对照。历史数据缺少当时实际收件证明。

[Project home](../README.md)
