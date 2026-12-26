"""Read-only, forward-only coverage projection. No estimator, HTTP or replay calls.

One observation is an eligible asset start. Calendar opportunities do not
prove that a job ran. A settlement can attest to earlier stages only after
the original commitment and input prefixes have been verified.
"""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import subprocess

from scripts import board_prices as prices

ANCHOR = "3f7a34e8bbd193931235a6f49cd2266a07f58a22"
FOLLOW = "2026-12-26"
HOUR = timedelta(hours=1)
LAG = HOUR / 4
# First checkpoint with this track enabled. Include the first in-flight issue window.
START = {"gvs": "2026-12-21T13:53:07Z", "issuer": "2026-12-21T15:15:57Z"}
TRACKS = {
    "gvs": ("gvs04", "gvs-04-clock-and-evidence-1", "codex-gvs04-blind-1"),
    "issuer": ("issuer_gvs04", "gvs-04-issuers-v1", "issuer-gvs04-v1"),
    "rule": ("cloud", "cloud-h1-v1", "dual-text-v1"),
}
MODEL = "gpt-6.3-astra"
# Exactly one terminal bucket per planned asset-hour. No archived attempt
# is different from no eligible article. Unknowns never become zero scores.
BUCKETS = ("unknown", "unverified", "masked", "empty", "late", "unscored", "unused", "paired")
MATCH = ("asset", "contract", "t", "target", "cutoff", "mask", "known", "actual")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def dt(s):
    v = datetime.fromisoformat(s)
    require(v.tzinfo is not None and v.utcoffset() == timedelta(0), "UTC required")
    return v


def utc(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=True,
                             separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args])


def records(rev, name):
    return json.loads(git("show", rev + ":" + name + ".json"))


def ledger(rev, name):
    out = records(rev, name)
    chunks = git("ls-tree", "--name-only", rev).decode().splitlines()
    for i, part in enumerate(sorted(f for f in chunks if re.fullmatch(name+r"-\d{6}\.json", f)), 1):
        require(part == f"{name}-{i:06d}.json" and len(out) == i*10000, "Incomplete ledger")
        out.extend(records(rev, part[:-5]))
    return out


def commitments(rev, track):
    """First git witness for each seal. Never substitute a later verification timestamp."""
    name = (track+"_" if track != "rule" else "")+"seals"
    changes = git("log", "--first-parent", "--reverse", "--format=%H %ct", rev,
                  "--", name+".json").decode().splitlines()
    blobs = {}
    for entry in changes:
        commit, stamp = entry.split()
        for start, seal in records(commit, name).items():
            blobs.setdefault(start, (datetime.fromtimestamp(int(stamp), timezone.utc), seal))
    return blobs


def unique_windows(rows, track, checked):
    study, version, _ = TRACKS[track]
    windows = defaultdict(dict)
    repeats = 0
    for row in rows:
        a, t, arm = row["asset"], dt(row["t"]), row["arm"]
        require((row["study"], row["version"]) == (study, version), "Study or version drift")
        require(arm in (("price", "rule", "news") if track == "issuer" else ("price", "news")),
                "Unrecognized arm")
        require(row["mask"] in ("sina", "bbc", "sina,bbc", "price"), "Unrecognized source mask")
        require(prices.eligible(a, t) and row["contract"] == prices.contract(a, t), "Invalid contract or session")
        require(dt(row["cutoff"]) == t-LAG <= dt(row["issued"]) < t-timedelta(seconds=25) and
                t+HOUR == dt(row["target"]) <= dt(row["known"]) <= dt(checked), "Invalid clocks")
        require(all(math.isfinite(row[x]) for x in ("actual", "shared_heads", "pooled_xgb")), "Missing value")
        group = windows[a, t]
        if arm in group:
            require(row == group[arm], "Conflicting duplicate")
            repeats += 1
        group[arm] = row
    for group in windows.values():
        require("price" in group, "Unpaired record")
        base = group["price"]
        require(all(r[k] == base[k] for r in group.values() for k in (*MATCH, "issued")), "Key mismatch")
        require("news" not in group or base["mask"] != "price", "Semantic arm without source")
        if track == "issuer":
            require(("rule" in group) == (base["mask"] != "price"), "Company rule mismatch")
    return windows, repeats


def batch_valid(rows, track, witness):
    if not witness:
        return False
    observed, seal = witness
    first = rows[0]
    if (seal.get("problem") or len(rows) != seal["n"] or
            sum(r["arm"] == "news" for r in rows) != seal.get("newsCount") or
            not dt(seal["issued"]) <= observed < dt(first["t"])):
        return False
    if not all(r["asset"] in seal["assets"] and all(r[k] == seal[k] for k in ("version", "mask", "issued"))
               for r in rows):
        return False
    raw = [dict(r, actual=None, known=None) for r in rows]
    if track == "issuer":
        raw.sort(key=lambda r: (r["asset"], ("price", "rule", "news").index(r["arm"])))
    elif track == "gvs":
        raw.sort(key=lambda r: ("oil" if r["asset"] in ("Brent", "WTI") else "metal", r["arm"], r["asset"]))
    else:
        # Legacy forecaster appends in original order. Only compare complete batches.
        from scripts.board_models import _pool
        raw.sort(key=lambda r: (_pool(r["asset"]), r["asset"], ("price", "news").index(r["arm"])))
    return digest(raw) == seal["commitment"]


def verified(rev, track, meta):
    prefix = "" if track == "rule" else track+"_"
    rows = records(rev, prefix+"settled")
    require(digest(rows) == meta["settledHash"] and len(rows) == meta["settled"], "Invalid settlement snapshot")
    groups, repeats = unique_windows(rows, track, meta["checked"])
    by_start = defaultdict(list)
    for (_, t), group in groups.items():
        by_start[utc(t)].extend(group.values())
    book = commitments(rev, track)
    valid = {s:book[s][1] for s,batch in by_start.items() if batch_valid(batch, track, book.get(s))}
    return groups, valid, repeats


def grid(track, checked):
    begin = dt(START[track])
    t = begin.replace(minute=0, second=0, microsecond=0)
    assets = [a for a in prices.ASSETS if (a in (*prices.ROOTS, "GLD")) == (track == "gvs")]
    while t <= dt(checked):
        if t > begin:
            for a in assets:
                if prices.eligible(a, t):
                    yield a, t, prices._session(a, t).isoformat()
        t += HOUR/2


def stage(candidate, received, scored, used):
    require(not used or scored, "Unscored model input")
    require(not scored or received, "Score without receipt")
    require(not received or candidate, "Receipt without candidate")
    if not candidate:
        return "empty"
    if not received:
        return "late"
    if not scored:
        return "unscored"
    return "paired" if used else "unused"


def evidence(track, seal, t, bars, log, extra, seed):
    """Use the production selectors with the exact input prefixes, no refitting."""
    from scripts import board_semantic as sem, board_issuerfit as company
    from scripts import board_gvs04 as gv
    cut = t-LAG
    sources = set(seal["mask"].split(",")) & {"sina", "bbc"}
    data = log[:seal["featureCount"]]
    history = bars[:seal["barCount"]]
    if track == "issuer":
        news = seed + extra[:seal["ruleCount"]]
        identity = company.Frozen(news).identify(history, data)
    else:
        identity = sem.identify(history, data)
    if identity != seal["inputs"]:
        return None
    if not sources:
        return lambda a, used: "masked"
    if track == "issuer":
        selected = [x for x in news if x["source"] in sources]
        reader = company.Readings(selected, data, cut)
        possible = {a for x in selected if not x["history"] and cut-6*HOUR < dt(x["revision"]) <= cut
                    for a in x["scores"]}

        def inspect(a, used):
            n, vector = reader.features(a, cut, live=True)
            return stage(a in possible, n > 0, bool(n and vector is not None), used)
    else:
        selected = sem.merged(data)
        index = gv.index(selected)
        possible = {a for x in selected if x["source"] in sources and not x["history"]
                    and cut-6*HOUR < dt(x["published"]) <= cut for a in x["assets"]}

        def inspect(a, used):
            f = gv.features(index, a, cut, live=True, mask=seal["mask"])
            return stage(a in possible, f["n"] > 0, f["complete"], used)
    return inspect


def compute(rev):
    from scripts import board_news as bn
    require(re.fullmatch("[0-9a-f]{40}", rev), "Immutable revision required")
    require(subprocess.run(["git", "merge-base", "--is-ancestor", ANCHOR, rev]).returncode == 0,
            "Unrelated or incomplete data history")
    current = records(rev, "current")
    require((current["version"], current["signalVersion"]) == TRACKS["rule"][1:], "Rule version drift")
    bars = records(rev, "bars")
    seed, extra = bn.load_seed(), ledger(rev, "news")
    require(digest(bars) == current["barsHash"], "Invalid bars checksum")
    rules, rule_seals, rule_repeats = verified(rev, "rule", current)
    result = dict(schema="r8-forward-1", revision=rev, anchor=ANCHOR,
                  checked=utc(dt(current["checked"])), followAfter=FOLLOW,
                  rule=TRACKS["rule"][1], signal=TRACKS["rule"][2], ruleDuplicates=rule_repeats)
    for track in START:
        meta = current[track]
        require((meta["version"], meta["protocol"], meta["model"]) == (*TRACKS[track][1:], MODEL),
                "New track requires a separate cohort")
        windows, signed, repeats = verified(rev, track, meta)
        log = ledger(rev, track+"_news")
        selectors = {s:evidence(track, b, dt(s), bars, log, extra, seed) for s,b in signed.items()}
        cells = defaultdict(Counter)
        matched = 0
        for a,t,day in grid(track, meta["checked"]):
            cell = cells[a,day]
            group = windows.get((a,t))
            if not group:
                cell["unknown"] += 1
                continue
            matched += 1
            base = group["price"]
            compare = group.get("rule")
            if track == "gvs" and utc(t) in rule_seals:
                compare = rules.get((a,t), {}).get("news")
            select = selectors.get(utc(t))
            if not select:
                cell["unverified"] += 1
                continue
            why = select(a, "news" in group)
            cell[why] += 1
            if compare and all(base[k] == compare[k] for k in MATCH):
                cell["rule"] += 1
                if why == "paired":
                    cell["triple"] += 1
        require(matched == len(windows), "Settled window outside grid")
        result[track] = dict(start=START[track], checked=utc(dt(meta["checked"])), model=MODEL,
                             version=TRACKS[track][1], protocol=TRACKS[track][2],
                             settledHash=meta["settledHash"], duplicates=repeats,
                             sealedBatches=len(signed), pending=int(meta["pending"]),
                             quarantine=int(meta["quarantined"]),
                             days=[dict(asset=a,day=d,market=prices.MARKET[a],
                                        closed=d < dt(meta["checked"]).astimezone(
                                            prices.ZONES[prices.MARKET[a]]).date().isoformat(),
                                        **dict(counts))
                                   for (a,d),counts in sorted(cells.items())])
    if rev == ANCHOR:
        for track, plan, n, paired, triple in (("gvs",213,25,19,15), ("issuer",281,101,1,1)):
            total = Counter()
            for row in result[track]["days"]:
                total.update({k:v for k,v in row.items() if type(v) is int})
            require(sum(total[k] for k in BUCKETS) == plan and plan-total["unknown"] == n
                    and not total["unverified"] and total["paired"] == paired and total["triple"] == triple,
                    "Frozen reconstruction mismatch: "+str(total))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default=ANCHOR)
    parser.add_argument("--out", type=Path, required=True)
    opt = parser.parse_args()
    projection = compute(opt.revision)
    for track in START:
        counts = Counter()
        for row in projection[track]["days"]:
            counts.update({k:v for k,v in row.items() if type(v) is int})
        print(track, "eligible", sum(counts[k] for k in BUCKETS), dict(counts))
    opt.out.write_text(json.dumps(projection, sort_keys=True, separators=(",",":"))+"\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
