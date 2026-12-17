# 新闻采集与研究数据库

[项目首页](../README.md) · [回测看板](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/) · [两路云端采集记录](../actions/workflows/crawl.yml)

## 正在运行的入口

| 来源 | 采集位置 | 持续采集 | 历史回溯 |
| --- | --- | --- | --- |
| 新浪财经 | GitHub Actions | 滚动取最新稿 | 按发布时间游标回溯 |
| BBC | GitHub Actions | 滚动取最新稿 | 沿商业栏目历史页回溯，记录修订时间 |
| Financial Times | 本机 LTC | 按小时尝试，受限时只保留公开标题 | 独立的本机历史队列，保留原始时间和收件回执 |

[云端定时任务](../.github/workflows/crawl.yml)每 15 分钟计划触发，按源约每小时运行历史任务。排队、站点退避或缺稿会改变实际频率。旧版样本总量上限已退出主流程。云端不依赖本机开机，最近七天的批次可从中转索引追补。公开分支包含加密批次、去重链接及状态。收件私钥、FT 订阅会话和新稿正文留在本机。

- 实时库 `stream.sqlite3` 记录收到和评分的真实时刻。超过六小时后才送达的公共源稿件转入历史流程。FT 标题独立标记，不计作正文。
- 历史库 `tri_history.sqlite3` 保留发布时间及采集凭据。修订和版本冲突单列。历史补稿不能追写已签发预测。
- 本机开机、联网且用户会话可用时接收云端批次，并执行 FT 任务。FT 若遇访问拒绝，正文任务将暂停。登录页可读或 RSS 成功不能证明后台正文可采。

## 旧版共享快照

以下下载说明仅适用于此前已封存的仓库快照。旧版手工导入流程不参与当前定时采集。查看新实验请使用看板上的快照时间。

## 下载和在 DBeaver 中打开

1. 打开 [data/news.sqlite3](../data/news.sqlite3)，使用 GitHub 文件页的 **Download raw file** 下载原始文件。也可以点击仓库的 **Code → Download ZIP**，解压后使用其中的 `data/news.sqlite3`。
2. 在 DBeaver 中选择 **新建数据库连接 → SQLite**。
3. 在数据库文件路径中选择下载的 `news.sqlite3`，完成连接。SQLite 无需服务器地址、账号或密码。
4. 展开 **Tables → news**，右键查看数据；或者打开 [queries.sql](../queries.sql) 执行常用查询。

也可下载 [data/news.csv](../data/news.csv)，用 Excel、文本编辑器或其他分析工具打开。CSV 使用带 BOM 的 UTF-8，包含与 SQLite 相同的八个字段及全文；GitHub 能否直接预览取决于文件大小和页面限制。

## 共享方式

仓库地址：[jonehandson11-spec/News-AI-quant-project](https://github.com/jonehandson11-spec/News-AI-quant-project)。本快照放在已有的共享项目中，沿用项目原有成员设置。当前仓库公开，任何人都可查看和下载；写入权限由项目所有者在 [Settings → Collaborators](https://github.com/jonehandson11-spec/News-AI-quant-project/settings/access) 管理。

GitHub 保存的是**版本化文件快照**，不是可让多台电脑直接连接并同时执行 SQL 读写的数据库服务。每位共享成员下载或 clone 仓库后，在自己的电脑上用 DBeaver 打开 SQLite 文件。

可以用 `git clone https://github.com/jonehandson11-spec/News-AI-quant-project.git` 获取副本，后续用 `git pull` 同步新版本。更新前关闭 DBeaver 对该文件的连接，并将个人修改保存在另外的数据库副本中，避免覆盖或产生二进制文件冲突。

若以后需要多人实时查询同一个在线数据库，可将数据导入 PostgreSQL 等数据库服务，再由 DBeaver 连接该服务。

## 文件

| 文件 | 用途 |
| --- | --- |
| [data/news.sqlite3](../data/news.sqlite3) | 主数据库快照 |
| [data/news.csv](../data/news.csv) | 同内容的 UTF-8 BOM CSV |
| [data/manifest.json](../data/manifest.json) | 时间窗口、来源数量、覆盖范围、文件 SHA-256 |
| [data/progress.json](../data/progress.json) | 当前进度、剩余数量、下次计划时间 |
| [data/source_reports/bbc.json](../data/source_reports/bbc.json) | BBC 采集摘要 |
| [data/source_reports/sina.json](../data/source_reports/sina.json) | 新浪财经采集摘要 |
| [data/source_reports/ft.json](../data/source_reports/ft.json) | FT 采集摘要及健康状态 |
| [schema.sql](../schema.sql) | 数据库结构；供检查或建立空库 |
| [queries.sql](../queries.sql) | 常用 SQL |
| [scripts/validate_database.py](../scripts/validate_database.py) | 只读验证工具，不需要第三方 Python 包 |
| [scripts/crawl_daily.py](../scripts/crawl_daily.py) | 每日采集、去重、上限控制和安全试跑 |
| [crawler/](../crawler/) | BBC、新浪与 FT 适配器和正文解析代码 |

仓库包含新闻数据、爬虫代码、测试和工作流。原始网页缓存、个人日志和连接凭据均未包含。Actions 使用仓库内置的临时令牌保存数据；FT 登录凭据只由本地采集程序读取。

## 数据表结构

主表 `news` 一行对应一篇新闻，全部字段为 `TEXT`；`article_id` 是主键，`url` 有唯一约束。完整定义见 [schema.sql](../schema.sql)。

| 字段 | 含义 |
| --- | --- |
| `article_id` | 规范化 URL 的 SHA-256 前 32 位，作为稳定标识 |
| `source` | `BBC News`、`新浪财经` 或 `Financial Times` |
| `title` | 原语言新闻标题 |
| `content` | 解析到的文章正文（FT 使用获授权账户读取），保留原语言与段落 |
| `publish_time` | 原始发布时间，ISO 8601，带 `+08:00` 时区偏移 |
| `crawl_time` | 获取正文时间，ISO 8601，带 `+08:00` 时区偏移 |
| `url` | 原文链接；去除查询参数和片段后的规范化 URL |
| `language` | 语言标记，如 `en`、`zh-CN` |

辅助表 `collection_info(key, value)` 存储采集元数据。视图包括 `bbc_news`、`sina_news`、`ft_news`（按来源筛选）、`raw_news`（兼容同样的八字段）和 `source_summary`（每个来源的数量及最早、最晚发布时间）。

## 覆盖范围

- **BBC News：初始 23 篇。** 初始发现范围为 BBC World RSS 当时提供的 27 个条目，其中 4 个视频条目跳过。每日采集现覆盖头条、World、UK、Business、Politics、Technology、Science/Environment、Entertainment/Arts、Health 共 9 个官方 RSS，跨栏目去重。读取文章公开 JSON-LD 中的 `datePublished`，不把 RSS 更新时间当作原始发布时间。这不是 BBC 全站近两天的完整归档。
- **新浪财经：初始 158 篇。** 初始数据来自财经滚动列表（`pageid=153`、`lid=2516`）的 6 页结果。每日分页读取近期列表，并逐篇检查文章页面的原始发布时间；最多读取 100 页以限制请求。这不代表新浪所有频道的全部新闻。
- **Financial Times：** 从 World、Global Economy、Europe、US、Asia Pacific、Markets、Central Banks、Equities、Commodities、Currencies、Technology、Companies、Energy 分类 RSS 发现文章；只保存账户获准读取的可见正文，不把 RSS 摘要、付费墙或订阅广告当作新闻。
- FT 五天补录还会分页发现分类文章。单篇跳转到允许范围之外时拒绝跳转、记入跳过计数并继续下一篇；登录/订阅验证失败、403、429 仍停止采集。候选链接数量不等于最终可入库的正文数量。
- 五天自动补录成功入库后，个别文章解析失败或孤立网络错误会保留在报告中，但不会阻止继续下一批；来源被停止、访问限制、零新增或达到总上限时仍结束本轮补录。
- 窗口外、视频、直播、无可识别正文或可信发布时间、访问失败的条目不纳入快照。三个来源合并后，URL 唯一，标题与正文非空。

新闻正文和原始内容的权利归各自权利人。本仓库未对这些第三方内容授予开源许可；原文链接保留在每条记录中。

## 验证下载的文件

使用 Python 3.10 或更新版本，在仓库根目录运行：

```sh
python scripts/validate_database.py
```

也可以从其他目录指定仓库位置：

```sh
python scripts/validate_database.py --root <仓库目录>
```

验证器会检查 SQLite 完整性、manifest 中的文件 SHA-256 和计数、八字段结构、URL 和文章标识、北京时间时间窗、来源摘要、CSV 编码与逐字段一致性。所有检查只读，不会修改数据库；发生错误时以非零状态退出。

开发验证（Python 3.10+）：

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/crawl_daily.py --probe --cloud-only
```

BBC／新浪使用 GitHub 定时任务；FT 使用本机定时任务上传批次，交由 GitHub 串行合并。遇到人工提交冲突时停止推送，不强制覆盖仓库。

FT 本机自动程序、Windows 任务和故障弹窗的操作方法见[本机自动采集说明](ft-local-automatic.md)。日常采集与上传不需要 Codex 运行。
