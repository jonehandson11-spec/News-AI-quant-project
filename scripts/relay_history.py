"""Backward paging of public full articles only, with source-local cursors.

Sina's roll service accepts an exclusive ctime upper bound. BBC Business
paginates its latest articles via ?page=N. Neither the list clock nor a
headline is an article. Require the original publication clock and visible
prose from the corresponding crawler parser. No raw text in reports/state.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
import math
import re
import time
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup
from crawler import bbc, sina
from crawler.bbc_impl.article import parse_article as parse_bbc
from crawler.bbc_impl.fulltext import USER_AGENT as BBC_AGENT
from crawler.sina_impl.parser import canonicalize_url, is_article_url, parse_article as parse_sina

UTC = timezone.utc
BBC = 'https://www.bbc.co.uk/news/business'
ARTICLE = re.compile(r'/news/(?:articles/[a-z0-9]{10,18}|(?:[a-z][a-z0-9-]*-)?\d{7,9})')
HOSTS = {'sina': {'feed.mix.sina.com.cn', 'finance.sina.com.cn', 'finance.sina.cn'},
         'bbc': {'www.bbc.co.uk', 'www.bbc.com', 'bbc.co.uk', 'bbc.com'}}
PAGES = 4
PAUSE = 2.2
RETAIN = 128


def now():
    return datetime.now(UTC)


def utc(t):
    if t.utcoffset() is None:
        raise ValueError('UTC offset required')
    return t.astimezone(UTC)


def iso(t):
    return utc(t).isoformat().replace('+00:00','Z')


def digest(url):
    return sha256(url.encode()).hexdigest()


class Hold(Exception):
    def __init__(self, reason, seconds=900):
        self.reason, self.seconds = reason, seconds


def delay(code, header):
    base = 3600 if code in (401,403,429) else 900
    try:
        extra = (int(header) if header.isdecimal()
                 else math.ceil((utc(parsedate_to_datetime(header))-now()).total_seconds()))
        return max(base, min(extra, 31536000))
    except (ValueError,TypeError,AttributeError,OverflowError):
        return base


def allowed(name,url):
    u=urlsplit(url)
    return u.scheme=='https' and u.netloc.lower() in HOSTS[name] and not re.search(r'[\s\\\x00-\x1f]',url)


class Public:
    def __init__(self,name,counts):
        self.name,self.counts=name,counts
        self.agent=sina.USER_AGENT if name=='sina' else BBC_AGENT
        self.rules={}
        self.last=None
        self.pause=PAUSE

    def request(self,url,robots=False):
        if not allowed(self.name,url):
            raise Hold('unexpected_origin')
        if self.last is not None:
            time.sleep(max(0,self.last+self.pause-time.monotonic()))
        self.last=time.monotonic()
        self.counts['requests']+=1
        with requests.get(url,headers={'User-Agent':self.agent},allow_redirects=False,
                          timeout=(5,12),stream=True) as resp:
            code=resp.status_code
            if code in (404,410):
                return b'' if robots else None,None
            if not robots and code in (301,302,303,307,308) and resp.headers.get('Location'):
                return None,urljoin(url,resp.headers['Location'])
            if code!=200:
                raise Hold('http_'+str(code),delay(code,resp.headers.get('Retry-After')))
            data=bytearray()
            for chunk in resp.iter_content(65536):
                data.extend(chunk)
                if len(data)>(512000 if robots else 8000000):
                    raise Hold('size_limit')
            return bytes(data),None

    def get(self,url):
        for _ in range(4):
            if not allowed(self.name,url):
                raise Hold('unexpected_origin')
            origin='https://'+urlsplit(url).netloc
            if origin not in self.rules:
                raw,_=self.request(origin+'/robots.txt',True)
                if b'<html' in raw.lower():
                    raise Hold('robots_unavailable')
                rules=RobotFileParser()
                rules.parse(raw.decode('utf-8-sig').splitlines())
                rate=rules.request_rate(self.agent)
                self.pause=max(self.pause,float(rules.crawl_delay(self.agent) or 0),
                               rate.seconds/rate.requests if rate and rate.requests else 0)
                if self.pause>15:
                    raise Hold('long_crawl_delay',3600)
                self.rules[origin]=rules
            if not self.rules[origin].can_fetch(self.agent,url):
                raise Hold('robots_denied',3600)
            raw,redirect=self.request(url)
            if not redirect:
                return raw,url
            url=redirect
        raise Hold('redirect_limit')


def sina_list(client,state):
    before=state['before']
    params=dict(pageid=153,lid=2516,num=50,page=state['page'],ctime=before)
    raw,_=client.get(sina.FEED_URL+'?'+urlencode(params))
    if not raw:
        raise Hold('missing_listing')
    import json
    result=json.loads(raw)['result']
    items=result['data']
    if not isinstance(items,list) or not items or result.get('status',{}).get('code',0) not in (0,'0'):
        raise Hold('invalid_listing')
    links=[]
    for item in items:
        ts=int(item['ctime'])
        if ts>=before or ts<=0:
            raise Hold('non_decreasing_feed')
        url=canonicalize_url(str(item.get('url') or ''))
        if allowed('sina',url) and is_article_url(url):
            links.append((url,ts))
    if not links:
        raise Hold('empty_listing')
    return sorted(links,key=lambda x:-x[1]),True


def bbc_list(client,state):
    page=state['page']
    raw,_=client.get(BBC+'?page='+str(page))
    if not raw:
        raise Hold('missing_listing')
    soup=BeautifulSoup(raw,'html.parser')
    links={}
    for tag in soup.select('main ol a[href]'):
        url=canonicalize_url(urljoin(BBC,tag['href']))
        if allowed('bbc',url) and ARTICLE.fullmatch(urlsplit(url).path):
            links.setdefault(url,None)
    if not links:
        raise Hold('empty_listing')
    pages={int(match[1]) for tag in soup.select('a[href*="page="]')
           if (match:=re.search(r'[?&]page=(\d+)',tag['href']))}
    if not pages:
        raise Hold('missing_pagination')
    return list(links.items()),max(pages)>page


def article(name,raw,url,end):
    if not raw:
        return None
    if name=='bbc':
        if not ARTICLE.fullmatch(urlsplit(url).path):
            return None
        html=raw.decode('utf-8-sig')
        content=parse_bbc(html)
        pub=bbc.publication_time(html)
        parser=bbc.MetadataParser()
        parser.feed(html)
        item,=[a for obj in parser.documents for a in bbc._structured_articles(obj)]
        title=item.get('headline')
        mod=item.get('dateModified')
        modified=utc(datetime.fromisoformat(mod.replace('Z','+00:00'))) if mod else None
    else:
        if not is_article_url(url):
            return None
        try:
            html=raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            html=raw.decode('gb18030')
        doc=BeautifulSoup(html,'html.parser')
        for node in doc.select('script, style, noscript'):
            node.decompose()
        if re.search(r'登录后阅读|订阅后阅读|会员专享|付费阅读|登录后查看全文|展开剩余全文',doc.get_text(' ',strip=True)):
            return None
        row=parse_sina(html,url)
        pub=utc(datetime.fromisoformat(row['publish_time']))
        # Reject a calendar date silently normalized to midnight by the parser.
        if sina.normalize_time(row['publish_time']).time().isoformat()=='00:00:00':
            return None
        title,content=row['title'],row['content']
        mod=doc.select_one('meta[property="article:modified_time"],meta[name="lastmod"]')
        modified=utc(sina.normalize_time(mod['content'])) if mod and mod.get('content') else None
    seen=now()
    if not isinstance(title,str) or not 2<=len(title.strip())<=500 or len(content)>200000:
        return None
    if '\ufffd' in title+content or title.strip()==content.strip() or pub>seen:
        return None
    if modified and not pub<=modified<=seen:
        return None
    result=dict(source=name,title=title.strip(),url=url,content=content,
                publish_time=iso(pub),crawl_time=iso(seen))
    if modified and modified>pub:
        result['updated_time']=iso(modified)
    return result


def initial(name,end,state):
    edge=utc(datetime.fromisoformat(state['end'])) if state else end
    if state and state.get('source')!=name:
        raise ValueError('wrong source cursor')
    history=[x for x in state.get('recent',[]) if isinstance(x,str) and re.fullmatch('[a-f0-9]{64}',x)]
    resume=state.get('not_before')
    return dict(source=name,end=iso(edge),page=max(1,int(state.get('page',1))),
                before=int(state.get('before',math.ceil(edge.timestamp()))),
                recent=history[-RETAIN:],done=bool(state.get('done')),
                not_before=iso(datetime.fromisoformat(resume)) if resume else None)


def capture_history(name,end,state,limit=10):
    """Return full article rows, non-sensitive counters, and the next cursor.

    A history frontier is fixed on the first successful call. Changing the live
    window on later invocations cannot turn this into another latest-news feed.
    """
    if name not in HOSTS or not isinstance(limit,int) or not 0<=limit<=50:
        raise ValueError('invalid history parameters')
    end=utc(end)
    cur=initial(name,end,state)
    boundary=min(end,utc(datetime.fromisoformat(cur['end'])))
    rows=[]
    counts=Counter()
    def finish(status,error=None):
        return rows,dict(status=status,rows=len(rows),counts=dict(counts),error=error),cur
    if cur['not_before'] and utc(datetime.fromisoformat(cur['not_before']))>now():
        return finish('partial','cooldown')
    cur['not_before']=None
    if cur['done'] or not limit:
        return finish('complete')
    client=Public(name,counts)
    started=time.monotonic()
    try:
        for _ in range(PAGES):
            links,more=(sina_list if name=='sina' else bbc_list)(client,cur)
            counts['pages']+=1
            prev=cur['before']
            for url,ts in links:
                key=digest(url)
                if key in cur['recent']:
                    counts['known']+=1
                    continue
                if counts['articles']>=limit+8 or time.monotonic()-started>100:
                    return finish('partial','request_budget')
                counts['articles']+=1
                raw,final=client.get(url)
                try:
                    record=article(name,raw,canonicalize_url(final),boundary)
                except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
                    record=None
                if not record:
                    counts['headline_only']+=1
                elif utc(datetime.fromisoformat(record['publish_time']))>=boundary:
                    counts['outside']+=1
                elif digest(record['url']) in cur['recent']:
                    counts['known']+=1
                else:
                    rows.append(record)
                    if record['url']!=url:
                        cur['recent'].append(digest(record['url']))
                cur['recent']=(cur['recent']+[key])[-RETAIN:]
                if ts is not None:
                    # Include timestamp ties on the next page, identified by URL hashes.
                    cur.update(before=ts+1,page=1)
                if len(rows)>=limit:
                    return finish('complete')
            if not more:
                cur['done']=True
                return finish('complete')
            if name=='bbc' or cur['before']==prev:
                cur['page']+=1
        return finish('partial','page_budget')
    except Hold as exc:
        cur['not_before']=iso(now()+timedelta(seconds=exc.seconds))
        return finish('partial' if rows else 'failed',exc.reason)
    except Exception as exc:
        cur['not_before']=iso(now()+timedelta(minutes=15))
        return finish('partial' if rows else 'failed',type(exc).__name__)
