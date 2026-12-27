# -*- coding: utf-8 -*-
import argparse
import base64, gzip
from pathlib import Path
import re, hashlib, unicodedata, io, json
import numpy as np
import pandas as pd


def norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(s))).strip().casefold()


def digest(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def prepare(file):
    df = pd.read_csv(file, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    df.columns = [c.strip().lower() for c in df]
    assert df.columns.is_unique, "请移除重名字段"
    required = ["title", "source", "publish_time", "content", "url"]
    if missing := set(required) - set(df):
        raise ValueError("缺少字段 " + str(missing))
    for k in [
        "language",
        "article_id",
        "crawl_time",
        "scored_at_utc",
        "first_seen_utc",
        "version_id",
    ]:
        if k not in df:
            df[k] = ""
    for c in df:
        df[c] = df[c].str.strip()
    df["row_id"] = np.arange(1, len(df) + 1)
    for fld, target in [
        ("publish_time", "published"),
        ("crawl_time", "crawled"),
        ("first_seen_utc", "received"),
        ("scored_at_utc", "scored"),
    ]:
        v = df[fld]
        has_zone = v.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", case=False)
        df[target] = pd.to_datetime(v.where(has_zone), utc=True, errors="coerce", format="mixed")
    df["archive_lag_min"] = (df.crawled - df.published).dt.total_seconds() / 60
    for fld in ("content", "title"):
        df[fld + "_norm"] = df[fld].map(norm)
        df[fld + "_hash"] = df[fld + "_norm"].map(lambda x: digest(x) if x else "")
    df["footer_only"] = (
        df.content_norm.str.startswith("24小时滚动播报最新的财经资讯和视频")
        & df.content_norm.str.contains("新浪财经意见反馈")
        & df.content_norm.str.len().lt(350)
    )
    df.loc[df.footer_only, "content_norm"] = ""
    df.loc[df.footer_only, "content_hash"] = ""
    df["nchars"] = df.content_norm.str.len()
    df["usable_text"] = df.title_norm.ne("") | df.content_norm.ne("")
    # 需要可核验的首次接收时间、评分时间及对应的文本版本。补抓时间不替代其中任何一项。
    valid = (
        (df.received >= df.published)
        & (df.scored >= df.received)
        & df.version_id.ne("")
        & df.usable_text
    )
    df["available_utc"] = df.scored.where(valid)
    df["row_key"] = [
        digest("|".join([url, t, body, head]))
        for url, t, body, head in zip(df.url, df.publish_time, df.content_hash, df.title_hash)
    ]
    df["source_id_missing"] = df.article_id.eq("")
    df.loc[df.source_id_missing, "article_id"] = df.row_key[df.source_id_missing].str[:32]
    df["content_copy"] = False
    order = df.loc[df.nchars.ge(40)].sort_values(["published", "row_id"])
    df.loc[order.index, "content_copy"] = order.content_hash.duplicated().to_numpy()
    df["title_repeat"] = False
    order = df.loc[df.title_norm.ne("")].sort_values(["published", "row_id"])
    df.loc[order.index, "title_repeat"] = order.title_hash.duplicated().to_numpy()
    return df


def quality(df):
    d = pd.DataFrame(
        {
            "n": 1,
            "published_utc": df.published.dt.floor("h"),
            "crawled_utc": df.crawled.dt.floor("h"),
            "source": df.source,
            "archive_lag_min": df.archive_lag_min,
            "invalid_publish": df.published.isna(),
            "time_fields_complete": df.available_utc.notna(),
            "empty_body": df.nchars.eq(0),
            "within_60m": df.archive_lag_min.between(0, 60),
            "missing_crawl": df.crawled.isna(),
            "negative_lag": df.archive_lag_min.lt(0),
            "title_repeat": df.title_repeat,
            "content_copy": df.content_copy,
        }
    )

    def summarize(x):
        return (
            x.groupby("source")
            .agg(
                articles=("n", "sum"),
                pub_hours=("published_utc", "nunique"),
                crawl_hours=("crawled_utc", "nunique"),
                lag_median_minutes=("archive_lag_min", "median"),
                **{k: (k, "sum") for k in d.columns[5:]},
            )
            .reset_index()
        )

    return pd.concat([summarize(d), summarize(d.assign(source="TOTAL"))], ignore_index=True)

# 顺序与系数无关。每组匹配都允许多标签，单篇对同一主题只计一次。
TOPICS = {
    "growth": (
        "经济增长",
        r"国内生产总值|经济(?:扩张|增速|萎缩|衰退|活动|复苏|增长|放缓|走强)|景气指数|采购经理(?:人)?指数|制造业指数|商业活动指数|经济将增长|增长预期|消费者信心|\b(?:recession|economic (?:activity|slowdown|growth|expansion|recovery)|consumer confidence)\b|(?<![a-z])(?:gdp|pmi)(?![a-z])",
    ),
    "inflation": (
        "通胀",
        r"通[货貨]?膨胀|通胀|通缩|通货紧缩|消费者?物价|消费者?价格指数|物价(?:总水平|涨幅|指数)|生产(?:者|商)价格指数|(?<![a-z])(?:cpi|ppi|pce)(?![a-z])|\b(?:disinflation|inflation(?:ary)?|deflation|consumer prices?|producer prices?)\b",
    ),
    "rate": (
        "政策利率",
        r"政策利率|加息|降息|减息|升息|基准利率|利率决定|联邦基金利率|目标利率|存款便利利率|议息|利率决议|央行.{0,8}利率|\b(?:(?:policy|interest|benchmark) rates?|rate (?:cuts?|increases?|hikes?)|federal funds rate|rate rise|raise rates|monetary (?:easing|tightening))\b",
    ),
    "liquidity": (
        "流动性与信贷",
        r"流动性|逆回购|准备金率|降准|净投放|净回笼|信贷|货币供应|量化宽松|量化紧缩|融资环境|融资条件|银行放贷|新增贷款|社会融资规模|\b(?:liquidity|credit (?:crunch|conditions|growth|supply)|bank lending|quantitative (?:easing|tightening))\b",
    ),
    "supply": (
        "供给",
        r"停供|停产|减产|增产|复产|投产|短缺|供应|供给|产能|产量|运力|停运|停航|断供|恢复生产|释放.{0,8}储备|限产|扩产|开工率|\b(?:supply|supplies|shortage[s]?|output|production|production capacity|supply chains?|factory closures?|disruptions?)\b",
    ),
    "demand": (
        "需求",
        r"需求|销量|销售量|销售额|订单|零售额|消费量|消费支出|预订量|采购协议|市场需求|消费需求|消费信心|消费意愿|交付量|\b(?:demand|sales|deliveries|new orders|retail sales|consumer spending|consumption|bookings|purchase agreement)\b",
    ),
    "geopolitics": (
        "地缘风险",
        r"冲突|停火|战争|紧张局势(?:再度)?升温|交战|战事|空袭|轰炸|封锁|制裁|军事行动|军事打击|导弹|战火|武装袭击|战斗机|无人机袭击|地缘政治|和平谈判|和谈|核武器|外交危机|入侵|战乱|\b(?:war|wars|conflict|invasion|airstrikes?|missiles?|sanctions?|ceasefire|peace talks|military|blockade|drone strikes?|drone attacks?)\b",
    ),
    "regulation": (
        "监管与贸易限制",
        r"监管|禁令|禁止|解除限制|放宽限制|出台新规|反垄断|关税|法规|新规|出口管制|贸易壁垒|进口限制|出口限制|交易限制|合规要求|许可证|放松管制|\b(?:regulations?|regulatory|tariffs?|embargo|export controls?|antitrust|ban(?:s|ned)?|restrictions?)\b",
    ),
    "technology": (
        "技术进展",
        r"新技术|技术突破|突破性技术|人工智能|大模型|芯片|半导体|机器人|量子计算|自动驾驶|算力|首次.{0,6}(?:入轨|轨道飞行)|火箭发射|技术创新|研发|(?<![a-z])ai(?![a-z])|\b(?:technology|breakthrough|artificial intelligence|robots?|robotics|semiconductors?|chips?|quantum computing|self-driving)\b",
    ),
    "uncertainty": (
        "不确定性",
        r"不确定|不明朗|不明晰|难以预测|分歧(?:加剧|扩大|弥合|缩小)|变数|前景不明|悬而未决|走向不明|\b(?:uncertain(?:ty|ties)?|unpredictab\w*|outlook (?:is )?unclear|unclear outlook|in doubt)\b",
    ),
    "employment": (
        "就业",
        r"非农|失业|就业|裁员|劳动(?:力)?市场|劳动力短缺|招聘人数|岗位空缺|新增岗位|劳工市场|减员|\b(?:unemployment|employment|jobless|payrolls?|hiring|cut jobs|vacancies|[\d,]+ jobs|jobs? data|layoffs?|lay off|jobs? (?:cuts?|report|growth|losses|market)|labo[u]?r market)\b",
    ),
    "fiscal": (
        "财政政策",
        r"财政(?:政策|刺激|赤字|盈余|收入|支出|预算|紧缩|补贴|扩张)|政府(?:预算|债务|支出|开支|补贴|停摆)|减税|增税|加税|税率|预算赤字|刺激计划|债务上限|\b(?:fiscal|tax (?:comes into effect|cuts?|hikes?|increases?|rises?)|budget deficit|government (?:spending|debt|shutdown|budget)|debt ceiling|stimulus package|excise duty|tax rise)\b",
    ),
}
FAC = list(TOPICS)
LABELS = {k: t[0] for k, t in TOPICS.items()}
REGEX = {k: re.compile(t[1]) for k, t in TOPICS.items()}
LEAD = 240


def scan(df):
    hits = []
    for r in df.itertuples():
        for fac, rx in REGEX.items():
            for where, field in [
                ("title", r.title_norm),
                ("lead", r.content_norm[:LEAD]),
                ("body", r.content_norm),
            ]:
                m = rx.search(field)
                if m:
                    hits.append((r.row_id, fac, where, m.group(0), m.start()))
                    break
    return pd.DataFrame(hits, columns=["row_id", "factor", "first_match", "term", "position"])

# 仅提出需要复核的变化线索。正负针对变量本身，不能推断资产价格。
UP = r"加速|上调|上修|上行|攀升|回升|升至|走高|走强|上升|增长|增加|扩大|增强|提升|上扬|抬升|增至|激增|飙升|增强|大增|反弹|改善|上涨|回暖"
DOWN = r"放缓|下调|下修|下行|回落|降至|跌至|降温|走弱|转弱|下降|下跌|下滑|下挫|收缩|缩小|减少|减弱|减缓|下行|缩水|大跌|骤降|锐减|萎缩|恶化|减至|趋弱|跌幅扩大"
FLAT = r"持平|保持不变|维持不变|保持稳定"
GAP = r"(?:同比|环比|较上月|较上年同期|较去年同期|较前值|有所|出现|大幅|小幅|明显|显著|进一步|持续|继续|意外|略有|再度|正在|已经|加快|则|也|已|将|了|正|又|仅|仍|从[\d.]+%?|由[\d.]+%?|\s){0,4}"
EN_UP = r" (?:rose|rises?|increased|surged|grew|jumped|climbed|picked up|accelerated|strengthened|rebounded|expanded)\b"
EN_DOWN = r" (?:fell|falls?|dropped|declined|shrank|decreased|eased|slowed|dipped|weakened|cooled|slumped|contracted)\b"


def change(cn, en):
    return (
        rf"(?:{cn}){GAP}(?:{UP})|\b(?:{en})(?: has| have)?{EN_UP}",
        rf"(?:{cn}){GAP}(?:{DOWN})|\b(?:{en})(?: has| have)?{EN_DOWN}",
        rf"(?:{cn}){GAP}(?:{FLAT})|\b(?:{en}) (?:was|remained) unchanged\b",
    )


def extra(base, plus="", minus="", flat=""):
    return tuple(a + "|" + b if b else a for a, b in zip(base, [plus, minus, flat]))


RULES = {
    "growth": extra(
        change(
            r"pmi|采购经理(?:人)?指数|经济增速|经济增长(?:率|速度)?|经济活动|制造业指数|商业活动指数|gdp增速|gdp增长率|消费者信心指数",
            r"pmi|economic growth|economic activity|gdp growth|consumer confidence",
        ),
        r"(?:上调|上修).{0,10}(?:经济增长预期|经济增速预测|gdp预期)",
        r"(?:下调|下修).{0,10}(?:经济增长预期|经济增速预测|gdp预期)",
    ),
    "inflation": change(
        r"(?:通胀率?|通货膨胀率?|cpi同比增速|cpi涨幅|物价涨幅|pce涨幅)",
        r"inflation|inflation rate",
    ),
    "rate": extra(
        change(
            r"(?:基准利率|政策利率|联邦基金利率|目标利率|加息预期|加息概率)",
            r"interest rates?|policy rate",
        ),
        r"(?:上调|调高|提高)(?:政策|基准|存款|贷款|目标)?利率|(?:央行|联储)(?:宣布|决定|再次|已)加息|raised interest rates",
        r"(?:下调|调降|降低)(?:政策|基准|存款|贷款|目标)?利率|(?:央行|联储)(?:宣布|决定|再次|已)降息|(?:下调|削减).{0,9}加息预期|cut interest rates",
        r"维持(?:政策|基准|目标)?利率(?:在.{1,9})?不变|kept interest rates unchanged",
    ),
    "liquidity": extra(
        change(
            r"信贷规模|新增贷款|信贷投放|货币供应量|流动性", r"liquidity|bank lending|money supply"
        ),
        r"净投放[\d,.]+亿|放松信贷|加大.{0,6}信贷支持|下调.{0,5}存款准备金率",
        r"净回笼[\d,.]+亿|收紧信贷|信贷收紧|流动性收紧|上调.{0,5}存款准备金率",
    ),
    "supply": extra(
        change(r"产量|产能|供给|供应量?|运力|开工率", r"output|production|supply|capacity"),
        r"(?:同意|决定|宣布)释放.{0,10}储备|正式复产|恢复生产|供需双增|供需同增|resumed production",
        r"宣布减产|暂停生产|被迫停产|供应链受阻|供应中断|供应受阻|停止供应|供需双降|supply disruption|halted production",
    ),
    "demand": extra(
        change(
            r"需求|订单|销量|零售额|消费量|消费支出|采购量|交付量",
            r"demand|sales|new orders|retail sales|consumer spending|consumption|bookings",
        ),
        r"达成.{0,12}采购协议|供需双增|供需同增",
        r"供需双降|需求疲软加剧|订单恶化",
    ),
    "geopolitics": (
        r"(?:冲突|战争|战事|地缘(?:政治)?风险|军事行动|紧张局势|袭击)(?:进一步|持续|大幅|再度)?(?:升级|加剧|爆发|上升|升温)|发动空袭|实施封锁|escalat(?:es|ed|ing) .{0,8}attacks|attacks are intensifying|war broke out",
        r"达成.{0,5}停火(?:协议)?|解除封锁|紧张局势缓解|agreed (?:to )?a ceasefire|ceasefire takes effect",
        r"维持停火状态不变",
    ),
    "regulation": (
        r"收紧.{0,6}(?:管制|监管|限制)|加强.{0,4}监管|加征.{0,5}关税|提高关税|新增禁令|上调关税|raised tariffs|tightened restrictions",
        r"放松.{0,8}(?:监管|管制|限制)|解除.{0,8}(?:限制|禁令)|下调关税|取消关税|lifted (?:the )?ban|eased restrictions",
        r"维持.{0,6}(?:关税|监管|限制)不变|将.{0,14}禁令延长",
    ),
    "technology": (
        r"实现.{0,6}技术突破|首次.{0,6}(?:入轨|轨道飞行|实现量产)|研发成功|技术取得突破|achieved a breakthrough",
        r"技术能力退化|技术路线宣告失败|technology failed",
        r"技术能力维持不变",
    ),
    "uncertainty": extra(
        change("不确定性", "uncertainty"),
        r"不确定性加剧|分歧扩大|分歧加剧|uncertainty has grown",
        r"不确定性降低|不确定性缓解|消除不确定性|分歧缩小|分歧弥合",
    ),
    "employment": extra(
        change(
            r"就业(?:人数|形势|市场)?|就业增长|劳动力市场|新增就业(?:人数|岗位)?|岗位空缺",
            r"employment|job growth|payrolls|labour market|labor market",
        ),
        rf"失业率{GAP}(?:{DOWN})|unemployment(?: rate)?{EN_DOWN}",
        rf"失业率{GAP}(?:{UP})|unemployment(?: rate)?{EN_UP}|宣布裁员|裁员[\d,]+[万名人]|cut [\d,]+ jobs",
        r"失业率持平",
    ),
    "fiscal": extra(
        change(
            r"财政支出|政府支出|政府开支|财政刺激|政府补贴", r"government spending|fiscal stimulus"
        ),
        r"宣布减税|加大财政支出|increased government spending",
        r"削减.{0,6}(?:政府开支|财政支出)|宣布加税|cut government spending",
    ),
}

# 补充英语新闻标题常见的现在时、倒装与短语。所有变化仍然需要看上下文。
EN_EXTRA = {
    "inflation": (
        r"\binflation (?:jumps|surges|shoots up|shot up|climbs|speeds up|accelerates)\b",
        r"\binflation (?:slows|falls back|cools|eases|drops)\b",
    ),
    "employment": (
        r"\b(?:hiring accelerates|payrolls surge|job growth accelerates|unemployment drops)\b",
        r"\b(?:cut(?:s|ting)? jobs|hiring slow(?:s|ed)|vacancies (?:fell|declined)|jobs? market (?:sees|saw) (?:a )?(?:sharp )?slowdown|job losses mount|hiring fell)\b",
    ),
    "demand": (
        r"\b(?:sales|deliveries|orders) (?:rise|climb|jump|rebound|surge)\b",
        r"\b(?:sales|deliveries|orders) (?:fall|fell|decline|slump|slide|drop)\b",
    ),
    "supply": (
        r"\b(?:supplies recover|resumes production|output jumps)\b",
        r"\b(?:supplies (?:run|ran) dry|output falls|halts production|production stops|plant shuts down)\b",
    ),
    "geopolitics": (
        r"\b(?:us|uk|eu|china|russia) (?:sanctions |imposes sanctions|launches strikes)\b",
        r"\b(?:reach(?:ed)? (?:a )?ceasefire|lifts blockade)\b",
    ),
    "fiscal": (
        r"\b(?:tax cut takes effect|cuts income tax|raises public spending)\b",
        r"\b(?:tax comes into effect|raises taxes|cuts public spending|tax hike takes effect)\b",
    ),
}
for key, (up, down) in EN_EXTRA.items():
    RULES[key] = extra(RULES[key], up, down)

assert list(RULES) == FAC
STAGES = [
    (
        "conditional",
        r"如果|一旦|若|传闻|不排除|可能|拟将|或将|希望|呼吁|有望|或会|否认|并未|尚未|未能|未必|能否|并非|是否|\b(?:if|may|could|might|would|denied|not)\b",
    ),
    (
        "forecast",
        r"预期|预估|预计|预测|展望|前瞻|料将|计划|将会|加息概率|\b(?:forecast|expected|expect|outlook|plans to|prediction)\b",
    ),
    (
        "release",
        r"数据|公布|报告|pmi|cpi|显示|统计|同比|环比|\b(?:data|report|survey|statistics)\b",
    ),
]


def signals(df):
    patterns = [(k, v, re.compile(p)) for k, ps in RULES.items() for v, p in zip([1, -1, 0], ps)]
    res = []
    for r in df.itertuples():
        seen = set()
        for wh, s in [("title", r.title_norm), ("lead", r.content_norm[:LEAD])]:
            for k, v, rx in patterns:
                if (k, v) in seen:
                    continue
                m = rx.search(s)
                if m:
                    ctx = s[max(0, m.start() - 22) : m.end() + 14]
                    kind = next((a for a, p in STAGES if re.search(p, ctx)), "other")
                    res.append((r.row_id, k, v, wh, m.group(), m.start(), kind))
                    seen.add((k, v))
    g = pd.DataFrame(
        res, columns=["row_id", "factor", "sign", "field", "trigger", "offset", "stage_hint"]
    )
    g["conflict"] = g.duplicated(["row_id", "factor"], keep=False)
    return g.sort_values(["row_id", "factor", "sign"]).reset_index(drop=True)

def build_cases(cases, variants, catalog, m):
    cases = cases.copy()
    mapping = []
    for r in cases.itertuples():
        for idx in [r.ref_row, *map(int, str(r.other_rows).split())]:
            mapping.append([r.event_id, idx])
    for r in catalog.itertuples():
        for idx in map(int, str(r.rows).split()):
            mapping.append([r.event_id, idx])
    links = pd.DataFrame(mapping, columns=["event_id", "row_id"]).drop_duplicates()
    # 同篇可涉及其他事件，这里仅指定本次审查的主事件。
    assert links.row_id.is_unique and catalog.event_id.is_unique
    links = links.merge(
        catalog[["event_id", "scope", "description"]], on="event_id", validate="m:1"
    ).merge(
        m[["row_id", "article_id", "published", "source", "title", "url"]],
        on="row_id",
        validate="1:1",
    )
    links = links.sort_values(["event_id", "published", "row_id"])
    assert len(links) == len(set(y[1] for y in mapping))
    for col in ["actual", "prior", "expected"]:
        cases[col] = pd.to_numeric(cases[col].replace("", np.nan), errors="raise")
    cases["vs_prior"] = (cases.actual - cases.prior).round(6)
    cases["vs_reported_expectation"] = (cases.actual - cases.expected).round(6)
    cases["delta_unit"] = cases.unit.replace({"%": "百分点"})
    cases["tradable"] = False
    variants = variants.merge(
        links[["event_id", "row_id", "article_id", "url"]],
        on=["event_id", "row_id"],
        validate="m:1",
    )
    assert len(variants) == 9 and len(cases) == 29
    cases = cases.merge(
        m[["row_id", "article_id", "url"]], left_on="ref_row", right_on="row_id", validate="m:1"
    ).drop(columns=["other_rows", "row_id"])
    assert len(cases) == 29 and cases.event_id.nunique() == 26
    return cases, variants, links


def pilot_outputs(m, hits, s, fixtures):
    def read(k):
        return pd.read_csv(io.StringIO(fixtures[k]), keep_default_na=False)

    review = read("review")
    keys = [c for c in review if c != "review"]
    pd.testing.assert_frame_equal(review[keys], s[keys], check_dtype=False)
    s = s.merge(review, on=keys, validate="1:1")
    assert len(s) == 337
    cases, variants, links = build_cases(read("cases"), read("variants"), read("catalog"), m)
    s = s.merge(links[["row_id", "event_id", "scope"]], on="row_id", how="left", validate="m:1")
    primary = s[s.review == "reported_candidate"]
    assert primary.event_id.notna().all()
    stats = (
        primary.groupby("scope")
        .agg(
            hints=("row_id", "size"),
            articles=("row_id", "nunique"),
            event_groups=("event_id", "nunique"),
        )
        .reset_index()
    )
    grouped = (
        primary.groupby(["event_id", "scope"])
        .agg(
            hints=("sign", "size"),
            articles=("row_id", "nunique"),
            factors=("factor", lambda x: " ".join(sorted(set(x)))),
            raw_sign_conflict=("conflict", "max"),
        )
        .reset_index()
    )
    grouped = grouped.merge(read("catalog")[["event_id", "description"]], on="event_id")
    # 对照 V5 的十个因子。新增的就业、财政不参与，分开列出两种抽样。
    previous = read("v5")
    x = previous.merge(m[["article_id", "row_id"]], on="article_id", validate="m:1")
    assert len(x) == 1000
    x = x.merge(
        hits[["row_id", "factor", "first_match"]],
        how="left",
        on=["row_id", "factor"],
        validate="1:1",
    )
    x = x[x.with_lead.ne("NA")].copy()
    x["same_sign_candidate"] = [
        bool(
            ((s.row_id == r.row_id) & (s.factor == r.factor) & (s.sign == int(r.with_lead))).any()
        )
        for r in x.itertuples()
    ]
    x["topic_found"] = x.first_match.notna()
    x["agreed_candidate"] = [
        bool(
            (
                (primary.row_id == r.row_id)
                & (primary.factor == r.factor)
                & (primary.sign == int(r.with_lead))
            ).any()
        )
        for r in x.itertuples()
    ]
    x = x.merge(m[["row_id", "title"]], on="row_id")
    assert len(x) == 34
    return {
        "Triage": s,
        "Primary_groups": grouped,
        "Scope_counts": stats,
        "Numeric_cases": cases,
        "Event_links": links,
        "Variant_values": variants,
        "V5_comparison": x,
    }

def count_coverage(m, h, s, marked=None):
    rows = []
    for f in FAC + ["ANY"]:
        a = h if f == "ANY" else h[h.factor == f]
        b = s if f == "ANY" else s[s.factor == f]
        r = {
            "factor": f,
            "name": LABELS.get(f, "至少一个主题"),
            "title": a[a.first_match == "title"].row_id.nunique(),
            "title_lead": a[a.first_match != "body"].row_id.nunique(),
            "full": a.row_id.nunique(),
            "direction_hint": b.row_id.nunique(),
        }
        if marked is not None:
            c = marked[marked.review == "reported_candidate"]
            if f != "ANY":
                c = c[c.factor == f]
            r.update(reviewed_candidates=c.row_id.nunique(), groups=c.event_id.nunique())
        rows.append(r)
    tab = pd.DataFrame(rows)
    assert (tab.title <= tab.title_lead).all() and (tab.title_lead <= tab.full).all()
    return tab


def calendar_table(m, h, s):
    good = m[m.published.notna()].copy()
    if not len(good):
        return pd.DataFrame(
            columns=[
                "publish_hour_utc",
                "archive_count",
                "coverage",
                "topic_articles",
                "direction_articles",
            ]
            + FAC
        )
    good["hour"] = good.published.dt.floor("h")
    timerange = pd.date_range(good.hour.min(), good.hour.max(), freq="h", name="publish_hour_utc")
    out = good.groupby("hour").size().reindex(timerange, fill_value=0).to_frame("archive_count")
    out["coverage"] = np.where(out.archive_count > 0, "observed", "unobserved")
    for tag, ids in [("topic_articles", h.row_id), ("direction_articles", s.row_id)] + [
        (k, h.loc[h.factor == k, "row_id"]) for k in FAC
    ]:
        count = good.row_id.isin(ids).groupby(good.hour).sum()
        out[tag] = count.reindex(timerange).astype("Int64")
    return out.rename_axis("publish_hour_utc").reset_index()


def overlaps(m, base):
    rows = m[["row_id", "article_id", "url", "title", "published"]].copy()
    for key in ["url", "content_hash", "title_hash", "article_id"]:
        refs = base.loc[base[key].ne("")].groupby(key).row_id.agg(lambda x: "|".join(map(str, x)))
        rows["old_" + key] = m[key].map(refs).fillna("")
    rows["review_overlap"] = rows.filter(regex="^old_").ne("").any(axis=1)
    return rows


def reports(m, h, s, base, extras):
    out = extras.copy()
    assert len(m) > 0
    tab = count_coverage(m, h, s, out.get("Triage"))
    hourly = calendar_table(m, h, s)
    articles = m[
        [
            "row_id",
            "article_id",
            "source",
            "title",
            "url",
            "language",
            "published",
            "crawled",
            "received",
            "scored",
            "version_id",
            "available_utc",
            "archive_lag_min",
            "nchars",
            "footer_only",
            "title_repeat",
            "content_copy",
            "source_id_missing",
        ]
    ].copy()
    articles["topics"] = m.row_id.map(h.groupby("row_id").factor.agg("|".join)).fillna("")
    articles["direction_hints"] = m.row_id.map(s.groupby("row_id").size()).fillna(0).astype(int)
    articles["dup_id"] = m.article_id.duplicated(keep=False)
    articles["dup_url"] = m.url.duplicated(keep=False) & m.url.ne("")
    articles["needs_check"] = (
        m.published.isna()
        | m.nchars.eq(0)
        | m.title.eq("")
        | m.url.eq("")
        | m.source.eq("")
        | m.archive_lag_min.lt(0)
        | articles.dup_id
        | articles.dup_url
    )
    articles["matched_body_group"] = m.content_hash.where(
        m.content_hash.ne("") & m.content_hash.duplicated(keep=False), ""
    )
    articles["matched_title_group"] = m.title_hash.where(
        m.title_hash.ne("") & m.title_hash.duplicated(keep=False), ""
    )
    sources = (
        articles.assign(has_hint=articles.direction_hints.gt(0), has_topic=articles.topics.ne(""))
        .groupby("source")
        .agg(n=("row_id", "size"), topic=("has_topic", "sum"), direction=("has_hint", "sum"))
        .reset_index()
    )
    out.update(
        {
            "Source_quality": quality(m),
            "Coverage": tab,
            "Article_index": articles,
            "Topic_hits": h,
            "Direction_hints": s,
            "Hours_UTC": hourly,
            "Language_check": sources,
            "Text_checks": articles.loc[
                articles.needs_check
                | articles.matched_title_group.ne("")
                | articles.matched_body_group.ne("")
            ],
        }
    )
    if not extras:
        out["V5_archive_overlap"] = overlaps(m, base)
    return out


def export_results(output, folder):
    dest = Path(folder)
    dest.mkdir(exist_ok=True, parents=True)
    for name, table in output.items():
        safe = table.copy()
        # 避免新批次的外部文本在表格软件中被当成公式。
        for k in safe.select_dtypes(include=["object", "string"]):
            safe[k] = safe[k].map(
                lambda v: "'" + v if isinstance(v, str) and re.match(r"^\s*[=+@\-]", v) else v
            )
        safe.to_csv(dest / (name + ".csv"), index=False, encoding="utf-8-sig", lineterminator="\n")
    print("导出结果表", len(output))

def read_metadata(raw):
    df = pd.read_csv(io.StringIO(raw), dtype=str, keep_default_na=False)
    for k in ["published", "crawled", "received", "scored", "available_utc"]:
        df[k] = pd.to_datetime(df[k], utc=True, format="mixed", errors="coerce")
    for k in ["row_id", "nchars", "archive_lag_min"]:
        df[k] = pd.to_numeric(df[k], errors="coerce")
    for k in ["footer_only", "source_id_missing", "content_copy", "title_repeat", "usable_text"]:
        df[k] = df[k].map({"True": True, "False": False})
    return df


def run_v6(files, input_file=None):
    base = read_metadata(files["meta"])
    pilot = input_file is None
    if input_file is None:
        m = base.copy()
        h = pd.read_csv(io.StringIO(files["matches"]), keep_default_na=False)
        s = pd.read_csv(io.StringIO(files["dirs"]), keep_default_na=False)
    else:
        m = prepare(input_file)
        if m.empty:
            raise ValueError("只有表头，没有新闻记录")
        h, s = scan(m), signals(m)
        m = m.drop(columns=["title_norm", "content", "content_norm"])
        pilot = (
            m.row_key.tolist() == base.row_key.tolist()
            and m.article_id.tolist() == base.article_id.tolist()
            and m.crawl_time.tolist() == base.crawl_time.tolist()
            and m.source.tolist() == base.source.tolist()
            and m.available_utc.isna().all()
        )
    if pilot:
        assert len(m) == m.article_id.nunique() == 3138
        assert all(digest(url)[:32] == k for url, k in zip(m.url, m.article_id))
        extras = pilot_outputs(m, h, s, files)
    else:
        extras = {}
    results = reports(m, h, s, base, extras)
    if pilot:
        last = results["Coverage"].iloc[-1]
        assert last[
            ["title", "title_lead", "full", "direction_hint", "reviewed_candidates", "groups"]
        ].tolist() == [834, 1691, 2365, 281, 87, 54]
        assert len(results["Hours_UTC"]) == 632
        assert results["Hours_UTC"].archive_count.sum() == len(m)
        assert results["Hours_UTC"].archive_count.eq(0).sum() == 325
        assert results["Primary_groups"].groupby("scope").size()["macro"] == 16
    return results

from matplotlib import pyplot as plt
from matplotlib.colors import ListedColormap, BoundaryNorm


def make_figure(out):
    cov = out["Coverage"].iloc[:-1].sort_values("full")
    h = out["Hours_UTC"]
    navy, teal, orange, shade, gray = "#18354f", "#087d79", "#d9772a", "#dce6ed", "#536b7a"
    fig, (left, right) = plt.subplots(
        1, 2, figsize=(12, 5.5), gridspec_kw={"width_ratios": [1, 1.12]}
    )
    fig.subplots_adjust(wspace=0.33, left=0.11, right=0.97, bottom=0.22, top=0.82)
    for ax in (left, right):
        for spine in ax.spines.values():
            spine.set_visible(False)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, labelsize=9.5, pad=5, colors=navy)
    left.set_title(
        "Which topics appear?", loc="left", fontsize=14, color=navy, weight="bold", pad=25
    )
    left.text(
        0,
        1.045,
        "Articles, multiple topics allowed",
        transform=left.transAxes,
        color=gray,
        fontsize=10,
    )
    left.grid(axis="x", color=shade, alpha=0.6)
    v = np.arange(len(cov))
    for field, col, tag in [
        ("full", shade, "Full text + title"),
        ("title_lead", teal, "Title + lead"),
        ("title", navy, "Title"),
    ]:
        left.barh(v, cov[field], color=col, label=tag, height=0.66)
    for i, val in enumerate(cov.full):
        left.text(
            val + max(1, cov.full.max()) * 0.02,
            i,
            f"{val:,}",
            color=navy,
            va="center",
            fontsize=9.5,
        )
    left.set(
        yticks=v,
        yticklabels=[i.title() for i in cov.factor],
        xlim=(0, max(1, cov.full.max()) * 1.20),
    )
    left.legend(
        loc="upper center",
        bbox_to_anchor=(0.5, -0.095),
        ncol=3,
        fontsize=9,
        frameon=False,
        columnspacing=1.0,
        handlelength=1,
    )
    right.set_title(
        "When did coverage exist?", loc="left", fontsize=14, color=navy, weight="bold", pad=25
    )
    right.text(
        0,
        1.045,
        "UTC publication hour   /   observed article count",
        transform=right.transAxes,
        color=gray,
        fontsize=10,
    )
    if len(h):
        dates = h.publish_hour_utc.dt.strftime("%Y-%m-%d")
        a = (
            h.archive_count.groupby([dates, h.publish_hour_utc.dt.hour])
            .sum()
            .unstack()
            .reindex(columns=range(24))
        )
        cmap = ListedColormap(["#f1f3f6", "#afdad8", "#5bb5af", teal, navy])
        cmap.set_bad("#ffffff")
        right.imshow(
            a.to_numpy(dtype=float).T,
            aspect="auto",
            origin="lower",
            cmap=cmap,
            norm=BoundaryNorm([0, 1, 6, 16, 31, np.inf], 5),
            interpolation="nearest",
        )
        right.set(yticks=[0, 4, 8, 12, 16, 20, 23])
        pos = np.linspace(0, len(a) - 1, min(len(a), 6)).round().astype(int)
        right.set_xticks(pos, [a.index[j][5:] for j in pos])
        from matplotlib.patches import Patch

        right.legend(
            handles=[
                Patch(color=c, label=t)
                for c, t in zip(cmap.colors, ["No record", "1–5", "6–15", "16–30", "31+"])
            ],
            loc="upper center",
            bbox_to_anchor=(0.50, -0.095),
            ncol=5,
            fontsize=8.7,
            frameon=False,
            handlelength=1,
            columnspacing=0.9,
        )
    else:
        right.text(0.5, 0.5, "No valid timestamp", ha="center")
    fig.text(
        0.11,
        0.045,
        "V6   /   A topic match does not establish direction. An empty archive hour may reflect a collection gap.",
        color=gray,
        fontsize=10,
    )
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=120, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return buffer.getvalue()

def main():
    parser = argparse.ArgumentParser(description='V6 global news pilot and new CSV screening')
    parser.add_argument('csv', nargs='?')
    parser.add_argument('--out', type=Path, default=None)
    args=parser.parse_args()
    path=Path(__file__).resolve().parents[1]/'General_News_V6.ipynb'
    payload=json.loads(path.read_text(encoding='utf-8'))['metadata']['v6_pilot']
    blob=base64.b64decode(payload)
    if hashlib.sha256(blob).hexdigest()!='d6ccc3f1ca8a927c614c1d384c17fe033794a51211b773a96f9ab44d5520e57e':
        raise ValueError('Use the original V6 notebook included in this package.')
    out=run_v6(json.loads(gzip.decompress(blob)),args.csv)
    folder=args.out or Path('V6_pilot_results' if 'Triage' in out else 'V6_new_results')
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError('Please use a new output folder so earlier runs remain intact.')
    export_results(out,folder)
    (folder/'Coverage.png').write_bytes(make_figure(out))
    print(out['Coverage'].to_string(index=False))

if __name__=='__main__':
    main()
