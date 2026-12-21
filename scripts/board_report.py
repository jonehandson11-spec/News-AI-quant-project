"""Readable metrics from one public checkpoint. No raw text or unsettled values."""
from collections import Counter
from datetime import datetime, timedelta
from statistics import fmean

GVS = ("Brent", "WTI", "GC=F", "GLD")


def key(r):
    return r["asset"], r.get("contract"), r["t"], r["target"]


def metrics(rows):
    if not rows:
        return None
    if len(set(map(key, rows))) != len(rows):
        raise ValueError("Duplicate comparison")
    n = len(rows)
    days = len({r.get("session") or r["t"][:10] for r in rows})
    nz = [r for r in rows if r["actual"] != 0]
    def side(name):
        return (fmean(abs(r[name]-r["actual"]) for r in rows),
                sum(r[name]*r["actual"] > 0 for r in nz))
    base, h0 = side("price")
    news, h1 = side("full")
    return n, days, base, news, len(nz), h0, h1


def matched(rows):
    # A paper comparison requires both arms of the same precommitted forecast.
    groups = {}
    for r in rows:
        if not (r["cutoff"] <= r["issued"] < r["t"] < r["target"] <= r["known"]):
            raise ValueError("Invalid settlement clock")
        k = key(r) + (r["version"], r["issued"], r["cutoff"], r["mask"], r["study"])
        group = groups.setdefault(k, {})
        if r["arm"] in group:
            raise ValueError("Duplicate arm")
        group[r["arm"]] = r
    result = []
    for group in groups.values():
        if "news" not in group or "price" not in group:
            continue
        p, q = group["price"], group["news"]
        if p["actual"] != q["actual"]:
            raise ValueError("Different outcomes")
        result.append(dict(p, price=p["pooled_xgb"], full=q["pooled_xgb"]))
    return result


def line(label, rows):
    stats = metrics(rows)
    if stats is None:
        return f"| {label} | 0 | — | — | — | — | — |"
    n, days, a, b, d, x, y = stats
    change = f"{(a-b)*100/a:+.2f}%" if a else "—"
    accuracy = f"{100*x/d:.2f}% → {100*y/d:.2f}% ({d})" if d else "—"
    return f"| {label} | {n} | {days} | {a:.5f} | {b:.5f} | {change} | {accuracy} |"


def table(out, label):
    out.extend(["", "## "+label, "",
        "| 资产与时段 | 资产小时 | 日数 | 纯行情 MAE | 加新闻 MAE | 误差改善 | 方向命中率（非零样本） |",
        "|---|---:|---:|---:|---:|---:|---:|"])


def render(state):
    c = state["current"]
    g = c["gvs"]
    day = datetime.fromisoformat(c["checked"])-timedelta(days=1)
    votes = {(r["key"], r["kind"]):r for r in state["gvs_news"]}
    done = [r for r in votes.values() if r["review"]]
    recent = [r for r in done if datetime.fromisoformat(
        r["review"]["semantic_available_utc"]) > day]
    out = ["# GVS 04 云端研究简报", "",
        f'检查 {c["checked"]} · 回测 {g["backtestAt"]} · {g["version"]} · {g["model"]}',
        "", "比较同一资产、合约和小时的池化 XGBoost。MAE 是一小时收益率的平均绝对误差，单位为百分点。"
        "改善率为（纯行情误差 − 加新闻误差）÷ 纯行情误差，正值表示改善。方向从纯行情到加新闻，排除实际收益为零的小时。",
        "", f'新评分通道累计 {len({r["key"] for r in done})} 篇、{g["scored"]}/{g["eligible"]} 份，'
        f'待评 {g["missing"]} 份。最近 24 小时回传 {len(recent)} 份，其中历史补评 {sum(r["history"] for r in recent)} 份。'
        '同一篇可能评两个类别。回传数不能当作入模数。']
    for src in c["sources"][:3]:
        out.append(f'- {src["name"]} {src["status"]}，最近实收 {src.get("received") or "—"}')
    out.append(f'- 行情覆盖 {c["nAssets"]} 个标的，最近检查状态 {dict(Counter(r["status"] for r in state["sources"]))}')
    hist = state["gvs_replay"]["walk"]
    table(out,"历史模拟 · 按发表和修订时间，允许事后评分")
    for phase, label in (("archive","原始"),("later","12 月留出"),("extension","后续回放")):
        for a in GVS:
            rows = [r for r in hist if r["phase"] == phase and r["asset"] == a]
            out.append(line(a+" · "+label,rows))
    out += ["", "上表按交易日去重。后续回放只纳入行情合格且有匹配新闻和完整判读的小时。"
            "各期覆盖不同，短样本不能外推。历史判读与新评分模型分别留版。"]
    paired = matched(state["gvs_settled"])
    table(out,"GVS 04 前向 · 只计同一次签发且两边均已结算的预测")
    for a in GVS:
        out.append(line(a,[r for r in paired if r["asset"] == a]))
    out += ["", f'按 UTC 日期去重。已结算 {g["settled"]} 条，其中新闻 {g["newsSettled"]} 条，'
            f'可比 {len(paired)} 个资产小时。待结 {g["pending"]} 条，其中新闻 {g["newsPending"]} 条。'
            f'隔离 {g["quarantined"]} 条。最近签发 {g["lastIssue"] or "—"}。']
    if not paired:
        out.append("当前没有可比较的前向结果。")
    eq = [r for r in state["replay"]["walk"] if r["asset"] not in GVS]
    assets = sorted(set(r["asset"] for r in eq))
    table(out,f'公司规则对照 · {c["version"]} · {len(assets)}/24 家 · {c["backtestAt"]}')
    out.append(line("公司合计",eq))
    for a in assets:
        out.append(line(a,[r for r in eq if r["asset"] == a]))
    out += ["", "公司按 UTC 日期去重，整体按资产小时等权。公司新闻使用双源规则，与上面的 GVS 04 结果分列。",
            "", "[回测](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/) · "
            "[前向](https://jonehandson11-spec.github.io/News-AI-quant-project/predict/)"]
    return "\n".join(out)+"\n"
