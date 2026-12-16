import {impact,forward} from './drivers.mjs';
// Field definitions are part of the reviewed dashboard. A feed update supplies numbers only.
const companies = [
  ['XOM','Exxon Mobil'],['SHEL','Shell'],['EOG','EOG Resources'],['PAA','Plains All American Pipeline'],
  ['DHT','DHT Holdings'],['STNG','Scorpio Tankers'],['VLO','Valero Energy'],['MPC','Marathon Petroleum'],
  ['SLB','SLB'],['CVX','Chevron'],['COP','ConocoPhillips'],['OXY','Occidental Petroleum'],
  ['PSX','Phillips 66'],['KMI','Kinder Morgan'],['HAL','Halliburton'],['EQNR','Equinor'],['TTE','TotalEnergies'],['BP','BP'],
  ['CNQ.TO','Canadian Natural Resources','Canada'],['ATD.TO','Alimentation Couche-Tard','Canada'],
  ['0883.HK','CNOOC','Hong Kong'],['0386.HK','Sinopec','Hong Kong'],['0857.HK','PetroChina','Hong Kong'],
  ['2222.SR','Saudi Aramco','Saudi Arabia']
].map(([symbol,name,region='US'])=>{
  const bench={US:'SPY',Canada:'XIU.TO','Hong Kong':'Hang Seng (^HSI)'}[region];
  return {symbol,name,region,group:'companies',target:'1h open to close',
    base:symbol+(bench?' and '+bench:' only')+' · '+(region==='Hong Kong'?'10:30–11:30 HKT returns':'t−2h to t−1h returns'),
    added:'Brent and WTI · 1h returns', extra:'RBOB gasoline and NY Harbor ULSD · 1h returns',
    news:'Separate forward pairs',features:bench?6:5};
});
const gold=[['GC=F','Gold futures','COMEX'],['GLD','SPDR Gold Shares','NYSE Arca']].map(([symbol,name,region])=>({
  symbol,name,region,group:'gold',target:'Close to next close',
  base:'Prior 1d and 5d returns, 5d volatility',added:'UUP, TLT, SPY, Brent and WTI · 1d returns. DFII10 change in bp, lag ≥7 days',
  extra:'',news:'Separate forward pairs',features:9
}));
const oils=[['WTI','CL=F','Brent','US crude, Cushing, Permian, EIA'],['Brent','BZ=F','WTI','North Sea, Forties, Ekofisk']].map(([symbol,ticker,peer,focus])=>({
  symbol,name:ticker,region:'NYMEX',group:'oil',target:'1h close to close',
  base:'1h and 3h returns, 1h range, 6h volatility, '+peer+' 1h return, NY hour sine and cosine',
  added:'16 news inputs · volume, age, direction, timing and local mentions. '+focus,extra:'',news:'Bilingual rules',features:23
}));
const instruments=[...oils,...gold,...companies];
const repo='https://github.com/jonehandson11-spec/News-AI-quant-project/blob/main/web/monitor/variables.md';
const $=id=>document.getElementById(id);
const int=v=>v.toLocaleString('en-US');
const renderPct=(m,n)=>m===0?'N/A':((n>m?'+':n<m?'−':'')+Math.abs(100*(n-m)/m).toFixed(3)+'%');
const tone=(m,n)=>m===n?'':n<m?'good':'bad';
const at=(s,t)=>'<a href="#'+s.group+'/'+encodeURIComponent(s.symbol)+'">'+t+'</a>';
const dims=group=>group==='gold'?gold:companies;
const options=(rows,value)=>rows.map(v=>'<option value="'+v.symbol+'"'+(v.symbol===value?' selected':'')+'>'+v.symbol+' · '+v.name+'</option>').join('');
const groupName={oil:'Oil',companies:'Companies',gold:'Gold'};
const item=(s,label)=>'<td data-label="'+label+'">'+s+'</td>';
const ths=list=>'<thead><tr>'+list.map(e=>'<th scope="col">'+e+'</th>').join('')+'</tr></thead>';
function download(name,rows){
  const q=x=>'"'+String(x).replaceAll('"','""')+'"';
  const csv='\ufeff'+rows.map(line=>line.map(q).join(',')).join('\r\n');
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));
  a.download=name+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
function catalog(){
  $('researchPanel').innerHTML=`
  <section class="card wide catalog">
    <div class="title"><div><h2>Inputs by asset</h2><p class="subtitle">Target, baseline and variables added in each test. Counts cover the full input set.</p></div>
      <div class="right"><a href="${repo}" lang="zh">中文全表 ↗</a><button type="button" class="link" id="saveMap">Export CSV ↓</button></div>
    </div>
    <div class="selectors">
      <input id="findAsset" type="search" placeholder="Search tickers, names or inputs" aria-label="Search tickers, names or inputs">
      <select id="category" aria-label="Asset group"><option value="">All groups</option><option value="oil">Oil</option><option value="companies">Companies</option><option value="gold">Gold</option></select>
      <span class="caption" id="visibleCount" role="status"></span>
    </div>
    <table class="gridtable inputs" aria-label="Model inputs">
      ${ths(['Asset','Return target','Baseline','Added in comparison','News use'])}<tbody id="assetRows"></tbody>
    </table>
    <details class="fieldnotes"><summary>All 16 news inputs for crude oil</summary>
      <p>Two headline counts over 1h and 6h, average age in minutes, fresh shares over 1h and 6h, six direction tags (supply tighter or easier, demand up or down, risk up or down), local exposure, immediate language, outlook language, and 1h and 6h directional pressure.</p>
      <p>Local exposure detects market-specific wording. It does not measure open interest or order-book depth. Unavailable direction is missing. Both news counts are zero in an empty window.</p>
    </details>
    <p class="basis">The company baseline uses the last eligible stock and index bar. Each oil and fuel input uses the last complete hour by the cutoff. The Saudi model has no local benchmark. Gold inputs precede the simulated 09:00 New York decision.</p>
  </section>`;
  let visible=[];
  const apply=()=>{
    const q=$('findAsset').value.toLowerCase().trim(),group=$('category').value;
    visible=instruments.filter(s=>(!group||group===s.group)&&Object.values(s).join(' ').toLowerCase().includes(q));
    $('visibleCount').textContent=visible.length+' of '+instruments.length+' assets';
    $('assetRows').innerHTML=visible.map(s=>`<tr>
      ${item(at(s,s.symbol)+'<small>'+s.name+' · '+s.region+'</small>','Asset')}
      ${item(s.target+'<small>'+s.features+' fields</small>','Return target')}
      ${item(s.base,'Baseline')}
      ${item(s.added+(s.extra?'<small>Then add '+s.extra+'</small>':''),'Added inputs')}
      ${item(s.group==='oil'?s.news:'<a href="#news">'+s.news+'</a>','News use')}</tr>`).join('')||'<tr><td colspan="5">No matching assets.</td></tr>';
    $('saveMap').disabled=!visible.length;
  };
  $('findAsset').oninput=apply;$('category').onchange=apply;
  $('saveMap').onclick=()=>download('model-inputs',[['Ticker','Name','Group','Market','Return target','Baseline','Additional inputs','Further inputs','News use','Total fields'],
    ...visible.map(s=>[s.symbol,s.name,groupName[s.group],s.region,s.target,s.base,s.added,s.extra,s.news,s.features])]);
  apply();
}

const validReplay=doc=>doc?.schema===2 && Number.isFinite(Date.parse(doc.asOf)) && Date.parse(doc.asOf)<=Date.now()+120000 &&
  [...companies,...gold].every(s=>{
    const row=doc.assets?.[s.symbol],dim=s.group==='gold'?2:3;
    const valid=a=>Array.isArray(a)&&a.length===dim&&a.every(Number.isFinite);
    return row && valid(row.mae)&&valid(row.training?.mae)&&row.mae.every(x=>x>=0)&&row.training.mae.every(x=>x>=0)
      &&Number.isInteger(row.n)&&row.n>0&&Number.isInteger(row.training.n)&&row.training.n>0
      &&Number.isFinite(Date.parse(row.through))&&Number.isFinite(Date.parse(row.training.at))
      &&Array.isArray(row.hours)&&row.hours.length===Math.min(row.n,48)
      &&row.hours.every((p,i)=>Number.isFinite(Date.parse(p.t))&&Number.isFinite(p.y)&&valid(p.p)&&(!i||p.t>row.hours[i-1].t));
  });
const key='asset-replay:v2';
let records,loading=false,feed='packaged',baseStamp,view='oil',chosen,variant=1,
    picked,rows=[],interactive;
function status(){
  if(!$('replayStatus'))return;
  const fresh=records&&feed==='current'&&Date.now()-Date.parse(records.asOf)<45*60000;
  $('replayStatus').className=fresh?'good':'delayed';
  $('replayStatus').textContent=records? (fresh?'Checked ':feed==='offline'?'Offline · Saved ':'Saved ')+
    interactive.stamp(records.asOf)+' UTC':'Loading verified results…';
  $('recheck').disabled=loading;
}
function accept(doc,kind){
  if(!validReplay(doc)) throw new Error('Invalid replay data');
  if(records && (doc.asOf<records.asOf || Object.keys(records.assets).some(s=>doc.assets[s].through<records.assets[s].through))) {
    if(kind==='current')feed='older';return;
  }
  const changed=!records||JSON.stringify(records.assets)!==JSON.stringify(doc.assets);
  records=doc;
  feed=kind;
  if(kind==='current')try{localStorage.setItem(key,JSON.stringify(doc));}catch{}
  if(changed && ['gold','companies'].includes(view)) show();
  status();
}
async function load(){
  if(loading || !['gold','companies'].includes(view))return;
  loading=true;status();
  try{
    if(!records){
      try{accept(JSON.parse(localStorage.getItem(key)),'cached');}catch{}
      try{const fallback=await(await fetch('./replay.json',{cache:'no-store'})).json();
        baseStamp=fallback.asOf;accept(fallback,'packaged');}catch{}
    }
    const r=await fetch('https://news-price-query-en.onrender.com/api/asset-replay',{
      credentials:'omit',cache:'no-store',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(55000)});
    if(!r.ok)throw new Error('Feed unavailable');
    const doc=await r.json();accept(doc,doc.asOf===baseStamp?'packaged':'current');
  }catch{feed='offline';}
  finally{
    loading=false;
    if(!records&&['companies','gold'].includes(view)){
      $('researchPanel').innerHTML='<p class="card wide">No verified replay is available. <button id="retry">Retry</button></p>';
      $('retry').onclick=load;
    }
    status();
  }
}
function compareBlock(label,pair,count,note){
  const [a,b]=pair;
  return `<article class="card kpi"><div class="khead"><h2>${label}</h2><span>${count}</span></div>
    <div class="results"><b class="${tone(a,b)}">${renderPct(a,b)}</b><span>${a.toFixed(5)} → ${b.toFixed(5)} pp</span></div>
    <div class="caption">${note}</div></article>`;
}
function selection(i){
  if(!rows.length)return;
  i=Math.max(0,Math.min(rows.length-1,i));
  const p=rows[i],daily=view==='gold',sign=interactive.sign;
  picked=p.t;
  $('prior').disabled=i===0;$('later').disabled=i===rows.length-1;
  $('sampleAt').textContent=daily?interactive.day(p.t)+' '+p.t.slice(0,4)+' · 09:00 New York':interactive.stamp(p.t)+' UTC';
  $('sampleValues').innerHTML=['Actual','Baseline',daily?'With drivers':variant===1?'With crude':'Crude + fuels'].map((name,k)=>
    '<tr><td><i class="marker '+['actual','market','news'][k]+'"></i>'+name+'</td><td>'+sign(p.v[k])+'%</td><td>'+
    (k?(p.errors[k-1]/10000).toFixed(4)+' pp':'—')+'</td></tr>').join('');
  $('sampleDelta').innerHTML='Change in absolute error<strong class="'+tone(0,p.diff)+'">'+sign(p.diff/10000)+' pp</strong>';
  $('replayChart').querySelectorAll('[data-spot]').forEach(n=>{n.style.display=+n.dataset.spot===i?'':'none';});
}
function extreme(direction){
  selection(rows.reduce((j,r,i)=>direction*(r.diff-rows[j].diff)>0?i:j,0));
}
function detailChart(){
  const root=$('replayChart');
  if(!root?.clientWidth)return;
  interactive.timeline(root,rows,selection,view==='gold');
  const index=rows.findIndex(r=>r.t===picked);
  selection(index<0?rows.length-1:index);
}
let chartObserver;
function show(){
  if(!records || !['gold','companies'].includes(view))return;
  chartObserver?.disconnect();
  const daily=view==='gold',list=dims(view),s=list.find(r=>r.symbol===chosen)||list[0],x=records.assets[s.symbol];
  const variantLabel=daily?'Macro + crude':variant===1?'Crude oil':'Crude + fuels';
  const unit=daily?'days':'hours';
  const date=daily?x.through:interactive.stamp(x.through)+' UTC';
  const series=daily?'With drivers':variant===1?'With crude oil':'With crude + fuels';
  const extra=s.added+(variant===2?' · '+s.extra:'');
  const scale=z=>Math.round(z*1e4);
  rows=x.hours.map(r=>{
    const v=[r.y,r.p[0],r.p[variant]],errors=v.slice(1).map(z=>Math.abs(scale(z)-scale(r.y)));
    return {t:r.t,v,errors,diff:errors[1]-errors[0]};
  });
  const a=x.training.mae,b=x.mae,k=variant;
  const better=list.filter(c=>{const m=records.assets[c.symbol].mae;return m[k]<m[0];}).length;
  $('researchPanel').innerHTML=`
  <div class="tools replaytools">
    <div class="controls">
      <select aria-label="Instrument" id="instrument">${options(list,s.symbol)}</select>
      ${daily?'':`<select id="comparison" aria-label="Inputs added to baseline">
        <option value="1">Add crude oil</option><option value="2" ${variant===2?'selected':''}>Add crude + fuels</option></select>`}
    </div>
    <div class="update"><span id="replayStatus" role="status"></span><button id="recheck" type="button" class="link">Refresh</button></div>
  </div>
  <div class="replayHeading"><span>Historical replay</span><strong>${s.name} · ${s.target}</strong><span>Monthly ridge · Data through ${date}</span></div>
  <section class="overview" aria-label="Historical model comparison">
    ${compareBlock('Training error',[a[0],a[k]],int(x.training.n)+' rows','Fit for '+x.training.at.slice(0,7))}
    ${compareBlock('Test error',[b[0],b[k]],int(x.n)+' '+unit,'All held-out '+unit+' · '+variantLabel)}
    <article class="card kpi wins"><div class="khead"><h2>${daily?'Gold instruments':'Companies'} improved</h2></div>
      <div class="results"><b>${better} <small>/ ${list.length}</small></b></div><div class="caption">Lower test error with ${variantLabel.toLowerCase()}</div></article>
  </section>
  <p class="basis">Relative change in mean absolute error · Baseline → ${series.toLowerCase()} · Lower is better. These tests use price drivers only. News is excluded.</p>
  <div class="evidence"><div><b>Baseline</b>${s.base}</div><div><b>Added inputs</b>${extra}</div><div><a href="#drivers/${encodeURIComponent(s.symbol)}">Driver impact →</a><br><a href="#news">News forward →</a></div></div>
  <section class="card wide">
    <div class="title"><div><h2>${s.symbol} · Actual vs. predicted returns</h2>
      <div class="subtitle">Most recent ${rows.length} scored ${unit} · Error cards use the full test sample</div></div>
      <button type="button" class="link" id="exportSeries">Export chart CSV ↓</button></div>
    <div class="split">
      <div><div class="key"><span><i class="marker actual"></i>Actual</span><span><i class="marker market"></i>Baseline</span>
      <span><i class="marker news"></i>${series}</span></div><div class="plot" id="replayChart"></div>
      <p class="note">${daily?'Scored decisions at 09:00 New York time · One point per decision day':'UTC · Lines join consecutive hours only'} · pp = percentage points</p></div>
      <aside>
        <div class="asidehead"><h3>Selected ${daily?'day':'hour'}</h3><div class="arrowset">
        <button id="prior" aria-label="Previous observation">←</button><button id="later" aria-label="Next observation">→</button></div></div>
        <div id="sampleAt"></div>
        <table>${ths(['Series','Return','Abs. error'])}<tbody id="sampleValues"></tbody></table>
        <div id="sampleDelta"></div>
        <div class="jump"><button id="setback">Biggest setback</button><button id="improved">Best gain</button><button id="recent">Latest</button></div>
      </aside>
    </div>
  </section>
  <section class="card wide">
    <div class="title"><div><h2>${daily?'Gold instruments':'All companies'} · Test error</h2>
      <div class="subtitle">${variantLabel} vs. baseline · MAE in percentage points · Separate model for each asset</div></div>
      <button type="button" class="link" id="exportTests">Export test CSV ↓</button></div>
    <table class="gridtable resultsTable">${ths(['Asset',daily?'Venue':'Market','Scored '+unit,'Baseline MAE',variantLabel+' MAE','Change'])}
      <tbody>${list.map(r=>{
        const d=records.assets[r.symbol],m=d.mae;
        return '<tr class="'+(s.symbol===r.symbol?'focusrow':'')+'">'+
          item(at(r,r.symbol)+'<small>'+r.name+'</small>','Asset')+item(r.region,daily?'Venue':'Market')+item(int(d.n),'Scored '+unit)+
          item(m[0].toFixed(5),'Baseline MAE')+item(m[k].toFixed(5),variantLabel+' MAE')+
          item('<strong class="'+tone(m[0],m[k])+'">'+renderPct(m[0],m[k])+'</strong>','Change')+'</tr>';
      }).join('')}</tbody></table>
  </section>
  <details class="card wide method">
    <summary>Timing, test design and limitations</summary>
    <p>${daily?'The daily model uses previous closes and an inflation-indexed yield change lagged by at least seven calendar days. GC=F is a continuous futures series. GLD is a listed fund. Neither is a spot gold quote. Returns run from the decision date close to the next joint-calendar close, where both are available.':
    'The model uses a 15-minute cutoff. The baseline uses the stock and a market proxy when available. Hong Kong targets at 13:30 or 14:30 HKT share the 10:30–11:30 HKT inputs. Fuel inputs are RBOB gasoline and NY Harbor ultra-low sulfur diesel. Crude + fuels is compared with the same baseline as crude alone.'}</p>
    <p>Each month uses only prior eligible observations. Training error summarizes the latest fit. Test error covers all scored months. A historical archive can contain revisions. It cannot establish when each observation first became available. Values measure changes in error, not causal effects.</p>
    <p>Full sample MAEs use original precision and are published to six decimal places. The recent chart uses four-decimal returns. The data date reflects the last scored outcome. A feed check can succeed with no new outcomes.</p>
  </details>`;
  $('instrument').onchange=e=>{location.hash=view+'/'+encodeURIComponent(e.target.value);};
  if(!daily)$('comparison').onchange=e=>{variant=Number(e.target.value);show();};
  $('recheck').onclick=load;
  const idx=()=>rows.findIndex(r=>r.t===picked);
  $('prior').onclick=()=>selection(idx()-1);
  $('later').onclick=()=>selection(idx()+1);
  $('setback').onclick=()=>extreme(1);
  $('improved').onclick=()=>extreme(-1);
  $('recent').onclick=()=>selection(rows.length-1);
  $('exportSeries').onclick=()=>download(s.symbol+'-recent-replay',[[daily?'decision_utc':'start_utc','asset','actual_pct','baseline_pct',variantLabel+' pct','error_change_pp'],
    ...rows.map(r=>[r.t,s.symbol,...r.v,r.diff/10000])]);
  $('exportTests').onclick=()=>download(view+'-replay-mae',[['Asset','Name','Through','Test '+unit,'Baseline MAE pp',variantLabel+' MAE pp','Change'],
    ...list.map(c=>{const r=records.assets[c.symbol];return [c.symbol,c.name,r.through,r.n,r.mae[0],r.mae[k],renderPct(r.mae[0],r.mae[k])];})]);
  status();
  detailChart();
  let w=$('replayChart').clientWidth;
  chartObserver=new ResizeObserver(()=>{if($('replayChart')?.clientWidth!==w){w=$('replayChart')?.clientWidth;detailChart();}});
  chartObserver.observe($('replayChart'));
}
function navigate(){
  const [hash,parameter]=location.hash.slice(1).split('/');
  const next=['gold','companies','assets','drivers','news'].includes(hash)?hash:'oil';
  if(view!==next)variant=1;
  view=next;
  const selection=instruments.find(r=>r.group===view&&encodeURIComponent(r.symbol)===parameter);
  picked=null;chosen=selection?.symbol;
  chartObserver?.disconnect();
  for(const a of document.querySelectorAll('.tabs a')){
    if(a.hash==='#'+view)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
  }
  $('oilPanel').hidden=view!=='oil';
  $('researchPanel').hidden=view==='oil';
  if(view==='oil')interactive.selectOil(chosen);
  else if(view==='assets')catalog();
  else if(view==='drivers')impact(download);
  else if(view==='news')forward([...gold,...companies],download);
  else{
    if(records)show();
    else $('researchPanel').innerHTML='<p class="card wide">Loading verified results…</p>';
    load();
  }
  window.scrollTo(0,0);
}
export function setupResearch(kit){
  interactive=kit;
  window.addEventListener('hashchange',navigate);
  const refresh=()=>{if(!document.hidden)view==='news'?forward([...gold,...companies],download):load();};
  document.addEventListener('visibilitychange',refresh);
  setInterval(refresh,60000);
  navigate();
}
