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


def matched(rows, *, issuer=False):
    # A paper comparison requires both arms of the same precommitted forecast.
    groups = {}
    for r in rows:
        if issuer and r["study"] != "issuer_gvs04":
            raise ValueError("Wrong issuer study")
        if not (r["cutoff"] <= r["issued"] < r["t"] < r["target"] <= r["known"]):
            raise ValueError("Invalid settlement clock")
        k = key(r) + (r["version"], r["issued"], r["cutoff"], r["mask"], r["study"])
        group = groups.setdefault(k, {})
        if r["arm"] in group:
            raise ValueError("Duplicate arm")
        group[r["arm"]] = r
    result = []
    for group in groups.values():
        if "news" not in group or "price" not in group or (issuer and "rule" not in group):
            continue
        p, q = group["price"], group["news"]
        if p["actual"] != q["actual"] or (issuer and p["actual"] != group["rule"]["actual"]):
            raise ValueError("Different outcomes")
        row = dict(p, price=p["pooled_xgb"], full=q["pooled_xgb"])
        if issuer:
            row.update(rule=group["rule"]["pooled_xgb"], ridge_rule=group["rule"]["shared_heads"],
                       ridge_price=p["shared_heads"], ridge_full=q["shared_heads"])
        result.append(row)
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


def _hours(rows):
    return f'{len(rows)}/{len({r["t"][:10] for r in rows})}'


def _errors(rows, prefix=""):
    return [fmean(abs(r[prefix+k]-r["actual"]) for r in rows) for k in ("price","rule","full")]


def _issuer_line(label, rows, prefix):
    if not rows:
        return f"| {label} | 0/0 | — | — | — | — |"
    price, rule, full = _errors(rows, prefix)
    def gain(base):
        return f"{100*(base-full)/base:+.2f}%" if base else "—"
    nz = [r for r in rows if r["actual"]]
    rates = [100*sum(r["actual"]*r[prefix+k] > 0 for r in nz)/len(nz)
             for k in ("price","rule","full")] if nz else []
    accuracy = " / ".join(f"{p:.1f}%" for p in rates)+f" ({len(nz)})" if nz else "—"
    return (f"| {label} | {_hours(rows)} | {price:.5f} / {rule:.5f} / {full:.5f} | "
            f"{gain(price)} | {gain(rule)} | {accuracy} |")


def leave_one_day(rows):
    """Sensitivity of aggregate losses. Keep the original predictions fixed."""
    days = Counter(r["t"][:10] for r in rows)
    if len(days)<2:
        return "不足两个有新闻的日期，无法逐日剔除。"
    parts=[]
    for model, prefix in (("XGBoost",""),("Ridge","ridge_")):
        losses=Counter()
        residuals=Counter()
        for r in rows:
            day=r["t"][:10]
            losses[day]+=abs(r[prefix+"rule"]-r["actual"])
            residuals[day]+=abs(r[prefix+"full"]-r["actual"])
        baseline=sum(losses.values())
        total=sum(residuals.values())
        gains=[(100*(1-(total-residuals[d])/(baseline-losses[d])),d)
               for d in days if baseline-losses[d]>1e-12]
        if gains:
            lo,first=min(gains)
            hi,last=max(gains)
            parts.append(f"{model} 最低 {lo:+.2f}%（去掉 {first}），最高 {hi:+.2f}%（去掉 {last}）")
    if not parts:
        return "逐日剔除后规则误差为零，无法计算相对改善。"
    return "固定原预测，每次剔除一个有新闻的 UTC 日期再算相对规则的 MAE 改善。"+"。".join(parts)+"。这项检查只衡量单日影响。"


def issuer_report(state):
    meta = state["current"]["issuer"]
    replay = state["issuer_replay"]
    coverage = replay["coverage"]["byAsset"]
    rows = replay["walk"]
    hits = [r for r in rows if r["n"] > 0]
    empty = [r for r in rows if r["n"] == 0]
    settled = state["issuer_settled"]
    if (replay["version"] != meta["version"] or replay["at"] != meta["backtestAt"]
            or len(rows) != meta["nWalk"] or len(hits) != meta["hits"]
            or len(empty) != meta["noMatches"] or len(hits)+len(empty) != len(rows)
            or len(settled) != meta["settled"] or sum(r["arm"] == "news" for r in settled) != meta["newsSettled"]
            or any(r["known"] > meta["checked"] or r["version"] != meta["version"] for r in settled)):
        raise ValueError("Mismatched issuer report")
    forward = matched(settled, issuer=True)
    for rr in (rows, forward):
        if len(set(map(key, rr))) != len(rr):
            raise ValueError("Duplicate company-hour")
    receipts = state["issuer_news"]
    historical = sum(r["history"] for r in receipts)
    numeric = sum(r["review"]["actual"] is not None for r in receipts)
    decisions = Counter(r["review"]["decision"] for r in receipts)
    channels = Counter(r["review"].get("channel") for r in receipts)
    day = datetime.fromisoformat(meta["checked"])-timedelta(days=1)
    recent = [r for r in receipts if r["review"].get("semantic_available_utc")
              and datetime.fromisoformat(r["review"]["semantic_available_utc"])>day]
    profile = replay["coverage"]
    cold = sum(r.get("cold",0) for r in coverage.values())
    out = ["", f'## 公司 GVS 04 · {meta["version"]} · {meta["model"]} · {meta["backtestAt"]}', "",
        f'已评 {meta["scored"]}/{meta["eligible"]} 份，待评 {meta["missing"]} 份。'
        f'回传 {len(receipts)} 份，其中历史补评 {historical} 份，有实际数值 {numeric} 份。'
        f'正向 {decisions["up"]}、负向 {decisions["down"]}、中性 {decisions["neutral"]}、弃权 {decisions["abstain"]}。'
        '同一篇涉及多家公司时分别计数。',
        f'最近 24 小时回传 {len(recent)} 份，其中历史补评 {sum(r["history"] for r in recent)} 份。'
        f'累计覆盖 {sum(c.get("scored",0)>0 for c in coverage.values())}/24 家，'
        f'测试时段有新闻 {len({r["asset"] for r in hits})}/24 家。'
        f'经营指标 {channels["metric"]} 份，直接经营事件 {channels["operations"]} 份，'
        f'跨稿预期代理 {profile.get("priorProxies",0)} 份。代理不能证明预期早于实际披露。',
        f'初始训练期有新闻且齐评 {profile.get("trainingHits",0)} 个公司小时，'
        f'缺评 {profile.get("trainingMissing",0)} 个。',
        "", f'回放含事后判读，缺评排除 {meta["unscored"]} 个公司小时，训练不足排除 {cold} 个，'
        f'纳入的无新闻对照 {meta["noMatches"]} 个。交易日按起点 UTC 日期去重。']
    if rows or forward:
        out += ["", "下表按公司小时等权。三组依次为纯行情、公司规则、GVS 04。"
                "改善率按各自基准 MAE 计算，正值表示 GVS 04 误差更低。空窗仅检验模型差异。",
                "", "| 样本 · 模型 | 小时/日 | 三组 MAE（百分点） | 较行情改善 | 较规则改善 | 三组方向（非零数） |",
                "|---|---:|---:|---:|---:|---:|"]
        for label, subset in (("全部回放",rows),("有新闻",hits),("无新闻",empty),("已结前向",forward)):
            for model, prefix in (("XGBoost",""),("Ridge","ridge_")):
                out.append(_issuer_line(label+" · "+model, subset, prefix))
    out += ["", f'前向按同一次签发、同一来源组合、相同实际收益匹配三组。已结算 {meta["settled"]} 条'
            f'（LLM {meta["newsSettled"]}），待结 {meta["pending"]} 条（LLM {meta["newsPending"]}），'
            f'隔离 {meta["quarantined"]} 条。三组分别计数。']
    used=profile.get("used")
    if hits and used:
        out.append(f'有新闻回放实际涉及 {used["items"]} 篇稿件、{used["editions"]} 个版本、'
                   f'{used["pairs"]} 份公司判读，其中有经营方向 {used["directional"]} 份，'
                   f'有实值 {used["numeric"]} 份。多个小时可以引用同一稿件。')
    if hits and (not (decisions["up"] or decisions["down"]) or (used and not used["directional"])):
        out.append("有新闻回放没有可确认的经营方向。差异可来自事件类型、中性、弃权和热度，不能归因于方向判断。")
    if hits:
        out.append(leave_one_day(hits))
    if not hits:
        out.append("暂无完整判读且有新闻的回放小时，不能判断新闻增益。")
    if not forward:
        out.append("暂无三组可比的公司前向结果。")
    out += ["", "### 公司覆盖与有新闻时段的 XGBoost 误差", "",
            "| 公司 | 原版小时/日 | 候选小时 | 无新闻对照 | 缺评 | 训练不足 | 纳入小时/日 | 有新闻小时/日 | 有新闻三组 MAE | 前向小时/日 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for asset, c in sorted(coverage.items()):
        original = [r for r in state["replay"]["walk"] if r["asset"] == asset]
        included = [r for r in rows if r["asset"] == asset]
        news = [r for r in hits if r["asset"] == asset]
        live = [r for r in forward if r["asset"] == asset]
        errors = " / ".join(f"{v:.5f}" for v in _errors(news)) if news else "—"
        out.append(f'| {asset} | {_hours(original)} | {c["candidate"]} | {c["noMatches"]} | '
                   f'{c["unscored"]} | {c.get("cold",0)} | '
                   f'{_hours(included)} | {_hours(news)} | {errors} | {_hours(live)} |')
    return out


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
    table(out,f'原版公司规则对照 · {c["version"]} · {len(assets)}/24 家 · {c["backtestAt"]}')
    out.append(line("公司合计",eq))
    if not c.get("issuer"):
        for a in assets:
            out.append(line(a,[r for r in eq if r["asset"] == a]))
    out += ["", "原版使用双源规则，按 UTC 日期去重、按公司小时等权。原版样本单列，不能跨表计算增益。"]
    if c.get("issuer"):
        out += issuer_report(state)
    out += ["", "[回测](https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/) · "
            "[前向](https://jonehandson11-spec.github.io/News-AI-quant-project/predict/)"]
    return "\n".join(out)+"\n"
