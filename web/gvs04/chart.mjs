// UTC windows are discrete. Never interpolate a missing hour, vote or contract.
export const HOUR = 3600000;
const clamp = (x,lo,hi) => Math.min(hi,Math.max(lo,x));
const keys = ['actual','model','price'];
const colors = {actual:'#007b76', model:'#df642a', price:'#7360bd'};
const minute = s => String(s || '').slice(0,16).replace('T',' ');
const fmt = new Intl.DateTimeFormat('en-US',{month:'short',day:'numeric',timeZone:'UTC'});
const day = s => fmt.format(new Date(s));
export const transform = (v,metric) => !Number.isFinite(v) ? null :
  metric==='magnitude' ? Math.abs(v) : metric==='direction' ? Math.sign(v) : v;
export const commonRows = (rows,visible,metric) => rows.filter(r=>
  visible.every(k=>Number.isFinite(r[k])) && (metric!=='direction'||r.actual!==0));
export function limitView(n, start, span) {
  const size=clamp(Math.round(span),Math.min(3,n),n);
  return [clamp(Math.round(start),0,n-size),size];
}
export function magnify(n, [start,span], factor, at=.5, moveTo=at) {
  const size=limitView(n,0,span*factor)[1];
  return limitView(n,start+(span-1)*at-(size-1)*moveTo,size);
}
export function split(a,b){
  if(!a || a.horizon!==b.horizon || a.contract!==b.contract)return true;
  // The next traded observation can be days away, including a DST change.
  return a.horizon==='1d' ? a.target!==b.t : Date.parse(b.t)-Date.parse(a.t)!==HOUR;
}
export function errorText(forecast,actual,signed=true){
  const diff=forecast-actual;
  const v=signed?diff:Math.abs(diff);
  const places=Math.abs(v)>0&&Math.abs(v)<.00005?5:4;
  return (signed&&v>0?'+':'')+v.toFixed(places)+' pp';
}
function vertical(values,metric){
  if(metric==='direction') return {ticks:[-1,0,1],low:-1.22,high:1.22};
  let min=0,max=0;
  for(const v of values) if(Number.isFinite(v)){min=Math.min(min,v);max=Math.max(max,v);}
  if(!(max>min)){min=metric==='magnitude'?0:-.1;max=.1;}
  const raw=(max-min)/5, power=10**Math.floor(Math.log10(raw));
  const step=([1,1.5,2,2.5,3,4,5,6,8,10].find(i=>i>=raw/power)||10)*power;
  const low=Math.floor(min/step),high=Math.ceil(max/step);
  const ticks=Array.from({length:high-low+1},(_,i)=>(low+i)*step);
  return {ticks,low:(low-.12)*step,high:(high+.12)*step};
}
const q = n=>Number(n.toFixed(2));
const line=(x,y,x2,y2,cls)=>`<path d="M${q(x)} ${q(y)}L${q(x2)} ${q(y2)}" class="${cls}"/>`;
const dot=(x,y,r,color)=>`<circle cx="${q(x)}" cy="${q(y)}" r="${r}" fill="${color}"/>`;
const text=(x,y,label,anchor='middle')=>`<text x="${q(x)}" y="${q(y)}" text-anchor="${anchor}">${label}</text>`;

function trace(rows, key, metric, x, y, mini=false) {
  const shade=mini?'#64a4a3':colors[key];
  let path='',dots='',previous=false,count=0;
  const discrete=metric==='direction' && !mini;
  for(let i=0;i<rows.length;i++){
    const v=transform(rows[i][key],metric);
    if(v===null){previous=false;continue;}
    const link=previous&&!split(rows[i-1],rows[i]);
    const cx=q(x(i)),cy=q(y(v));
    path+=`${link?'L':'M'}${cx} ${cy}`;
    const isolated=!link && (!rows[i+1]||split(rows[i],rows[i+1])||!Number.isFinite(rows[i+1][key]));
    if(isolated||(!mini && rows.length<=25)||discrete){
      dots+=dot(cx,cy,mini?1:discrete?(key==='actual'?3.8:2.4):3,shade);
    }
    previous=true;count++;
  }
  if(!count)return '';
  const dash=mini?'none':key==='price'?'6 4':discrete&&key==='model'?'4 5':'none';
  return `<g data-trace="${key}" data-n="${count}"><path fill="none" stroke="${shade}" stroke-width="${mini?1.2:key==='actual'?2.15:2.3}" stroke-dasharray="${dash}" stroke-linecap="round" stroke-linejoin="round" d="${path}"/>${dots}</g>`;
}

export function makeChart(root, changed) {
  const get=id=>root.querySelector('#'+id);
  const graph=get('plot'), svg=get('lines'), cursor=get('cursor'), tip=get('tip'), navigator=get('navigator');
  const overlay=get('selection'), mini=get('overview'), handles=[get('start'),get('end')];
  let rows=[], metric='return', visible=keys.slice(0,2), view=[0,0], T=(en)=>en, layout, pinned=null;
  let points=new Map(), drag=null, slide=null, inFrame=0;
  const present=v=>v==null?'—':metric==='direction'?
      (v>0?T('Up','上涨'):v<0?T('Down','下跌'):T('Flat','持平')):
      (v>0&&metric!=='magnitude'?'+':'')+v.toFixed(v&&Math.abs(v)<.00005?5:4)+'%';
  function paintMini(){
    const w=mini.clientWidth,h=mini.clientHeight;
    if(!w||!rows.length)return;
    const values=rows.flatMap(r=>visible.map(k=>transform(r[k],metric)));
    const {low,high}=vertical(values,metric);
    const x=i=>rows.length===1?w/2:2+(w-4)*i/(rows.length-1);
    const y=v=>3+(h-6)*(high-v)/(high-low);
    mini.setAttribute('viewBox',`0 0 ${w} ${h}`);
    mini.innerHTML=line(0,y(0),w,y(0),'zero')+visible.map(k=>trace(rows,k,metric,x,y,true)).join('');
  }
  function position(){
    const [a,size]=view,n=rows.length,b=a+size-1;
    const left=100*a/n,right=100*(n-a-size)/n;
    overlay.style.left=left+'%';overlay.style.right=right+'%';
    handles.forEach((el,i)=>{
      const idx=i?b:a;
      el.setAttribute('aria-valuemin',i?Math.min(n-1,a+2):0);
      el.setAttribute('aria-valuemax',i?n-1:Math.max(0,b-2));
      el.setAttribute('aria-valuenow',idx);
      el.setAttribute('aria-valuetext',minute(rows[idx].t)+' UTC');
    });
    navigator.dataset.from=a;navigator.dataset.size=size;
  }
  function paint(){
    if(!rows.length || !graph.clientWidth || !graph.clientHeight)return;
    const w=graph.clientWidth,h=graph.clientHeight,compact=w<530;
    const [a,size]=view, windowRows=rows.slice(a,a+size);
    const {low,high,ticks}=vertical(windowRows.flatMap(r=>visible.map(k=>transform(r[k],metric))),metric);
    const daily=windowRows[0].horizon==='1d';
    const left=compact?49:64, right=w-(compact?12:19),top=13,bottom=h-(daily?32:43);
    const x=i=>size===1?(left+right)/2:left+(right-left)*i/(size-1);
    const y=v=>top+(bottom-top)*(high-v)/(high-low);
    const ticksN=Math.min(size,Math.max(2,Math.floor((right-left)/(compact?78:127))+1));
    let bg='';
    for(const v of ticks){
      const label=metric==='direction'?present(v):v===0?'0%':Number(v.toPrecision(4))+'%';
      bg+=line(left,y(v),right,y(v),v===0?'zero':'grid')+text(left-9,y(v)+4,label,'end');
    }
    for(let j=0;j<ticksN;j++){
      const i=ticksN===1?0:Math.round((size-1)*j/(ticksN-1)), s=windowRows[i].t;
      const align=ticksN===1?'middle':j===0?'start':j===ticksN-1?'end':'middle';
      bg+=line(x(i),top,x(i),bottom,'vert')+text(x(i),bottom+(daily?21:18),day(s),align);
      if(!daily)bg+=text(x(i),bottom+33,s.slice(11,16),align);
    }
    for(let i=1;i<size;i++) if(split(windowRows[i-1],windowRows[i])){
      const mid=(x(i)+x(i-1))/2;
      bg+=line(mid,top,mid,bottom,'gap');
    }
    svg.setAttribute('viewBox',`0 0 ${w} ${h}`);
    svg.innerHTML=bg+visible.map(k=>trace(windowRows,k,metric,x,y)).join('');
    layout={x,y,left,right,top,bottom,w,h,windowRows};
    graph.dataset.first=windowRows[0].t;graph.dataset.last=windowRows.at(-1).t;
    position();
    changed(windowRows,view,rows);
    if(pinned!==null) inspect(pinned,true);
  }
  function repaint(){
    if(!inFrame)inFrame=requestAnimationFrame(()=>{inFrame=0;paint();});
  }
  function clear(){
    pinned=null;tip.hidden=true;cursor.innerHTML='';
  }
  function inspect(index,sticky=false){
    if(!layout)return;
    const {x,y,top,bottom,windowRows,w}=layout;
    const r=windowRows[index];
    if(!r){clear();return;}
    if(sticky)pinned=index;
    const at=x(index);
    let cross=line(at,top,at,bottom,'hair');
    tip.replaceChildren();
    function add(label,value,color){
      const row=document.createElement('div'),word=document.createElement('span');
      word.textContent=label;row.append(word);
      if(value!=null){
        const val=document.createElement('strong');val.textContent=value;
        row.append(val);
      }
      if(color)word.style.setProperty('--swatch',color);
      tip.append(row);
    }
    if(r.horizon==='1d'){
      add(T('Start','起点'),minute(r.t)+' UTC');
      add(T('End','终点'),minute(r.target)+' UTC');
    }else add(minute(r.t)+' UTC');
    if(r.contract) add(T('Contract','合约'),r.contract);
    const names={actual:T('Actual','实际'),model:T('Forecast','预测'),price:T('Price only','纯行情')};
    for(const key of visible){
      const v=transform(r[key],metric);
      add(names[key],present(v),colors[key]);
      if(v!==null)cross+=dot(at,y(v),5.6,'#fff')+dot(at,y(v),3.7,colors[key]);
    }
    if(visible.includes('actual')&&visible.includes('model')&&Number.isFinite(r.actual)&&Number.isFinite(r.model)){
      const actual=transform(r.actual,metric),model=transform(r.model,metric);
      if(metric==='direction')add(T('Direction','方向'),actual===0?T('Flat · excluded','平盘 · 不计'):actual===model?T('Match','一致'):T('Mismatch','不同'));
      else{
        add(T('Forecast − actual','预测 − 实际'),errorText(model,actual));
        add(T('Abs. error','绝对误差'),errorText(model,actual,false));
      }
    }
    if(r.issued)add(T('Issued','签发'),minute(r.issued));
    cursor.setAttribute('viewBox',svg.getAttribute('viewBox'));cursor.innerHTML=cross;
    tip.hidden=false;
    tip.classList.toggle('daily',r.horizon==='1d');
    const anchor=visible.map(k=>transform(r[k],metric)).find(Number.isFinite);
    tip.classList.toggle('below',Number.isFinite(anchor)&&y(anchor)<(top+bottom)/2);
    const offset=tip.offsetWidth;
    tip.style.left=clamp(at+offset+17>w?at-offset-13:at+13,0,Math.max(0,w-offset))+'px';
  }
  function update(start,size){
    if(!rows.length)return;
    const next=limitView(rows.length,start,size);
    if(next[0]===view[0]&&next[1]===view[1])return;
    view=next;clear();repaint();
  }
  function ratio(clientX){
    const l=layout;
    return l?clamp((clientX-graph.getBoundingClientRect().left-l.left)/(l.right-l.left),0,1):.5;
  }
  const nearest=clientX=>Math.round(ratio(clientX)*(view[1]-1));
  function zoom(factor,at=.5){
    update(...magnify(rows.length,view,factor,at));
  }
  graph.addEventListener('wheel',e=>{
    if(!rows.length)return;
    e.preventDefault();
    const scale=e.deltaMode===1?17:e.deltaMode===2?graph.clientWidth:1;
    if(e.shiftKey || Math.abs(e.deltaX)>Math.abs(e.deltaY)){
      const amount=(e.deltaX||e.deltaY)*scale;
      update(view[0]+Math.sign(amount)*Math.max(1,Math.round(Math.abs(amount)*view[1]/graph.clientWidth)),view[1]);
    }else if(e.deltaY){
      const inc=clamp(e.deltaY*scale*(e.ctrlKey ? .009 : .002),-.65,.65);
      zoom(inc<0?Math.min(Math.exp(inc),1-1/view[1]):Math.max(Math.exp(inc),1+1/view[1]),ratio(e.clientX));
    }
  },{passive:false});
  function rebase(moved=false){
    const v=Array.from(points.values());
    drag=v.length?{view:[...view],center:v.length>1?(v[0]+v[1])/2:v[0],
      dist:v.length>1?Math.max(1,Math.abs(v[1]-v[0])):0,moved}:null;
  }
  graph.onpointerdown=e=>{
    if(e.button!==0||!rows.length||points.size>=2)return;
    graph.setPointerCapture(e.pointerId);points.set(e.pointerId,e.clientX);
    rebase(points.size>1);graph.classList.add('moving');
    if(points.size===2)clear();
  };
  graph.onpointermove=e=>{
    if(!rows.length||!layout)return;
    if(!points.has(e.pointerId)){
      if(!points.size&&e.pointerType!=='touch'&&pinned===null)inspect(nearest(e.clientX));
      return;
    }
    points.set(e.pointerId,e.clientX);
    if(points.size===2){
      const [a,b]=Array.from(points.values());
      const factor=drag.dist/Math.max(2,Math.abs(a-b));
      update(...magnify(rows.length,drag.view,factor,ratio(drag.center),ratio((a+b)/2)));
    }else{
      const px=drag.center-e.clientX;
      if(Math.abs(px)>3)drag.moved=true;
      if(drag.moved)update(drag.view[0]+px*(drag.view[1]-1)/(layout.right-layout.left),drag.view[1]);
    }
  };
  function finish(e){
    if(!points.delete(e.pointerId))return;
    if(e.type==='pointerup'&&!drag.moved&&!points.size){
      const i=nearest(e.clientX);
      if(pinned===i)clear();else inspect(i,true);
    }
    rebase(true);if(!points.size)graph.classList.remove('moving');
  }
  graph.onpointerup=graph.onlostpointercapture=graph.onpointercancel=finish;
  graph.onpointerleave=()=>{if(pinned===null)clear();};
  graph.ondblclick=()=>{clear();update(0,rows.length);};
  function step(delta){
    if(!rows.length||!layout)return;
    const i=pinned===null?(delta>0?0:view[1]-1):pinned+delta;
    if(i<0||i>=view[1]){
      update(view[0]+delta,view[1]);pinned=clamp(i,0,view[1]-1);
    }else inspect(i,true);
  }
  graph.onkeydown=e=>{
    if(!rows.length)return;
    if(e.key==='Escape')clear();
    else if(e.key==='+'||e.key==='=')zoom(.67);
    else if(e.key==='-')zoom(1.5);
    else if(e.key==='Home')update(0,view[1]);
    else if(e.key==='End')update(rows.length-view[1],view[1]);
    else if(['ArrowRight','ArrowLeft'].includes(e.key)){
      const delta=e.key==='ArrowRight'?1:-1;
      if(e.shiftKey)update(view[0]+delta*Math.ceil(view[1]/4),view[1]);
      else step(delta);
    }else return;
    e.preventDefault();
  };
  function resizeHandle(side,index,base=view){
    const [a,count]=base,b=a+count;
    if(side===0){const next=clamp(index,0,Math.max(0,b-3));update(next,b-next);}
    else update(a,clamp(index+1-a,Math.min(3,rows.length),rows.length-a));
  }
  handles.forEach((el,k)=>el.onkeydown=e=>{
    const v=Number(el.getAttribute('aria-valuenow'));
    const next={ArrowLeft:v-1,ArrowRight:v+1,Home:0,End:rows.length-1}[e.key];
    if(next!==undefined){e.preventDefault();resizeHandle(k,next);}
  });
  navigator.onpointerdown=e=>{
    if(!rows.length||slide||e.button!==0)return;
    e.preventDefault();clear();navigator.setPointerCapture(e.pointerId);
    const handle=handles.findIndex(el=>el.contains(e.target));
    if(handle<0&&!overlay.contains(e.target)){
      const a=(e.clientX-navigator.getBoundingClientRect().left)*rows.length/navigator.clientWidth;
      update(a-view[1]/2,view[1]);
    }
    slide={id:e.pointerId,x:e.clientX,handle,base:[...view]};
  };
  navigator.onpointermove=e=>{
    if(!slide||e.pointerId!==slide.id)return;
    const delta=Math.round((e.clientX-slide.x)*rows.length/navigator.clientWidth);
    const [a,size]=slide.base;
    if(slide.handle<0)update(a+delta,size);
    else resizeHandle(slide.handle,(slide.handle?a+size-1:a)+delta,slide.base);
  };
  navigator.onlostpointercapture=navigator.onpointerup=navigator.onpointercancel=()=>{slide=null;};
  new ResizeObserver(()=>{paintMini();repaint();}).observe(graph);
  return {
    zoom, step, reset:()=>{clear();update(0,rows.length);},
    last:n=>update(rows.length-n,n),
    pan:n=>update(view[0]+n*Math.ceil(view[1]/2),view[1]),
    render(next, options){
      const prior=rows, [a,size]=view;
      const selected=options.preserve&&pinned!==null?prior[a+pinned]?.t:null;
      clear();rows=next;metric=options.metric;visible=options.visible;T=options.T;
      if(!rows.length){
        layout=null;view=[0,0];svg.innerHTML='';mini.innerHTML='';
        delete graph.dataset.first;delete graph.dataset.last;
        delete navigator.dataset.size;delete navigator.dataset.from;
        return;
      }
      const initial=rows[0].horizon==='1d'?rows.length:72;
      if(options.preserve&&prior.length){
        const left=rows.findIndex(r=>r.t===prior[a]?.t);
        const right=rows.findIndex(r=>r.t===prior[a+size-1]?.t);
        if(left>=0&&right>=left)view=limitView(rows.length,left,right-left+1);
        else if(prior===rows)view=limitView(rows.length,a,size);
        else view=limitView(rows.length,rows.length-initial,initial);
      }else view=limitView(rows.length,rows.length-initial,initial);
      if(selected){
        const index=rows.findIndex(r=>r.t===selected)-view[0];
        if(index>=0&&index<view[1])pinned=index;
      }
      paintMini();paint();
    }
  };
}
