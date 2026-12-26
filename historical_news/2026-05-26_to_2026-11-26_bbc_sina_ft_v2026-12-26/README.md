- 下载地址：[news_clean.sqlite3 (Release v2026-12-26)](https://github.com/jonehandson11-spec/News-AI-quant-project/releases/download/v2026-12-26/news_clean.sqlite3)（[Release 页面](https://github.com/jonehandson11-spec/News-AI-quant-project/releases/tag/v2026-12-26)）

```text
[news_clean.sqlite3 / articles] 2026-05-26 ~ 2026-11-26（共 185 天，总计 19859 篇，总日均 107.3 篇/天，总CV=0.17）
来源           |   篇数 |   占比 |   日均 |  均匀CV |  覆盖天数 | 缺失日期
-----------------------------------------------------------------------------------------------
Financial Times  |  7766 |  39.1% |   42.0 |   0.25 |  185/185  | 无
Sina News        |  7216 |  36.3% |   39.0 |   0.14 |  185/185  | 无
BBC News         |  4877 |  24.6% |   26.4 |   0.36 |  185/185  | 无
（注：CV = 日篇数标准差/均值，越小越均匀；<0.25 很均匀，0.25~0.5 较均匀）
```

- 时区：中国标准时间（CST, UTC+8）
- 结构：主表 `articles(title, publish_time, crawled_time, source_website, url, content)` + 自动排序视图 `articles_sorted`
