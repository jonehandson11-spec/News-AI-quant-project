// Historical tests and pre-issued pairs have distinct targets and clocks.
const $=id=>document.getElementById(id);
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const cols=labels=>'<thead><tr>'+labels.map(x=>'<th scope="col">'+x+'</th>').join('')+'</tr></thead>';
const row=(labels,items)=>'<tr>'+items.map((x,i)=>'<td data-label="'+labels[i]+'">'+x+'</td>').join('')+'</tr>';
const num=n=>n.toLocaleString('en-US');
const gain=(a,b)=>a>0?100*(1-b/a):null;
const pct=x=>x==null?'—':(x>0?'+':'')+x.toFixed(x!==0&&Math.abs(x)<0.0005?5:3)+'%';
const tone=x=>x>0?'good':x<0?'bad':'';
const value=x=>'<b class="'+tone(x)+'">'+pct(x)+'</b>';
const kpi=(title,v,sub)=>'<article><span>'+title+'</span><strong>'+v+'</strong><small>'+sub+'</small></article>';
const page=()=>location.hash.slice(1).split('/')[0];
const link='https://github.com/jonehandson11-spec/News-AI-quant-project/blob/main/web/monitor/impact.md';
const api='https://news-price-query-en.onrender.com/api/news-forward';
const dec=n=>n.toFixed(6);
const heading=['Step & driver','Test MAE (pp)','Step gain','Alone gain','Total gain','Months better'];
const path=(s,m)=>'#drivers/'+encodeURIComponent(s)+(m==='main'?'':'/'+encodeURIComponent(m));
function steps(s){
  return s.steps.map((v,i)=>{
    const prior=i?s.steps[i-1].mae:s.mae;
    return {...v,index:i+1,prior,delta:gain(prior,v.mae),single:gain(s.mae,v.alone),total:gain(s.mae,v.mae)};
  });
}
function exportRows(list){
  return [['Symbol','Test','Name','Target','First','Last','Held out','Baseline','Base MAE pp','Step','Driver','Type','Previous MAE pp','Test MAE pp','Step gain %','Step 2.5%','Step 97.5%','Alone MAE pp','Alone gain %','Total gain %','Months better','Months tested','Notes','Excluded'],
    ...list.flatMap(s=>steps(s).map(v=>[s.symbol,s.study,s.name,s.target,s.start,s.end,s.n,s.baseline,s.mae,v.index,v.factor,v.kind,v.prior,v.mae,v.delta,...v.ci,v.alone,v.single,v.total,v.wins,v.folds,s.notes,s.missing.join(' / ')]))];
}
let tests;
export async function impact(download){
  const panel=$('researchPanel');
  if(!tests)panel.innerHTML='<p class="card wide">Loading paired tests…</p>';
  try{
    tests??=await (await fetch('./drivers.json',{cache:'no-store'})).json();
    if(page()!=='drivers')return;
    const [,code,study]=location.hash.split('/');
    const base=tests.filter(x=>x.study==='main');
    const chosen=base.find(x=>[x.symbol,encodeURIComponent(x.symbol)].includes(code))||base[0];
    const variants=tests.filter(x=>x.symbol===chosen.symbol);
    const s=variants.find(x=>x.study===study)||chosen;
    const added=steps(s),last=added.at(-1),scale=Math.max(...added.map(v=>Math.abs(v.delta)),0.000001);
    function mini(g){
      return '<span class="mini '+tone(g)+'"><i aria-hidden="true"><em style="width:'+Math.abs(50*g/scale)+'%;'+(g>0?'left':'right')+':50%"></em></i>'+pct(g)+'</span>';
    }
    const options=(xs,get,label)=>xs.map(x=>'<option value="'+esc(get(x))+'" '+(get(x)===get(s)?'selected':'')+'>'+esc(label(x))+'</option>').join('');
    const summary=['Asset','Test rows','Drivers','Baseline MAE','Final MAE','Total gain'];
    panel.innerHTML=`
    <section class="card wide impact">
      <div class="title"><div><h2>Which inputs reduced forecast error?</h2>
      <p class="subtitle">Historical holdout · Same test rows at every step · Positive gain means lower error.</p></div>
      <div class="right"><a href="${link}" lang="zh">中文结果 ↗</a><button type="button" class="link" id="allDrivers">All tests CSV ↓</button></div></div>
      <div class="selectors">
        <select id="instrumentDriver" aria-label="Asset">${options(base,x=>x.symbol,x=>x.symbol+' · '+x.name)}</select>
        ${variants.length>1?'<select id="testDriver" aria-label="Target">'+options(variants,x=>x.study,x=>x.target)+'</select>':''}
        <button type="button" id="oneDriver" class="link">Selected test CSV ↓</button>
      </div>
      <h3>${esc(s.target)} · ${s.start} – ${s.end}</h3>
      <div class="overview">
        ${kpi('Baseline MAE',dec(s.mae)+' pp',esc(s.baseline))}
        ${kpi('All '+added.length+' drivers',dec(last.mae)+' pp',num(s.n)+' held-out observations')}
        ${kpi('Total gain',value(last.total),'95% range · '+s.ci.map(pct).join(' to '))}
      </div>
      <p class="basis"><b>Step</b> compares with the row above. <b>Alone</b> adds just this driver to the baseline. <b>Total</b> compares the full sequence so far with the baseline. Months better counts months with a lower MAE than the prior step.</p>
      <table class="gridtable" id="impactSteps" aria-label="Incremental effects">${cols(heading)}
      <tbody>${added.map(v=>row(heading,['<b>'+v.index+' · '+esc(v.factor)+'</b><small>'+esc(v.kind)+'</small>',dec(v.mae),mini(v.delta)+'<small>'+v.ci.map(pct).join(' to ')+'</small>',value(v.single),value(v.total),v.wins+' / '+v.folds])).join('')}</tbody></table>
      <p class="basis">Ranges under each step show the middle 95% of 4,000 paired resamples of test months. A range crossing zero includes both gains and losses. No adjustment for multiple tests.</p>
      <p class="basis">${esc(s.notes)}</p>
      ${s.missing.length?'<p class="basis"><b>Unmeasured</b> · '+esc(s.missing.join(' · '))+'</p>':''}
      <p class="basis">Gain = 100 × (1 − new MAE / comparison MAE). Other replay tabs show the change in error with the opposite sign. Each month refits on earlier data. Order matters. These exploratory tests do not establish causality or future performance.</p>
    </section>
    <section class="card wide impact"><div class="title"><h2>All 28 assets · Return targets</h2><a href="#news">See news forecasts →</a></div>
    <p class="subtitle">Choose an asset for the steps. Sample periods and forecast horizons differ.</p>
    <table class="gridtable" id="allAssets" aria-label="Final results by asset">${cols(summary)}<tbody>${base.map(x=>row(summary,['<a href="'+path(x.symbol,'main')+'">'+esc(x.symbol)+'</a><small>'+esc(x.name)+'</small>',num(x.n),x.steps.length,dec(x.mae),dec(x.steps.at(-1).mae),value(gain(x.mae,x.steps.at(-1).mae))])).join('')}</tbody></table></section>`;
    $('instrumentDriver').onchange=e=>location.hash=path(e.target.value,'main');
    if($('testDriver'))$('testDriver').onchange=e=>location.hash=path(s.symbol,e.target.value);
    $('oneDriver').onclick=()=>download(s.symbol+'-'+s.study,exportRows([s]));
    $('allDrivers').onclick=()=>download('driver-impact',exportRows(tests));
  }catch{
    if(page()==='drivers'){tests=null;panel.innerHTML='<p class="card wide">Results unavailable. <button id="driverRetry">Retry</button></p>';$('driverRetry').onclick=()=>impact(download);}
  }
}

const stamp=t=>t?new Date(t).toISOString().slice(0,16).replace('T',' '):'—';
const statuses={sealed:'Sealed',waiting:'Waiting',scored:'Scored',closed:'Closed',stale:'Delayed',error:'Check feed'};
const key='news-forward-v3';
let news,source,busy=false;
function accept(doc,how,list){
  if(doc?.schema!==3||!Number.isFinite(Date.parse(doc.observed))||Date.parse(doc.observed)>Date.now()+120000)return;
  for(const s of list){
    const x=doc.assets?.[s.symbol];
    if(!x||!Object.hasOwn(statuses,x.status)||!['n','pending','active','withNews','matchedPending'].every(k=>Number.isSafeInteger(x[k])&&x[k]>=0)
      ||x.active>x.withNews||x.withNews>x.n||x.matchedPending>x.pending)return;
    for(const [n,p] of [[x.n,x.mae],[x.withNews,x.nwMae]])if(n?!(Array.isArray(p)&&p.length===2&&p.every(v=>Number.isFinite(v)&&v>=0)):p!==null)return;
    if((x.pending&&!Number.isFinite(Date.parse(x.next)))||(x.n&&!Number.isFinite(Date.parse(x.last))))return;
    if(news&&x.n<news.assets[s.symbol].n)return;
  }
  if(news&&Date.parse(doc.observed)<Date.parse(news.observed))return;
  news=doc;source=how;
  if(how==='Feed')try{localStorage.setItem(key,JSON.stringify(doc));}catch{}
}
function renderNews(list,download){
  if(page()!=='news'||!news)return;
  const cells=['Asset','Status','Pending / matched','Next start · UTC','Scored / matched / changed','All pairs','Matched only'];
  const sum=k=>list.reduce((a,s)=>a+news.assets[s.symbol][k],0);
  const errors=p=>p?value(gain(...p))+'<small>'+p.map(dec).join(' → ')+'</small>':'—';
  const recent=Date.now()-Date.parse(news.observed)<100*60000&&source==='Feed';
  $('researchPanel').innerHTML=`
  <section class="card wide impact">
    <div class="title"><div><h2>News impact · Next session</h2>
      <p class="subtitle">24 companies + 2 gold instruments · One paired one-hour forecast per eligible day</p></div>
      <div class="right"><button type="button" id="reloadNews" class="link" ${busy?'disabled':''}>Refresh</button><button type="button" class="link" id="exportNews">Export CSV ↓</button></div></div>
    <p class="basis"><span id="newsStatus" role="status" class="${recent?'good':'delayed'}">${source} · Checked ${stamp(news.observed)} UTC${recent?'':' · Last available snapshot'}</span></p>
    <div class="overview">
     ${kpi('Pending pairs',sum('pending'),sum('matchedPending')+' with matched headlines')}
     ${kpi('Scored pairs',sum('n'),sum('withNews')+' with matched headlines')}
     ${kpi('Changed by news',sum('active'),'Scored pairs with distinct predictions')}
    </div>
    <p class="basis"><b>${sum('n')?'Positive gain means lower MAE.':'No settled pairs yet. A dash means no estimate.'}</b> Results show market-only → with news MAE in percentage points. Matched pairs include neutral news. Changed counts only distinct predictions.</p>
    <details class="fieldnotes"><summary>How are forecasts locked and scored?</summary>
    <p>Each daily run locks two forecasts before the target hour. The market model uses earlier prices. Its paired forecast adds a fixed directional adjustment from unique, timestamped headlines received in the preceding 24 hours. The signal has a 12-hour half-life and can move a forecast by at most 10% of the training median absolute return. This rule is being evaluated prospectively.</p>
    <p>Stocks and GLD use their local opening hour. GC=F uses 10:00–11:00 New York time. A healthy feed with no match leaves the forecast unchanged. An unavailable feed blocks issuance. Only complete outcomes are scored. This experiment is separate from the historical tests. Predictions stay private.</p></details>
    <table class="gridtable newsrows" aria-label="Paired news forecasts">${cols(cells)}<tbody>${list.map(s=>{
      const r=news.assets[s.symbol];
      return row(cells,['<a href="'+path(s.symbol,'main')+'">'+esc(s.symbol)+'</a><small>'+esc(s.name)+'</small>',statuses[r.status],
      r.pending+' / '+r.matchedPending,stamp(r.next),r.n+' / '+r.withNews+' / '+r.active,errors(r.mae),errors(r.nwMae)]);
    }).join('')}</tbody></table>
    <p class="basis">Counts are asset-hours. Several markets can share a news event. The worker checks once an hour when the host is running. The page checks the feed every minute. A missing or zero baseline has no relative gain.</p>
  </section>`;
  $('reloadNews').onclick=()=>forward(list,download);
  $('exportNews').onclick=()=>download('news-forward',[['Asset','Observed UTC','Status','Pending','Pending matched','Next start UTC','Last scored start UTC','Scored','Matched','Changed','Market MAE pp','News MAE pp','Gain %','Matched market MAE pp','Matched news MAE pp','Matched gain %'],...list.map(s=>{
    const v=news.assets[s.symbol],pair=p=>p?[...p,gain(...p)??'']:['','',''];
    return [s.symbol,news.observed,v.status,v.pending,v.matchedPending,v.next??'',v.last??'',v.n,v.withNews,v.active,...pair(v.mae),...pair(v.nwMae)];
  })]);
}
export async function forward(list,download){
  if(!news)$('researchPanel').innerHTML='<p class="card wide">Checking sealed pairs…</p>';
  if(busy){renderNews(list,download);return;}
  busy=true;
  const get=async url=>{
    const r=await fetch(url,{cache:'no-store',credentials:'omit',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(55000)});
    if(!r.ok)throw Error('Feed unavailable');
    return r.json();
  };
  if(!news){
    try{accept(JSON.parse(localStorage.getItem(key)),'Cached',list);}catch{}
    try{accept(await get('./news.json'),'Packaged',list);}catch{}
  }
  renderNews(list,download);
  if(news)source='Cached';
  try{accept(await get(api),'Feed',list);}catch{}
  busy=false;
  if(page()!=='news')return;
  if(news)renderNews(list,download);
  else{
    $('researchPanel').innerHTML='<p class="card wide">No verified pairs available. <button id="reloadNews">Retry</button></p>';
    $('reloadNews').onclick=()=>forward(list,download);
  }
}
