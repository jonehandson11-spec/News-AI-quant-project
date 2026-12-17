# 新闻与行情预测研究

新浪财经、BBC 和 Financial Times 的新闻，能为下一小时的收益率预测增加多少信息？我们在相同的资产和交易时段，对比只用行情与加入新闻后的预测误差。研究覆盖 Brent、WTI、黄金期货、黄金 ETF 和 24 家公司。

**[打开 GVS 04 回测看板](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/)** · **[打开预测监控](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/)** · [查询历史行情](https://news-price-query-en.onrender.com/) · [查看研究记录](docs/research-progress.md)

## 从哪里看结果

| 想了解什么 | 入口 |
| --- | --- |
| 同一小时两版模型差多少？ | 打开[中英文回测看板](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/)，选择资产、模型和样本期。点击分布柱可筛选小时，选择曲线上的节点可定位误差、新闻数量和行情。公开版按页首时间显示快照，前向模拟只含已结算记录。 |
| 某个小时为什么预测偏差大？ | 在[两油预测](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#oil)选择资产和模型，点击时点对照实际收益与两组预测。 |
| 每个资产用了哪些变量？ | 查[资产变量表](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#assets)，再看[逐项回测](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#drivers)中的 257 项增量测试。 |
| 公司和黄金的结果在哪里？ | [公司回放](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#companies)和[黄金回放](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#gold)展示行情模型。[新闻前向实验](https://jonehandson11-spec.github.io/News-AI-quant-project/monitor/#news)单列已结算与待结算样本。 |

**注意指标方向。** 两油页的 MAE 变化率为负，表示平均绝对误差下降。变量增量和新闻前向页的改善率为正，表示误差下降。[指标定义与更新频率](web/monitor/README.md)

## 从新闻到预测

1. [采集新闻](docs/news-collection.md)并去重，分别记录发布时间和实际收到时间。前向模拟只使用预测截止前可用的信息。
2. 按交易时间对齐行情和新闻。分月期货研究用同一交割月计算窗口收益，保留无新闻时段。
3. 将行情与新闻特征合并，比较共享岭回归和池化 XGBoost。历史实验包括[三源新闻对照](docs/research/three-source-replay.md)和[事件聚类与时间衰减](docs/research/event-decay.md)。
4. 前向模拟先保存预测，待实际行情到齐后配对计算误差。监控展示研究结果，不执行交易。

## 本地核验与预览

在仓库根目录用 Python 3.10 或更高版本运行。以下命令使用[汇总数据](docs/research/metrics.json)和仓库快照，无需下载行情或配置账号。

```sh
python docs/research/check_metrics.py
python web/build_site.py --output _site
python -m http.server 4187 --bind 127.0.0.1 --directory _site
```

打开 `http://127.0.0.1:4187/gvs04/` 查看回测，或访问 `/monitor/` 查看预测监控。完整训练和定时采集在独立研究环境运行。

[行情建库](docs/price-store.md) · [网页与 API](web/README.md) · [新闻事件查询](docs/news-price-query.md) · [部署说明](deploy/README.md)
