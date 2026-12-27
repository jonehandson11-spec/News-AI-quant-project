"""Reconstruct the 60 + 40 pilot by passing the pinned team's data/news.csv to this script."""

from pathlib import Path
import csv, hashlib, re, sys, unicodedata

COMMIT = "cb4f2b2e272f01a4138725d3efde7c90a33acf69"
GIT_BLOB = "b5786926e2079134c65614a8fd706659e34e8f2f"
SEED = "william-v5-20261218"
KEYWORDS = {
    "growth": r"国内生产总值|GDP|经济增长|经济增速|经济扩张|经济萎缩|衰退|PMI|economic growth|recession",
    "inflation": r"通胀|通货膨胀|物价|CPI|PPI|inflation|consumer prices",
    "rate": r"政策利率|降息|加息|基准利率|议息|维持利率|利率不变|interest rates?|rate cuts?|rate hikes?",
    "liquidity": r"流动性|逆回购|净投放|回笼|信贷|融资环境|量化宽松|货币供应|量化紧缩|liquidity|quantitative easing|lending|credit crunch",
    "supply": r"减产|停产|增产|产能|产量|短缺|供应|供给|断供|复产|output|production|supply|shortage",
    "demand": r"需求|订单|销量|消费量|零售额|预订量|销售量|订购|demand|orders|consumption|retail sales",
    "geopolitics": r"冲突|伊朗|制裁|停火|封锁|导弹|战争|peace talks|attack|ceasefire|sanctions|\bwar\b",
    "regulation": r"监管|新规|法规|出台|禁止|禁令|关税|反垄断|审查|放宽|取消限制|restrictions?|regulation|tariffs?|\bban\b",
    "technology": r"新技术|研发|芯片|人工智能|机器人|技术突破|新模型|\bAI\b|quantum|robot|chip|breakthrough",
    "uncertainty": r"不确定|不明朗|不确定性|变数|分歧加剧|前景不明|悬而未决|走向不明|迷雾|uncertain|unclear|unpredictab|in doubt",
}


def clean(x):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", x)).strip().casefold()


def key(row, group):
    return hashlib.sha256((SEED + "|" + group + "|" + row["article_id"]).encode()).hexdigest()


def sample(rows):
    assert len(rows) == 3138 and len({r["article_id"] for r in rows}) == len(rows)
    assert all(hashlib.sha256(r["url"].encode()).hexdigest()[:32] == r["article_id"] for r in rows)
    seen = set()
    ans = []
    for group, pattern in [("random", None)] + list(KEYWORDS.items()):
        eligible = [
            z
            for z in rows
            if clean(z["title"]) not in seen
            and (pattern is None or re.search(pattern, clean(z["title"]), re.I))
        ]
        pos = 0
        for rec in sorted(eligible, key=lambda r: key(r, group)):
            title = clean(rec["title"])
            if title in seen:
                continue
            seen.add(title)
            pos += 1
            ans.append(
                {
                    k: rec[k]
                    for k in [
                        "article_id",
                        "source",
                        "publish_time",
                        "crawl_time",
                        "url",
                        "title",
                        "language",
                    ]
                }
                | {"stratum": group, "sample": "random" if not pattern else "targeted"}
            )
            if pos == (60 if not pattern else 4):
                break
        assert pos == (60 if not pattern else 4), (group, pos)
    ans.sort(key=lambda r: key(r, "blind-a"))
    return [{"id": f"N{i:03d}", **r} for i, r in enumerate(ans, 1)]


if __name__ == "__main__":
    data = Path(sys.argv[1]).read_bytes()
    blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if blob != GIT_BLOB:
        raise ValueError(
            "Use the exact GitHub CSV from " + COMMIT + " without newline conversions."
        )
    with Path(sys.argv[1]).open(encoding="utf-8-sig", newline="") as f:
        chosen = sample(list(csv.DictReader(f)))
    with Path("resampled.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(chosen[0]))
        w.writeheader()
        w.writerows(chosen)
