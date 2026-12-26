// Public returns are rounded to 0.0001 percentage points. Use integers for paired errors.
const $ = id => document.getElementById(id);
const series = ['actual', 'market', 'news'];
const colors = ['var(--ink)', 'var(--blue)', 'var(--amber)'];
const API = 'https://news-price-query-en.onrender.com/api/training-monitor';
const HOUR = 3600000, cache = 'oil-monitor:v1';
let data, asset='WTI', model='shared', selected=null, follow=true, packagedAt;
let points=[], fitted, loading=false, source='loading';
const attrs = {market:'Market only', news:'Market + news', actual:'Actual'};
const sign = (v, d=4) => (v<0?'−':v>0?'+':'')+Math.abs(v).toFixed(d);
const delta = n => n>0?'bad':n<0?'good':'';
const day = t => new Date(t).toLocaleDateString('en-GB',{timeZone:'UTC',day:'numeric',month:'short'});
const hr = t => new Date(t).toISOString().slice(11,16);
const stamp = t => day(t)+' '+hr(t);
const clock = t => stamp(t)+' UTC';
const unit = x => Math.round(x*1e4);
const average = (xs,fn) => xs.reduce((s,p)=>s+fn(p),0)/xs.length;
const numericalPair = xs => Array.isArray(xs) && xs.length===2 && xs.every(Number.isFinite);
function valid(doc) {
  const utc = t => typeof t==='string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/.test(t) && Number.isFinite(Date.parse(t));
  if (doc?.schema!==1 || !utc(doc.asOf) || !utc(doc.fitAt) ||
      Date.parse(doc.fitAt)+HOUR>Date.parse(doc.asOf) || Date.parse(doc.asOf)>Date.now()+120000 ||
      ![doc.pending,doc.excluded].every(n=>Number.isSafeInteger(n)&&n>=0)) return false;
  const w = doc.assets?.WTI?.hours;
  return !!w?.length && ['WTI','Brent'].every(key=>{
    const a=doc.assets[key], rows=a?.hours;
    return Array.isArray(rows) && rows.length===w.length && rows.at(-1)?.t===doc.fitAt &&
      rows.every((r,i)=>utc(r.t) && r.t===w[i].t && (!i||r.t>rows[i-1].t) &&
        Number.isFinite(r.y) && numericalPair(r.shared) && numericalPair(r.xgb)) &&
      ['shared','xgb'].every(k=>{
        const f=a.training?.[k];
        return numericalPair(f?.mae) && f.mae.every(x=>x>=0) && Number.isSafeInteger(f.n) && f.n>0 &&
          Array.isArray(f.bins) && f.bins.every(b=>Array.isArray(b)&&b.length===4&&b.every(Number.isFinite)&&
            b.slice(2).every(v=>Number.isInteger(v)&&v>=0)) && [2,3].every(i=>f.bins.reduce((n,b)=>n+b[i],0)===f.n);
      });
  });
}
function displayStatus() {
  const current = source==='feed' && data && Date.now()-Date.parse(data.asOf)<35*60000;
  $('status').dataset.ready=current?'yes':'no';
  $('status').textContent = data ? (current?'Feed updated ':source==='snapshot'?'Saved snapshot ':'Last update ')+clock(data.asOf) : 'Connecting…';
  let message='';
  if (!data && !loading) message='No verified data available. Retry with Refresh.';
  else if (data && !current && !loading) message=source==='offline'?
    'Feed unavailable. Showing the most recent saved results. Automatic retries are on.':
    'Waiting for a fresh publisher update. These results may be delayed.';
  $('warning').textContent=message;
  $('warning').hidden=!message;
}
function accept(doc, kind) {
  if (!valid(doc)) throw new Error('Invalid snapshot');
  if (data && (doc.asOf<data.asOf || doc.fitAt<data.fitAt)) {
    if (kind==='feed') source='behind';
    return;
  }
  source=kind;
  const changed=!data || data.asOf!==doc.asOf;
  data=doc;
  if (changed) {
    $('content').hidden=false;
    render();
  }
  displayStatus();
  if (kind==='feed') try {localStorage.setItem(cache, JSON.stringify(doc));} catch {}
}
async function refresh(first=false) {
  if (loading) return;
  loading=true;
  $('refresh').disabled=true;
  try {
    if (first) {
      try {accept(JSON.parse(localStorage.getItem(cache)),'snapshot');} catch {}
      try {
        const packaged=await (await fetch('./snapshot.json',{cache:'no-store'})).json();
        packagedAt=packaged.asOf;
        accept(packaged,'snapshot');
      } catch {}
    }
    const url = location.hostname==='news-price-query-en.onrender.com'?'/api/training-monitor':API;
    const r=await fetch(url,{cache:'no-store',credentials:'omit',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(55000)});
    if (!r.ok) throw new Error('Unavailable');
    const update=await r.json();
    accept(update,update.asOf===packagedAt?'snapshot':'feed');
  } catch { source='offline'; }
  finally {
    loading=false;
    $('refresh').disabled=false;
    displayStatus();
  }
}

function metric(prefix,values) {
  const [m,n]=values, e=$(prefix+'Effect');
  e.className=delta(n-m);
  e.textContent=m===0?'N/A':sign((n-m)*100/m,2)+'%';
  $(prefix+'Values').textContent=m.toFixed(4)+' → '+n.toFixed(4)+' pp';
}
function render() {
  if (!data) return;
  const a=data.assets[asset];
  fitted=a.training[model];
  points=a.hours.slice(-Number($('window').value)).map(row=>{
    const v=[row.y,...row[model]], errors=v.slice(1).map(z=>Math.abs(unit(z)-unit(row.y)));
    return {t:row.t,v,errors,diff:errors[1]-errors[0]};
  });
  const first=points[0],last=points.at(-1),n=points.length;
  if(follow || !points.some(p=>p.t===selected)) {selected=last.t;follow=true;}
  const gain=points.filter(p=>p.diff<0).length,loss=points.filter(p=>p.diff>0).length,tie=n-gain-loss;
  metric('forecast',[0,1].map(k=>average(points,p=>p.errors[k])/10000));
  metric('training',fitted.mae);
  $('count').textContent=n+' settled';
  $('fitCount').textContent=fitted.n+' rows';
  $('trainingCaption').textContent='Fit for '+clock(data.fitAt);
  const dates=day(first.t)+(first.t.slice(0,10)===last.t.slice(0,10)?'':' – '+day(last.t))+' '+last.t.slice(0,4);
  $('forecastCaption').textContent='Rolling forecasts · '+dates;
  $('pending').textContent=data.pending+' pending '+(data.pending===1?'pair':'pairs');
  $('wins').innerHTML=gain+' <small>/ '+n+'</small>';
  $('winText').textContent=gain+' improved · '+loss+' worse · '+tie+' tied';
  $('winBar').innerHTML=[gain,loss,tie].map((k,i)=>k?'<i class="'+['good','bad',''][i]+'" style="flex:'+k+'"></i>':'').join('');
  $('chartTitle').textContent=asset+' · One-hour returns';
  $('range').textContent=stamp(first.t)+' – '+stamp(last.t)+' UTC · '+$('model').selectedOptions[0].text;
  $('trainNote').textContent=fitted.n+' observations · Fit for '+clock(data.fitAt);
  $('evalNote').textContent=n+' settled hours · '+dates;
  $('provenance').textContent='Paired one-hour model v2 · Shared news controls v1. Last settled window starts '+clock(data.fitAt)+
    '. '+a.hours.length+' settled, '+data.pending+' pending and '+data.excluded+' excluded across the full paired ledger.';
  charts();
}
function selectIndex(i,track=false) {
  if(!points.length) return;
  const p=points[Math.min(Math.max(0,i),points.length-1)];
  follow=track;
  if(selected!==p.t) {selected=p.t; highlight();}
}
function highlight() {
  const idx=points.findIndex(p=>p.t===selected),p=points[idx];
  if (!p) return;
  $('prev').disabled=idx===0;
  $('next').disabled=idx===points.length-1;
  $('at').textContent=stamp(p.t)+'–'+hr(Date.parse(p.t)+HOUR)+' UTC';
  $('details').innerHTML=series.map((s,k)=>'<tr><td><i class="marker '+s+'"></i>'+attrs[s]+'</td><td>'+
    sign(p.v[k])+'%</td><td>'+(k?(p.errors[k-1]/10000).toFixed(4)+' pp':'—')+'</td></tr>').join('');
  $('verdict').innerHTML=(p.diff>0?'News increased error':p.diff<0?'News reduced error':'No change in error')+
    '<strong class="'+delta(p.diff)+'">'+sign(p.diff/10000)+' pp</strong>';
  $('oilPanel').querySelectorAll('[data-spot]').forEach(el=>{el.style.display=+el.dataset.spot===idx?'':'none';});
  $('evalTip').textContent=clock(p.t)+' · Actual '+sign(p.v[0])+'% · With news '+sign(p.v[2])+'%';
}
function extreme(direction) {
  selectIndex(points.reduce((i,p,k)=>direction*p.diff > direction*points[i].diff ? k : i,0));
}
function csv() {
  const rows=[['start_utc','asset','model','actual_pct','market_pct','with_news_pct','market_abs_error_pp','news_abs_error_pp','error_change_pp'],
    ...points.map(p=>[p.t,asset,model,...p.v,...p.errors.map(e=>e/1e4),p.diff/1e4])];
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([rows.map(r=>r.join(',')).join('\r\n')],{type:'text/csv'}));
  a.download=asset+'-'+model+'-'+points.length+'-settled-hours.csv';
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}

function svg(node,width,height,label) {
  node.replaceChildren();
  const root=document.createElementNS('http://www.w3.org/2000/svg','svg');
  for(const [name,value] of Object.entries({width,height,viewBox:'0 0 '+width+' '+height,role:'img','aria-label':label}))
    root.setAttribute(name,value);
  node.append(root);
  return root;
}
function draw(parent,type,opts={},content) {
  const shape=document.createElementNS(parent.namespaceURI,type);
  for (const [k,v] of Object.entries(opts)) shape.setAttribute(k,v);
  if(content!=null) shape.textContent=content;
  parent.append(shape);return shape;
}
const line=(root,x1,y1,x2,y2,stroke,more)=>draw(root,'line',{x1,y1,x2,y2,stroke,...more});
const text=(root,x,y,s,anchor='middle')=>draw(root,'text',{x,y,'text-anchor':anchor},s);
function mark(root,x,y,k,r,opacity=1) {
  const opts={fill:colors[k],opacity};
  if(!k) return draw(root,'circle',{cx:x,cy:y,r,...opts});
  return draw(root,'rect',{x:x-r,y:y-r,width:2*r,height:2*r,...opts,transform:k===1?'rotate(45 '+x+' '+y+')':''});
}
function step(raw) {
  const power=Math.pow(10, Math.floor(Math.log10(Math.max(.00001,raw))));
  return [1,2,2.5,4,5,10].find(v=>v*power>=raw-1e-10)*power;
}
function domain(lo,hi,n) {
  const s=step((hi-lo)/n||.01);
  const a=Math.floor(lo/s+1e-8),b=Math.ceil(hi/s-1e-8);
  const values=Array.from({length:Math.max(1,b-a)+1},(_,i)=>+((a+i)*s).toFixed(6));
  return {lo:values[0],hi:values.at(-1),values};
}
const tick=v=>(v>0?'+':'')+String(+v.toFixed(5)).replace('-','−');
const scale=(d,a,b)=>z=>a+(b-a)*(z-d.lo)/(d.hi-d.lo);
const gridColor=z=>z===0?'#99aabb':'var(--grid)';
function timeline(root=$('timeline'), rows=points, onPick=selectIndex, daily=false) {
  const points=rows,w=root.clientWidth,n=points.length;
  const small=w<495,left=small?39:47,right=w-13,top=30,base=small?190:198;
  const bottom=base+117,barsTop=base+48;
  const graph=svg(root,w,bottom+36,'Actual and predicted returns, with changes in absolute error in percentage points.');
  const raw=points.flatMap(p=>p.v),diff=points.map(p=>p.diff/10000);
  const d=domain(Math.min(0,...raw),Math.max(0,...raw),5),e=domain(Math.min(0,...diff),Math.max(0,...diff),3);
  const y=scale(d,base,top),b=scale(e,bottom,barsTop);
  const slot=(right-left)/n, x=i=>left+slot*(i+.5);
  const gap=i=>i>0 && (daily ? Date.parse(points[i].t)-Date.parse(points[i-1].t)>4.1*24*HOUR :
    Date.parse(points[i].t)-Date.parse(points[i-1].t)!==HOUR);
  text(graph,0,16,'Return (%)','start');
  text(graph,0,base+30,'Change in absolute error (pp)','start');
  const label=text(graph,right,base+30,'+ worse','end');
  label.style.fill='var(--red)';
  for(const [domain,convert] of [[d,y],[e,b]]) {
    for(const z of domain.values){
      line(graph,left,convert(z),right,convert(z),gridColor(z));
      text(graph,left-7,convert(z)+4,tick(z),'end');
    }
  }
  let lastLabel=-100;
  const r=Math.max(1.3, Math.min(3.2,slot*.26));
  points.forEach((p,i)=>{
    const cx=x(i),q=points[i-1],isGap=gap(i);
    if(isGap && slot>4) for(const [a,z] of [[top,base],[barsTop,bottom]])
      line(graph,cx-slot/2,a,cx-slot/2,z,'#b3c2d1',{'stroke-dasharray':'3 4'});
    const px=b(diff[i]),barWidth=Math.max(.6,Math.min(30,slot*.65));
    if(p.diff!==0) draw(graph,'rect',{x:cx-barWidth/2,y:Math.min(b(0),px),width:barWidth,height:Math.max(.7,Math.abs(b(0)-px)),
      fill:p.diff>0?'#d85e54':'#209273'});
    if (i===n-1 || (cx-lastLabel>(small?54:63) && x(n-1)-cx>(small?49:55))) {
      const t=day(p.t);
      text(graph,cx,bottom+16,daily?t:hr(p.t));
      text(graph,cx,bottom+31,daily?p.t.slice(0,4):t);
      lastLabel=cx;
    }
    const group=draw(graph,'g',{'data-spot':i});
    draw(group,'rect',{x:cx-Math.min(18,slot/2),y:top,width:Math.min(36,slot),height:base-top,fill:'#2b5b94',opacity:.075});
    line(group,cx,top,cx,base,'#627e9c',{'stroke-dasharray':'3 3'});
    if(p.diff!==0) draw(group,'rect',{x:cx-barWidth/2-2,y:Math.min(b(0),px)-2,width:barWidth+4,
      height:Math.abs(b(0)-px)+4,fill:'none',stroke:'#607b97',rx:1});
    for (const k of [1,2,0]) {
      if(i&&!isGap) line(graph,x(i-1),y(q.v[k]),cx,y(p.v[k]),colors[k],
        {'stroke-width':k===0?2:1.75,'stroke-dasharray':k===1?'5 3':''});
      mark(graph,cx,y(p.v[k]),k,r);
      mark(group,cx,y(p.v[k]),k,r+2);
    }
  });
  const hot=draw(graph,'rect',{x:left,y:top,width:right-left,height:bottom-top,fill:'transparent',class:'hover'});
  const pick=e=>onPick(Math.floor((e.clientX-hot.getBoundingClientRect().left)/slot));
  hot.onpointermove=e=>{if(e.pointerType==='mouse')pick(e);};
  hot.onclick=pick;
}
function scatterDomain(pairs) {
  let lo=0,hi=0;
  for(const p of pairs) {lo=Math.min(lo,p.x,p.y);hi=Math.max(hi,p.x,p.y);}
  return domain(lo,hi,6);
}
function scatter(nodeId,pairs,d,training) {
  const root=$(nodeId),w=root.clientWidth,left=42;
  const size=Math.min(w-left-22,375),y0=19,x0=(w-left-20-size)/2+left;
  const plot=svg(root,w,size+70,training?'Fitted versus actual binned training returns':'Forecast versus actual returns for settled hours');
  const x=scale(d,x0,x0+size),y=scale(d,y0+size,y0);
  for(const z of d.values) {
    line(plot,x0,y(z),x0+size,y(z),gridColor(z));
    line(plot,x(z),y0,x(z),y0+size,gridColor(z));
    text(plot,x0-7,y(z)+4,tick(z),'end');
    text(plot,x(z),y0+size+18,tick(z));
  }
  text(plot,x0,11,training?'Fitted return (%)':'Forecast return (%)','start');
  text(plot,x0+size/2,y0+size+40,'Actual one-hour return (%)');
  line(plot,x0,y0+size,x0+size,y0,'#60798f',{'stroke-width':1.4,'stroke-dasharray':'6 5'});
  for(const p of pairs) {
    p.cx=x(p.x);p.cy=y(p.y);
    mark(plot,p.cx,p.cy,p.k,training?Math.min(8,1.3+Math.sqrt(p.n)):3.4,training ? .51 : .78);
  }
  if(!training) points.forEach((p,i)=>{
    const spot=draw(plot,'g',{'data-spot':i});
    for(const k of [1,2]) {
      const cx=x(p.v[0]);
      line(spot,cx,y(p.v[0]),cx,y(p.v[k]),colors[k],{'stroke-width':1.4,'stroke-dasharray':'3 3'});
      mark(spot,cx,y(p.v[k]),k,4.7);
    }
    mark(spot,x(p.v[0]),y(p.v[0]),0,3.2);
  });
  const help='Point size shows observations per 0.05 pp bin.';
  if(training) $('fitTip').textContent=help;
  const hot=draw(plot,'rect',{x:x0,y:y0,width:size,height:size,fill:'transparent',class:'hover'});
  function nearest(e) {
    const rect=plot.getBoundingClientRect();
    const dist=p=>(e.clientX-rect.left-p.cx)**2+(e.clientY-rect.top-p.cy)**2;
    const p=pairs.reduce((a,b)=>dist(a)<dist(b)?a:b);
    if(dist(p)>625) return;
    if(training) $('fitTip').textContent='Actual '+sign(p.x,2)+'% · Fit '+sign(p.y,2)+'% · Market '+p.bin[2]+' / With news '+p.bin[3];
    else selectIndex(p.i);
  }
  hot.onpointermove=e=>{if(e.pointerType==='mouse')nearest(e);};
  hot.onclick=nearest;
  hot.onpointerleave=()=>{if(training)$('fitTip').textContent=help;};
}
function charts() {
  if(!points.length || !$('timeline').clientWidth) return;
  timeline();
  const trains=fitted.bins.flatMap(bin=>[1,2].filter(k=>bin[k+1]).map(k=>({x:bin[0],y:bin[1],n:bin[k+1],k,bin})));
  const forwards=points.flatMap((p,i)=>[1,2].map(k=>({x:p.v[0],y:p.v[k],k,i})));
  const common=$('match').checked?scatterDomain(trains.concat(forwards)):null;
  scatter('fitPlot',trains,common||scatterDomain(trains),true);
  scatter('evalPlot',forwards,common||scatterDomain(forwards),false);
  highlight();
}
import {setupResearch} from './research.mjs';
if(!location.hash){
  location.replace(location.pathname.startsWith('/News-AI-quant-project/')
    ? '../gvs04/' : 'https://jonehandson11-spec.github.io/News-AI-quant-project/gvs04/');
}else{
  openArchive();
}

function openArchive(){
for(const button of document.querySelectorAll('[data-asset]')) button.onclick=()=>{
  asset=button.dataset.asset;
  for(const el of document.querySelectorAll('[data-asset]')) el.setAttribute('aria-pressed',el===button);
  render();
};
$('model').onchange=()=>{model=$('model').value;render();};
$('window').onchange=render;
$('match').onchange=charts;
$('refresh').onclick=()=>refresh();
$('prev').onclick=()=>selectIndex(points.findIndex(p=>p.t===selected)-1);
$('next').onclick=()=>selectIndex(points.findIndex(p=>p.t===selected)+1);
$('worst').onclick=()=>extreme(1);
$('best').onclick=()=>extreme(-1);
$('latest').onclick=()=>selectIndex(points.length-1,true);
$('download').onclick=csv;
let width=0;
new ResizeObserver(entries=>{
  const w=Math.round(entries[0].contentRect.width);
  if (width!==w && w>0){width=w;charts();}
}).observe($('timeline'));
document.addEventListener('visibilitychange',()=>{if(!document.hidden)refresh();});
setInterval(()=>{if(!document.hidden)refresh();},60000);
refresh(true);
setupResearch({timeline, sign, day, hr, stamp, selectOil: symbol=>{
  if(symbol)document.querySelector('[data-asset="'+symbol+'"]')?.click();
  charts();
}});
}
