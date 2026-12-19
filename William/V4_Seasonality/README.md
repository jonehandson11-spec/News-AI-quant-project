# V4 ｜ 预测原油一小时波动幅度

[打开 Notebook](./Brent_WTI_Seasonality_V4.ipynb) · [查看 11 个方案的排名](./Brent_WTI_V4_Ranking.csv) · [逐小时预测](./Brent_WTI_V4_Predictions.csv)

V3 发现在 12 月将时段从四小时缩到两小时可以降低误差，但模型同时改变了收缩权重。V4 分开检验这两项改动，并测试相邻时段、中位数回归和移动分组边界。

## 建议保留 NY4，优先跟踪 Shift4

以下改善率均相对固定的 NY4，正数表示绝对收益的平均绝对误差（MAE）下降。每种油的主回放包含 227 个小时，另有 7 个小时仅用于补充检验。

| 模型 | 9 至 10 月改善率 | 12 月 MAE（百分点） | 12 月改善率 | 用途 |
|---|---:|---:|---:|---|
| NY4 | 0.00% | 0.19808 | 0.00% | V2 和 V3 沿用的基准 |
| Shift4 | +0.61% | 0.19604 | +1.03% | 唯一通过早期筛选的方案，分别用四套起点划分时段，取四个预测的平均值 |
| Local3 | −1.21% | 0.19210 | +3.02% | 12 月误差最低，取目标小时和前后各一小时的历史样本中位数 |
| NY2 | −3.08% | 0.19328 | +2.42% | 用来研究更细分组与收缩权重的影响 |

NY2 的 12 月改善中，约 2.26 个百分点来自分组变细，0.16 个百分点来自去掉收缩。早期验证的两部分结果均为负。Shift4 在 12 月前六天改善 2.19%，后六天落后 0.27%，按交易日重抽样的全段改善率区间覆盖零。12 月数据已经参与过前几版研究，仍需新的交易日验证。

![验证与回放的比较](./Brent_WTI_V4_Comparison.png)

## 复现

在 VS Code 中用 Python 3.12 打开 Notebook。第一节给出依赖版本。输入数据已包含在 Notebook 元数据里。运行全部单元可复现结果。设置 `EXPORT=True` 可将结果写入工作目录下的 `V4_Seasonality`，同名文件会更新。

## 单独生成一小时预测

将 [clock_v4.py](./clock_v4.py) 和 [Brent_WTI_V4_Clock.csv](./Brent_WTI_V4_Clock.csv) 放在同一工作目录。脚本使用 Python 标准库。若系统缺少纽约时区数据库，可安装 `tzdata`。下面用历史时间复查 12 月 9 日的 Brent。

```python
from clock_v4 import read_profile, at_hour, attach_outcome

profile = read_profile("Brent_WTI_V4_Clock.csv")
row = at_hour(profile, "Brent", "BZG27.NYM", "2026-12-09T10:00:00-05:00")
print(row["cutoff"], row["NY4"], row["Shift4"])
# 同一合约两笔价格到齐后，再用实际价格计算误差。
# scored = attach_outcome(row, start_price, end_price, "BZG27.NYM")
```

此例在纽约 09:45 截止，预测 10:00 至 11:00 的幅度。NY4 约为 0.348%，Shift4 约为 0.371%。时段表固定使用 2026 年 9 至 10 月样本。调用方负责确认合约有效、市场开市、时间和价格来源正确。接口不自动采集行情，也不判断涨跌方向。

## 诊断表

| 文件 | 内容 |
|---|---|
| [Brent_WTI_V4_Validation.csv](./Brent_WTI_V4_Validation.csv) | 三轮验证，两种油的改善率，以及是否通过早期筛选 |
| [Brent_WTI_V4_Effects.csv](./Brent_WTI_V4_Effects.csv) | 拆分时段宽度、取消收缩对误差改善率的贡献 |
| [Brent_WTI_V4_Daily.csv](./Brent_WTI_V4_Daily.csv) | 12 个交易日相对 NY4 的 MAE 降幅（%） |
| [Brent_WTI_V4_ByHour.csv](./Brent_WTI_V4_ByHour.csv) | 按纽约时间的起始小时统计 MAE。saved_pp 表示该小时对 Shift4 总体误差下降的贡献，单位为收益率百分点 |

主排名表的 `selected` 表示按早期验证规则选中，`dec_rank` 为 12 月重放名次。`refit_gain` 与每天重估的 NY4 比较。逐小时表中 `actual` 保留涨跌正负号，`amp` 为真实幅度，`daily_` 开头的列来自每日重估。时间戳使用 UTC。

[行情来源](https://github.com/jonehandson11-spec/News-AI-quant-project/blob/63d6c210c628756e04c7b79a47b6f30a60193625/web/gvs04/results.json.gz) · [V3 对照版本](https://github.com/jonehandson11-spec/News-AI-quant-project/tree/edc8a21e4758bf1b7289991823ce67647449afa8/William/V3_GARCH)
