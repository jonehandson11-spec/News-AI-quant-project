// The hourly board and the sealed next-session replay have separate readers.
// Both use percentage returns. No levels, compounding or fitted values.
const futures = ['Brent','WTI','GC=F'];
const primary = [...futures,'GLD'];
// Keep the full board_prices.MARKET selectable even with no forward issues.
const issuers = 'ATD.TO BP CNQ.TO COP CVX DHT EOG EQNR HAL KMI MPC OXY PAA PSX SHEL SLB STNG TTE VLO XOM 0386.HK 0857.HK 0883.HK 2222.SR'.split(' ');
const phases = {archive:['Original','原样本'], later:['December','12 月'],
  december:['December','12 月'], extension:['Extension','续样本'], cloud:['Extension','续样本']};
const frozenGvs = 'gvs-04-clock-and-evidence-1';
const finite = v => Number.isFinite(v) ? v : null;
const time = v => typeof v==='string' && v.endsWith('Z') && Number.isFinite(Date.parse(v)) ? v : null;
const hour = r => time(r.t) && time(r.target) && Date.parse(r.target)-Date.parse(r.t)===3600000 &&
  (!futures.includes(r.asset) || !!r.contract);

export const dailyVersion='gvs04-all-46d14f86d9f9ae89';
const dailyHash='5e6df6f44971bd89e52e2d0abaf878f72e062c160c2e5ba39c467712e5319a6a';
export async function decodeDaily(bytes){
  const hash=await crypto.subtle.digest('SHA-256',bytes);
  const hex=Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('');
  if(hex!==dailyHash)throw Error('Unexpected daily replay digest');
  const data=JSON.parse(new TextDecoder().decode(bytes));
  if(data.schema!==1 || data.type!=='historical-replay' || data.horizon!=='1d' ||
     data.unit!=='percent' || data.version!==dailyVersion) throw Error('Invalid daily replay');
  return data;
}
export async function loadDaily(){
  const response=await fetch(new URL('./daily-v1.json?v='+dailyHash.slice(0,12),import.meta.url),
    {credentials:'omit',signal:AbortSignal.timeout(20000)});
  if(!response.ok)throw Error('Daily replay unavailable');
  return decodeDaily(await response.arrayBuffer());
}
const utcMinute=m=>new Date(m*60000).toISOString().replace('.000Z','Z');
export function dailyFor(data,mode,asset,model){
  if(mode!=='backtest'||data?.version!==dailyVersion||data.type!=='historical-replay'||
     data.horizon!=='1d'||!Object.hasOwn(data.series,asset)||
     !['pooled_xgb','shared_heads'].includes(model))return [];
  const ridge=model==='shared_heads';
  const rows=data.series[asset].map(([start,end,contract,actual,xgb,shared,xgbPrice,sharedPrice])=>({
    t:utcMinute(start),target:utcMinute(end),horizon:'1d',contract,actual,
    model:ridge?shared:xgb,price:ridge?sharedPrice:xgbPrice
  }));
  return [{id:'backtest/daily/'+dailyVersion,label:'GVS 04 · Layered',zh:'GVS 04 · 分层评分',
    source:'Daily replay',horizon:'1d',version:dailyVersion,rows}];
}

export function assetsFor(data,mode) {
  const q=data?.queries || {};
  const symbols=new Set([...primary,...issuers]);
  const tables=mode==='predict' ? ['paper','issuer'] : ['gvs','issuer','hours','walk'];
  for(const name of tables) for(const r of q[name]?.rows || [])
    if(typeof r.asset==='string' && r.asset) symbols.add(r.asset);
  for(const symbol of Object.keys(q.issuer?.coverage || {})) symbols.add(symbol);
  return [...symbols];
}

function settled(r,checked) {
  if(!hour(r) || ![r.cutoff,r.issued,r.known].every(time) || !Number.isFinite(r.actual)) return false;
  const [cut,issued,t,target,known]=[r.cutoff,r.issued,r.t,r.target,r.known].map(Date.parse);
  return cut<=issued && issued<t && target<=known && (!checked || known<=Date.parse(checked));
}

function point(r,prediction,price,forward=false) {
  return {t:r.t,target:r.target,contract:r.contract || r.asset,actual:finite(r.actual),
    model:finite(prediction),price:finite(price),issued:forward ? time(r.issued) : null,
    cutoff:time(r.cutoff),known:forward ? time(r.known) : null,mask:r.mask || null};
}

function replay(data,asset,model,add) {
  const {queries:q,cloud}=data;
  const prefix=model==='shared_heads' ? 'ridge_' : '';
  const read=r=>point(r,r[prefix+'full'],r[prefix+'price']);
  const loaded=new Set();
  for(const r of q.gvs?.rows || []) {
    if(r.asset!==asset || !hour(r) || !Object.hasOwn(phases,r.phase)) continue;
    loaded.add(r.phase);
    add('gvs04',r.version || cloud?.gvs?.version,r.period,r.phase,'GVS 04','GVS 04','GVS 04',0,read(r));
  }
  // The pinned m0/m15 controls match the two fixed board_gvsfit checksums.
  // Do not append the same hours again when their verified replay has loaded.
  for(const r of q.hours?.rows || []) {
    if(r.asset!==asset || r.model!==model || !hour(r) || loaded.has(r.period) ||
       !['archive','later'].includes(r.period)) continue;
    add('fixed',r.version || frozenGvs,r.period,r.period,'GVS 04 · Frozen','GVS 04 · 封存',
        'GVS 04',0,point(r,r.m15,r.m0));
  }
  for(const r of q.issuer?.rows || []) {
    if(r.asset!==asset || !hour(r)) continue;
    add('issuer',r.version || cloud?.issuer?.version,r.period,r.phase || r.period,
        'Issuer GVS 04','公司 GVS 04','Issuer GVS 04',0,read(r));
  }
  // The walk table only carries row-level XGBoost forecasts, even when its
  // accompanying summary also reports Ridge errors.
  if(prefix) return;
  const run=data.history?.runs?.findLast(s=>s.status==='complete' && s.rows?.some(r=>r.period==='archive'));
  for(const r of q.walk?.rows || []) {
    if(r.asset!==asset || !hour(r)) continue;
    const live=r.period==='cloud';
    const version=live ? cloud?.version : futures.includes(asset) ? run?.fixedVersion : run?.equityVersion;
    add('walk',r.version || version,r.period,live ? r.phase : r.phase || r.period,
        live?'Cloud rules':'Archive · Rules',live?'云端规则':'封存规则',
        live?'Cloud rules':'Rules',live?1:2,read(r));
  }
}

// Each legacy family gets one named comparison. Its other experimental arms
// remain in the archive and can never supply another study's missing baseline.
const studies={
  gvs04:['news','GVS 04','GVS 04','GVS 04',0],
  cloud:['news','Cloud rules','云端规则','Cloud rules',1],
  monthly:['full','Archive · Monthly','封存月度版','Monthly',2],
  quarter:['production','Archive · Quarterly','封存季度版','Quarterly',2],
  monthly_price_only:[null,'Archive · Monthly','封存月度版','Monthly',3]
};

function forecasts(data,asset,model,add) {
  const {queries:q,cloud}=data;
  const prefix=model==='shared_heads' ? 'ridge_' : '';
  // board-feed already checked the exact issuer commitment and all three arms.
  for(const r of q.issuer?.rows || []) {
    if(r.asset!==asset || !settled(r,cloud?.issuer?.checked)) continue;
    add('issuer',r.version || cloud?.issuer?.version,null,null,'Issuer GVS 04','公司 GVS 04',
        'Issuer GVS 04',0,point(r,r[prefix+'full'],r[prefix+'price'],true));
  }
  const packets=new Map();
  for(const r of q.paper?.rows || []) {
    if(r.asset!==asset || !Object.hasOwn(studies,r.study) || !r.version ||
       !(r.arm==='price' || (r.arm && r.arm===studies[r.study][0]))) continue;
    const checked=r.study==='gvs04' ? cloud?.gvs?.checked : r.study==='cloud' ? cloud?.checked : null;
    if(!settled(r,checked)) continue;
    const arm=r.arm==='price'?'price':'model';
    const key=JSON.stringify([r.study,r.version,r.asset,r.contract,r.t,r.target,r.cutoff,r.issued,
      r.mask, r.mask ? null : arm]); // Unknown masks cannot establish a common issue.
    if(!packets.has(key)) packets.set(key,{});
    const p=packets.get(key);
    if(p[arm] && (p[arm][model]!==r[model] || p[arm].actual!==r.actual || p[arm].known!==r.known))
      p.conflict=true;
    p[arm]=r;
  }
  for(const {model:pred,price,conflict} of packets.values()) {
    if(conflict || (price && pred && pred.actual!==price.actual)) continue;
    const r=pred || price;
    const [,label,zh,source,rank]=studies[r.study];
    const row=point(r,pred?.[model],price?.[model],true);
    if(price && Date.parse(price.known)>Date.parse(row.known)) row.known=price.known;
    add(r.study,r.version,null,null,label,zh,source,rank,row);
  }
}

export function seriesFor(data,mode,asset,model) {
  if(!data?.queries || !['pooled_xgb','shared_heads'].includes(model)) return [];
  const groups=new Map();
  function add(study,version,period,phase,label,zh,source,rank,row) {
    const id=[mode,study,version,period,phase].join('/');
    if(!groups.has(id)) {
      const suffix=Object.hasOwn(phases,phase) ? phases[phase] : phase ? [phase,phase] : null;
      groups.set(id,{id,label:suffix?label+' · '+suffix[0]:label,zh:suffix?zh+' · '+suffix[1]:zh,
        source,version:version || null,horizon:'1h',rows:[],rank,phase});
    }
    groups.get(id).rows.push(row);
  }
  if(mode==='backtest') replay(data,asset,model,add);
  if(mode==='predict') forecasts(data,asset,model,add);
  const result=[];
  for(const {phase,rank,rows,...segment} of groups.values()) {
    // Keep price-only hours on the timeline as holes in the model curve.
    // If two distinct commitments share a start, never join them or draw a
    // vertical line between them. Preserve unmatched controls separately.
    const starts=new Set(rows.filter(r=>r.model!==null).map(r=>r.t));
    const series=[],separate=[];
    for(const row of rows) (row.model===null && starts.has(row.t)?separate:series).push(row);
    for(const part of [series,separate]) {
      if(!part.length) continue;
      const unique=new Map();
      for(const row of part) {
        if(!unique.has(row.t)) unique.set(row.t,row);
        else if(JSON.stringify(unique.get(row.t))!==JSON.stringify(row)) unique.set(row.t,null);
      }
      const sorted=[...unique.values()].filter(Boolean).sort((a,b)=>a.t.localeCompare(b.t));
      if(!sorted.length) continue;
      const onlyPrice=sorted.every(r=>r.model===null) && sorted.some(r=>r.price!==null);
      const out={...segment,rows:sorted};
      if(onlyPrice) {
        out.id+='/price';
        out.label+=' · Price only';
        out.zh+=' · 仅行情';
      }
      const predictions=sorted.filter(r=>r.model!==null).length;
      result.push({out,priority:rank+(predictions?0:10),original:phase==='archive',predictions});
    }
  }
  return result.sort((a,b)=>a.priority-b.priority || b.original-a.original ||
      b.predictions-a.predictions || b.out.rows.at(-1).t.localeCompare(a.out.rows.at(-1).t))
    .map(r=>r.out);
}
