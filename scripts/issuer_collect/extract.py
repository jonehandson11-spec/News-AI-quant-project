"""Parse public disclosure directories, source clocks and tables without running page scripts."""
from transport import *
import sys,html as entities
from lxml import html
from zoneinfo import ZoneInfo
import transport
import pypdfium2 as pdf
def tidy(s):return ' '.join(s.split())
def raw(r):
 b=gzip.decompress((transport.WORK/'raw'/(r['sha256']+'.gz')).read_bytes())
 if sha(b)!=r['sha256']:raise ValueError('payload_hash')
 return b
def listing(r,days=31):
 a=r['a'];kind=r['source'];b=raw(r);ts=dt.datetime.fromisoformat(r['received_at'])
 since=ts-dt.timedelta(days=days)
 rows={}
 def add(u,title,pub=None,key=None,rev=False,form=''):
  u=urljoin(r['url'],u).split('#')[0]
  checkurl(u)
  if pub and not since<dt.datetime.fromisoformat(pub)<=ts:return
  title=tidy(entities.unescape(title)) or u.split('/')[-1]
  rows.setdefault(u,dict(a=a,url=u,title=title,source=kind,article_id=key or a+':IR:'+sha(u)[:24],published_at=pub,revision=bool(rev or re.search(r'correction|revised|replacement|erratum',title,re.I)),form=form))
 if kind=='SEC':
  meta=json.loads(b);f=meta['filings']['recent']
  if a.split('.')[0] not in meta['tickers'] or not r['url'].endswith(meta['cik']+'.json'):raise ValueError('issuer_identity')
  if min(f['acceptanceDateTime'])>z(since):raise ValueError('truncated_index')
  for i,t in enumerate(f['acceptanceDateTime']):
   v={k:l[i] for k,l in f.items()};form=v['form'];num=v['accessionNumber']
   if form.split('/')[0] not in ['10-K','10-Q','8-K','6-K','20-F','40-F']:continue
   u='https://www.sec.gov/Archives/edgar/data/'+str(int(meta['cik']))+'/'+num.replace('-','')+'/'+v['primaryDocument']
   add(u,' '.join([a,form,v['primaryDocDescription'],v['items']]),t,'SEC:'+num,form.endswith('/A'),form)
 elif kind=='HKEX':
  meta=json.loads(b);docs=json.loads(meta['result'])
  if meta['hasNextRow'] or len(docs)!=meta['recordCnt']:raise ValueError('truncated_index')
  for v in docs:
   if '0'+a[:4] not in v['STOCK_CODE'].split('<br/>') or not v['FILE_LINK'].startswith('/listedco/'):raise ValueError('issuer_identity')
   t=dt.datetime.strptime(v['DATE_TIME'],'%d/%m/%Y %H:%M').replace(second=59,tzinfo=ZoneInfo('Asia/Hong_Kong'))
   add('https://www1.hkexnews.hk'+v['FILE_LINK'],v['TITLE'],z(t),'HKEX:'+str(v['NEWS_ID']))
 elif kind=='IR' and a in ('MPC','PSX','2222.SR'):
  # Issuer RSS is the source of the original publication clock; no SEC clock substitution.
  from email.utils import parsedate_to_datetime
  from lxml import etree
  if len(b)>2_000_000 or b'<!DOCTYPE' in b.upper():raise ValueError('bad_feed')
  channel=etree.fromstring(b,parser=etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False))
  feed=channel.xpath('/rss/channel/item')
  if not 1<=len(feed)<=250:raise ValueError('unexpected_feed')
  host=urlsplit(CONFIG[a]['ir']).hostname
  prefix={'MPC':'/investor/news-releases/news-details/','PSX':'/financial-information/news-releases/news-release-details/','2222.SR':'/en/news-media/news/'}[a]
  since=ts-dt.timedelta(days=120)
  for item in feed:
   url=(item.findtext('link') or '').strip();u=urlsplit(url)
   title=(item.findtext('title') or '').strip()
   if u.hostname!=host or not u.path.startswith(prefix) or not title:continue
   if re.search(r'\bto (?:announce|speak|report|release)\b|conference call|quarterly dividend|board of directors|official fuel partner',title,re.I):continue
   try:date=parsedate_to_datetime(item.findtext('pubDate') or '')
   except (ValueError,TypeError,OverflowError):continue
   if date is None or date.tzinfo is None:continue
   add(url,title,z(date))
 elif kind=='IR' and a=='CNQ.TO':
  # Calendar-day precision is insufficient for a trading cutoff. Never invent an hour.
  doc=html.fromstring(b.decode('utf8','replace'))
  cards=doc.xpath('//cnrl-news-release-card[@link]')
  if not cards:raise ValueError('empty_issuer_cards')
  for card in cards:
   link=card.get('link','')
   match=re.fullmatch(r'/wp-content/uploads/(20\d\d)/(\d\d)/[^/?#]+[.]pdf',link,re.I)
   if not match or re.search('dividend|voting-results',link,re.I):continue
   try:date=dt.date(int(match[1]),int(card.get('month')),int(card.get('day')))
   except (ValueError,TypeError):continue
   if date.month!=int(match[2]) or not 0<=(ts.date()-date).days<=120:continue
   title=tidy(card.text_content())
   if title and 'Canadian Natural' in title:add(link,title)
 elif a in ('KMI','VLO'):
  for q in json.loads(b)['GetFinancialReportListResult']:
   for d in q['Documents']:
    if re.search('release|results|earnings',d['DocumentTitle'],re.I) and re.search(r'\.pdf\b',d['DocumentPath'],re.I):add(d['DocumentPath'],q['ReportTitle']+' '+d['DocumentTitle'])
 elif a=='EQNR':
  obj=json.JSONDecoder().raw_decode(b.decode('utf8').split('window[Symbol.for("InstantSearchInitialResults")] = ',1)[1])[0]
  for v in obj['prod_NEWS_en-GB']['results'][0]['hits']:add(v['slug'],v['pageTitle'],v['publishDateTime'],'EQNR:'+str(v['objectID']))
 else:
  doc=html.fromstring(b.decode('utf8','replace'));host=urlsplit(r['url']).hostname
  for x in doc.xpath('//a[@href]'):
   u=urljoin(r['url'],x.get('href'));p=urlsplit(u)
   if p.hostname!=host and not (a=='PAA' and p.hostname=='ir.plains.com'):continue
   path=p.path.rstrip('/')
   if host=='www.prnewswire.com':
    # Legacy wire pages can consist entirely of decade-old material.
    stamp=re.search(r'\b(20\d\d)\b',tidy(x.text_content())[:42])
    if not stamp or not ts.year-1<=int(stamp[1])<=ts.year:continue
    if not re.match(r'^/news-releases/[^/]+-\d{7,}\.html$',path):continue
    if not re.search({'CVX':'chevron','PSX':'phillips-66','MPC':'marathon-petroleum','2222.SR':'aramco'}[a],path,re.I):continue
   elif a=='TTE':
    if not re.match('/newsroom/[^/]{22,}$',path):continue
   elif not re.search(r'/202\d-\d\d-\d\d-.+|/newsroom/press-release/\d{4}/|/press-releases/detail/\d+|/press-release/[^/]{15,}|/news-release-details/|/story/[^/]{12,}|/scorpio-tankers-inc-|/dht-holdings-inc-|/[^/]*earningspressrelease\.pdf$|/[^/]{14,}\.pdf$|/news/media-releases/.+\.html|/news-and-media-releases/.+\.html',path,re.I):continue
   if re.search(r'sustainability|slide|presentation|stewardship|to-announce|to-hold|conference-call|earnings-call|/20(1.|2[0-4])/',path,re.I):continue
   title=tidy(x.text_content())
   if len(title)<20 or 'read press' in title.lower():title=path.split('/')[-1].replace('-',' ')
   add(u,title)
  if not rows:raise ValueError('empty_or_dynamic_listing')
 return list(rows.values())
# Public issuer originals archived by the Dutch Authority for the Financial Markets.
# Only the stable register detail address is retained. Download links are temporary.
AFM='https://www.afm.nl'
AFM_XML=AFM+'/export.aspx?type=fb94a1d1-ee14-4103-b6ca-02ad6ec9d8b6&format=xml'
AFM_DETAIL=AFM+'/en/sector/registers/meldingenregisters/openbaarmaking-voorwetenschap/details?id='
def afm_shell(r):
 from lxml import etree
 b=raw(r)
 if r['url']!=AFM_XML or b'<!DOCTYPE' in b.upper():raise ValueError('afm_source')
 root=etree.fromstring(b,parser=etree.XMLParser(resolve_entities=False,no_network=True,load_dtd=False))
 if root.tag!='register' or root.get('name')!='openbaarmaking-voorwetenschap':raise ValueError('afm_register')
 day=dt.datetime.fromisoformat(r['received_at']).date()
 rows={}
 for row in root.iterchildren('vermelding'):
  if (row.findtext('statutairenaam') or '').strip().casefold()!='shell plc':continue
  title=tidy(row.findtext('titel') or '')
  if not re.search(r'quarter.*(?:results|update note)|annual results|first oil|first gas|start.up|shutdown|outage|resumes production|update on its facilities',title,re.I):continue
  if re.search(r'buyback|dividend|equivalent|conference call',title,re.I):continue
  key=row.findtext('formid') or ''
  if not re.fullmatch(r'C\d{4}-\d{4,9}',key):continue
  # The source supplies a local date without a verified offset. It only limits the search.
  try:stamp=dt.datetime.strptime(row.findtext('publicationdate') or '','%m/%d/%Y %I:%M:%S %p').date()
  except ValueError:continue
  if not 0<=(day-stamp).days<=120:continue
  rows[key]=(stamp,dict(a='SHEL',source='IR',article_id='AFM:'+key,url=AFM_DETAIL+key,
             title=title,published_at=None,listing_sha=r['sha256'],
             revision=bool(re.search(r'correction|revised|replacement|erratum',title,re.I))))
 return [v for _,v in sorted(rows.values(),key=lambda x:x[0],reverse=True)]
def afm_pdf(v,r):
 key=v['article_id'].removeprefix('AFM:')
 if v['url']!=r['url'] or r['url']!=AFM_DETAIL+key:raise ValueError('afm_key')
 doc=html.fromstring(raw(r).decode('utf8','replace'))
 if 'shell plc' not in tidy(doc.text_content()).casefold():raise ValueError('afm_company')
 links=set()
 for link in doc.xpath('//a[@href]'):
  name=tidy(link.text_content())
  if not name.startswith(key+'_') or not re.search(r'\.pdf\b',name,re.I):continue
  href=link.get('href')
  if not re.fullmatch(r'/downloadregisterfile\.aspx\?type=openbaarmaking-voorwetenschap&enc=[a-zA-Z0-9+/%=_-]{20,1800}',href):continue
  links.add(AFM+href)
 if len(links)!=1:raise ValueError('afm_single_file_required')
 return links.pop()
def extract(b):
 tables=[];lines=[];clocks={};format='html'
 if b[:5]==b'%PDF-':
  format='pdf';doc=pdf.PdfDocument(b)
  try:
   for j,page in enumerate(doc):
    txt=page.get_textpage()
    try:
     for line_no,l in enumerate(txt.get_text_bounded().splitlines()):
      line=tidy(l)
      if not line:continue
      lines.append(line)
      nums=re.findall(r'(?<![\w.])\(?[-−+]?\$?\d+(?:,\d{3})*(?:\.\d+)?%?\)?',line)
      if len(nums)>=2:tables.append(dict(page=j+1,line=line_no+1,row=line,number_tokens=nums))
    finally:txt.close();page.close()
  finally:doc.close()
 else:
  if b[:2] in (b'PK',b'\x1f\x8b'):raise ValueError('unhandled_attachment')
  s=b.decode('utf8','replace');d=html.fromstring(s)
  for k,key in [('datePublished','published_at'),('dateModified','revised_at')]:
   v=re.search('"'+k+r'"\s*:\s*"([\dT:.+\-Z]+)"',s)
   prop='article:'+('published_time' if k=='datePublished' else 'modified_time')
   vals=([v[1]] if v else [])+d.xpath('//meta[@property="'+prop+'"]/@content')
   for t in vals:
    try:
     when=dt.datetime.fromisoformat(t)
     if when.tzinfo:clocks[key]=z(when);break
    except ValueError:pass
  local=re.search(r'ITEMDATE: (.{19}) (E[SD]T) -->',s)
  if local:
   when=dt.datetime.fromisoformat(local[1]).replace(tzinfo=ZoneInfo('America/Toronto'))
   if when.tzname()==local[2]:clocks['published_at']=z(when)
  for tag in d.xpath('//script|//nav|//footer|//style|//noscript|//header'):tag.drop_tree()
  # Exclude short navigation forms. Do not remove forms enclosing entire IR pages.
  for form in d.xpath('//form'):
   if len(tidy(form.text_content()))<1500 and len(form.xpath('.//p'))<=1 and not form.xpath('.//table'):form.drop_tree()
  root=max((d.xpath('//article|//main') or [d]),key=lambda node:len(node.text_content()))
  for j,tab in enumerate(root.xpath('.//table')):
   for i,tr in enumerate(tab.xpath('./tr|./tbody/tr|./thead/tr|./tfoot/tr')):
    cells=[tidy(el.text_content()) for el in tr.xpath('./th|./td')]
    if cells:tables.append(dict(table=j+1,line=i+1,cells=cells))
  lines=[tidy(el.text_content()) for el in root.xpath('.//h1|.//h2|.//h3|.//p[not(ancestor::tr)]|.//tr|.//li[not(ancestor::tr) and not(descendant::p)]')]
  if len(' '.join(lines))<300:lines=[tidy(root.text_content())]
 text='\n'.join(x for x in lines if x)
 if len(text)<180 or re.search(r'access denied|verify you are human|enable javascript to continue|just a moment\.\.\.|request rate threshold exceeded',text[:600],re.I):raise ValueError('no_verified_text')
 return dict(text=text,format=format,tables=tables,**clocks)
