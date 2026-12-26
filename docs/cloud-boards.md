# Cloud backtests and forward settlement · 云端回测与前向结算

## Presentation standard · 长期展示规范

**English first, with concise Chinese explanations.** Apply this to public pages, the README, Workflow labels and resources, and reports for faculty and investors. Start in English even on a Chinese-language device. Keep the language switch and remember only an explicit choice. Use English for primary navigation, chart titles, axes, legends, metric names, table headings, units and status labels. Place a short Chinese explanation beside important definitions, findings and limitations. Update both languages together when a filter, sample, clock or version changes.

每次发布都要在全新浏览器环境和手机宽度核对三个入口，验证默认英文、中文解释、语言切换和跨页记忆。报告需明确资产、时间范围、样本量、对照组、单位、误差方向及限制。历史回放、前向签发与合成示例分栏，标明 UTC 和研究版本，避免把候选模型写成已部署。保留过往报告原件与封存记录。

[Backtest](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/) 与 [Predict](https://jonehandson11-spec.github.io/News-AI-quant-project/predict/) 从同一批已提交的云端结果中分别读取历史回放和前向结算。两页均可在研究电脑关机时更新。页首时间、行情覆盖时间、文章实际收到时间和最后一次结算时间各自保留。

## 读懂公开看板

[Workflow](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/#workflow) 是现有流程的只读状态页。网页在前台时每分钟核对结果，约每五分钟读取主分支最近 60 次公开运行。任务按定时、推送、手动等实际触发方式区分。GitHub 限流时会明确显示无法读取。调度周期不保证实际到达频率，单项来源可能只收到部分数据。

各环节的最近收件、评分完成、评分包签收与签发可以对应不同批次。已结示例的五个时刻来自同一条通过摘要和时间顺序核验的记录。终价可用时刻不代表结算任务执行时刻。最近检查超过一小时会标记滞后，休市或未到窗口不能据此推断为数据故障。FT 暂停，合成示例只在页面内演示时间规则。

[研究汇总](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/#studies) 独立于滚动回放。新增离线研究须经过汇总核验并更新[版本清单](../web/gvs04/research-manifest.json)及摘要，再由原 Pages 流程发布。页面校验失败时不展示该批研究，原回放和前向继续可用。R1、R2 仍为历史探索。要回退展示版本，可恢复上个已验收提交的页面和清单，不需回滚数据分支或重签预测。

## 谁在执行

| 工序 | 执行位置 | 产物 |
| --- | --- | --- |
| 采集与筛选 | GitHub Actions | 新浪、BBC 原稿加密保存在云端，另按 GVS 04 筛出待评稿件。FT 暂停新增。行情由云端独立更新。 |
| 给新稿打分 | 研究电脑定时调用已登录的 Codex 模型 | 只处理已筛选稿件，确认云端逐份收到后释放队列里的全文缓存。保留证据、版本、时间及去重记录。该任务不改评分定义。 |
| 训练、回测 | GitHub Actions | 按发稿及修订时间做历史模拟。分别计算纯行情和加入新闻的误差，固定样本和追加回放分开。 |
| 前向预测与结算 | GitHub Actions | 在预测起点前封存，价格到齐后配对。未及时收到的评分不能回填。 |
| 研究简报 | GitHub Actions | 每次保存时生成[同一批数据的简报](https://github.com/jonehandson11-spec/News-AI-quant-project/blob/codex/board-data/report.md)。报告只读，训练程序不读取报告。 |

评分任务使用 Codex 登录额度。电脑休眠、断网或退出登录会影响新评分。采集、回测、行情更新和已签发预测的结算仍由云端运行。研究电脑不运行第二套定时采集和训练，不需要对外开放端口。

## 运行顺序

1. [新浪与 BBC](../.github/workflows/crawl.yml) 分别运行实时采集与历史回补。原稿加密中转，原油和黄金沿用 [GVS 04](../scripts/board_gvs04.py) 筛选，公司沿用[双源规则](../scripts/board_news.py)确定候选稿件。FT 保持暂停。
2. [研究任务](../.github/workflows/board-cycle.yml) 计划每 10 分钟触发，采集流程完成后也会触发。GitHub 排队可能延迟或跳过某次运行。缺行情、迟到或错过签发时间时会留下空档。对服务限流执行退避。
3. 每次读取 [独立数据分支](https://github.com/jonehandson11-spec/News-AI-quant-project/tree/codex/board-data) 的上一次状态。按各市场日历更新 28 个标的的完整小时行情。在同一个数据提交中保存计算结果、首见时间、待结摘要及状态。发生冲突时拒绝覆盖。
4. 每个 UTC 四小时区间首次运行时做扩展窗口回测。新预测只可在目标起点前最后 15 分钟封存。未来价格到达后，核对当时输入、模型版本、预测摘要和标的，匹配后才计算误差。已结算的行不会被后来的价格修订覆盖。
5. 页面每分钟检查[结果索引](https://raw.githubusercontent.com/jonehandson11-spec/News-AI-quant-project/refs/heads/codex/board-data/current.json)。各文件摘要须与索引相符。网络故障时保留上次有效数据或随站归档，页面会提示状态。

## 原油与黄金的 GVS 04 与 LLM

| 工序 | 输入 | 输出与使用限制 |
| --- | --- | --- |
| 原始判读 | 890 篇历史文章 | 固定 456 份原油、515 份黄金判读。同一篇可以涉及两个类别。原记录为 GPT-6 会话，未标记可调用的模型快照。 |
| 新稿判读 | 内部加密稿件、版本、时间、[原提示词与证据要求](../scripts/board_llm.py) | 研究电脑登录时，专用 Codex 任务每 4 分钟检查队列。有新增才调用模型，记录实际模型 gpt-6.3-astra。模型看不到预测结果、旧分和事后行情。 |
| 云端收件 | 稿件版本、脱敏数值、判读时钟和签名 | [收件端](../web/gvs_inbox.py) 验证签名和字段。原文、摘录及回答全文留在私有研究环境。评分以服务端可用和实际评分完成两者较晚时间为准。离线时新稿待评。 |
| [拟合与复算](../scripts/board_gvsfit.py) | 分月价格、原始特征、事实与经济含义、独立预期证据、时间和传播信息 | 先复算 2,303 个资产小时，对照纯行情与四层版本。逐项核对两种模型共 9,212 个历史输出。原样本按交易时段扩展训练，12 月及新增回放沿用原实验的冻结训练集。 |
| [事前签发和结算](../scripts/board_semantic.py) | 目标开始前 15 分钟已收到的有效价格、及时新闻和判读 | 两油沿用原实时口径，黄金期货及 GLD 按原黄金回测口径扩展。空窗、缺行情、迟到或有稿未评时不能记为完整 LLM 签发。已封存的预测只用当时输入复算。 |

原始对照包含历史 FT。新增回放按可核验的发布或修订时间，允许事后判读，和真实前向分别统计。原油新增预期差只接受不同稿件、同一指标、周期、口径和单位，且在实际公布之前已收到的独立预期。黄金沿用原历史指标，新证据不足时留缺。模型或提示词变化须独立留版，不能用前向结果重写旧分。

云端时钟另设每小时第 18 分钟和第 47 分钟两个检查点，分别检查采集及结算、预测签发。检查点需要 GitHub 可用，不能保证准点。请以实际运行记录及事前封存数核对。时段以 UTC 计，遇休市或缺少必要行情的时段跳过。

原版来源检查按预测截止前最近一次查询判断。过去一小时内完整查询且发现了稿件，或者部分成功且有实际新增的有效稿件，才允许该来源入选。采集受限、已过期、没有成功入库的部分批次，或尚未完成版本核验的稿件均不能进入完整评分。数据源页保留原始批次状态。

## 24 家公司的 GVS 04 与 LLM

同一版稿件涉及多家公司时，LLM 按[每家公司的经营指标](issuer-drivers.md)分别判读。[公司回测](../scripts/board_issuerfit.py)按交易日扩展训练，纯行情、行情加原双源规则、行情加公司判读三组共用相同的训练和测试样本，分别运行共享岭回归和池化 XGBoost。

- **历史回放**按发表或修订时间选稿，允许事后补评。没有匹配稿件的小时保留作对照。有稿但任一判读缺失时，三组共同排除该公司小时，另记缺评。
- **实时前向**要求有匹配稿件，且在预测起点前 15 分钟已收到稿件、完成评分并可用，才签发公司 LLM 预测。只比较同一次签发、同一来源组合、三组均已结算且实际收益一致的公司小时。迟到评分不回填。
- **[晨报](https://github.com/jonehandson11-spec/News-AI-quant-project/blob/codex/board-data/report.md)** 分列回放、前向和逐股覆盖，报告三组 MAE 及非零收益的方向命中率。原版公司规则全样本单列，改善率只用三组共同样本计算。

## 双源规则对照与历史归档

| 项目 | 云端版本 | 原版归档 |
| --- | --- | --- |
| 输入 | 新浪、BBC、分月原油与黄金期货、GLD、24 家公司 | 保留既有三源回测、固定 GVS 样本和历史模拟账本 |
| 模型 | `cloud-h1-v1`，共享岭回归与池化 XGBoost。原油、黄金期货、GLD 和公司分池训练 | 按原来的研究版本及输入组合查询 |
| 新闻 | `dual-text-v1` 规则提取资产、无方向热度、供需与风险等信号，窗口 6 小时，半衰期 1 小时 | 原有规则及历史 LLM 实验不重算 |
| 评估 | 模拟回测按发表或修订时间，前向以已实收且评分完成为准 | 不与云端新签发的预测合算改善率 |

回测以已核验的原版历史价格对为起点，9–10 月用于训练，12 月及新增时段按交易日向前滚动。期货和 GLD 使用同一标的的前收至期末，公司使用小时开盘至收盘。连续黄金只在原版中留作独立对照。原版待结算的 8 条已签发记录通过一次性过渡流程核对对应行情，仅在结算后进入公开记录。

回测图默认比较 XGBoost 纯行情和双源新闻。运行记录另列两种模型的 MAE。回测行数是资产小时数，同一时刻多个资产有共同风险。前向可按模型和输入设置产生多条预测，只有已实收结果参与统计。没有新闻来源时只尝试纯行情。延迟和缺档不得当作无新闻。自动运行仅用于研究，不触发交易。

## 运维核查

- 在 [Actions 记录](https://github.com/jonehandson11-spec/News-AI-quant-project/actions/workflows/board-cycle.yml) 核对运行状态和已发布提交。可从 main 手动触发同一个任务恢复。运行成功不代表该时段一定具备可签发的行情。
- 版本切换前应复核未结摘要。预测数值不写入公开待结文件。结算时从封存当时的数据前缀重算并比对，任何版本变化或数值不一致都隔离。预测归属以首次公开提交时间和原始时间戳双重核验。
- 当前日历覆盖至 2027 年底。换年、更新模型依赖、变更输入表或计价合约前，重新核对日期和时点。项目根目录运行 `python -m unittest discover -s price_query_tests` 可检查研究与页面边界。云端依赖固定在工作流内。
