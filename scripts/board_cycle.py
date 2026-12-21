"""Restart-safe research state, isolated from the encrypted news relay and the source branch."""
import argparse
from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time
from scripts import board_prices as prices

REF = "refs/heads/codex/board-data"
UTC = timezone.utc
BOOK = ("bars","attempts","sources","news","seals","replay","settled","current","transition",
        "gvs_news","gvs_seals","gvs_replay","gvs_settled",
        "issuer_news","issuer_seals","issuer_replay","issuer_settled")
ROOT = Path(__file__).resolve().parents[1]

def now():
    return datetime.now(UTC)

def stamp(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode()

def git(*args, raw=None, env=None):
    return subprocess.check_output(["git",*args],input=raw,env=env,cwd=ROOT)

def head():
    rows = git("ls-remote","--heads","origin",REF).decode().splitlines()
    if not rows:
        return None
    oid, ref = rows[0].split()
    if ref != REF or len(rows) != 1:
        raise ValueError("ambiguous state")
    return oid

def restore():
    oid=head()
    if not oid:
        return {},None
    git("fetch","--no-tags","--depth=1","origin",REF)
    if git("rev-parse","FETCH_HEAD").decode().strip() != oid:
        raise RuntimeError("concurrent update")
    files=set(git("ls-tree","-r","--name-only",oid).decode().splitlines())
    # This file is derived for readers. Never ingest prose into model state.
    files.discard("report.md")
    parts = sorted(f for f in files if re.fullmatch(r"(?:gvs_|issuer_)?news-\d{6}\.json",f))
    if not {"bars.json","attempts.json","sources.json"} <= files or files - {k+".json" for k in BOOK} - set(parts):
        raise ValueError("unexpected state files")
    data={f[:-5]:json.loads(git("show",oid+":"+f)) for f in files-set(parts)}
    for field in ("news","gvs_news","issuer_news"):
        for i,f in enumerate([p for p in parts if p.startswith(field+"-")],1):
            if f!=field+"-%06d.json"%i or len(data[field])!=i*10000:
                raise ValueError("non-contiguous news state")
            data[field].extend(json.loads(git("show",oid+":"+f)))
    return data,oid

def persist(state,oid):
    if set(state) - set(BOOK):
        raise ValueError("unexpected export")
    with TemporaryDirectory() as work:
        env=dict(os.environ,GIT_INDEX_FILE=str(Path(work)/"index"))
        git("read-tree","--empty",env=env)
        files=dict(state)
        for field in ("news","gvs_news","issuer_news"):
            if field in state:
                files[field]=state[field][:10000]
                for start in range(10000,len(state[field]),10000):
                    files[field+"-%06d"%(start//10000)]=state[field][start:start+10000]
        for k,v in sorted(files.items()):
            data=encode(v)
            if len(data)>48_000_000:
                raise ValueError("oversized "+k)
            sha=git("hash-object","-w","--stdin",raw=data).decode().strip()
            git("update-index","--add","--cacheinfo","100644",sha,k+".json",env=env)
        if "gvs_replay" in state and "gvs" in state.get("current",{}):
            from scripts import board_report
            summary=board_report.render(state).encode("utf-8")
            sha=git("hash-object","-w","--stdin",raw=summary).decode().strip()
            git("update-index","--add","--cacheinfo","100644",sha,"report.md",env=env)
        tree=git("write-tree",env=env).decode().strip()
        parent=["-p",oid] if oid else []
        new=git("-c","user.name=github-actions[bot]","-c","user.email=41898282+github-actions[bot]@users.noreply.github.com",
                "commit-tree",tree,*parent,"-m","Research checkpoint "+stamp(now()),env=env).decode().strip()
        if git("ls-remote","--heads","origin","refs/heads/main").split()[0] != git("rev-parse","HEAD").strip():
            raise RuntimeError("stale worker")
        git("push","origin",new+":"+REF,env=env)
        if head()!=new:
            raise RuntimeError("unconfirmed publish")
        return new

def collect(state):
    bars=state.setdefault("bars",[])
    fresh,status=prices.fetch(now(),prices.ASSETS,bars,throttle=state.setdefault("attempts",{}))
    bars.extend(fresh)
    if len({(r["asset"],r["t"]) for r in bars})!=len(bars):
        raise ValueError("duplicate observation")
    state["sources"]=status
    print("New completed bars", len(fresh), "saved", len(bars),
          "assets",len({r["asset"] for r in bars}), "held",sum(s["status"]=="held" for s in status),flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--relay",required=True,type=Path)
    parser.add_argument("--publish",action="store_true")
    args=parser.parse_args()
    if args.publish and (os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("GITHUB_REF")!="refs/heads/main"
                         or os.environ.get("GITHUB_REPOSITORY")!="jonehandson11-spec/News-AI-quant-project"):
        raise RuntimeError("publish only from the main workflow")
    state,parent=restore()
    parent_time = stamp(datetime.fromtimestamp(int(git("show","-s","--format=%ct",parent)),UTC)) if parent else None
    relay=json.loads(args.relay.read_bytes())
    collect(state)
    from scripts import board_engine, board_transition
    board_transition.collect(state,now())
    if state["bars"]:
        latest=max(r["known"] for r in state["bars"])
        if latest>stamp(now()):
            time.sleep(1)
    held=state.get("current",{}).get("quarantined",0)
    prior_gvs=state.get("current",{}).get("gvs",{}).get("quarantined",0)
    prior_issuer=state.get("current",{}).get("issuer",{}).get("quarantined",0)
    board_engine.run(state,relay,parent_time)
    from scripts import board_semantic
    board_semantic.run(state,relay,parent_time)
    from scripts import board_issuerfit
    board_issuerfit.run(state,relay,parent_time)
    if args.publish:
        oid=persist(state,parent)
        print("Saved",oid)
        c=state["current"]
        report=os.environ.get("GITHUB_STEP_SUMMARY")
        if report:
            with open(report,"a",encoding="utf-8") as f:
                print("### Cloud research · "+c["checked"],file=f)
                print("Model", c["version"],"· assets",c["nAssets"],"· observations",c["nBars"],
                      "· news features",c["nFeatures"],"· replay rows",c["nWalk"],file=f)
                print("\nIssue",c["issue"],"· pending",c["pending"],"· settled",c["settled"],
                      "· quarantined",c["quarantined"],file=f)
                g=c["gvs"]
                print("\nGVS 04",g["version"],"· replay",g["nWalk"],"· news scores",g["scored"],
                      "· pending",g["pending"],"· news pending",g["newsPending"],"· settled",g["settled"],file=f)
                i=c["issuer"]
                print("\nIssuer GVS 04",i["version"],"· replay",i["nWalk"],"· hits",i["hits"],
                      "· scored",i["scored"],"/",i["eligible"],"· pending",i["pending"],
                      "· news settled",i["newsSettled"],file=f)
        if (not c["nBars"] or c["quarantined"]>held or c["gvs"]["quarantined"]>prior_gvs
                or c["issuer"]["quarantined"]>prior_issuer):
            raise SystemExit("Check price coverage or quarantined commitments")

if __name__=="__main__":
    main()
