import {watch} from '../board-feed.mjs';
import {assetsFor,seriesFor} from './series.mjs?v=m1';
import {commonRows,makeChart,transform} from './chart.mjs?v=m1';

const root=document.querySelector('#research');
const url=new URL(location.href);
const legacy=['studies','runs','rolling','workflow','coverage','versions','replay','paper','quotes','sources','issuer'];
const detail=()=>legacy.includes(location.hash.slice(1));
const forwardPath=document.body.dataset.monitor==='predict';
const oldLink=forwardPath && !detail();
if(oldLink){
  const next=new URL('../gvs04/',location.href);
  next.search=url.search;
  next.searchParams.set('mode','predict');
  location.replace(next);
}else if(detail()){
  document.querySelector('#monitorStyle').remove();
  for(const name of ['app','workflow','studies']){
    const css=document.createElement('link');
    css.rel='stylesheet';css.href=new URL('./'+name+'.css?v=r8',import.meta.url);
    document.head.append(css);
  }
  window.addEventListener('hashchange',()=>{if(!detail())location.reload();});
  import('./board.mjs?v=m1');
}else{
  window.addEventListener('hashchange',()=>{if(detail())location.reload();});
  monitor();
}

function monitor(){
  const storage='gvs04.language.choice';
  let en=true;
  try{en=localStorage.getItem(storage)!=='zh';}catch{}
  const T=(english,zh)=>en?english:zh;
  const $=id=>root.querySelector('#'+id);
  const forward=()=>mode==='predict';
  let mode=url.searchParams.get('mode')==='predict'?'predict':'backtest';
  let horizon=url.searchParams.get('horizon')==='1d'?'1d':'1h';
  let asset=url.searchParams.get('asset')||'Brent';
  let model=url.searchParams.get('model')==='shared_heads'?'shared_heads':'pooled_xgb';
  let metric=['direction','magnitude'].includes(url.searchParams.get('view'))?url.searchParams.get('view'):'return';
  let selected=url.searchParams.get('sample')||'';
  let data=null,status='loading',stop=null,active=null;
  let shown=['actual','model'],priorMode='';
  const names={Brent:['Brent crude','布伦特原油'],WTI:['WTI crude','WTI 原油'],'GC=F':['Gold futures','黄金期货'],GLD:['GLD · Gold ETF','GLD 黄金 ETF']};
  const companies={'0386.HK':'Sinopec','0857.HK':'PetroChina','0883.HK':'CNOOC','2222.SR':'Saudi Aramco','ATD.TO':'Couche-Tard',
    'CNQ.TO':'Canadian Natural Resources',BP:'BP',COP:'ConocoPhillips',CVX:'Chevron',DHT:'DHT Holdings',EOG:'EOG Resources',
    EQNR:'Equinor',HAL:'Halliburton',KMI:'Kinder Morgan',MPC:'Marathon Petroleum',OXY:'Occidental',PAA:'Plains All American',
    PSX:'Phillips 66',SHEL:'Shell',SLB:'SLB',STNG:'Scorpio Tankers',TTE:'TotalEnergies',VLO:'Valero',XOM:'ExxonMobil'};
  const metricNames={return:['Return','收益率'],direction:['Direction','方向'],magnitude:['Magnitude','幅度']};
  const name=k=>names[k]?T(...names[k]):companies[k]&&companies[k]!==k?k+' · '+companies[k]:k;
  const title='Forecast & Backtest Monitor';
  const date=t=>t?t.slice(0,16).replace('T',' '):'—';
  const icons={minus:'M5 12h14',plus:'M5 12h14M12 5v14',reset:'M4 10a8 8 0 1 1 1.8 7M4 4v6h6',
    left:'M15 5l-7 7 7 7',right:'M9 5l7 7-7 7',arrow:'M6 18 18 6M6 6h12v12',
    more:'M5 9l7 7 7-7',tune:'M4 7h5m5 0h6M4 17h9m5 0h2M9 4v6m8 4v6'};
  const icon=k=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[k]}"/></svg>`;
  const select=id=>`<label class="control"><span id="${id}Title"></span><select id="${id}"></select>${icon('more')}</label>`;
  const buttons=(keys,attr)=>keys.map(k=>`<button type="button" data-${attr}="${k}"></button>`).join('');
  root.innerHTML=`<header><div class="page bar">
    <a class="brand" href="../gvs04/"><img src="./mark.svg" height="32" width="32" alt="">News Quant</a>
    <a class="flow" id="flow" href="../gvs04/#workflow">Workflow ${icon('arrow')}</a>
    <div class="lang" aria-label="Language / 语言"><button id="en">EN</button><button id="zh">中文</button></div>
  </div></header>
  <div class="page canvas">
    <div class="intro"><div><h1 id="title"></h1><p id="subtitle"></p></div>
    <div id="mode" class="seg mode">${buttons(['backtest','predict'],'mode')}</div></div>
    <section class="frame" aria-label="Forecast comparison">
      <div class="filters">${['asset','horizon','model','sample'].map(select).join('')}</div>
      <div id="empty" role="status" hidden></div>
      <div id="chartArea" hidden>
        <div class="chartHead">
          <div class="legend">${buttons(['actual','model','price'],'series')}</div>
          <div class="seg metric" id="metrics">${buttons(Object.keys(metricNames),'metric')}</div>
        </div>
        <div class="actions">
          <div class="units"><b id="unit"></b><span id="range"></span></div>
          <div class="zooms"><div id="last">${buttons(['24','72','168','all'],'last')}</div>
          <div class="zoomBtns"><button id="out">${icon('minus')}</button><button id="in">${icon('plus')}</button><button id="reset">${icon('reset')}<span></span></button></div></div>
        </div>
        <div id="plot" tabindex="0" role="group" aria-describedby="hint">
          <svg id="lines" aria-hidden="true"></svg><svg id="cursor" aria-hidden="true"></svg><div id="tip" hidden></div>
        </div>
        <div class="navRow">
          <button id="prev">${icon('left')}</button>
          <div id="navigator"><svg id="overview" aria-hidden="true"></svg>
            <div id="selection"><i id="start" role="slider" tabindex="0"></i><i id="end" role="slider" tabindex="0"></i></div>
          </div><button id="next">${icon('right')}</button>
        </div>
        <div class="caption"><span id="hint"></span><span id="windows"></span></div>
        <div id="values"></div>
      </div>
    </section>
    <div class="foot"><span id="fresh"></span><span id="version"></span></div>
    <details id="details"><summary>${icon('tune')}<span id="diagTitle"></span>${icon('more')}</summary>
      <div class="notes"><p id="meaning"></p><p id="note"></p><nav id="links"></nav></div>
    </details>
  </div>`;
  const each=(attr,fn)=>root.querySelectorAll('button[data-'+attr+']').forEach(el=>fn(el,el.dataset[attr]));
  const press=(el,on)=>el.setAttribute('aria-pressed',String(!!on));
  function label(id,s){
    $(id).title=s;$(id).setAttribute('aria-label',s);
  }
  function options(id,values,value) {
    const el=$(id);
    el.replaceChildren(...values.map(([k,n])=>new Option(n,k)));
    el.value=value;
  }
  function locationState(){
    const next=new URL(location.href);
    next.search='';
    for(const [k,v] of Object.entries({mode,asset,model,horizon,view:metric,sample:selected})){
      if(v&&v!==({mode:'backtest',asset:'Brent',model:'pooled_xgb',horizon:'1h',view:'return'})[k]) next.searchParams.set(k,v);
    }
    history.replaceState(null,'',next);
  }
  function refresh(dataChange=false,preserve=false){
    const assets=assetsFor(data,mode);
    if(!assets.includes(asset))asset='Brent';
    options('asset',assets.map(k=>[k,name(k)]),asset);
    options('horizon',[['1h',T('1 hour','1 小时')],['1d',T('1 day · No series','1 天 · 暂无曲线')]],horizon);
    options('model',[['pooled_xgb','XGBoost'],['shared_heads','Shared Ridge']],model);
    const groups=horizon==='1h'?seriesFor(data,mode,asset,model):[];
    const old=active;
    active=groups.find(g=>g.id===selected)||groups[0]||null;
    if(data&&!groups.some(g=>g.id===selected))selected='';
    $('sample').disabled=!groups.length;
    const desc=g=>en?g.label:g.zh;
    options('sample',groups.length?groups.map(g=>[g.id,desc(g)+(groups.filter(o=>desc(o)===desc(g)).length>1?' · '+String(g.version||'').slice(-9):'')]):[['',status==='loading'?T('Loading…','加载中…'):'—']],active?.id||'');
    $('sample').title=active?desc(active):'';
    const rows=active?.rows||[];
    const has=key=>rows.some(r=>Number.isFinite(r[key]));
    if(dataChange&&(old?.id!==active?.id||priorMode!==mode))shown=has('model')?['actual','model']:['actual','price'];
    priorMode=mode;
    shown=shown.filter(has);
    if(!shown.length)shown=['actual','model'].filter(has);
    $('chartArea').hidden=!rows.length;
    $('empty').hidden=!!rows.length;
    if(!rows.length){
      const loading=status==='loading'&&horizon==='1h';
      $('empty').classList.toggle('loading',loading);
      $('empty').replaceChildren();
      const p=document.createElement('b'),sub=document.createElement('span');
      p.textContent=horizon==='1d'?T('No daily time series','暂无日频逐点数据'):loading?T('Loading observations…','正在加载观测值…'):
        !data?T('Data unavailable','暂时无法读取数据'):forward()?T('No settled forecasts for this selection','当前选择没有已结算预测'):T('No matching backtest','当前选择没有匹配回测');
      sub.textContent=horizon==='1d'?forward()?T('Only one-hour settlements are published here.','目前仅有逐小时结算记录。'):
          T('Daily research is published as summaries. Hourly values are not combined.','日频研究仅有汇总。小时结果没有拼接成日频。'):
          loading?'':!data?T('The monitor retries automatically.','稍后自动重试。'):T('Try another asset or model. Missing observations stay blank.','可切换资产或模型，缺测保留为空。');
      $('empty').append(p,sub);
      if(!loading){
        const back=document.createElement('button');back.textContent=horizon==='1d'?T('View 1 hour','查看 1 小时'):T('View Brent · XGBoost','查看布伦特 · XGBoost');
        back.onclick=()=>{if(horizon==='1d')horizon='1h';else{asset='Brent';model='pooled_xgb';}selected='';refresh(true);};
        $('empty').append(back);
        if(horizon==='1d'&&!forward()){
          const a=document.createElement('a');a.href='../gvs04/#studies';a.textContent=T('Daily research summaries ↗','日频研究汇总 ↗');$('empty').append(a);
        }
      }
    }
    each('series',(el,k)=>{
      const text={actual:T('Actual','实际'),model:T('Model forecast','模型预测'),price:T('Price only','纯行情')}[k];
      el.textContent=text;el.disabled=!has(k);el.title=has(k)?text:T('No matching observations','无同口径记录');
      press(el,shown.includes(k));
    });
    const assetClock=active?.source==='Issuer GVS 04'?data?.cloud?.issuer:active?.source==='GVS 04'?data?.cloud?.gvs:data?.cloud;
    const frozen=/\/(fixed|monthly|quarter|monthly_price_only)\//.test(active?.id||'')||active?.label?.includes('Archive');
    const clock=frozen?null:forward()?assetClock?.checked:assetClock?.backtestAt;
    const network=status==='online'&&clock;
    const stamp=network?clock:rows.at(-1)?.t;
    const state=network?(forward()?T('Feed checked','数据核对'):T('Replay completed','回测完成')):T('Saved sample · Last start','封存样本 · 最后起点');
    $('fresh').textContent=rows.length?state+'  '+date(stamp)+' UTC':'';
    $('version').textContent=active?.version?T('Version ','版本 ')+active.version:'';
    $('note').textContent=forward()?
      T('Only settled forecasts issued before the window are shown. A missing model or control stays blank. Company GVS requires three matched arms.','仅显示窗口前已签发且已结算的预测。公司 GVS 要求三组同键配对，缺测保留为空。'):
      T('Historical replay uses archived observations. The same hour may have different model versions in separate samples.','历史回放只使用所选样本。同一时点的不同版本分开查看。');
    chart.render(rows,{metric,visible:['actual','model','price'].filter(k=>shown.includes(k)),T,preserve:preserve&&active?.id===old?.id});
    if(data||horizon==='1d') locationState();
  }
  const chart=makeChart(root,(part,[offset,size],all)=>{
    const end=offset+size===all.length;
    $('range').textContent=date(part[0].t)+' – '+date(part.at(-1).t)+' UTC';
    $('windows').textContent=T(`${size} of ${all.length} windows`,`${size} / ${all.length} 个时点`);
    $('plot').setAttribute('aria-label',name(asset)+' · '+$('unit').textContent+' · '+$('range').textContent);
    $('prev').disabled=offset===0;$('next').disabled=end;
    $('in').disabled=size<=3;$('out').disabled=size===all.length;
    each('last',(el,k)=>{
      el.disabled=k!=='all'&&Number(k)>=all.length;
      press(el,k==='all'?size===all.length:end&&size===Number(k));
    });
    const result=[];
    const paired=commonRows(part,shown,metric);
    for(const key of ['model','price']){
      if(!shown.includes('actual')||!shown.includes(key))continue;
      const n=paired.length;
      const err=n?paired.reduce((s,r)=>s+Math.abs(transform(r.actual,metric)-transform(r[key],metric)),0)/n:0;
      const match=n?paired.filter(r=>Math.sign(r.actual)===Math.sign(r[key])).length/n:0;
      const value=metric==='direction'?(match*100).toFixed(1)+'%':err.toFixed(4)+' pp';
      const word=key==='model'?T('Model','模型'):T('Price only','纯行情');
      result.push(word+' '+(metric==='direction'?T('match','一致率'):T('MAE','平均绝对误差'))+'  '+(n?value:'—'));
    }
    $('values').textContent=result.join('     /     ')+T('  ·  '+paired.length+' paired','  ·  '+paired.length+' 对');
    $('values').hidden=!result.length;
  });
  function labels(){
    document.documentElement.lang=en?'en':'zh-CN';
    document.title=title+' · '+T(forward()?'Forward':'Backtest',forward()?'事前预测':'历史回测');
    $('title').textContent=T(title,'预测与回测看板');
    $('subtitle').textContent=T(forward()?'Issued before the window · 事前签发，仅显示已结算预测':'Historical replay · 历史回测，同一时点比较实际与预测',
      forward()?'真实前向 · 只看窗口前已签发、现已结算的预测':'历史回测 · 同一资产、同一时点比较实际与预测');
    $('flow').firstChild.textContent=T('Workflow ','工作流程 ');
    press($('en'),en);press($('zh'),!en);
    each('mode',(el,v)=>{press(el,v===mode);el.textContent=v==='predict'?T('Forward','真实前向'):T('Backtest','历史回测');});
    each('metric',(el,v)=>{press(el,v===metric);el.textContent=T(...metricNames[v]);});
    each('last',(el,v)=>{el.textContent=v==='all'?T('All','全部'):v;el.title=v==='all'?T('All windows','全部时点'):T('Last '+v+' windows','最近 '+v+' 个时点');});
    for(const [id,pair] of Object.entries({asset:['Asset','资产'],model:['Model','模型'],horizon:['Horizon','预测区间'],sample:['Sample','样本']}))$(id+'Title').textContent=T(...pair);
    $('unit').textContent=T(...metricNames[metric])+(metric==='direction'?'':' (%)');
    $('reset').querySelector('span').textContent=T('Reset','重置');
    for(const [id,pair] of Object.entries({prev:['Earlier windows','向前查看'],next:['Later windows','向后查看'],in:['Zoom in','放大'],out:['Zoom out','缩小'],reset:['Reset zoom','重置缩放'],start:['Range start','区间起点'],end:['Range end','区间终点']}))label(id,T(...pair));
    $('hint').textContent=matchMedia('(pointer:coarse)').matches?
      T('Pinch to zoom  ·  Drag  ·  Tap to pin','双指缩放 · 左右拖动 · 点按锁定'):
      T('Scroll to zoom  ·  Drag to pan  ·  Click a point to pin','滚轮缩放  ·  左右拖动  ·  点击锁定时点');
    $('diagTitle').textContent=T('Chart notes & diagnostics','图表说明与诊断');
    $('meaning').textContent=T('Points are one-hour returns in %, equally spaced by observed UTC start. Lines break at gaps or contract changes. Direction uses the sign and excludes flat outcomes from the match rate. Magnitude is the absolute return. Metrics use only times shared by all visible lines. MAE is in percentage points (pp).',
      '各点为 1 小时收益率，按已观测 UTC 起点等距排列。缺测或换合约处断线。方向按正负判断，实际平盘不计入一致率。幅度为收益率的绝对值。指标只用当前可见曲线都有记录的时点，平均绝对误差单位为百分点。');
    const links=forward()?
      [['paper','Settlements','已结算记录'],['coverage','Coverage','覆盖'],['issuer','Company details','公司明细'],['quotes','Quote timing','行情时效'],['versions','Versions','版本'],['sources','Sources','数据源']]:
      [['studies','Research summaries','研究汇总'],['rolling','Error distribution','误差分布'],['issuer','Company details','公司明细'],['versions','Versions','版本'],['runs','Run history','运行记录'],['sources','Sources','数据源']];
    $('links').replaceChildren(...links.map(([hash,a,b])=>{
      const el=document.createElement('a');el.href='../'+(forward()?'predict':'gvs04')+'/#'+hash;
      el.textContent=T(a,b)+' ↗';return el;
    }));
  }
  function load(){
    stop?.();status='loading';data=null;active=null;
    labels();refresh();
    stop=watch(mode,(doc,state)=>{
      const old=data;status=state;data=doc;
      refresh(true,!!old);
    });
  }
  each('mode',(el,k)=>el.onclick=()=>{
    if(k===mode)return;
    mode=k;selected='';$('details').open=false;locationState();load();
  });
  each('metric',(el,k)=>el.onclick=()=>{metric=k;labels();refresh(false,true);});
  each('series',(el,k)=>el.onclick=()=>{
    if(shown.includes(k)&&shown.length===1)return;
    shown=shown.includes(k)?shown.filter(x=>x!==k):[...shown,k];
    refresh(false,true);
  });
  each('last',(el,k)=>el.onclick=()=>k==='all'?chart.reset():chart.last(Number(k)));
  $('asset').onchange=e=>{asset=e.target.value;selected='';refresh(true);};
  $('sample').onchange=e=>{selected=e.target.value;refresh(true);};
  $('horizon').onchange=e=>{horizon=e.target.value;selected='';refresh(true);};
  $('model').onchange=e=>{model=e.target.value;refresh(true,true);};
  $('in').onclick=()=>chart.zoom(.64);$('out').onclick=()=>chart.zoom(1.6);
  $('reset').onclick=()=>chart.reset();
  $('prev').onclick=()=>chart.pan(-1);$('next').onclick=()=>chart.pan(1);
  function language(isEn){
    en=isEn;
    try{localStorage.setItem(storage,en?'en':'zh');}catch{}
    labels();refresh(false,true);
  }
  $('en').onclick=()=>language(true);$('zh').onclick=()=>language(false);
  load();
}
