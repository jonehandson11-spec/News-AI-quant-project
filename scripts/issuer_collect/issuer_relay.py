"""Independent issuer feed. No raw material in the outgoing tree or job logs."""
from __future__ import annotations
import argparse,base64,datetime as dt,gzip,json,os,re,sys,tempfile
from pathlib import Path
from urllib.parse import urlsplit
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import padding,rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import transport as io
import extract as parser
from transport import sha,z,now,save

LABEL=b'news-relay-v1'
RECIPIENT='24d76e242f30acf77927a72bc200c8cd3b8c7fa6c11261caa76bc8d3e0c84d9e'
FORMAT='issuer-relay-v1'
MAX_PART=9_000_000
def encode(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def recipient(p):
    data=p.read_bytes()
    if sha(data.replace(b'\r\n',b'\n'))!=RECIPIENT and sha(data)!=RECIPIENT:
        raise ValueError('unapproved_recipient')
    key=serialization.load_pem_public_key(data)
    if not isinstance(key,rsa.RSAPublicKey) or key.key_size<2048:
        raise ValueError('recipient_type')
    return key
def seal(data,key):
    # Same envelope as scripts/cloud_relay.py. The payload schema is issuer-only.
    raw=encode(data)
    if len(raw)>16_000_000:raise ValueError('payload_limit')
    secret,nonce=AESGCM.generate_key(bit_length=256),os.urandom(12)
    header=key.encrypt(secret,padding.OAEP(padding.MGF1(hashes.SHA256()),hashes.SHA256(),LABEL))
    return header+nonce+AESGCM(secret).encrypt(nonce,gzip.compress(raw,compresslevel=3,mtime=0),LABEL)
def digest(x):
    return isinstance(x,str) and re.fullmatch('[a-f0-9]{64}',x)
def valid(index):
    if set(index)!={'v','items','hold'} or index['v']!=1:raise ValueError('schema')
    for key,editions in index['items'].items():
        if not digest(key) or not isinstance(editions,dict) or not editions:raise ValueError('url_key')
        for edition,parts in editions.items():
            if not digest(edition) or not isinstance(parts,list) or not 1<=len(parts)<=6 or not all(digest(x) for x in parts):
                raise ValueError('edition')
    for key,until in index['hold'].items():
        if not digest(key) or not isinstance(until,int) or not 0<until<9_999_999_999:raise ValueError('hold')
    return index
def load(path):
    if not path.exists():return {'v':1,'items':{},'hold':{}}
    if path.stat().st_size>30_000_000:raise ValueError('index_limit')
    return valid(json.loads(path.read_bytes()))
def hosthash(host):return sha('host|'+host)
def article(v):return sha(v['a']+'\0'+v['url'])
def apply_cooldown(index,receipts):
    for r in receipts:
        if r['status'] in (401,403,429):
            host=io.checkurl(r.get('final_url') or r['url'])
            key=hosthash(host)
            until=int(dt.datetime.fromisoformat(r['received_at']).timestamp())+21600
            index['hold'][key]=max(index['hold'].get(key,0),until)
def selection(index,ts,items,limit=2):
    # New links first. Unchanged successful URLs get a daily refresh for revisions.
    def relevant(v):
        return bool(re.search(r'production|output|sales|start.?up|shutdown|halt|first oil|first gas|earnings|results|quarter|throughput|8-K|6-K|10-[KQ]|volume|fleet|outage',v['title'],re.I))
    def priority(v):
        k=article(v)
        return (k not in index['items'],relevant(v),-index['hold'].get(k,0))
    allowed=[v for v in items if index['hold'].get(article(v),0)<=ts and not re.search(
        r'\b201\d\b|\b202[0-3]\b|announcement has just been published|to release|conference call|to report|to announce',
        v['title'],re.I)]
    return sorted(allowed,key=priority,reverse=True)[:limit]
def afm_pairs(index,ts):
    # A full register export is large. Check at most twice a day and take at most two originals.
    from urllib.robotparser import RobotFileParser
    gate=hosthash('www.afm.nl')
    if gate in index['hold'] and index['hold'][gate]>ts:return [],0
    index['hold'][gate]=ts+43200
    policy=RobotFileParser()
    def fetch(url):
        if io.checkurl(url)!='www.afm.nl':raise ValueError('afm_host')
        if url!=parser.AFM+'/robots.txt' and not policy.can_fetch(io.UA,url):raise ValueError('afm_policy')
        r=io.fetch(('SHEL','AFM',url))
        apply_cooldown(index,[r])
        if r['status']!=200 or 'sha256' not in r:raise ValueError('afm_unavailable')
        return r
    pairs=[];fail=0
    try:
        policy.parse(parser.raw(fetch(parser.AFM+'/robots.txt')).decode('utf8','replace').splitlines())
        if (policy.crawl_delay(io.UA) or 0)>1 or policy.request_rate(io.UA):raise ValueError('afm_interval')
        rows=parser.afm_shell(fetch(parser.AFM_XML))
        for v in selection(index,ts,rows,2):
            try:
                detail=fetch(v['url'])
                pdf=fetch(parser.afm_pdf(v,detail))
                if not parser.raw(pdf).startswith(b'%PDF-'):raise ValueError('afm_original')
                # The receipt clock belongs to the actual bytes, identity to the public register.
                pairs.append((v,dict(pdf,url=v['url'])))
            except Exception:
                fail+=1
                if 'www.afm.nl' in io.blocked:break
    except Exception:fail+=1
    return pairs,fail
def harvest(index,at):
    ts=int(at.timestamp());failure=0
    io.blocked.clear()
    io.blocked.update(h for h in io.ALLOWED if index['hold'].get(hosthash(h),0)>ts)
    jobs=list(io.fetchlist(at))
    catalog=io.batch([j for j in jobs if io.checkurl(j[2]) not in io.blocked])
    apply_cooldown(index,catalog)
    pick=[];checked=[]
    for r in catalog:
        if 'error' in r:failure+=1;continue
        try:
            docs=parser.listing(r)
            selected=selection(index,ts,docs)
        except Exception:
            failure+=1;continue
        checked.append(r['a'])
        for v in selected:
            v['listing_sha']=r['sha256']
            if io.checkurl(v['url']) not in io.blocked:pick.append(v)
    # Bounded batches. Do not retry a denied host through another endpoint.
    fetched=io.batch([(v['a'],'DETAIL',v['url'])for v in pick])
    apply_cooldown(index,fetched)
    pairs=[]
    for v,r in zip(pick,fetched):
        if 'error' in r:
            failure+=1
            if r.get('error')!='source_cooldown':index['hold'][article(v)]=int(dt.datetime.fromisoformat(r['received_at']).timestamp())+21600
            continue
        pairs.append((v,r))
    # Run after the existing sources to preserve their order and transfer budget.
    extra,errors=afm_pairs(index,ts)
    pairs.extend(extra);failure+=errors
    if extra:checked.append('SHEL')
    return pairs,dict(indexes_ok=len(checked),issuers_checked=len(set(checked)),failures=failure,skipped=len(jobs)-len(catalog))
def local_packets(files,root,index):
    # Offline acceptance test only. Never copy raw test packets to the repository.
    pairs=[]
    for file in files:
        p=json.loads(file.read_bytes())
        apply_cooldown(index,p['index']+p['details'])
        pairs.extend(p['documents'])
    io.WORK=root
    return pairs,dict(packets=len(files))
def deliver(v,r,key,index,dest):
    if v['a'] not in io.CONFIG or v['url']!=r['url'] or v['a']!=r['a'] or not digest(r['sha256']):raise ValueError('receipt')
    io.checkurl(v['url'])
    if r['status']!=200:raise ValueError('no_payload')
    content=parser.raw(r)
    try:result=parser.extract(content)
    except Exception as exc:raise ValueError('document_parse') from exc
    if v['article_id'].startswith('AFM:'):
        if result['format']!='pdf' or 'shell plc' not in result['text'].casefold():raise ValueError('afm_identity')
    # A linked SEC acceptance is not evidence of the original issuer PDF release time.
    published=v.get('published_at') or result.get('published_at')
    modified=result.get('revised_at')
    if published:published=z(dt.datetime.fromisoformat(published))
    if modified:modified=z(dt.datetime.fromisoformat(modified))
    text=sha(parser.tidy(result['text']))
    edition=sha(json.dumps([v['a'],v['url'],v['title'],text,published,modified],ensure_ascii=False,separators=(',',':')))
    urlkey=article(v)
    existing=index['items'].get(urlkey,{})
    until=int(dt.datetime.fromisoformat(r['received_at']).timestamp())+86400
    index['hold'][urlkey]=max(until,index['hold'].get(urlkey,0))
    if edition in existing:return 0,0
    meta=dict(a=v['a'],url=v['url'],title=v['title'],source=v['source'],article_id=v['article_id'],
              version_sha256=edition,text_sha256=text,raw_sha256=r['sha256'],first_seen=r['received_at'],
              published_at=published,revised_at=modified,effective_at=None,scored_at=None,available_at=None,
              revision=bool(existing or v.get('revision')),listing_sha256=v.get('listing_sha'),format=result['format'])
    parts=[];n=(len(content)+MAX_PART-1)//MAX_PART
    for i in range(n):
        block=content[i*MAX_PART:(i+1)*MAX_PART]
        obj=dict(schema=FORMAT,meta=meta,part=i,total=n,payload_b64=base64.b64encode(block).decode('ascii'))
        encrypted=seal(obj,key);h=sha(encrypted)
        save(dest/(h+'.bin'),encrypted)
        parts.append(h)
    index['items'].setdefault(urlkey,{})[edition]=parts
    return 1,len(parts)
def run(dest,recipient_file,files=(),root=None,work=None):
    if dest.exists() and any(dest.iterdir()):raise ValueError('fresh_output_required')
    dest.mkdir(parents=True,exist_ok=True)
    pointer=dest.parent/'prior.json'
    index=load(pointer);before=encode(index)
    key=recipient(recipient_file)
    with tempfile.TemporaryDirectory(dir=work) as folder:
        io.WORK=Path(folder)
        if files:pairs,stats=local_packets(files,root,index)
        else:pairs,stats=harvest(index,now())
        n=chunks=fail=deferred=total=0
        for v,r in pairs:
            if total+r.get('size',0)>60_000_000:
                deferred+=1
                continue
            try:added,parts=deliver(v,r,key,index,dest)
            except (ValueError,RuntimeError,KeyError,IndexError,TypeError):
                if files:raise
                fail+=1
                index['hold'][article(v)]=int(now().timestamp())+21600
                continue
            n+=added;chunks+=parts;total+=r.get('size',0)
        stats.update(deferred=deferred,checked=len(pairs)-deferred,new_versions=n,new_parts=chunks,parser_failures=fail,urls=len(index['items']),
                     indexed_versions=sum(len(q)for q in index['items'].values()))
        data=encode(valid(index))
        if len(data)>30_000_000:raise ValueError('index_limit')
        if data!=before or not pointer.exists():save(dest/'index.json',data)
        stats['index_changed']=(dest/'index.json').exists()
    return stats
def main():
    arg=argparse.ArgumentParser()
    arg.add_argument('--dest',type=Path,required=True)
    arg.add_argument('--recipient',type=Path,default=Path(__file__).resolve().parents[1]/'relay_recipient.pem')
    arg.add_argument('--packet',type=Path,action='append')
    arg.add_argument('--raw-root',type=Path)
    if '--packet' in sys.argv and os.environ.get('GITHUB_ACTIONS')=='true':raise ValueError('cloud_mode')
    args=arg.parse_args()
    if bool(args.packet)!=bool(args.raw_root):raise ValueError('offline_options')
    result=run(args.dest,args.recipient,args.packet,args.raw_root,args.dest.parent)
    print(encode(result).decode('ascii'))
    if result.get('issuers_checked',24)==0:print('::warning::No issuer index available; honor source cooldown')
if __name__=='__main__':
    try:main()
    except Exception as e:
        print('issuer relay stopped:',type(e).__name__,file=sys.stderr)
        raise SystemExit(1)
