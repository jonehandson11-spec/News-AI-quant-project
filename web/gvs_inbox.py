"""Short-lived inbox for signed GVS projections. No source text and no model predictions."""
from datetime import datetime, timezone, timedelta
from threading import Lock
import json

from web.monitor_api import MonitorError, _verify, _unique_object

KIND="gvs04-receipts-v1"
ROUTE="/api/gvs04-scores"
ISSUER_ROUTE="/api/gvs04-issuers"
ISSUER_KIND="gvs04-issuers-v1"

def validate(row,company):
    if company:
        from scripts import board_issuer
        board_issuer.validate(row)
        if not row["review"]:
            raise ValueError("issuer receipt requires a vote")
    else:
        from scripts import board_gvs04
        board_gvs04.validate(row)

def parse(body,signature,clock,company=False):
    from scripts import board_gvs04 as gv
    _verify(body,signature)
    data=json.loads(body,object_pairs_hook=_unique_object)
    if set(data)!={"kind","sent","rows"} or data["kind"]!=(ISSUER_KIND if company else KIND) or not 1<=len(data["rows"])<=900:
        raise ValueError("receipt shape")
    sent=datetime.fromisoformat(data["sent"].replace("Z","+00:00"))
    if abs(clock-sent)>timedelta(minutes=10):
        raise ValueError("receipt age")
    ids=set()
    for r in data["rows"]:
        validate(r,company)
        k=(r["kind"],r["key"])
        if k in ids or gv._dt(r["received"])>sent:
            raise ValueError("receipt key or clock")
        ids.add(k)
        v=r["review"]
        if v and (gv._dt(v["scored_utc"])>sent or v["semantic_available_utc"]!=v["scored_utc"]):
            raise ValueError("future or predated result")
    return data,sent

class ScoreInbox:
    def __init__(self,company=False):
        self.company=company
        self.lock=Lock()
        self.data={}
        self.last=None
        self.snapshot=None

    def publish(self,body,signature):
        from scripts import board_gvs04 as gv
        try:
            now=datetime.now(timezone.utc)
            data,sent=parse(body,signature,now,self.company)
            with self.lock:
                if self.last and sent<=self.last:
                    raise MonitorError(409,"Out of sequence")
                saved={}
                for row in data["rows"]:
                    key=(row["kind"],row["key"])
                    old=self.data.get(key)
                    if old and old["review"]:
                        if row["review"] and old["review"]["audit_sha256"]!=row["review"]["audit_sha256"]:
                            raise ValueError("mismatched review")
                        row=old
                    elif row["review"]:
                        v=row["review"]
                        at=max(gv._dt(v["scored_utc"]),now)
                        v["semantic_available_utc"]=gv._utc(at)
                        if v.get("events"):
                            v["events"]=[e for e in v["events"] if e["role"]!="prior" or gv._dt(e["release"])>at]
                        validate(row,self.company)
                    saved[key]=row
                at=gv._utc(now)
                payload=json.dumps(dict(kind=data["kind"],at=at,rows=list(saved.values())),
                                   ensure_ascii=True,separators=(",",":"),allow_nan=False).encode()
                self.data=saved
                self.snapshot=payload
                self.last=sent
                return at
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
            raise MonitorError(400,"Invalid GVS receipt") from None

    def read(self):
        with self.lock:
            return self.snapshot
