// The immutable local study is a baseline. Cloud rows are appended only after
// reading the complete data branch and verifying the hashes of this generation.
const source = 'https://raw.githubusercontent.com/jonehandson11-spec/News-AI-quant-project/refs/heads/codex/board-data/';
const folders = {backtest:'gvs04', predict:'predict'};

async function read(url, expected, timeout=16000) {
  const controller = new AbortController();
  const id = setTimeout(()=>controller.abort(), timeout);
  try {
    const response = await fetch(url,{cache:'no-store',credentials:'omit',referrerPolicy:'no-referrer',
                                      redirect:'error',signal:controller.signal});
    if(!response.ok) throw Error('Unavailable');
    const raw = await response.arrayBuffer();
    if(expected) {
      const digest = new Uint8Array(await crypto.subtle.digest('SHA-256',raw));
      if(Array.from(digest,x=>x.toString(16).padStart(2,'0')).join('') !== expected)
        throw Error('Mixed generations');
    }
    return JSON.parse(new TextDecoder().decode(raw));
  } finally {clearTimeout(id);}
}

function addDaily(old,rows,asof) {
  const groups=new Map();
  for(const r of rows){
    const day=r.known.slice(0,10);
    if(!groups.has(day)) groups.set(day,{n:0,hours:new Set()});
    const group=groups.get(day);
    group.n++;group.hours.add(r.asset+'|'+r.t);
  }
  const out=[];
  const first=Date.parse(old[0].day+'T00:00:00Z');
  for(let t=first;t<=Date.parse(asof);t+=86400000){
    const day=new Date(t).toISOString().slice(0,10), group=groups.get(day);
    out.push({day,n:group?.n||0,hours:group?.hours.size||0});
  }
  return out;
}

function addQuotes(rows,bars) {
  // Arrival is measured separately in each environment, even for the same bar.
  const quotes=new Map(rows.map(r=>['local|'+r.layer+'|'+r.symbol+'|'+r.market_end,r]));
  for(const b of bars){
    const key='cloud|'+b.symbol+'|'+b.target;
    const lag=(Date.parse(b.known)-Date.parse(b.target))/1000;
    if(!Number.isFinite(lag)||lag<0) throw Error('Unknown clock');
    const dated=['GC=F','Brent','WTI'].includes(b.asset);
    const lag_bin=lag<=900?'within_15m':lag<=1800?'over_15_to_30m':lag<=3600?'over_30_to_60m':'over_60m';
    quotes.set(key,{symbol:b.symbol,bar_start:b.t,market_end:b.target,grid_utc:b.known,
                    first_seen:b.known,source:'cloud_chart',role:dated?'contract':'target',
                    layer:dated?'dated':'event',status:'received',close:b.end,lag_seconds:lag,lag_bin});
  }
  return [...quotes.values()];
}

const gvsAssets = new Set(['Brent','WTI','GC=F','GLD']);
function verifyGvs(name,g,part) {
  const replay=name==='backtest';
  const rows=replay?part?.walk:part;
  if(!g.version || !Number.isFinite(Date.parse(g.checked)) || !Array.isArray(rows) ||
     rows.length!==(replay?g.nWalk:g.settled)) throw Error('Incomplete GVS release');
  if(replay){
    if(part.at!==g.backtestAt || part.version!==g.version || !Array.isArray(part.coverage?.byPhase) ||
       !rows.every(r=>r.period==='cloud'&&['archive','later','extension'].includes(r.phase)&&r.target<=part.at&&
       [r.price,r.no_ft,r.full,r.ridge_price,r.ridge_no_ft,r.ridge_full].every(Number.isFinite)))
       throw Error('Incomplete GVS replay');
  } else if(rows.filter(r=>r.arm==='news').length!==g.newsSettled || !rows.every(r=>
       r.study==='gvs04'&&['price','news'].includes(r.arm)&&r.cutoff<=r.issued&&r.issued<r.t&&
       r.target<=r.known&&r.known<=g.checked&&[r.shared_heads,r.pooled_xgb].every(Number.isFinite)))
    throw Error('Invalid GVS settlement');
  if(!rows.every(r=>gvsAssets.has(r.asset)&&r.t<r.target&&Number.isFinite(r.actual)) ||
     new Set(rows.map(r=>[r.asset,r.t,r.arm,r.version].join('|'))).size!==rows.length)
    throw Error('Invalid GVS hours');
}

const count = n => Number.isSafeInteger(n) && n >= 0;
const company = asset => typeof asset==='string' && !!asset && !gvsAssets.has(asset);

function issuerPanel(name, meta, part) {
  const replay=name==='backtest', rows=replay?part?.walk:part;
  if(!meta.version || !Number.isFinite(Date.parse(meta.checked)) ||
     ![meta.eligible,meta.scored,meta.missing,meta.pending,meta.newsPending,meta.settled,meta.newsSettled,
       meta.nWalk,meta.hits,meta.unscored,meta.noMatches].every(count) ||
     meta.scored+meta.missing!==meta.eligible || meta.newsPending>meta.pending ||
     !Array.isArray(rows) || rows.length!==(replay?meta.nWalk:meta.settled) ||
     !rows.every(r=>company(r.asset) && r.contract===r.asset && Number.isFinite(r.actual) &&
       Date.parse(r.target)-Date.parse(r.t)===3600000) ||
     new Set(rows.map(r=>[r.asset,r.t,replay?'':r.arm].join('|'))).size!==rows.length)
    throw Error('Invalid issuer release');
  if(replay) {
    const coverage=part.coverage?.byAsset;
    if(part.version!==meta.version || part.at!==meta.backtestAt || !coverage ||
       !Object.entries(coverage).every(([asset,r])=>company(asset) &&
         [r.candidate,r.noMatches,r.unscored,r.hits,r.nWalk,r.eligible,r.scored,r.cold??0].every(count) &&
         r.nWalk===r.hits+r.noMatches && r.candidate===r.nWalk+r.unscored+(r.cold??0)) ||
       meta.nWalk!==meta.hits+meta.noMatches ||
       !(Date.parse(part.at)<=Date.parse(meta.checked)) || rows.filter(r=>r.n>0).length!==meta.hits ||
       !rows.every(r=>Object.hasOwn(coverage,r.asset) && Date.parse(r.target)<=Date.parse(part.at) &&
         count(r.n) && r.ft===0 && [r.price,r.rule,r.full,r.ridge_price,r.ridge_rule,r.ridge_full].every(Number.isFinite)))
      throw Error('Incomplete issuer replay');
    return {rows,coverage};
  }
  // Keep the original three arms apart until the exact commitment and outcome agree.
  const groups=new Map();
  for(const r of rows) {
    if(r.study!=='issuer_gvs04' || r.version!==meta.version || !r.mask ||
       !['price','rule','news'].includes(r.arm) || ![r.shared_heads,r.pooled_xgb].every(Number.isFinite) ||
       !(Date.parse(r.cutoff)<=Date.parse(r.issued) && Date.parse(r.issued)<Date.parse(r.t) &&
         Date.parse(r.target)<=Date.parse(r.known) && Date.parse(r.known)<=Date.parse(meta.checked)))
      throw Error('Invalid issuer settlement');
    const key=JSON.stringify([r.asset,r.contract,r.version,r.t,r.target,r.cutoff,r.issued,r.mask]);
    if(!groups.has(key)) groups.set(key,{});
    groups.get(key)[r.arm]=r;
  }
  if(rows.filter(r=>r.arm==='news').length!==meta.newsSettled) throw Error('Invalid issuer counts');
  const matched=[];
  for(const {price,rule,news} of groups.values()) {
    if(!price || !rule || !news) continue;
    if(price.actual!==news.actual || rule.actual!==news.actual) throw Error('Conflicting issuer outcomes');
    matched.push({asset:news.asset,t:news.t,target:news.target,actual:news.actual,issued:news.issued,
      cutoff:news.cutoff,known:[price.known,rule.known,news.known].sort().at(-1),
      price:price.pooled_xgb,rule:rule.pooled_xgb,full:news.pooled_xgb,
      ridge_price:price.shared_heads,ridge_rule:rule.shared_heads,ridge_full:news.shared_heads});
  }
  return {rows:matched};
}

export function combine(name, base, c, data, bars=[], carry={rows:[]}, gvs, issuer) {
  if(c.schema!==1 || !c.version || !Number.isFinite(Date.parse(c.checked)) || !Array.isArray(c.sources))
    throw Error('Unknown release');
  const q={...base.queries}, h={...base.history,checked:c.checked,sources:c.sources};
  if(c.gvs) verifyGvs(name,c.gvs,gvs);
  if(c.issuer) q.issuer=issuerPanel(name,c.issuer,issuer);
  if(name==='backtest'){
    if(data.at!==c.backtestAt || data.walk.length!==c.nWalk || data.version!==c.version ||
       !data.walk.every(r=>r.period==='cloud'&&r.target<=data.at&&Number.isFinite(r.actual)))
      throw Error('Incomplete replay');
    q.walk={rows:[...base.queries.walk.rows,...data.walk]};
    // Both releases use period=cloud. Keep their clocks and denominators separate.
    if(c.gvs) q.gvs={rows:gvs.walk,summary:gvs.summary,coverage:gvs.coverage};
    h.runs=[...base.history.runs,...data.runs];
  } else {
    if(data.length!==c.settled || bars.length!==c.nBars || !data.every(r=>
       r.study==='cloud'&&r.issued<r.t&&r.t<r.target&&r.target<=r.known&&r.known<=c.checked&&
       [r.actual,r.shared_heads,r.pooled_xgb].every(Number.isFinite))) throw Error('Incomplete outcomes');
    if(!carry.rows.every(r=>r.issued<r.t&&r.target<=r.known&&r.known<=c.checked&&Number.isFinite(r.actual)))
      throw Error('Unsettled archive');
    const rows=[...q.paper.rows,...carry.rows,...data,...(c.gvs?gvs:[])];
    h.pending=c.pending+(c.gvs?.pending||0);
    h.legacyPending=c.legacyPending??base.history.pending;
    h.settled=rows.length;
    h.hours=new Set(rows.map(r=>r.asset+'|'+r.t)).size;
    h.daily=addDaily(h.daily,rows,c.gvs?.checked>c.checked?c.gvs.checked:c.checked);
    q.paper={rows,source:{snapshot:rows.reduce((last,r)=>r.known>last?r.known:last,base.queries.paper.source.snapshot)}};
    q.quotes={rows:addQuotes(q.quotes.rows,bars)};
  }
  return {...base,at:name==='backtest'?(c.gvs?.backtestAt||c.backtestAt):c.checked,queries:q,history:h,cloud:c};
}

// Read-only workflow projection. Return clocks from ONE settled record per
// track, never a sequence assembled from unrelated maxima or a pending seal.
export function settledClock(rows, meta, track) {
  if(!Array.isArray(rows) || rows.length!==meta.settled) throw Error('Incomplete settlements');
  if(track==='gvs') verifyGvs('predict',meta,rows);
  else if(track==='issuer') issuerPanel('predict',meta,rows);
  else if(track!=='rule'||!rows.every(r=>r.study==='cloud')) throw Error('Unknown track');
  let latest=null;
  for(const r of rows) {
    const times=[r.cutoff,r.issued,r.t,r.target,r.known,meta.checked].map(Date.parse);
    const [cut,issued,t,target,known,checked]=times;
    if(!times.every(Number.isFinite)||!(cut<=issued && issued<t && t<target && target<=known && known<=checked))
      throw Error('Invalid settlement clock');
    if(!latest||known>Date.parse(latest.known)||(known===Date.parse(latest.known)&&issued>Date.parse(latest.issued))) {
      latest={cutoff:r.cutoff,issued:r.issued,t:r.t,target:r.target,known:r.known};
    }
  }
  return latest;
}

export async function fetchClock(meta,track) {
  const hash=meta.settledHash;
  if(!/^[a-f0-9]{64}$/.test(hash)) throw Error('No digest');
  const path=({rule:'settled',gvs:'gvs_settled',issuer:'issuer_settled'})[track];
  if(!path)throw Error('Missing track');
  return settledClock(await read(source+path+'.json?v='+hash,hash),meta,track);
}

export function watch(name, draw) {
  if(!Object.hasOwn(folders,name)) throw Error('Unknown monitor');
  let base=null, latest=null, busy=false, closed=false, status='', cache=new Map();
  const show=(doc,next)=>{
    if(closed || (latest===doc&&status===next)) return;
    latest=doc;status=next;draw(doc,next);
  };
  async function part(path, hash){
    if(!/^[a-f0-9]{64}$/.test(hash)) throw Error('Missing digest');
    if(cache.get(path)?.hash===hash) return cache.get(path).body;
    const body=await read(source+path+'.json?v='+hash,hash,28000);
    cache.set(path,{hash,body});return body;
  }
  async function poll(){
    if(closed||busy)return;
    busy=true;
    try{
      const meta=read(source+'current.json?v='+Math.floor(Date.now()/60000),null,10500).catch(()=>null);
      base=base||await read(new URL('./'+folders[name]+'/results.json',import.meta.url),null,30000);
      const c=await meta;
      if(!c || (latest?.cloud&&c.checked<latest.cloud.checked)) throw Error('Offline');
      if(latest?.cloud?.gvs && (!c.gvs || c.gvs.checked<latest.cloud.gvs.checked)) throw Error('Stale GVS release');
      if(latest?.cloud?.issuer && (!c.issuer || c.issuer.checked<latest.cloud.issuer.checked)) throw Error('Stale issuer release');
      if(c.checked===latest?.cloud?.checked && c.gvs?.checked===latest.cloud.gvs?.checked &&
         c.issuer?.checked===latest.cloud.issuer?.checked && c.issuer?.replay===latest.cloud.issuer?.replay &&
         c.issuer?.settledHash===latest.cloud.issuer?.settledHash &&
         c.gvs?.replay===latest.cloud.gvs?.replay && c.gvs?.settledHash===latest.cloud.gvs?.settledHash){
        show(latest,'online');return;
      }
      const replay=name==='backtest';
      const [data,bars,carry,gvs,issuer]=await Promise.all([
        replay?part('replay',c.replay):part('settled',c.settledHash),
        !replay?part('bars',c.barsHash):undefined,
        !replay&&c.transition?part('transition',c.transition):undefined,
        c.gvs?(replay?part('gvs_replay',c.gvs.replay):part('gvs_settled',c.gvs.settledHash)):undefined,
        c.issuer?(replay?part('issuer_replay',c.issuer.replay):part('issuer_settled',c.issuer.settledHash)):undefined]);
      show(combine(name,base,c,data,bars,carry,gvs,issuer),'online');
    }catch{show(latest||base,latest||base?'cached':'offline');}
    finally{busy=false;}
  }
  const visible=()=>{if(!document.hidden)poll();};
  const timer=setInterval(visible,60000);
  document.addEventListener('visibilitychange',visible);
  window.addEventListener('online',visible);
  poll();
  return ()=>{closed=true;clearInterval(timer);document.removeEventListener('visibilitychange',visible);
              window.removeEventListener('online',visible);};
}
