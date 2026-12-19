# William ｜ 原油一小时预测与全球新闻因子研究

V1–V4 用 Brent 和 WTI 的历史行情检验一小时收益和波动幅度。V5–V6 把研究范围扩大到全球新闻，先检查经济变量的变化能否被识别、同一个事件的多篇报道如何归组，再评估新闻对预测的帮助。

## 原油预测 · V1–V4

我们想回答两个问题。第一，知道此前油价和最新库存公告，能否更准确地预测下一小时的带符号收益？第二，即使涨跌难以判断，能否估计这一小时通常会波动多大？

**主要发现**　V1 中的 AR(1) 与预测零收益几乎打平。V2 加入美国原油库存预期差后，平均绝对误差仅下降约 0.025%。按纽约交易时段估计绝对收益时，误差下降 3.65%，但在追加的七个小时中表现更差。两种任务的基准不同，幅度预测的改善不能用于判断涨跌。

**V3 更新**　加入近期波动后，GARCH 系列的幅度预测仍未超过纽约四小时时段模型（NY4）。两小时时段模型（NY2）在 12 月的平均绝对误差低了 2.42%，在早期验证中却高了 3.08%。暂时保留 NY4，继续用新交易日检验 NY2。

**V4 时段检验**　将四小时分组的起点错开再平均，Shift4 在早期验证中比 NY4 降低 MAE 0.61%，12 月回放降低 1.03%。按交易日重抽样的区间覆盖零，保留 NY4 作基准。

## 全球新闻 · V5–V6

V5 用 100 篇新闻试标十个因子。V6 加入就业和财政政策，扫描同一快照的全部 3,138 篇报道。初审保留 87 篇，暂归为 54 组候选事件，其中 16 组涉及宏观经济或总量政策。本文所列候选仍需独立复核。现有快照缺少历史评分完成时间，尚无法判断新闻能否改善小时级预测。

[查看 12 个主题的覆盖率](./V6_General_News/02_Results/Coverage.csv) · [查看候选事件](./V6_General_News/02_Results/Primary_groups.csv) · [下一批新闻采集说明](./V6_General_News/03_Next_batch/News_Collection_Guide.md)

## 版本导航

| 版本 | 研究问题与方法 | 打开结果 |
| --- | --- | --- |
| [V1 · 模型比较](./V1_Model_Comparison/) | 将同一个一小时收益目标交给 ARIMA、VAR、Ridge、随机森林和 XGBoost 等模型，比较固定参数及每日重估的表现。 | [18 项排名](./V1_Model_Comparison/Brent_WTI_Model_Ranking.csv) |
| [V2 · ARIMAX 与波动幅度](./V2_ARIMAX_and_Magnitude/) | 在 V1 的 AR(1) 上加入公告与跨市场变量，再单独估计一小时绝对收益。 | [41 项排名](./V2_ARIMAX_and_Magnitude/Brent_WTI_V2_Ranking.csv) · [逐小时预测](./V2_ARIMAX_and_Magnitude/Brent_WTI_V2_Predictions.csv) |
| [V3 · GARCH 与时段模型](./V3_GARCH/) | 比较 EWMA、GARCH、GJR-GARCH 和 EGARCH，检验近期波动对幅度和带符号收益预测的帮助。 | [Notebook](./V3_GARCH/Brent_WTI_GARCH_V3.ipynb) · [19 项排名](./V3_GARCH/Brent_WTI_V3_Ranking.csv) · [逐小时预测](./V3_GARCH/Brent_WTI_V3_Predictions.csv) |
| [V4 · 时段与季节性](./V4_Seasonality/) | 比较 11 种时段模型，分开检验时段宽度、分组起点和收缩权重。 | [Notebook](./V4_Seasonality/Brent_WTI_Seasonality_V4.ipynb) · [模型排名](./V4_Seasonality/Brent_WTI_V4_Ranking.csv) · [预测图表](./V4_Seasonality/Brent_WTI_V4_Comparison.png) |
| [V5 · 通用因子试标](./V5_General_News_Factors/) | 随机抽取 60 篇，另按主题补选 40 篇，检查十个因子的方向、覆盖和判读分歧。 | [Notebook](./V5_General_News_Factors/General_News_Factors_V5.ipynb) · [因子定义](./V5_General_News_Factors/01_Design/Factor_Codebook.csv) · [离线复核页](./V5_General_News_Factors/04_Human_Review/V5_Human_Review.html) |
| [V6 · 全球新闻全量筛查](./V6_General_News/) | 对 3,138 篇新闻提取 12 个主题，整理变化线索、重复报道、预期差和数据冲突。 | [Notebook](./V6_General_News/General_News_V6.ipynb) · [数值案例](./V6_General_News/02_Results/Numeric_cases.csv) · [采集模板](./V6_General_News/03_Next_batch/News_Template.csv) |

每个版本的目录都保留独立的 Notebook、结果和运行说明。仅查看结论时，可以直接打开各版本的 README 和 CSV。复现时，请将对应版本下载到本地，使用 Python 3.12 打开 Notebook 并运行全部单元。离线复算需要的数据随 Notebook 保存。V5 的复核页请下载后在浏览器中打开。V6 如需重新提取全文，可按该版 README 的说明加载团队原始 CSV。

## V1–V4 从行情到评分

1. **固定目标。** 在同一个交割月内，用起点到一小时后两次收盘价计算收益率。正负号保留在收益预测中，幅度预测取绝对值。
2. **限定信息。** 在目标起点前 15 分钟停止取数。例如 09:45 决策，预测 10:00 至 11:00。09:00 至 10:00 尚未结束，最近可用的完整小时截至 09:00。
3. **按时间选模型。** 2026 年 9 月 24 日至 10 月 30 日每种油有 497 个小时。三轮验证分别用前 10、15、20 个交易日训练，再验证接下来的 5 个交易日。
4. **比较同一批小时。** 12 月 2 日至 17 日，每种油有 227 个小时，覆盖 12 个交易日。V2 另用同一快照的报价补出每种油 7 小时，单独标记为扩展窗口。
5. **检查结果有多稳定。** 每次将同一天的两种油和全部小时一起抽样。表中的 MAE 是以收益率百分点计的平均绝对误差，越低越好。相对改善率为正表示优于该行的基准。

## V1–V4 如何理解预测结果

| 任务 | 参考模型 | 候选模型 | 参考 MAE | 候选 MAE |
| --- | --- | --- | ---: | ---: |
| V1 带符号收益 | 零收益 | AR(1)，12 月排名第一 | 0.312892 | 0.312887 |
| V2 带符号收益 | AR(1) | AR(1) 与库存 ARIMAX 等权，早期验证选出 | 0.312887 | 0.312810 |
| V2 绝对收益 | 各油训练期绝对收益中位数 | 纽约四小时时段分组，早期验证选出 | 0.205575 | 0.198077 |
| V3 绝对收益 | NY4 | NY2，12 月误差最低 | 0.198077 | 0.193282 |
| V3 绝对收益 | NY4 | 先按时段调整再用 GARCH，按训练期校准 | 0.198077 | 0.198569 |
| V4 绝对收益 | NY4 | Shift4，早期验证选出 | 0.198077 | 0.196042 |

12 月曾用于多轮诊断。排行榜反映历史回放表现，下一步应在新的交易日先保存预测，等同一合约的实际收益可得后再评分。重点记录行情、新闻和评分的首次可用时间。当前样本中没有按时完成 LLM 评分的原油小时，无法判断实时新闻语义的增量。

**数据来源**　[团队项目](https://github.com/jonehandson11-spec/News-AI-quant-project) · [GVS 04 固定快照](https://github.com/jonehandson11-spec/News-AI-quant-project/blob/63d6c210c628756e04c7b79a47b6f30a60193625/web/gvs04/results.json.gz) · [提交 63d6c21](https://github.com/jonehandson11-spec/News-AI-quant-project/commit/63d6c210c628756e04c7b79a47b6f30a60193625)
