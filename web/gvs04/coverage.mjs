// Forward asset-hours only. The client never downloads the news or pending forecasts.
const anchor='3f7a34e8bbd193931235a6f49cd2266a07f58a22';
const frozenHash='d54b7e88e7990f84904bb9b8c9ce42ee0c372472989041c436b1f0f0a82dfd8d';
const feed='https://raw.githubusercontent.com/jonehandson11-spec/News-AI-quant-project/refs/heads/codex/forward-coverage/coverage.json';
const lanes=['gvs','issuer'];
const buckets=['unknown','unverified','masked','empty','late','unscored','unused','paired'];
const keys=[...buckets,'rule','triple'];
const labels={
  unknown:['无已结行情对照 · 原因未知','No settled price control · Unknown'],
  unverified:['封存证据不足','Unverified commitment'],
  masked:['仅行情 · 新闻源未通过','Price only · No eligible feed'],
  empty:['6 小时内无候选','No 6h candidate'],
  late:['截止时无可用稿件','No usable edition by cutoff'],
  unscored:['评分不齐或过晚','Score incomplete or late'],
  unused:['有评分但未证实入模','Scored · Use unconfirmed'],
  paired:['GVS 已配对结算','Settled with GVS']
};
const stages=[
  ['日历计划','Planned'],['有候选','Candidate'],['准时可用','On time'],['评分齐全','Scored'],
  ['实际入模','Used'],['已签发','Issued'],['已结算','Settled']
];
const valid=(x)=>Number.isSafeInteger(x)&&x>=0;
function need(ok){if(!ok)throw Error('Coverage check failed');}
export function totals(rows){
  const v=Object.fromEntries(keys.map(k=>[k,rows.reduce((s,r)=>s+(r[k]??0),0)]));
  const planned=buckets.reduce((s,k)=>s+v[k],0),price=planned-v.unknown;
  const scored=v.unused+v.paired, received=scored+v.unscored, candidate=received+v.late;
  return {...v,planned,price,candidate,received,scored,
    funnel:[planned,candidate,received,scored,v.paired,v.paired,v.paired]};
}
export function checkedProjection(doc,reference){
  need(doc?.schema==='r8-forward-1'&&doc.anchor===anchor&&doc.followAfter==='2026-12-26'&&
    /^[a-f0-9]{40}$/.test(doc.revision)&&Number.isFinite(Date.parse(doc.checked))&&
    doc.rule==='cloud-h1-v1'&&doc.signal==='dual-text-v1');
  for(const id of lanes){
    const l=doc[id],seen=new Set(),oil=id==='gvs';
    need(l.version===(oil?'gvs-04-clock-and-evidence-1':'gvs-04-issuers-v1')&&
      l.protocol===(oil?'codex-gvs04-blind-1':'issuer-gvs04-v1')&&l.model==='gpt-6.3-astra'&&
      /^[a-f0-9]{64}$/.test(l.settledHash)&&Date.parse(l.checked)>=Date.parse(l.start)&&
      [l.duplicates,l.pending,l.quarantine,l.sealedBatches].every(valid)&&Array.isArray(l.days));
    const markets=new Map((reference||doc)[id].days.map(r=>[r.asset,r.market]));
    need(markets.size===(oil?4:24));
    for(const r of l.days){
      const key=r.day+'|'+r.asset;
      need(!seen.has(key)&&markets.get(r.asset)===r.market&&typeof r.closed==='boolean'&&
        /^\d{4}-\d\d-\d\d$/.test(r.day)&&r.day>=l.start.slice(0,10)&&
        Date.parse(r.day)<=Date.parse(l.checked)+86400000&&
        Object.keys(r).every(k=>['day','asset','market','closed'].includes(k)||(keys.includes(k)&&valid(r[k]))));
      seen.add(key);
      const s=totals([r]);
      need(s.planned>0&&s.planned<=24&&s.triple<=s.paired&&s.triple<=s.rule&&s.rule<=s.price);
    }
    const s=totals(l.days);
    if(!reference)need(doc.revision===anchor&&s.planned===(oil?213:281)&&s.price===(oil?25:101)&&
        s.paired===(oil?19:1)&&s.triple===(oil?15:1));
    else need(l.start===reference[id].start&&l.checked>=reference[id].checked&&
       reference[id].days.every(r=>seen.has(r.day+'|'+r.asset)));
  }
  return doc;
}

export function aligned(doc,cloud){
  return !!cloud&&doc.checked===cloud.checked&&lanes.every(k=>{
    const a=doc[k],b=cloud[k];
    if(!b||!['checked','version','protocol','model','pending','settledHash'].every(x=>a[x]===b[x]))return false;
    const s=totals(a.days);
    return s.paired<=b.newsSettled&&s.price<=b.settled;
  });
}

// Count distinct, completed exchange sessions with actual witnessed control
// settlements. A missing date stays in the denominator of the audit.
export function follow(rows,after){
  const planned=new Set(), seen=new Set();
  for(const row of rows){
    if(row.day<=after||!row.closed)continue;
    planned.add(row.day);
    const v=totals([row]);
    if(v.price>v.unverified)seen.add(row.day);
  }
  return {planned:planned.size,observed:seen.size,dates:[...seen].sort()};
}

async function read(url,sha,signal){
  const res=await fetch(url,{credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer',signal});
  if(!res.ok)throw Error('Projection unavailable');
  const bytes=await res.arrayBuffer();
  if(sha){
    const hash=await crypto.subtle.digest('SHA-256',bytes);
    need(Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('')===sha);
  }
  return JSON.parse(new TextDecoder().decode(bytes));
}
const pct=(a,b)=>b?(a*100/b).toFixed(1)+'%':'—';
const fraction=(a,b)=>a+' / '+b;
const clockText=s=>s.slice(0,19).replace('T',' ')+' UTC';
export function createCoverage({h,useState,useEffect}){
  return function Coverage({en,data,status,clock,active,compact=false}){
    const [base,setBase]=useState(null), [latest,setLatest]=useState(null);
    const [failed,fail]=useState(false),[frozen,pin]=useState(false);
    const [lane,setLane]=useState('issuer'),[asset,select]=useState(''),[day,pick]=useState('');
    const cloud=data?.cloud, t=(zh,eng)=>en?eng:zh;
    const minute=Math.floor(clock/60000);
    useEffect(()=>{
      if(!active)return;
      const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),16000);
      let stopped=false;
      (async()=>{
        const b=base||checkedProjection(await read(new URL('./coverage-frozen.json',import.meta.url),frozenHash,ctl.signal));
        if(stopped)return;
        if(!base)setBase(b);
        fail(false);
        if(!cloud||aligned(b,cloud)||aligned(latest||b,cloud))return;
        const live=checkedProjection(await read(feed+'?v='+minute,null,ctl.signal),b);
        if(!stopped&&aligned(live,cloud))setLatest(live);
      })().catch(()=>{if(!stopped)fail(true);}).finally(()=>clearTimeout(timer));
      return ()=>{stopped=true;clearTimeout(timer);ctl.abort();};
    },[active,minute,cloud?.checked,cloud?.issuer?.checked,cloud?.gvs?.checked]);
    if(!base)return h('p',{role:'status'},failed?t('覆盖数据无法核验，稍后重试。','Coverage unavailable. Retrying shortly.'):t('核验覆盖数据…','Checking coverage…'));
    const matched=latest&&aligned(latest,cloud)?latest:aligned(base,cloud)?base:null;
    const doc=frozen||!matched?base:matched;
    const track=doc[lane],all=track.days;
    const options=[...new Set(all.map(r=>r.asset))].sort();
    const selected=options.includes(asset)?asset:'';
    const filtered=all.filter(r=>!selected||r.asset===selected);
    const dates=[...new Set(filtered.map(r=>r.day))].sort();
    const date=dates.includes(day)?day:'';
    const s=totals(filtered.filter(r=>!date||r.day===date));
    const waiting=!matched||status!=='online'||clock-Date.parse(doc.checked)>3600000;
    const byMarket=[...new Set(filtered.map(r=>r.market))].sort().map(m=>[m,follow(filtered.filter(r=>r.market===m),doc.followAfter)]);
    const unresolved=s.unknown+s.unverified;
    const auditable=s.planned-unresolved;
    const loss=auditable-s.paired;
    const unknown=t('未知','Unknown');
    const chooser=(name,selected,change,all,items)=>h('label',null,name,h('select',{value:selected,onChange:e=>change(e.target.value)},
      h('option',{value:''},all),items.map(k=>h('option',{key:k,value:k},k))));
    const group=(id,zh,eng)=>{
      const v=totals(doc[id].days);
      return h('button',{key:id,type:'button','data-track':id,'aria-pressed':lane===id,
        onClick:()=>{setLane(id);select('');pick('');}},
        h('span',null,t(zh,eng)),h('strong',null,fraction(v.paired,v.price)),
        h('span',null,t('含原规则的三组交集 ','All three arms '),fraction(v.triple,v.price)));
    };
    return h('section',{className:'r8Coverage','data-snapshot':doc.revision,'aria-label':t('前向覆盖','Forward coverage')},
      h('div',{className:'r8Top'},
        h('h2',null,t('前向覆盖','Forward coverage')),
        h('a',{href:compact?'../predict/#coverage':'../gvs04/#workflow'},compact?t('进入预测看板 →','Open Predict →'):t('查看流程 →','View Workflow →'))),
      h('p',{className:'r8Meta','data-warn':waiting&&!frozen},
        doc===base?t('冻结核验','Frozen audit'):t('前向核验','Forward audit'),' · ',clockText(doc.checked),' · ',doc.revision.slice(0,8),
        !frozen&&(!matched?t(' · 新快照尚未核对',' · Latest checkpoint unconfirmed'):waiting?t(' · 检查滞后',' · Stale check'):''),
        matched&&matched!==base&&h('button',{type:'button',onClick:()=>{pin(!frozen);pick('');}},frozen?t('看最新','Show latest'):t('看冻结版','Show frozen'))),
      h('p',null,t('每项按已结算行情对照的资产小时计。大数字为 GVS 配对，小数字另要求原规则也匹配。','GVS matches per settled price-control hour. The second count also requires a matching rules forecast.')),
      h('div',{className:'r8Groups'},group('gvs','两油、黄金期货与 GLD','Oil, gold & GLD'),group('issuer','24 家公司','24 companies')),
      en&&h('p',{lang:'zh-CN',className:'zhContext'},'分母是已结算的行情对照小时。三组交集还要求规则组的合约、时段、截止、来源和结算结果一致。历史回放不计入。'),
      h('div',{className:'r8Controls'},chooser(t('资产','Asset'),selected,x=>{select(x);pick('');},t('全部资产','All assets'),options),
        chooser(t('交易日','Session'),date,pick,t('全部交易日','All sessions'),dates),
        h('span',null,track.version,' · ',track.protocol)),
      auditable?h('p',{className:'r8Kpi'},t('GVS 已配对 ','GVS matched '),h('b',null,fraction(s.paired,s.price)),' · ',pct(s.paired,s.price),
        t('　规则匹配 ','　Rules matched '),h('b',null,fraction(s.rule,s.price)),t('　三组交集 ','　All three '),h('b',null,fraction(s.triple,s.price))):
        h('p',{className:'r8Kpi'},t('未知 · 所选范围没有可核验的已结算行情对照，无法计算匹配率。','Unknown · No verified settled price control for this selection. Match rates are unavailable.')),
      h('ol',{className:'r8Steps'},stages.map(([zh,eng],i)=>h('li',{key:eng},h('span',null,t(zh,eng)),
        h('b',null,i&&!auditable?'—':s.funnel[i]),(i===0||auditable>0)&&h('progress',{value:s.funnel[i],max:s.planned||1,'aria-label':t(zh,eng)})))),
      h('p',{className:'r8Meta'},t('计划来自现行交易日历及预热规则。后六项仅统计已结算且可复核的窗口。待结签发不推断到个股。','Planned hours use the project calendar and warm-up rules. Later stages count verified settled windows only. Pending batches lack asset-level evidence.')),
      h('h3',null,t('每个计划时段只归一类','One outcome per planned hour')),
      h('div',{className:'r8Reasons'},buckets.map((k,i)=>h('div',{key:k},h('span',null,t(...labels[k])),h('b',null,i>=2&&!auditable?'—':s[k])))),
      h('p',{className:'r8Balance'},unresolved,' ',unknown,
        auditable>0&&(' + '+loss+t(' 个未配对 + ',' unmatched + ')+s.paired+t(' 个配对',' matched')),
        ' = ',s.planned,t(' 个计划资产小时',' planned asset-hours')),
      h('p',{className:'r8Meta'},t('无候选仅表示当时封存的来源中没有匹配。行情缺口不能归为漏采或评分失败。','No candidate means no match in the sealed sources. Missing price controls cannot be attributed to collection or scoring.')),
      h('h3',null,t('后续核验 · 每个市场至少 5 个交易日','Follow-up · Five observed sessions per market')),
      h('div',{className:'r8Follow'},byMarket.map(([m,v])=>h('span',{key:m},m,' ',h('b',null,fraction(Math.min(5,v.observed),5)),
        ' · ',v.planned,t(' 个计划日',' planned'),v.observed>=5?t(' · 已达标',' · Reached'):t(' · 待积累',' · Waiting')))),
      h('p',{className:'r8Meta'},t('按所选资产，自 2026-12-26 之后统计完整当地交易日。需有已核验的行情结算，零新闻日也算，不受上方日期筛选影响。','After 26 Dec 2026, a completed local session counts once with a verified price settlement, even without news. Asset filter applies, session filter does not.')),
      h('details',null,h('summary',null,t('核对口径与版本','Evidence & versions')),
        byMarket.map(([m,v])=>h('p',{key:m},m,t(' · 已核验的后续交易日 ',' · Verified follow-up sessions '),v.dates.join(', ')||t('尚无','None yet'))),
        h('p',null,t('每个资产、版本和起点只计一次，按相同合约、截止、目标、来源与终值配对。独立模型可在同一签发窗口内不同秒签发。','One count per asset, version and start. Contract, cutoff, target, source mask and outcome must match. Independent models may issue at different seconds inside the same window.')),
        h('p',null,t('截止为起点前 15 分钟。向前 6 小时，油金按发布、公司按修订选候选。实收、版本可见与评分均需准时。实际入模与签发由封存摘要及结算共同验证，未单独记录入模时刻。','Cutoff is 15 minutes before start. The six-hour window uses publication for oil and gold, revision for companies. Receipt, edition and review must be available by cutoff. Use and issue are verified together from commitments and settlements. No separate use timestamp exists.')),
        h('p',null,t('原规则可在零匹配时签发。复核从首次启用该版本起，计划含系统日历中的节前交易时间，不代表实际运行或交易所开市证明。','Rules may issue without news. The grid begins at first activation. Holiday hours follow the project calendar and do not prove a job ran or a market was open.')),
        h('p',null,track.model,' · ',doc.signal,' · ',lane==='gvs'?doc.rule:track.version,' · ',clockText(track.start),' → ',clockText(track.checked)),
        h('p',null,t('全组签发批次 ','Verified batches '),track.sealedBatches,t(' · 重复记录 ',' · Duplicate rows '),track.duplicates,
          t(' · 待结记录 ',' · Pending rows '),track.pending,t(' · 隔离记录 ',' · Quarantined rows '),track.quarantine)));
  };
}
