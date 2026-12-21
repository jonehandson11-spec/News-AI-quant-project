import {watch} from '../board-feed.mjs';
import {mount} from './app.js';

const monitor = document.body.dataset.monitor;
const forward = monitor === 'predict';
const utc = value => value ? value.slice(0, 19).replace('T', ' ') : '—';
const unique = rows => [...new Set(rows)].sort();
const number = v => Number.isFinite(v) ? v.toFixed(5) : '—';
const human = v => Number.isFinite(v) ? v.toLocaleString('en-US') : '—';
const mae = (rows, key) => rows.length && rows.every(r => Number.isFinite(r[key]) && Number.isFinite(r.actual))
  ? rows.reduce((a, r) => a + Math.abs(r[key] - r.actual), 0) / rows.length : null;
const date = v => v?.slice(0, 10);
const initialLanguage = () => {
  try { return localStorage.getItem('gvs04.interface') === 'en'; }
  catch { return false; }
};

function createBoard({createElement:h, useState, useEffect, Fragment}, Provider, charts) {
  function text(en) { return (zh, english) => en ? english : zh; }
  function select(label, value, options, set) {
    return h('label', null, label, h('select', {
      value, onChange: e => set(e.target.value)
    }, options.map(([key, name]) => h('option', {key, value:key}, name))));
  }
  function table(title, cols, rows, note) {
    return h('section', {className:'panel boardBox'},
      h('h2', null, title),
      note && h('p', null, note),
      h('div', {className:'boardScroll', role:'region', 'aria-label':title, tabIndex:0},
        h('table', null, h('thead', null, h('tr', null,
          cols.map((x, i) => h('th', {scope:'col', key:i}, x)))),
        h('tbody', null, rows.length ? rows.map((row, i) =>
          h('tr', {key:i}, row.map((x,j) => h('td', {key:j}, x)))) :
          h('tr', null, h('td', {colSpan:cols.length}, '—'))))));
  }
  function State({value, en}) {
    const labels = {
      complete:['已完成','Complete'], paused:['暂停新增','Paused'], waiting:['等待','Waiting'],
      partial:['部分','Partial'], held:['暂缓','Held'], failed:['失败','Failed'],
      unfinished:['未完成','Unfinished'], unknown:['未核实','Unverified'], stale:['滞后','Stale']
    };
    return h('span', {className:'boardState', 'data-state':value},
      (labels[value] || labels.unknown)[en ? 1 : 0]);
  }
  function Sources({history, en}) {
    const t = text(en);
    const names = {bbc:'BBC', sina:t('新浪财经','Sina Finance'), ft:'FT', 'GC=F':t('黄金期货','Gold futures')};
    const news = (history.sources || []).filter(r => ['bbc','sina','ft'].includes(r.name));
    const prices = (history.sources || []).filter(r => !news.includes(r));
    const state = r => h(State, {value:r.status, en});
    return h(Fragment, null,
      table(t('新闻接收','News feeds'),
        [t('来源','Source'),t('状态','Status'),t('云端批次 UTC','Batch UTC'),t('批次条数','Batch size'),t('最近实收 UTC','Last receipt UTC')],
        news.map(r => [names[r.name],state(r),utc(r.at),human(r.n),utc(r.received)]),
        t('FT 仅保留历史资料。批次条数不代表进入模型的文章数。','FT is historical only. Batch counts precede model filtering.')),
      table(t('期货行情','Futures quotes'),
        [t('资产','Asset'),t('状态','Status'),t('覆盖至 UTC','Coverage UTC'),t('最近实收 UTC','Last receipt UTC')],
        prices.map(r => [names[r.name] || r.name,state(r),utc(r.at),utc(r.received)]),
        t('最近检查','Last check')+' · '+utc(history.checked)+' UTC'));
  }
  function GvsVersions({data, en}) {
    const t = text(en), rows = data.queries.hours.rows;
    const [asset,setAsset] = useState('Brent');
    const [period,setPeriod] = useState('later');
    const choices = [
      ['m0',t('纯行情','Prices only')], ['rule',t('规则','Rules')], ['all',t('全量 LLM','Full LLM')],
      ['dec_all',t('方向解耦','Direction split')], ['m1',t('GVS 04 · 事实','GVS 04 · Facts')],
      ['m3',t('加经济含义','+ Economics')], ['m7',t('加预期差','+ Surprise')], ['m15',t('四层完整','All four layers')]
    ];
    const subset = rows.filter(r => r.asset === asset && r.period === period);
    const byModel = ['shared_heads','pooled_xgb'].map(m =>
      new Map(subset.filter(r => r.model === m && choices.every(([key]) => Number.isFinite(r[key])))
        .map(r => [[r.t, r.contract, r.actual].join('|'),r])));
    const keys = [...byModel[0].keys()].filter(k => byModel[1].has(k));
    const pair = byModel.map(map => keys.map(k => map.get(k)));
    const values = choices.map(([key,label]) => [label,keys.length,...pair.map(rr => number(mae(rr,key)))]);
    return h(Fragment, null,
      h('div',{className:'boardFilters'},
        select(t('资产','Asset'),asset,unique(rows.map(r => r.asset)).map(k=>[k,k]),setAsset),
        select(t('样本期','Window'),period,[['archive',t('历史样本','Archive')],['later',t('后续样本','Later sample')]],setPeriod)),
      table(t('GVS 编码与模型对照','GVS and model comparison'),
        [t('输入版本','Input version'),t('共同小时','Matched hours'),'Ridge MAE','XGBoost MAE'],values,
        t('只比较相同合约、时点和实际收益。MAE 单位为百分点，越小越好。','Same contract, time and realised return. Lower MAE in percentage points is better.')));
  }
  function Runs({history, en}) {
    const t = text(en), runs = [...(history.runs || [])].reverse();
    const [run,setRun] = useState('');
    const [day,setDay] = useState('');
    const filtered = runs.filter(r => !day || date(r.at) === day);
    const complete = filtered.filter(r => r.status === 'complete');
    const selected = complete.find(r => r.at === run) || complete[0];
    const period = p => p === 'archive' ? t('历史','Archive') : p === 'december' ? t('12 月','December') : p;
    return h(Fragment,null,
      h('div',{className:'boardFilters'},
        select(t('运行日 UTC','Run date UTC'),day,[['',t('全部日期','All dates')],...unique(runs.map(r=>date(r.at))).reverse().map(k=>[k,k])],
          value=>{setDay(value);setRun('');}),
        !!complete.length && select(t('完成时间 UTC','Completed UTC'),selected.at,complete.map(r=>[r.at,utc(r.at)]),setRun)),
      !!selected && table(t('例行回测 · 历史 FT 增量','Scheduled replay · Historical FT impact'),
        [t('资产','Asset'),t('样本期','Period'),t('模型','Model'),t('样本数','Samples'),t('纯行情','Prices'),t('不含 FT','Without FT'),t('含 FT','With FT')],
        selected.rows.map(r => [r.asset,period(r.period),r.model === 'shared_heads'?'Ridge':'XGBoost',human(r.n),number(r.price),number(r.no_ft),number(r.with_ft)]),
        t('下表为独立的例行实验。三列误差均为 MAE，单位为百分点。与逐时 GVS 回测的样本范围不同。','MAE in percentage points for a separate experiment. Coverage differs from the hourly GVS analysis.')),
      table(t('运行记录','Run history'),[t('时间 UTC','Time UTC'),t('状态','Status'),t('结果复用','Reused'),t('期货版本','Futures version'),t('公司及 GLD 版本','Equities & GLD version')],
        filtered.map(r => [r.status === 'complete' ?
          h('button',{type:'button','aria-pressed':r.at===selected?.at,onClick:()=>setRun(r.at)},utc(r.at)) :
          utc(r.at),h(State,{value:r.status,en}),r.status!=='complete'?'—':r.reused?t('是','Yes'):t('否','No'),r.fixedVersion||'—',r.equityVersion||'—']),
        t('点击完成时间查看该批次。未完成的记录显示启动时间。重复运行的样本不能累加。','Select a completion time to inspect a run. Incomplete runs show start times. Repeated samples are not additive.')));
  }
  function Rolling({data, en}) {
    const t = text(en), {T,metrics} = charts.useLabels();
    const [asset,setAsset] = useState('Brent');
    const [period,setPeriod] = useState('december');
    const [day,setDay] = useState('');
    const [point,setPoint] = useState('');
    const [bin,setBin] = useState(-1);
    const [metric,setMetric] = useState('delta');
    const [base,setBase] = useState('price');
    const rows = data.queries.walk?.rows || [];
    const scope = rows.filter(r => r.asset === asset && r.period === period);
    const days = unique(scope.map(r => date(r.t))).reverse();
    const results = scope.filter(r => !day || date(r.t) === day)
      .sort((a,b) => a.t.localeCompare(b.t)).map(r => charts.row(r,base,'full'));
    const bins = charts.bins(results,metric,T);
    const filtered = bins[bin]?.rows || results;
    const current = filtered.find(r => r.t === point) || filtered.at(-1);
    const reset = setter => value => {setter(value);setBin(-1);setPoint('');setDay('');};
    const labels = [['price',t('纯行情','Prices only')],['no_ft',t('不含 FT','Without FT')]];
    const selected = rows.filter(r=>r.asset===asset);
    const choices = unique(selected.map(r=>r.period)).map(k=>[k,k==='archive'?t('历史样本','Archive'):k==='december'?t('12 月','December'):k]);
    const last = days[0];
    const isStock = !['Brent','WTI','GC=F','GLD'].includes(asset);
    const selectedId = current?.t || '';
    useEffect(() => {
      const area = document.querySelector('.rollingDetail .boardScroll');
      const el = area?.querySelector('[aria-pressed=true]');
      if(el && area) area.scrollTop += el.getBoundingClientRect().top - area.getBoundingClientRect().top - 55;
    },[selectedId,filtered.length]);
    return h('article',{className:'gv'},
      h('div',{className:'boardFilters'},
        select(t('资产','Asset'),asset,unique(rows.map(r=>r.asset)).map(k=>[k,k]),reset(setAsset)),
        select(t('样本期','Period'),period,choices,reset(setPeriod)),
        select(t('日期 UTC','Day UTC'),day,[['',t('全部日期','All dates')],...days.map(k=>[k,k])],
          value=>{setDay(value);setPoint('');setBin(-1);}),
        select(t('基准','Baseline'),base,labels,value=>{setBase(value);setBin(-1);}),
        select(t('起点 UTC','Start UTC'),selectedId,[...filtered].reverse().map(r=>[r.t,utc(r.t)]),setPoint)),
      h('div',{className:'gvCaption'},'XGBoost · ',t('候选为含 FT 的历史三源模型。误差变化为正表示变差。','Candidate includes historical FT. A positive error change is worse. '),
        isStock ? t('公司按小时开盘至收盘。','Stocks use hourly open to close.') : t('按前收至期末计算。','Previous close to period end.'),
        ' · ',t('样本截至','Through'),' ',last || '—'),
      h('div',{className:'gvHint'},
        h('span',null,t('已选小时','Selected hours'),' ',h('b',null,filtered.length),' / ',scope.length),
        h('span',null,'MAE · pp　',t('基准','Baseline'),' ',h('b',null,number(mae(filtered,base))),'　',t('候选','Candidate'),' ',h('b',null,number(mae(filtered,'full'))))),
      h('div',{className:'gvTwin'},
        h('section',{className:'panel'},h('h2',null,t('实际与预测收益','Actual and predicted returns')),
          h(charts.Line,{rows:filtered,selected:current,onPick:r=>setPoint(r.t),inside:charts.all})),
        h('section',{className:'panel'},h('div',{className:'gvRow'},
          select(t('分布','Distribution'),metric,['delta','abs','actual','n'].map(k=>[k,metrics[k]]),v=>{setMetric(v);setBin(-1);}),
          h('button',{disabled:bin<0,onClick:()=>setBin(-1)},t('清除分组','Clear bin'))),
          h(charts.Histogram,{bins,bin,setBin,metric,selected:current}))),
      h('div',{className:'rollingDetail'},table(t('逐小时结果','Hourly results'),
        [t('起点 UTC','Start UTC'),t('终点 UTC','End UTC'),t('实际 %','Actual %'),t('基准 %','Baseline %'),t('候选 %','Candidate %'),
         t('误差变化 pp','Δ error pp'),t('新闻','News'),'FT',t('合约 / 标的','Contract / asset'),t('起价','Start price'),t('终价','End price')],
        [...filtered].reverse().map(r=>[h('button',{'aria-pressed':r===current,onClick:()=>setPoint(r.t)},utc(r.t)),utc(r.target),
          number(r.actual),number(r.base),number(r.next),number(r.delta),human(r.n),human(r.ft),r.contract||r.asset,number(r.start),number(r.end)]))));
  }
  function VersionTable({data,en}) {
    const t=text(en), paper=data.queries.paper.rows;
    const [day,setDay]=useState('');
    const [asset,setAsset]=useState('Brent');
    const [windowKey,setWindow] = useState('');
    const keyOf = r => [r.t,r.target,r.contract || r.asset,r.actual].join('|');
    const windows = new Map();
    const groups = new Map();
    for(const row of paper) {
      if(row.asset!==asset || day && day!==date(row.known)) continue;
      windows.set(keyOf(row),utc(row.t)+' · '+(row.contract||row.asset)+' · '+number(row.actual)+'%');
      if(windowKey && keyOf(row)!==windowKey) continue;
      const key=[row.study,row.version,row.arm].join('/');
      if(!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(row);
    }
    const days=data.history?.daily||[];
    return h(Fragment,null,
      h('div',{className:'boardFilters'},
        select(t('资产','Asset'),asset,unique(paper.map(r=>r.asset)).map(k=>[k,k]),v=>{setAsset(v);setWindow('');}),
        select(t('结算日 UTC','Settled UTC'),day,[['',t('全部日期','All dates')],...days.map(r=>[r.day,r.day])],v=>{setDay(v);setWindow('');}),
        select(t('起点 UTC · 合约 · 实际收益','Start UTC · Contract · Actual return'),windowKey,
          [['',t('全部时点','All hours')],...[...windows].sort(([a],[b])=>b.localeCompare(a))],setWindow)),
      table(t('已结算版本对比','Settled model comparison'),
        [t('研究','Study'),t('版本','Version'),t('输入','Input'),t('共同小时','Matched hours'),'Ridge MAE','XGBoost MAE'],
        [...groups.values()].map(rr=>[rr[0].study,rr[0].version,rr[0].arm,rr.length,number(mae(rr,'shared_heads')),number(mae(rr,'pooled_xgb'))]),
        windowKey?t('同一标的、合约、时点和实际收益。MAE 单位为百分点，越小越好。','Same asset, contract, time and realised return. Lower MAE in percentage points is better.'):
        t('每行在相同时点对比两种模型的 MAE，单位为百分点。选择起点可核对各版本的同一小时。','Compare MAE in percentage points within each row. Select a start time to match versions on a single hour.')),
      table(t('全部资产 · 结算记录','All assets · Settlement log'),
        [t('结果可见日 UTC','Label first seen UTC'),t('已结算记录','Settled records'),t('去重资产小时','Distinct asset-hours')],
        [...days].reverse().map(r=>[r.day,human(r.n),human(r.hours)]),
        t('每个输入和版本单独计数。同一资产起点在当日只计一个资产小时。','Each input and version is counted separately. Asset start times are deduplicated within each day.')));
  }
  return function Board({data,status}) {
    const [en,language]=useState(initialLanguage);
    const [tab,setTab]=useState(forward?'paper':'rolling');
    const [clock,setClock]=useState(Date.now);
    const [visited,setVisited]=useState([tab]);
    const t=text(en);
    const history=data?.history||{};
    const runs=history.runs||[];
    const stale=Date.parse(data?.at)<clock-(forward?60:360)*60000;
    const mode=forward?'Predict':'Backtest';
    useEffect(()=>{
      const timer=setInterval(()=>setClock(Date.now()),60000);
      return ()=>clearInterval(timer);
    },[]);
    useEffect(()=>{
      document.documentElement.lang=en?'en':'zh-CN';
      document.title='GVS 04 · '+mode+' · '+(forward?t('前向预测','Forward forecasts'):t('历史回测','Historical runs'));
      try{localStorage.setItem('gvs04.interface',en?'en':'zh');}catch{}
    },[en]);
    const tabs=forward ? {
      paper:[t('预测结算','Settled forecasts'),charts.paper],
      versions:[t('版本与日结','Versions & daily log'),VersionTable],
      quotes:[t('行情时效','Quote timing'),charts.quotes]
    } : {
      rolling:[t('滚动回测','Rolling replay'),Rolling],
      runs:[t('运行记录','Run history'),Runs],
      replay:[t('GVS 固定样本','GVS fixed sample'),charts.replay],
      versions:[t('版本对比','Versions'),GvsVersions]
    };
    tabs.sources=[t('数据源状态','Data sources'),Sources];
    const links=forward?[['oil',t('两油预测','Oil forecasts')],['news',t('公司与黄金前向','Stock & gold forecasts')]]:
       [['companies',t('公司回放','Companies')],['gold',t('黄金回放','Gold')],['drivers',t('驱动因素','Drivers')],['assets',t('资产变量','Variables')]];
    const last=key=>data?.queries[key]?.rows.reduce((m,r)=>m>r.t?m:r.t,'');
    const frozen=['replay','versions'].includes(tab)&&!forward;
    const summary=forward?
      [t('已结算','Settled')+' '+human(history.settled),t('去重资产小时','Distinct asset-hours')+' '+human(history.hours),t('待结算','Pending')+' '+human(history.pending)] :
      [t('完成批次','Completed runs')+' '+runs.filter(r=>r.status==='complete').length,
        t('其中复用','Reused')+' '+runs.filter(r=>r.status==='complete'&&r.reused).length,
        t('失败或未完成','Failed or incomplete')+' '+runs.filter(r=>r.status!=='complete').length];
    return h(Provider,{value:en},
      h('header',null,
        h('div',{className:'head'},h('div',{className:'badge'},
          h('svg',{width:26,height:22,viewBox:'0 0 26 22',fill:'none',stroke:'currentColor',strokeWidth:2.4,'aria-hidden':true},
            h('path',{d:'M1 18L9 7L16 13L25 2'}),h('path',{d:'M16 19H25',opacity:.52})), 'GVS 04'),
          h('nav',{className:'boardNav','aria-label':t('看板','Dashboards')},
            h('a',{href:'../gvs04/','aria-current':forward?undefined:'page'},'Backtest'),
            h('a',{href:'../predict/','aria-current':forward?'page':undefined},'Predict'))),
        h('div',{className:'boardLang',role:'group','aria-label':'语言 / Language'},
          ['中文','English'].map((name,i)=>h('button',{key:name,'data-lang':i?'en':'zh','aria-pressed':en===!!i,onClick:()=>language(!!i)},name)))),
      !data?h('p',{role:'alert'},t('数据暂时不可用，稍后将自动重试。','Data unavailable. Retrying automatically.')):
      h(Fragment,null,
        h('div',{className:'boardIntro'},
          h('h1',null,forward?t('前向预测','Forward forecasts'):t('历史回测','Historical backtests')),
          h('span',{className:'boardStatus','data-live':status==='online'&&!stale,role:'status'},
            status==='online'?t('在线数据','Online'):t('备用快照','Saved snapshot'),
            stale?' · '+t('更新滞后','Stale'):'',' · ',utc(data.at),' UTC')),
        h('div',{className:'boardCounts'},summary.join('　·　')),
        h('nav',{className:'boardTabs','aria-label':t('详情','Views')},Object.entries(tabs).map(([k,[name]])=>
          h('button',{type:'button',key:k,'data-view':k,'aria-pressed':tab===k,onClick:()=>{
            setTab(k); if(!visited.includes(k))setVisited([...visited,k]);
          }},name))),
        frozen&&h('div',{className:'boardNotice'},t('GVS 固定实验 · 最后样本起点','Fixed GVS study · Last sample start')+' '+utc(last('hours'))+' UTC · '+t('最新结果见滚动回测。','Recent results are under Rolling replay.')),
        visited.map(k=>h('div',{key:k,hidden:k!==tab},h(tabs[k][1],{active:k===tab,en,data,history}))),
        h('footer',{className:'boardLinks'},h('span',null,t('专项分析','More analysis')),
          links.map(([hash,name])=>h('a',{key:hash,href:'../monitor/#'+hash},name+' ↗')))));
  };
}

watch(monitor,mount(document.getElementById('research'),createBoard));
