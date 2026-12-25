"""Read-only public HTTPS transport. Cache each distinct payload once."""
import datetime as dt, json, os, re, threading, time, hashlib, csv, gzip
from pathlib import Path
from urllib.parse import urlsplit,urljoin,urlencode
from concurrent.futures import ThreadPoolExecutor
import requests
HERE=Path(__file__).resolve().parent
WORK=None
CONFIG=json.loads((HERE/'issuers.json').read_bytes())
UA='News Quant Research / corporate announcements contact https://github.com/jonehandson11-spec/News-AI-quant-project'
def now():return dt.datetime.now(dt.UTC)
def z(v):return v.astimezone(dt.UTC).isoformat().replace('+00:00','Z')
def sha(b):return hashlib.sha256(b if isinstance(b,bytes) else b.encode()).hexdigest()
def save(p,data):
 p.parent.mkdir(parents=True,exist_ok=True)
 tmp=p.with_suffix(p.suffix+'.tmp')
 tmp.write_bytes(data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False,indent=2).encode())
 os.replace(tmp,p)
def fetchlist(at,days=31):
 for a,c in CONFIG.items():
  if 'sec' in c:yield a,'SEC',c['sec']
  if 'ir' in c:yield a,'IR',c['ir'].format(year=at.year)
  if 'stockId' in c:
   hk=at.astimezone(dt.timezone(dt.timedelta(hours=8)))
   q={'sortDir':0,'sortByOptions':'DateTime','category':0,'market':'SEHK','stockId':c['stockId'],'documentType':-1,'fromDate':(hk-dt.timedelta(days=days)).strftime('%Y%m%d'),'toDate':hk.strftime('%Y%m%d'),'title':'','searchType':1,'t1code':-2,'t2Gcode':-2,'t2code':-2,'rowRange':100,'lang':'EN'}
   yield a,'HKEX','https://www.hkexnews.hk/search/titleSearchServlet.do?'+urlencode(q)
ALLOWED={urlsplit(u).hostname for a,s,u in fetchlist(now())}|{
 'www.sec.gov','www1.hkexnews.hk','www.dhtankers.com','s24.q4cdn.com','s23.q4cdn.com',
 'www.shell.com','ir.plains.com','ml-eu.globenewswire.com','www.aramco.com','investor.phillips66.com',
 'corporate.exxonmobil.com','filecache.investorroom.com','investorcenter.slb.com','pipeline2.kindermorgan.com'}
ALLOWED.add('www.afm.nl')
lock=threading.Lock();next_t={};blocked=set()
def checkurl(url):
 p=urlsplit(url)
 if p.scheme!='https' or p.hostname not in ALLOWED or p.port or p.username or p.password: raise ValueError('unapproved_host')
 return p.hostname
def pace(host):
 key='sec' if host.endswith('.sec.gov') else host
 with lock:
  if host in blocked:raise ValueError('source_cooldown')
  t=max(time.monotonic(),next_t.get(key,0));next_t[key]=t+(1.05 if key=='sec' else 1.0)
 time.sleep(max(0,t-time.monotonic()))
 with lock:
  if host in blocked:raise ValueError('source_cooldown')
def fetch(job):
 a,s,url=job;result=dict(a=a,source=s,url=url,started=z(now()),status=0)
 try:
  actual=url
  for _ in range(4):
   host=checkurl(actual);pace(host)
   with requests.get(actual,headers={'User-Agent':UA},timeout=(6,15),stream=True,allow_redirects=False) as res:
    if res.status_code in [301,302,307,308]:
     if s=='AFM':raise ValueError('afm_redirect')
     actual=urljoin(actual,res.headers['Location']);continue
    result.update(status=res.status_code,final_url=actual)
    if res.status_code in (401,403,429):
     with lock:blocked.add(host)
    if res.status_code!=200:raise ValueError('http_'+str(res.status_code))
    buf=bytearray()
    for chunk in res.iter_content(65536):
     buf.extend(chunk)
     if len(buf)>35*1024**2:raise ValueError('file_too_large')
    if not buf:raise ValueError('empty_response')
    result['received_at']=z(now())
    h=sha(bytes(buf));p=WORK/'raw'/(h+'.gz')
    with lock:
     if not p.exists():save(p,gzip.compress(buf,compresslevel=2,mtime=0))
    result.update(sha256=h,size=len(buf))
    return result
  raise ValueError('redirect_limit')
 except Exception as e:
  result.update(error=(str(e)[:70] if type(e)==ValueError else type(e).__name__),received_at=z(now()))
  return result
def batch(jobs):
 with ThreadPoolExecutor(5) as pool:return list(pool.map(fetch,jobs))
