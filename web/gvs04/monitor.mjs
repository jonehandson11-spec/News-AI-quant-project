import {watch} from '../board-feed.mjs';
import {assetsFor,seriesFor,dailyFor,loadDaily} from './series.mjs?v=d1';
import {commonRows,makeChart,transform} from './chart.mjs?v=d1';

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
  const daily=()=>horizon==='1d';
  const hourlyCache=new Map();
  let dailyRequest=null,generation=0,lastHourly='';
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
  const dateRange=g=>{const a=g.rows[0]?.t?.slice(0,10),b=g.rows.at(-1)?.t?.slice(0,10);return a&&b?(a===b?a:a+' – '+b):'—';};
  const replayGroups=groups=>{
    // Combine compatible disjoint historical windows only. Preserve all old links and rows.
    if(forward()||daily())return groups;
    const families=new Map();
    for(const g of groups){
      if(!g.version||g.id.endsWith('/price')||!g.rows.some(r=>Number.isFinite(r.model)))continue;
      const study=g.id.split('/')[1];
      const key=JSON.stringify([study,g.source,g.version,g.horizon]);
      if(!families.has(key))families.set(key,[]);
      families.get(key).push(g);
    }
    const combined=[];
    for(const family of families.values()){
      if(family.length<2)continue;
      const rows=family.flatMap(g=>g.rows).sort((a,b)=>a.t.localeCompare(b.t));
      if(new Set(rows.map(r=>r.t)).size!==rows.length)continue;
      const g=family[0];
      combined.push({...g,id:['backtest','all',g.id.split('/')[1],g.version].join('/'),label:g.source,zh:g.source,rows,combined:true});
    }
    const emitted=new Set();
    return groups.flatMap(g=>{const match=combined.find(c=>c.id===['backtest','all',g.id.split('/')[1],g.version].join('/'));if(!match||emitted.has(match.id))return [g];emitted.add(match.id);return [match,g];});
  };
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
      <div class="filters">
        ${select('asset')}
        <div class="control"><span id="horizonTitle"></span>
          <div class="seg horizon" id="horizon" role="group" aria-labelledby="horizonTitle">${buttons(['1h','1d'],'horizon')}</div>
        </div>
        ${select('model')}${select('sample')}
      </div>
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
        <div class="readout"><div id="values"></div>
          <div class="pointNav">
            <button id="pointPrev">${icon('left')}</button>
            <span id="pointLabel"></span>
            <button id="pointNext">${icon('right')}</button>
          </div>
        </div>
      </div>
    </section>
    <div class="foot"><span id="fresh"></span><span id="version"></span></div>
    <p id="qualityNote" class="caption" role="note" hidden></p>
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
    options('model',[['pooled_xgb','XGBoost'],['shared_heads','Shared Ridge']],model);
    const groups=replayGroups((daily()?dailyFor:seriesFor)(data,mode,asset,model));
    const old=active;
    active=groups.find(g=>g.id===selected)||groups[0]||null;
    if(data&&!groups.some(g=>g.id===selected))selected='';
    $('sample').disabled=!groups.length||daily();
    $('sample').parentElement.classList.toggle('single',daily());
    const desc=g=>dateRange(g)+' · '+(g.combined?(g.source||'GVS 04')+' · '+T('All available dates','全部可用日期'):(g.source||'GVS 04'))+(g.id.endsWith('/price')?T(' · Price only',' · 仅行情'):'')+' ('+g.rows.length+' '+(daily()?T('days','日'):T('hours','小时'))+')';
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
      const loading=status==='loading';
      const unavailable=daily()&&forward();
      $('empty').classList.toggle('loading',loading);
      $('empty').replaceChildren();
      const p=document.createElement('b'),sub=document.createElement('span');
      p.textContent=unavailable?T('No settled daily forecasts','暂无已结算的日频前向预测'):loading?T('Loading observations…','正在加载观测值…'):
        !data?T('Data unavailable','暂时无法读取数据'):forward()?T('No settled forecasts for this selection','当前选择没有已结算预测'):T('No matching backtest','当前选择没有匹配回测');
      sub.textContent=unavailable?T('Daily observations are available in Backtest. Forward has hourly settlements only.','逐日记录在历史回测中。真实前向目前只有小时结算。'):
          daily()&&!loading?T('Could not verify the saved daily sample. Retry to reload it.','封存的日频样本加载或校验失败，请重试。'):
          loading?'':!data?T('The monitor retries automatically.','稍后自动重试。'):T('Try another asset or model. Missing observations stay blank.','可切换资产或模型，缺测保留为空。');
      $('empty').append(p,sub);
      if(!loading){
        const back=document.createElement('button');back.textContent=horizon==='1d'?T('View 1 hour','查看 1 小时'):T('View Brent · XGBoost','查看布伦特 · XGBoost');
        back.onclick=()=>{if(daily())return setHorizon('1h');asset='Brent';model='pooled_xgb';selected='';refresh(true);};
        $('empty').append(back);
        if(daily()){
          const action=document.createElement('button');
          action.textContent=unavailable?T('View daily backtest','查看日频回测'):T('Retry','重试');
          action.onclick=()=>unavailable?setMode('backtest'):load();
          $('empty').append(action);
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
    const state=network?(forward()?T('Feed checked','数据核对'):T('Replay completed','回测完成')):T('Last available observation','最新可用观测');
    $('fresh').textContent=rows.length?state+'  '+date(stamp)+' UTC':'';
    $('version').textContent=active?.version?T('Version ','版本 ')+active.version:'';
    $('note').textContent=daily()?
      T('Frozen GVS 04 replay. Each forecast runs from one session’s reference time to the next. The tooltip shows both UTC timestamps. Weekends, holidays and daylight saving can change the elapsed hours. Displayed errors use rounded returns.','封存的 GVS 04 历史回测。每个点从当日取价时刻到下一交易日对应时刻，提示框显示两端 UTC 时间。周末、假期和夏令时会改变间隔。图中误差按已舍入收益率计算。'):forward()?
      T('Only settled forecasts issued before the window are shown. A missing model or control stays blank. Company GVS requires three matched arms.','仅显示窗口前已签发且已结算的预测。公司 GVS 要求三组同键配对，缺测保留为空。'):
      T('Historical dates are actual replay coverage, not a continuous price series. Missing intervals break the lines. Different model versions remain separately selectable.','日期是实际回测覆盖区间，并非连续价格序列；缺失区间断线，不同模型版本仍分开选择。');
    // The audited frozen hourly replay remains visible; the note does not change any observation.
    const qualityNote=$('qualityNote');
    const qualityRelevant=!!rows.length&&!forward()&&!daily()&&active?.source==='GVS 04'&&['Brent','WTI'].includes(asset);
    qualityNote.hidden=!qualityRelevant;
    qualityNote.textContent=qualityRelevant?T('Data quality note: In the audited frozen replay, 40 of 775 Brent windows and 8 of 775 WTI windows reference bars with reported zero volume (Sep 24–Oct 30, 2026). Original results remain unchanged; exclusion changes the evaluation sample, not the model.','数据质量说明：封存回测审计中，Brent 775个窗口的40个、WTI 775个窗口的8个引用了报告成交量为零的行情（2026年9月24日至10月30日）。原结果保留；剔除仅改变评估样本，不代表模型能力改善。'):'';
    chart.render(rows,{metric,visible:['actual','model','price'].filter(k=>shown.includes(k)),T,preserve:preserve&&active?.id===old?.id});
    if(data||horizon==='1d') locationState();
  }
  const chart=makeChart(root,(part,[offset,size],all)=>{
    const end=offset+size===all.length;
    $('range').textContent=daily()?part[0].t.slice(0,10)+' – '+part.at(-1).t.slice(0,10)+T(' · Start dates',' · 起始日期'):
      date(part[0].t)+' – '+date(part.at(-1).t)+' UTC';
    $('windows').textContent=daily()?T(`${size} of ${all.length} days`,`${size} / ${all.length} 个交易日`):
      T(`${size} of ${all.length} windows`,`${size} / ${all.length} 个时点`);
    $('plot').setAttribute('aria-label',name(asset)+' · '+$('unit').textContent+' · '+$('range').textContent);
    $('prev').disabled=offset===0;$('next').disabled=end;
    $('in').disabled=size<=3;$('out').disabled=size===all.length;
    each('last',(el,k)=>{
      const n=period(k);
      el.disabled=k!=='all'&&n>=all.length;
      press(el,k==='all'?size===all.length:end&&size===n);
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
  const period=k=>daily()?({'24':5,'72':20,'168':60})[k]:Number(k);
  function labels(){
    document.documentElement.lang=en?'en':'zh-CN';
    document.title=title+' · '+T(forward()?'Forward':'Backtest',forward()?'事前预测':'历史回测');
    $('title').textContent=T(title,'预测与回测看板');
    $('subtitle').textContent=daily()&&!forward()?T('One trading day · 历史回测，从当日到下一交易日','历史回测 · 当日至下一交易日对应时刻的收益率'):
      T(forward()?'Issued before the window · 事前签发，仅显示已结算预测':'Historical replay · 历史回测，同一时点比较实际与预测',
      forward()?'真实前向 · 只看窗口前已签发、现已结算的预测':'历史回测 · 同一资产、同一时点比较实际与预测');
    $('flow').firstChild.textContent=T('Workflow ','工作流程 ');
    press($('en'),en);press($('zh'),!en);
    each('mode',(el,v)=>{press(el,v===mode);el.textContent=v==='predict'?T('Forward','真实前向'):T('Backtest','历史回测');});
    each('metric',(el,v)=>{press(el,v===metric);el.textContent=T(...metricNames[v]);});
    each('horizon',(el,v)=>{
      press(el,v===horizon);
      el.textContent=v==='1d'?T('1 day','1 天'):T('1 hour','1 小时');
      el.title=v==='1d'?T('One trading day','1 个交易日'):T('One hour','1 小时');
    });
    each('last',(el,v)=>{
      const n=period(v);
      el.textContent=v==='all'?T('All','全部'):n;
      el.title=v==='all'?T('All windows','全部时点'):T('Last '+n+' windows','最近 '+n+' 个时点');
    });
    $('pointLabel').textContent=daily()?T('Day','逐日'):T('Point','逐点');
    label('pointPrev',T('Previous observation','上一个时点'));
    label('pointNext',T('Next observation','下一个时点'));
    for(const [id,pair] of Object.entries({asset:['Asset','资产'],model:['Model','模型'],horizon:['Horizon','预测区间'],sample:['Date range','日期区间']}))$(id+'Title').textContent=T(...pair);
    $('unit').textContent=T(...metricNames[metric])+(metric==='direction'?'':' (%)');
    $('reset').querySelector('span').textContent=T('Reset','重置');
    for(const [id,pair] of Object.entries({prev:['Earlier windows','向前查看'],next:['Later windows','向后查看'],in:['Zoom in','放大'],out:['Zoom out','缩小'],reset:['Reset zoom','重置缩放'],start:['Range start','区间起点'],end:['Range end','区间终点']}))label(id,T(...pair));
    $('hint').textContent=matchMedia('(pointer:coarse)').matches?
      T('Pinch to zoom  ·  Drag  ·  Tap to pin','双指缩放 · 左右拖动 · 点按锁定'):
      T('Scroll to zoom  ·  Drag to pan  ·  Click a point to pin','滚轮缩放  ·  左右拖动  ·  点击锁定时点');
    $('diagTitle').textContent=T('Chart notes & diagnostics','图表说明与诊断');
    $('meaning').textContent=T('Each point shows the '+(daily()?'next-session':'one-hour')+' return in %. The gap is forecast minus actual, in percentage points (pp). A positive gap means the forecast was higher. Use the arrows to step through observations. Equal spacing follows observed starts. Lines break at gaps or contract changes. Direction match excludes flat outcomes. Magnitude is absolute return. MAE uses only common times of all visible lines.',
      '每点为'+(daily()?'一个交易日':'一小时')+'的收益率。偏差为预测减实际，正数表示预测偏高，单位为百分点。用左右键逐点查看。按观测起点等距排列，缺测或换合约处断线。方向一致率排除实际平盘。幅度取绝对值，平均绝对误差只使用所有可见曲线都有记录的时点。');
    const links=forward()?
      [['paper','Settlements','已结算记录'],['coverage','Coverage','覆盖'],['issuer','Company details','公司明细'],['quotes','Quote timing','行情时效'],['versions','Versions','版本'],['sources','Sources','数据源']]:
      [['studies','Research summaries','研究汇总'],['rolling','Error distribution','误差分布'],['issuer','Company details','公司明细'],['versions','Versions','版本'],['runs','Run history','运行记录'],['sources','Sources','数据源']];
    $('links').replaceChildren(...links.map(([hash,a,b])=>{
      const el=document.createElement('a');el.href='../'+(forward()?'predict':'gvs04')+'/#'+hash;
      el.textContent=T(a,b)+' ↗';return el;
    }));
  }
  function load(){
    const current=++generation;
    stop?.();stop=null;data=null;active=null;
    if(!daily())data=hourlyCache.get(mode)||null;
    status=daily()&&forward()?'unavailable':data?'cached':'loading';
    labels();refresh();
    if(daily()){
      if(forward())return;
      dailyRequest??=loadDaily().catch(e=>{dailyRequest=null;throw e;});
      dailyRequest.then(doc=>{
        if(current!==generation)return;
        status='snapshot';data=doc;refresh(true);
      },()=>{
        if(current!==generation)return;
        status='offline';refresh();
      });
      return;
    }
    stop=watch(mode,(doc,state)=>{
      if(current!==generation)return;
      const old=data;status=state;
      if(doc){data=doc;hourlyCache.set(mode,doc);}
      refresh(true,!!old);
    });
  }
  function setHorizon(k){
    if(k===horizon)return;
    if(!daily())lastHourly=selected;
    horizon=k;selected=daily()?'':lastHourly;
    locationState();load();
  }
  function setMode(k){
    if(k===mode)return;
    mode=k;selected='';lastHourly='';$('details').open=false;locationState();load();
  }
  each('mode',(el,k)=>el.onclick=()=>setMode(k));
  each('horizon',(el,k)=>el.onclick=()=>setHorizon(k));
  each('metric',(el,k)=>el.onclick=()=>{metric=k;labels();refresh(false,true);});
  each('series',(el,k)=>el.onclick=()=>{
    if(shown.includes(k)&&shown.length===1)return;
    shown=shown.includes(k)?shown.filter(x=>x!==k):[...shown,k];
    refresh(false,true);
  });
  each('last',(el,k)=>el.onclick=()=>k==='all'?chart.reset():chart.last(period(k)));
  $('asset').onchange=e=>{asset=e.target.value;selected='';refresh(true);};
  $('sample').onchange=e=>{selected=e.target.value;refresh(true);};
  $('model').onchange=e=>{model=e.target.value;refresh(true,true);};
  $('in').onclick=()=>chart.zoom(.64);$('out').onclick=()=>chart.zoom(1.6);
  $('reset').onclick=()=>chart.reset();
  $('prev').onclick=()=>chart.pan(-1);$('next').onclick=()=>chart.pan(1);
  $('pointPrev').onclick=()=>chart.step(-1);$('pointNext').onclick=()=>chart.step(1);
  function language(isEn){
    en=isEn;
    try{localStorage.setItem(storage,en?'en':'zh');}catch{}
    labels();refresh(false,true);
  }
  $('en').onclick=()=>language(true);$('zh').onclick=()=>language(false);
  load();
}
