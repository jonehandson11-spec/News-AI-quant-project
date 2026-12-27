# V3 ｜ 近期波动能否改善 Brent 与 WTI 的一小时预测？

先读 [Notebook 的 Abstract 和模型原理](./Brent_WTI_GARCH_V3.ipynb)。其中有一个 12 月 9 日 Brent 下跌 0.823% 的例子，演示为什么预测涨跌幅度和预测正负方向需要分开评价。

## 核心结论

按纽约时间每四小时分组的 NY4 在早期验证中误差最低。12 月两小时时段模型 NY2 的幅度误差最小，但它在早期落后于 NY4。近期波动带来的增量尚不稳定，建议继续以 NY4 为幅度基准，同时在新交易日验证 NY2 和校准后的 NY+GJR。

| 幅度预测方案 | 9 至 10 月三折验证 MAE | 12 月主回放 MAE | 12 月相对 NY4 的误差变化 |
|---|---:|---:|---:|
| NY4 | 0.21330 | 0.19808 | 基准 |
| NY2 | 0.21987 | 0.19328 | 低 2.42% |
| NY+GARCH | 0.22170 | 0.20680 | 高 4.40% |
| NY+GARCH，经训练期校准 | 0.21661 | 0.19857 | 高 0.25% |
| NY+GJR，经训练期校准 | 0.21795 | 0.19829 | 高 0.11% |

带符号收益的 AR(1) 误差为 0.312887 个百分点，始终预测零的误差为 0.312892。加入波动权重后，带符号收益的误差没有下降。每个任务独立比较，幅度 MAE 与带符号收益 MAE 不能混合排名。

![相对 NY4 的幅度 MAE 增幅，越低越好](./Brent_WTI_V3_MAE.png)

## 复现与数据范围

在 VS Code 选择 Python 3.12，按 Notebook 第 1 节准备依赖后运行全部单元。输入快照和已执行输出都在 Notebook 里。默认不写文件。运行前设置 `EXPORT=True` 可在工作目录下生成 `V3_GARCH`，写入六张结果表与一张图，更新同名结果。

2026 年 9 月 24 日至 10 月 30 日每种油有 497 个小时。12 月 2 日至 17 日主回放每种油 227 个小时，追加 7 个小时来自 12 月 17 日。目标开始前 15 分钟停止取数，假设整点收盘即可获得行情。每个小时的结果按同一交割合约计算。12 月这 12 个交易日已在 V2 使用，后续需要新数据检验。

## 文件导航

| 文件 | 读法 |
|---|---|
| [Brent_WTI_V3_Ranking.csv](./Brent_WTI_V3_Ranking.csv) | 11 行幅度与 8 行带符号收益。各任务的 rank 单独计算。gain_pct 为误差降幅，正数越大越好，和上图增幅的符号相反。early 为早期验证，extra 为追加时段，all 为两段回放合计。EIA@0.5 沿用 V2，早期列留空 |
| [Brent_WTI_V3_Predictions.csv](./Brent_WTI_V3_Predictions.csv) | 每行一个油种和目标小时。时间为 UTC。part 为 later 时属于主回放，extension 为追加。actual 保留正负，评估幅度时要取绝对值。var_ 为条件二阶矩，cal_ 为校准幅度 |
| [Brent_WTI_V3_Calibration.csv](./Brent_WTI_V3_Calibration.csv) | 训练段拟合的每油缩放系数及补充实验的误差，与原始 NY4 比较 |
| [Brent_WTI_V3_Direction.csv](./Brent_WTI_V3_Direction.csv) | 实际值和各参评预测均非零的 398 行。hits 为命中次数，up_pct 为实际上涨比例 |
| [Brent_WTI_V3_Variance.csv](./Brent_WTI_V3_Variance.csv) | 方差的 QLIKE 损失，越小越好。delta 为相对时段基准的损失差 |
| [Brent_WTI_V3_Fits.csv](./Brent_WTI_V3_Fits.csv) | F1 到 F3 为早期验证，fixed 为 12 月使用的参数。普通 GARCH 没有 gamma 项 |

[固定行情快照](https://github.com/jonehandson11-spec/News-AI-quant-project/blob/63d6c210c628756e04c7b79a47b6f30a60193625/web/gvs04/results.json.gz) · [William 的 V2](https://github.com/jonehandson11-spec/News-AI-quant-project/tree/56e6ef45bbd5cdfa1bd2a110ab42a66dcc64dd5f/William/V2_ARIMAX_and_Magnitude)
