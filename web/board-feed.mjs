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

export function combine(name, base, c, data, bars=[], carry={rows:[]}) {
  if(c.schema!==1 || !c.version || !Number.isFinite(Date.parse(c.checked)) || !Array.isArray(c.sources))
    throw Error('Unknown release');
  const q={...base.queries}, h={...base.history,checked:c.checked,sources:c.sources};
  if(name==='backtest'){
    if(data.at!==c.backtestAt || data.walk.length!==c.nWalk || data.version!==c.version ||
       !data.walk.every(r=>r.period==='cloud'&&r.target<=data.at&&Number.isFinite(r.actual)))
      throw Error('Incomplete replay');
    q.walk={rows:[...base.queries.walk.rows,...data.walk]};
    h.runs=[...base.history.runs,...data.runs];
  } else {
    if(data.length!==c.settled || bars.length!==c.nBars || !data.every(r=>
       r.study==='cloud'&&r.issued<r.t&&r.t<r.target&&r.target<=r.known&&r.known<=c.checked&&
       [r.actual,r.shared_heads,r.pooled_xgb].every(Number.isFinite))) throw Error('Incomplete outcomes');
    if(!carry.rows.every(r=>r.issued<r.t&&r.target<=r.known&&r.known<=c.checked&&Number.isFinite(r.actual)))
      throw Error('Unsettled archive');
    const rows=[...q.paper.rows,...carry.rows,...data];
    h.pending=c.pending;
    h.legacyPending=c.legacyPending??base.history.pending;
    h.settled=rows.length;
    h.hours=new Set(rows.map(r=>r.asset+'|'+r.t)).size;
    h.daily=addDaily(h.daily,rows,c.checked);
    q.paper={rows,source:{snapshot:rows.reduce((last,r)=>r.known>last?r.known:last,base.queries.paper.source.snapshot)}};
    q.quotes={rows:addQuotes(q.quotes.rows,bars)};
  }
  return {...base,at:name==='backtest'?c.backtestAt:c.checked,queries:q,history:h,cloud:c};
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
      if(c.checked===latest?.cloud?.checked){show(latest,'online');return;}
      const [data,bars,carry]=name==='backtest'?[await part('replay',c.replay)]:
        await Promise.all([part('settled',c.settledHash),part('bars',c.barsHash),
                           c.transition?part('transition',c.transition):undefined]);
      show(combine(name,base,c,data,bars,carry),'online');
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
