import {watch} from '../board-feed.mjs';
import {mount} from './app.js';
import {createStudies} from './studies.mjs?v=r3en';
import {createWorkflow} from './workflow.mjs?v=r8';
import {createCoverage} from './coverage.mjs?v=r8b';

const monitor = document.body.dataset.monitor;
const forward = monitor === 'predict';
const views = forward ? ['paper','coverage','issuer','versions','quotes','sources'] :
  ['rolling','studies','issuer','runs','replay','versions','sources','workflow'];
const locationTab = () => views.includes(location.hash.slice(1)) ? location.hash.slice(1) : views[0];
const utc = value => value ? value.slice(0, 19).replace('T', ' ') : '—';
const unique = rows => [...new Set(rows)].sort();
const number = v => Number.isFinite(v) ? v.toFixed(5) : '—';
const human = v => Number.isFinite(v) ? v.toLocaleString('en-US') : '—';
const mae = (rows, key) => rows.length && rows.every(r => Number.isFinite(r[key]) && Number.isFinite(r.actual))
  ? rows.reduce((a, r) => a + Math.abs(r[key] - r.actual), 0) / rows.length : null;
const date = v => v?.slice(0, 10);
// The old key was set on every render, including a visitor's first visit.
// Only an explicit language choice can override the presentation default.
const chosenLanguage='gvs04.language.choice';
const initialLanguage = () => {
  try { return localStorage.getItem(chosenLanguage) !== 'zh'; }
  catch { return true; }
};

// Keep zoom a presentation-only window; never change statistics or table filters.
const clampZoom = (value, min, max) => Math.min(max, Math.max(min, value));
function zoomRange(total, current, anchor, direction) {
  const size = current[1] - current[0];
  const min = Math.min(3, total);
  const next = clampZoom(direction < 0 ? Math.floor(size * .58) : Math.ceil(size / .58), min, total);
  if (next === size) return current;
  const start = clampZoom(anchor - Math.floor(next / 2), 0, total - next);
  return [start, start + next];
}
function nearestCurvePoint(rows, svg, clientX) {
  const rect = svg.getBoundingClientRect(), width = svg.viewBox.baseVal.width;
  if (!rect.width || width <= 57) return null;
  const fraction = ((clientX - rect.left) * width / rect.width - 45) / (width - 57);
  if (fraction < 0 || fraction > 1) return null;
  const time = Date.parse(rows[0].t) + fraction * (Date.parse(rows.at(-1).t) - Date.parse(rows[0].t));
  return rows.reduce((a,b) => Math.abs(Date.parse(a.t) - time) <= Math.abs(Date.parse(b.t) - time) ? a : b);
}

function createBoard({createElement:h, useState, useEffect, useRef, Fragment}, Provider, charts) {
  const Studies=createStudies({h,useState,useEffect});
  const Coverage=createCoverage({h,useState,useEffect});
  const Workflow=createWorkflow({h,useState,useEffect,Coverage});
  function text(en) { return (zh, english) => en ? english : zh; }
  const phaseName = (t,key) => ({
    archive:t('原始样本','Original sample'), later:t('12 月','December'), extension:t('新增','Extension')
  })[key];
  const reviewNote = (t,g) => t('原始 971 份判读来自 GPT-6，新增由本机 Codex 专用评分任务处理','971 original reviews by GPT-6. New reviews by the local Codex reader')+
    ' · '+g.model+' · '+t('FT 仅存量','Historical FT only');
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
  function Sources({history, data, en}) {
    const t = text(en);
    const cloud = data.cloud;
    const g=cloud?.gvs;
    const names = {bbc:'BBC', sina:t('新浪财经','Sina Finance'), ft:'FT', 'GC=F':t('黄金期货','Gold futures')};
    const news = (history.sources || []).filter(r => ['bbc','sina','ft'].includes(r.name));
    const prices = (history.sources || []).filter(r => !news.includes(r));
    const state = r => h(State, {value:r.status, en});
    return h(Fragment, null,
      table(t('新闻接收','News feeds'),
        [t('来源','Source'),t('状态','Status'),t('云端批次 UTC','Batch UTC'),t('批次条数','Batch size'),t('最近实收 UTC','Last receipt UTC')],
        news.map(r => [names[r.name],state(r),utc(r.at),human(r.n),utc(r.received)]),
        (cloud ? t('采集批次','Collector batch')+' '+utc(cloud.sourceAt)+' UTC · '+cloud.signalVersion+' · ' : '')+
        t('FT 仅保留历史资料。批次条数不代表进入模型的文章数。','FT is historical only. Batch counts precede model filtering.')),
      g && table(t('GVS 04 · 评分回传','GVS 04 · Review receipts'),
        [t('应评份数','Eligible reviews'),t('LLM 已评','LLM scored'),t('未评','Unscored'),
          t('最近接收 UTC','Last receipt UTC'),t('最近评分完成 UTC','Latest review UTC'),t('最近检查 UTC','Checked UTC')],
        [[human(g.eligible),human(g.scored),human(g.missing),utc(g.lastReceipt),utc(g.latestScore),utc(g.checked)]],
        reviewNote(t,g)+' · '+t('同一篇同时涉及原油和黄金时计两份。','An article about both oil and gold counts twice.')),
      table(t('行情覆盖','Price coverage'),
        [t('资产','Asset'),t('状态','Status'),t('覆盖至 UTC','Coverage UTC'),t('最近实收 UTC','Last receipt UTC'),...(cloud?[t('本批新增小时','New bars')]:[])],
        prices.map(r => [names[r.name] || r.name,state(r),utc(r.at),utc(r.received),...(cloud?[human(r.n)]:[])]),
        t('最近检查','Last check')+' · '+utc(cloud?.checked || history.checked)+' UTC'+
        (cloud?' · '+human(cloud.nAssets)+' / '+prices.length+t(' 个资产有行情',' assets with data')+' · '+human(cloud.nBars)+t(' 个小时行情记录',' hourly bars'):'')));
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
  function Runs({history, data, en}) {
    const t = text(en), runs = [...(history.runs || [])].reverse();
    const g=data.cloud?.gvs, coverage=data.queries.gvs?.coverage;
    if(g && coverage) runs.unshift({at:g.backtestAt,study:'gvs04',rows:coverage.byPhase,
      fixedVersion:g.version,equityVersion:'GLD',status:'complete',reused:null});
    const keyOf=r=>r.study==='gvs04'?'gvs04/'+r.at:r.at;
    const [run,setRun] = useState('');
    const [day,setDay] = useState('');
    const filtered = runs.filter(r => !day || date(r.at) === day);
    const complete = filtered.filter(r => r.status === 'complete');
    const selected = complete.find(r => keyOf(r) === run) || complete[0];
    const cloud = selected?.rows[0]?.period === 'cloud';
    const period = p => p === 'archive' ? t('历史','Archive') : p === 'december' ? t('12 月','December') : p;
    return h(Fragment,null,
      h('div',{className:'boardFilters'},
        select(t('运行日 UTC','Run date UTC'),day,[['',t('全部日期','All dates')],...unique(runs.map(r=>date(r.at))).reverse().map(k=>[k,k])],
          value=>{setDay(value);setRun('');}),
        !!complete.length && select(t('完成时间 UTC','Completed UTC'),keyOf(selected),complete.map(r=>[keyOf(r),utc(r.at)+(r.study==='gvs04'?' · GVS 04':'')]),setRun)),
      selected?.study==='gvs04' ? table(t('GVS 04 · 各样本期误差','GVS 04 · Error by period'),
        [t('资产','Asset'),t('样本期','Period'),t('模型','Model'),t('小时','Hours'),t('交易日','Sessions'),
          t('纯行情','Prices only'),t('不含 FT','Without FT'),t('GVS 04 完整版','GVS 04 full')],
        selected.rows.map(r=>[r.asset,phaseName(t,r.phase),r.model==='shared_heads'?'Ridge':'XGBoost',
          human(r.n),human(r.sessions),number(r.price),number(r.no_ft),number(r.with_ft)]),
        g.version+' · '+t('MAE 单位为百分点，越低越好。新增样本只含新浪与 BBC。','Lower MAE in percentage points is better. Extension uses Sina and BBC only.')) :
      cloud ? table(t('云端回测 · 新浪与 BBC','Cloud replay · Sina & BBC'),
        [t('资产','Asset'),t('模型','Model'),t('样本数','Samples'),t('纯行情','Prices only'),t('行情与新闻','Prices + news')],
        selected.rows.map(r => [r.asset,r.model === 'shared_heads'?'Ridge':'XGBoost',human(r.n),number(r.price),number(r.no_ft)]),
        selected.fixedVersion+' · '+t('双源规则评分，按发布时间回放。MAE 单位为百分点，越低越好。','Two-source rules, using historical publication times. Lower MAE in percentage points is better.')) :
      !!selected && table(t('原版回测 · 历史 FT 增量','Archived replay · Historical FT impact'),
        [t('资产','Asset'),t('样本期','Period'),t('模型','Model'),t('样本数','Samples'),t('纯行情','Prices'),t('不含 FT','Without FT'),t('含 FT','With FT')],
        selected.rows.map(r => [r.asset,period(r.period),r.model === 'shared_heads'?'Ridge':'XGBoost',human(r.n),number(r.price),number(r.no_ft),number(r.with_ft)]),
        t('下表为独立的例行实验。三列误差均为 MAE，单位为百分点。与逐时 GVS 回测的样本范围不同。','MAE in percentage points for a separate experiment. Coverage differs from the hourly GVS analysis.')),
      table(t('运行记录','Run history'),[t('时间 UTC','Time UTC'),t('状态','Status'),t('结果复用','Reused'),t('期货版本','Futures version'),t('公司及 GLD 版本','Equities & GLD version')],
        filtered.map(r => [r.status === 'complete' ?
          h('button',{type:'button','aria-pressed':r===selected,onClick:()=>setRun(keyOf(r))},utc(r.at)+(r.study==='gvs04'?' · GVS 04':'')) :
          utc(r.at),h(State,{value:r.status,en}),r.status!=='complete'||r.reused==null?'—':r.reused?t('是','Yes'):t('否','No'),r.fixedVersion||'—',r.equityVersion||'—']),
        t('点击完成时间查看该批次。未完成的记录显示启动时间。重复运行的样本不能累加。','Select a completion time to inspect a run. Incomplete runs show start times. Repeated samples are not additive.')));
  }
  function ZoomCurve({rows, selected, onPick, en}) {
    const t = text(en), ref = useRef(null);
    const [range, setRange] = useState(null);
    const total = rows.length;
    const window = range && range[1] <= total ? range : [0,total];
    const visible = rows.slice(...window);
    const current = visible.find(row => row.t === selected?.t) ?? visible[Math.floor(visible.length / 2)];
    const setZoom = (direction, anchor = current) => {
      if (!anchor) return;
      const i = rows.findIndex(row => row.t === anchor.t);
      if (i < 0) return;
      const next = zoomRange(total, window, i, direction);
      if (next === window) return;
      setRange(next[1] - next[0] === total ? null : next);
      if (selected?.t !== anchor.t) onPick(anchor);
    };
    const fromPointer = (ev) => {
      const svg = ev.target.closest?.('svg[data-plot="curve"]');
      if (!svg || !visible.length) return null;
      const rect = svg.getBoundingClientRect(), height = svg.viewBox.baseVal.height;
      const y = (ev.clientY - rect.top) * height / rect.height;
      return y >= 16 && y <= 206 ? nearestCurvePoint(visible, svg, ev.clientX) : null;
    };
    // A native non-passive listener is needed only for the opted-in wheel gesture.
    useEffect(() => {
      const el = ref.current;
      if (!el) return;
      const wheel = ev => {
        if (!(ev.ctrlKey || ev.metaKey) || !ev.deltaY || total <= 3) return;
        const row = fromPointer(ev);
        if (!row) return;
        ev.preventDefault();
        setZoom(ev.deltaY < 0 ? -1 : 1, row);
      };
      el.addEventListener('wheel', wheel, {passive:false});
      return () => el.removeEventListener('wheel', wheel);
    });
    return h(Fragment,null,
      h('div',{className:'gvRow',role:'group','aria-label':t('图表缩放','Chart zoom')},
        h('button',{type:'button',disabled:visible.length<=3,onClick:()=>setZoom(-1)},t('放大选中点','Zoom in on point')),
        h('button',{type:'button',disabled:visible.length>=total,onClick:()=>setZoom(1)},t('缩小','Zoom out')),
        h('button',{type:'button',disabled:visible.length>=total,onClick:()=>setRange(null)},t('重置缩放','Reset zoom')),
        h('span',{role:'status'},visible.length+' / '+total+t(' 点',' points'))),
      h('p',{className:'gvFoot'},t('双击数据点，或按 Ctrl / ⌘ 滚动，放大该点附近。','Double-click a point or Ctrl / ⌘ + scroll to zoom around it.')),
      h('div',{ref,onDoubleClick:ev=>{const row=fromPointer(ev);if(row)setZoom(-1,row);}},
        h(charts.Line,{rows:visible,selected:current,onPick,inside:charts.all})));
  }
  function Rolling({data, en}) {
    const t = text(en), {T,metrics} = charts.useLabels();
    const [asset,setAsset] = useState('Brent');
    const [selectedPeriod,setPeriod] = useState('');
    const [phase,setPhase] = useState('archive');
    const [model,setModel] = useState('pooled_xgb');
    const [day,setDay] = useState('');
    const [point,setPoint] = useState('');
    const [bin,setBin] = useState(-1);
    const [metric,setMetric] = useState('delta');
    const [oldBase,setBase] = useState('price');
    const rows = data.queries.walk?.rows || [];
    const gvs = data.queries.gvs;
    const review = gvs?.rows.filter(r=>r.asset===asset) || [];
    const periods = unique(rows.filter(r=>r.asset===asset).map(r=>r.period));
    if(review.length) periods.unshift('gvs04');
    const period = periods.includes(selectedPeriod) ? selectedPeriod :
      review.length?'gvs04':periods.includes('cloud') ? 'cloud' : periods.includes('december') ? 'december' : periods[0];
    const cloud = period === 'cloud';
    const llm = period === 'gvs04', extension=llm&&phase==='extension';
    const fixed=llm&&!extension;
    const ridge=llm&&model==='shared_heads';
    const hasFT=!cloud&&!extension;
    const phaseRows=review.filter(r=>r.phase===phase);
    // The historical rule baseline is valid only on the exact matched panel.
    const original = fixed ? new Map(data.queries.hours.rows.filter(r=>r.asset===asset&&r.model===model&&r.period===phase)
      .map(r=>[r.t,r])) : null;
    const matched = fixed && phaseRows.length && phaseRows.every(r=>{
      const old=original.get(r.t);
      return old && old.contract===r.contract && old.target===r.target && Math.abs(old.actual-r.actual)<1e-8 &&
             Number.isFinite(old.rule);
    });
    const labels = [['price',t('纯行情','Prices only')]];
    if(matched) labels.push(['rule',t('原规则评分','Original rules')]);
    if(hasFT) labels.push(['no_ft',t('不含 FT','Without FT')]);
    const base = labels.some(([k])=>k===oldBase) ? oldBase : 'price';
    const scope = llm ? phaseRows.map(r=>({...r,rule:matched?original.get(r.t).rule:null,
      ...(ridge?{price:r.ridge_price,full:r.ridge_full,no_ft:r.ridge_no_ft}:{})})) :
      rows.filter(r => r.asset === asset && r.period === period);
    const days = unique(scope.map(r => date(r.t))).reverse();
    const currentDay = days.includes(day)?day:'';
    const results = scope.filter(r => !currentDay || date(r.t) === currentDay)
      .sort((a,b) => a.t.localeCompare(b.t)).map(r => charts.row(r,base,'full'));
    const bins = results.length ? charts.bins(results,metric,T) : [];
    const filtered = bins[bin]?.rows || results;
    const current = filtered.find(r => r.t === point) || filtered.at(-1);
    const reset = setter => value => {setter(value);setBin(-1);setPoint('');setDay('');};
    const choices = [['gvs04','GVS 04 · LLM'],['cloud',t('云端 · 双源规则','Cloud · 2-feed rules')],
      ['december',t('归档 · 12 月','Archive · December')],['archive',t('归档 · 历史样本','Archive · Original')]]
      .filter(([k])=>periods.includes(k));
    const phases=['archive','later','extension'].map(k=>[k,phaseName(t,k)+' · '+
      human(review.filter(r=>r.phase===k).length)+t(' 小时',' h')]);
    const coverage=gvs?.coverage;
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
        select(t('资产','Asset'),asset,unique([...rows,...(gvs?.rows||[])].map(r=>r.asset)).map(k=>[k,k]),
          reset(v=>{setAsset(v);setPeriod('');})),
        select(t('版本与样本期','Version & period'),period,choices,reset(setPeriod)),
        llm && select(t('样本期','Period'),phase,phases,reset(setPhase)),
        llm && select(t('模型','Model'),model,[['pooled_xgb','XGBoost'],['shared_heads','Ridge']],v=>{setModel(v);setBin(-1);}),
        labels.length>1 && select(t('基准','Baseline'),base,labels,value=>{setBase(value);setBin(-1);}),
        !!scope.length && select(t('日期 UTC','Day UTC'),currentDay,[['',t('全部日期','All dates')],...days.map(k=>[k,k])],
          value=>{setDay(value);setPoint('');setBin(-1);}),
        !!filtered.length && select(t('起点 UTC','Start UTC'),selectedId,[...filtered].reverse().map(r=>[r.t,utc(r.t)]),setPoint)),
      h('div',{className:'gvCaption'},ridge?'Ridge · ':'XGBoost · ',llm?
        (extension?t('新增回放只使用新浪与 BBC，需行情与评分齐备。','Extension requires prices and all relevant Sina and BBC reviews. '):
         t('原版 GVS 04 四层评分。','Original four-layer GVS 04. '))+
        t('按发布时间回放，含事后补评。','Replayed by publication time, including retrospective reviews. '):cloud ?
        t('基准为纯行情，候选加入新浪与 BBC 的规则评分，按发布时间回放。','Prices only vs. prices with Sina and BBC rule scores, using historical publication times. ') :
        t('候选为含 FT 的历史三源模型。','Candidate includes historical FT. '),
        t('误差变化为正表示变差。','A positive error change is worse. '),
        isStock ? t('公司按小时开盘至收盘。','Stocks use hourly open to close.') : t('按前收至期末计算。','Previous close to period end.'),
        ' · ',t('样本截至','Through'),' ',last || '—'),
      llm && h('p',{className:'boardMeta'},reviewNote(t,data.cloud.gvs)),
      extension && h('p',{className:'boardMeta'},t('四项资产合计','All four assets'),' · ',
        [[t('候选小时','Candidate hours'),coverage.candidate],[t('行情不足','Missing prices'),coverage.incomplete],
         [t('无匹配新闻','No matches'),coverage.noMatches],[t('评分不全','Incomplete reviews'),coverage.unscored],
         [t('已纳入','Included'),coverage.extension]].map(([label,n])=>label+' '+human(n)).join(' · ')),
      !scope.length ? h('section',{className:'panel boardBox'},h('h2',null,
        t('该资产暂无符合条件的小时','No eligible hours for this asset yet'))) : h(Fragment,null,
      h('div',{className:'gvHint'},
        h('span',null,t('已选小时','Selected hours'),' ',h('b',null,filtered.length),' / ',scope.length),
        h('span',null,'MAE · pp　',t('基准','Baseline'),' ',h('b',null,number(mae(filtered,base))),'　',t('候选','Candidate'),' ',h('b',null,number(mae(filtered,'full'))))),
      h('div',{className:'gvTwin'},
        h('section',{className:'panel'},h('h2',null,t('实际与预测收益','Actual and predicted returns')),
          h(ZoomCurve,{key:JSON.stringify([asset,period,phase,model,base,currentDay,bin,metric]),rows:filtered,selected:current,onPick:r=>setPoint(r.t),en})),
        h('section',{className:'panel'},h('div',{className:'gvRow'},
          select(t('分布','Distribution'),metric,['delta','abs','actual','n'].map(k=>[k,metrics[k]]),v=>{setMetric(v);setBin(-1);}),
          h('button',{disabled:bin<0,onClick:()=>setBin(-1)},t('清除分组','Clear bin'))),
          h(charts.Histogram,{bins,bin,setBin,metric,selected:current}))),
      h('div',{className:'rollingDetail'},table(t('逐小时结果','Hourly results'),
        [t('起点 UTC','Start UTC'),t('终点 UTC','End UTC'),t('实际 %','Actual %'),t('基准 %','Baseline %'),t('候选 %','Candidate %'),
         t('误差变化 pp','Δ error pp'),t('新闻','News'),...(hasFT?['FT']:[]),t('合约 / 标的','Contract / asset'),t('起价','Start price'),t('终价','End price')],
        [...filtered].reverse().map(r=>[h('button',{'aria-pressed':r===current,onClick:()=>setPoint(r.t)},utc(r.t)),utc(r.target),
          number(r.actual),number(r.base),number(r.next),number(r.delta),human(r.n),...(hasFT?[human(r.ft)]:[]),r.contract||r.asset,number(r.start),number(r.end)])))));
  }
  function Scope({value,options,onChange,label}) {
    return h('div',{className:'boardScope',role:'group','aria-label':label},
      options.map(([key,name])=>h('button',{key,type:'button','data-scope':key,
        'aria-pressed':key===value,onClick:()=>onChange(key)},name)));
  }
  function Paper({data,en}) {
    const t=text(en), cloud=data.cloud, paper=data.queries.paper.rows;
    const [selected,setSelected]=useState('');
    if (!cloud) return h(charts.paper);
    const g=cloud.gvs;
    const group=selected||(g?'gvs-news':'cloud');
    const archive=group==='legacy', gvs=group.startsWith('gvs-'), llm=group==='gvs-news';
    const stats=gvs?g:cloud;
    const pending=archive?data.history.legacyPending:gvs?(llm?g.newsPending:g.pending-g.newsPending):cloud.pending;
    const rows=paper.filter(r=>archive?!['cloud','gvs04'].includes(r.study):
      gvs?r.study==='gvs04'&&r.arm===(llm?'news':'price'):r.study==='cloud');
    const last=rows.reduce((m,r)=>m>r.known?m:r.known,'');
    const reasons={
      missing_lags:t('行情尚未补齐，本轮未签发。','No issue this cycle because required quotes were missing.'),
      missed:t('已错过签发时间，本轮留空。','The issue window closed. No prediction was backfilled.'),
      closed:t('当前不在可预测的交易时段。','No eligible trading hours in this cycle.'),
      outside_window:t('本轮没有新增签发。','No new issuance this cycle.'),
      sealed:t('本版本已在目标时段前封存预测。','This version committed forecasts before the target hour.')
    };
    return h(Fragment,null,
      h(Scope,{value:group,onChange:setSelected,
        label:t('结算范围','Forecast set'),options:[
          ...(g?[
            ['gvs-news','GVS 04 · LLM · '+human(g.newsSettled)],
            ['gvs-price',t('GVS 04 · 纯行情','GVS 04 · Prices only')+' · '+human(g.settled-g.newsSettled)]
          ]:[]),
          ['cloud',t('云端双源规则','Cloud rules')+' · '+human(cloud.settled)],
          ['legacy',t('原版封存','Archive')+' · '+human(paper.length-cloud.settled-(g?.settled||0))]]}),
      h('p',{className:'boardMeta'},archive ?
        t('原版模型的历史结算，另有 ','Archived settlements. ')+human(data.history.legacyPending)+
          t(' 条原版待结算，单独记录。',' original pending records tracked separately.') :
        stats.version+' · '+t('本组待结算 ','Pending in group ')+human(pending)+' · '+
        (stats.lastIssue?t('版本最近签发 ','Last issue for version ')+utc(stats.lastIssue)+' UTC · ':t('该版本尚无签发。','Version has no issues yet. '))+
        (reasons[stats.issue]||'')+(stats.quarantined?'　'+t('该版本待核验 ','Version under review ')+human(stats.quarantined):'')),
      gvs && h('p',{className:'boardMeta'},llm?
        t('两油与黄金须在截止前收到新闻并完成对应评分。公司同样本对照见“公司 GVS 04”。','Oil and gold require news and completed reviews by cutoff. See Company GVS 04 for matched equity results. ')+reviewNote(t,g):
        t('两油与黄金的纯行情对照，未要求同期有新闻。','Oil and gold price controls do not require news.')),
      rows.length?h(charts.paper,{key:group,paperRows:rows,observedAt:last}):
        h('section',{className:'panel boardBox'},
          h('h2',null,t('该组尚无已结算预测','No settled forecasts in this group yet')),
          h('p',null,pending?
            t('预测已封存。收到对应时段和合约的收盘价，并核对签发记录后，才会显示误差。','Forecasts are sealed. Errors appear after verifying the commitment and the matching closing price for the same instrument and hour.'):
            llm?t('当前没有待结算的 LLM 预测。纯行情签发单独计数。','No LLM forecasts are pending. Price-only issues are counted separately.'):
            t('首批预测将在交易时段内、有足够行情时签发。原有结果可在“原版封存”中查看。','Issuance requires an eligible trading hour and timely prices. Earlier results are available under Archive.'))));
  }
  function Issuers({data,en}) {
    const t=text(en), meta=data.cloud?.issuer, panel=data.queries.issuer;
    const [company,setCompany]=useState('');
    const [sample,setSample]=useState('hits');
    const [model,setModel]=useState('');
    const [day,setDay]=useState('');
    if(!panel) return h('section',{className:'panel boardBox'},
      h('h2',null,t('当前快照暂无公司 GVS 04 数据','Company GVS 04 is unavailable in this snapshot')),
      h('p',null,t('原有双源规则结果单独保留。','Original two-feed rule results remain separate.')));
    const {rows,coverage}=panel;
    const assets=coverage?Object.keys(coverage).sort():unique(rows.map(r=>r.asset));
    const cold=coverage?Object.values(coverage).reduce((n,r)=>n+(r.cold||0),0):0;
    const asset=assets.includes(company)?company:'';
    const scope=rows.filter(r=>(!asset || r.asset===asset) &&
      (forward || sample==='all' || (sample==='hits'?r.n>0:r.n===0)));
    const days=unique(scope.map(r=>date(r.t))).reverse();
    const selectedDay=days.includes(day)?day:'';
    const selected=scope.filter(r=>!selectedDay || date(r.t)===selectedDay)
      .sort((a,b)=>b.t.localeCompare(a.t)||a.asset.localeCompare(b.asset));
    const inputs=[['price',t('纯行情','Prices only')],['rule',t('公司规则','Company rules')],['full','GVS 04 · LLM']];
    const nonzero=selected.filter(r=>r.actual!==0);
    const rule=mae(selected,model+'rule');
    const nDays=selectedDay?1:days.length;
    return h(Fragment,null,
      h('p',{className:'boardMeta'},meta.version,' · ',meta.model,' · ',
        t('公司判读已完成 ','Company reviews completed '),human(meta.scored),' / ',human(meta.eligible),
        ' · ',t('缺评 ','Missing reviews '),human(meta.missing),
        !forward && ' · '+t('训练不足排除 ','Excluded for insufficient training data ')+human(cold)+t(' 个公司小时',' company-hours')),
      h('p',{className:'boardMeta'},forward?
        t('纯行情、公司规则和 GVS 04 须同一公司、同一小时、同一次签发且均已结算。没有匹配新闻或截止时缺评，不签发 LLM 预测。待结算按每组预测分别计数。',
          'Prices, company rules and GVS 04 must settle for the same company, hour and issue. No matching news or incomplete reviews at cutoff means no LLM forecast. Pending counts are per forecast.'):
        t('历史回放含事后补评。缺评小时不入样本。无匹配新闻的小时仅作对照，模型差异不能归因于当时的新闻。',
          'Replay includes retrospective reviews. Hours with missing reviews are excluded. Hours without matching news measure differences between models alone.')),
      h('div',{className:'boardFilters'},
        select(t('公司','Company'),asset,[['',t('全部公司','All companies')],...assets.map(k=>[k,k])],
          v=>{setCompany(v);setDay('');}),
        !forward && select(t('样本','Sample'),sample,[
          ['hits',t('有新闻且已评','Reviewed news')+' · '+human(rows.filter(r=>r.n>0&&(!asset||r.asset===asset)).length)],
          ['all',t('全部同池小时','All matched hours')],['empty',t('无匹配新闻','No matching news')]],
          v=>{setSample(v);setDay('');}),
        select(t('模型','Model'),model,[['','XGBoost'],['ridge_','Ridge']],setModel),
        select(t('起始日 UTC','Start date UTC'),selectedDay,[['',t('全部日期','All dates')],...days.map(k=>[k,k])],setDay)),
      selected.length ? h(Fragment,null,
        table(t('同样本对照','Matched comparison')+' · '+(model?'Ridge':'XGBoost'),
          [t('输入','Input'),t('公司小时','Company-hours'),t('天数 UTC','Days UTC'),'MAE (pp)',
            t('相对规则 ΔMAE (pp)','ΔMAE vs rules (pp)'),t('方向命中率','Direction accuracy')],
          inputs.map(([key,label])=>{
            const field=model+key, error=mae(selected,field);
            const hits=nonzero.filter(r=>r.actual*r[field]>0).length;
            return [label,human(selected.length),human(nDays),number(error),number(error-rule),
              nonzero.length?(100*hits/nonzero.length).toFixed(2)+'% ('+human(hits)+' / '+human(nonzero.length)+')':'—'];
          }),
          t('按公司小时等权。MAE 单位为百分点，负差值表示误差小于公司规则。方向统计排除实际收益为零的小时。',
            'Equal weight per company-hour. MAE in percentage points. Negative differences beat company rules. Direction excludes zero realised returns.')),
        table(t('逐小时对照','Hourly comparison'),
          [t('公司','Company'),t('起点 UTC','Start UTC'),t('终点 UTC','End UTC'),t('实际 %','Actual %'),
            ...inputs.map(([,label])=>label+' %'),...(forward?[t('截止 UTC','Cutoff UTC'),t('签发 UTC','Issued UTC'),
              t('三组均已结算 UTC','All settled UTC')]:[t('匹配新闻','News matches')])],
          selected.map(r=>[r.asset,utc(r.t),utc(r.target),number(r.actual),...inputs.map(([key])=>number(r[model+key])),
            ...(forward?[utc(r.cutoff),utc(r.issued),utc(r.known)]:[human(r.n)])]))) :
        h('section',{className:'panel boardBox'},h('h2',null,forward?
          t('暂无三组均已结算的公司小时','No company-hours settled across all three inputs yet'):
          t('所选范围暂无符合条件的小时','No eligible hours in this selection')),
          forward && h('p',null,meta.newsPending?
            t('已有公司 LLM 预测封存，待实际收益核验后再比较。','Sealed company LLM forecasts are awaiting verified outcomes.'):
            t('当前没有待结算的公司 LLM 预测。','No company LLM forecasts are pending.'))),
      coverage && table(t('各公司覆盖 · 全部日期','Company coverage · All dates'),
        [t('公司','Company'),t('候选小时','Candidate hours'),t('缺评小时','Incomplete reviews'),t('训练不足','Insufficient training'),
          t('已纳入小时','Included hours'),t('其中有新闻','With news'),t('无新闻对照','No-news controls'),t('判读完成 / 应评','Reviewed / eligible')],
        assets.map(k=>{
          const r=coverage[k];
          return [k,...[r.candidate,r.unscored,r.cold??0,r.nWalk,r.hits,r.noMatches].map(human),human(r.scored)+' / '+human(r.eligible)];
        })));
  }
  function Quotes({data,en}) {
    const t=text(en);
    const [all,setAll]=useState(false);
    if (!data.cloud) return h(charts.quotes);
    const rows=data.queries.quotes.rows.filter(r=>all||r.source==='cloud_chart');
    return h(Fragment,null,
      h(Scope,{value:all?'all':'cloud',onChange:k=>setAll(k==='all'),label:t('行情范围','Quote set'),
        options:[['cloud',t('云端首见','First seen in cloud')],['all',t('全部记录','All records')]]}),
      h(charts.quotes,{key:String(all),quoteRows:rows,checked:data.cloud.checked}));
  }
  function VersionTable({data,en}) {
    const t=text(en), paper=data.queries.paper.rows;
    const [day,setDay]=useState('');
    const [asset,setAsset]=useState('Brent');
    const [windowKey,setWindow] = useState('');
    const [paired,setPaired] = useState(false);
    const keyOf = r => [r.t,r.target,r.contract || r.asset,r.actual].join('|');
    const windows = new Map();
    const groups = new Map();
    const cloudDays = new Map();
    const rank = study=>study==='gvs04'?2:study==='cloud'?1:0;
    for(const row of paper) {
      const settledDay=date(row.known);
      if(!cloudDays.has(settledDay)) cloudDays.set(settledDay,{news:0,price:0,cloud:0,legacy:0});
      const daily=cloudDays.get(settledDay);
      daily[row.study==='gvs04'?row.arm:row.study==='cloud'?'cloud':'legacy']++;
      if(row.asset!==asset || day && day!==date(row.known)) continue;
      windows.set(keyOf(row),utc(row.t)+' · '+(row.contract||row.asset)+' · '+number(row.actual)+'%');
      if(windowKey && keyOf(row)!==windowKey) continue;
      const key=[row.study,row.version,row.arm].join('/');
      if(!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(row);
    }
    const days=data.history?.daily||[];
    const compare=!!data.cloud?.gvs&&['Brent','WTI','GC=F','GLD'].includes(asset);
    const entries=[...groups.values()].sort((a,b)=>rank(b[0].study)-rank(a[0].study));
    const pairs = compare&&paired ? entries.filter(rr=>rr[0].study==='gvs04').map(rr=>{
      const peer=groups.get(['gvs04',rr[0].version,rr[0].arm==='price'?'news':'price'].join('/'))||[];
      const keys=new Set(peer.map(keyOf));
      return rr.filter(r=>keys.has(keyOf(r)));
    }).filter(rr=>rr.length) : entries;
    return h(Fragment,null,
      h('div',{className:'boardFilters'},
        select(t('资产','Asset'),asset,unique(paper.map(r=>r.asset)).map(k=>[k,k]),v=>{setAsset(v);setWindow('');}),
        compare && select(t('样本','Sample'),paired?'paired':'all',[
          ['all',t('各版本全部结算','All settlements')],['paired',t('GVS 04 同小时对照','GVS 04 matched hours')]
        ],v=>setPaired(v==='paired')),
        select(t('结算日 UTC','Settled UTC'),day,[['',t('全部日期','All dates')],...days.map(r=>[r.day,r.day])],v=>{setDay(v);setWindow('');}),
        select(t('起点 UTC · 合约 · 实际收益','Start UTC · Contract · Actual return'),windowKey,
          [['',t('全部时点','All hours')],...[...windows].sort(([a],[b])=>b.localeCompare(a))],setWindow)),
      table(t('已结算版本对比','Settled model comparison'),
        [t('研究','Study'),t('版本','Version'),t('输入','Input'),t('共同小时','Matched hours'),'Ridge MAE','XGBoost MAE'],
        pairs.map(rr=>{
          const r=rr[0],gvs=r.study==='gvs04',cloud=r.study==='cloud';
          return [gvs?'GVS 04':cloud?t('云端双源规则','Cloud rules'):r.study,r.version,
            cloud||gvs?(r.arm==='news'?(gvs?t('行情与 LLM','Prices + LLM'):t('行情与新闻','Prices + news')):t('纯行情','Prices only')):r.arm,
            rr.length,number(mae(rr,'shared_heads')),number(mae(rr,'pooled_xgb'))];
        }),
        compare&&paired?t('仅含同版、同合约与同一实际收益的 LLM 和纯行情配对。MAE 单位为百分点。','Only LLM and price controls matched by version, hour, contract and realised return. MAE in percentage points.'):
        windowKey?t('同一标的、合约、时点和实际收益。MAE 单位为百分点，越小越好。','Same asset, contract, time and realised return. Lower MAE in percentage points is better.'):
        t('每行在相同时点对比两种模型的 MAE，单位为百分点。选择起点可核对各版本的同一小时。','Compare MAE in percentage points within each row. Select a start time to match versions on a single hour.')),
      table(t('全部资产 · 结算记录','All assets · Settlement log'),
        [t('结果可见日 UTC','Label first seen UTC'),...(data.cloud?.gvs?['GVS 04 · LLM',t('GVS 04 · 纯行情','GVS 04 · Prices')]:[]),
          t('云端双源规则','Cloud rules'),t('原版','Archive'),t('已结算记录','Settled records'),t('去重资产小时','Distinct asset-hours')],
        [...days].reverse().map(r=>{
          const c=cloudDays.get(r.day);
          return [r.day,...(data.cloud?.gvs?[human(c?.news||0),human(c?.price||0)]:[]),
            human(c?.cloud||0),human(c?.legacy||0),human(r.n),human(r.hours)];
        }),
        t('每个输入和版本单独计数。同一资产起点在当日只计一个资产小时。','Each input and version is counted separately. Asset start times are deduplicated within each day.')));
  }
  return function Board({data,status}) {
    const [en,language]=useState(initialLanguage);
    const [tab,setTab]=useState(locationTab);
    const [clock,setClock]=useState(Date.now);
    const [visited,setVisited]=useState([tab]);
    const t=text(en);
    const history=data?.history||{};
    const runs=history.runs||[];
    const cloud=data?.cloud;
    const g=cloud?.gvs;
    const issuer=tab==='issuer'?cloud?.issuer:null;
    const freshAt=(tab==='workflow'?cloud?.checked:null)||issuer?.checked||g?.checked||cloud?.checked||data?.at;
    const stale=Date.parse(freshAt)<clock-(forward||cloud?60:360)*60000;
    const flow=tab==='workflow', study=tab==='studies', coverage=tab==='coverage';
    const mode=flow?'Workflow':forward?'Predict':'Backtest';
    const choose=k=>{setTab(k);setVisited(v=>v.includes(k)?v:[...v,k]);};
    useEffect(()=>{
      const readHash=()=>choose(locationTab());
      window.addEventListener('hashchange',readHash);
      return ()=>window.removeEventListener('hashchange',readHash);
    },[]);
    useEffect(()=>{
      const timer=setInterval(()=>setClock(Date.now()),60000);
      return ()=>clearInterval(timer);
    },[]);
    useEffect(()=>{
      document.documentElement.lang=en?'en':'zh-CN';
      document.title='GVS 04 · '+mode+' · '+(flow?t('流程状态','Pipeline status'):forward?t('前向预测','Forward forecasts'):t('历史回测','Historical runs'));
    },[en,mode]);
    function chooseLanguage(value){
      language(value==='en');
      try{localStorage.setItem(chosenLanguage,value);}catch{}
    }
    const tabs=forward ? {
      paper:[t('预测结算','Settled forecasts'),Paper],
      coverage:[t('前向覆盖','Forward coverage'),Coverage],
      issuer:[t('公司 GVS 04','Company GVS 04'),Issuers],
      versions:[t('版本与日结','Versions & daily log'),VersionTable],
      quotes:[t('行情时效','Quote timing'),Quotes]
    } : {
      rolling:[t('滚动回测','Rolling replay'),Rolling],
      studies:[t('全量研究 · R1 / R2','Research · R1 / R2'),Studies],
      issuer:[t('公司 GVS 04','Company GVS 04'),Issuers],
      runs:[t('运行记录','Run history'),Runs],
      replay:[t('GVS 固定样本','GVS fixed sample'),charts.replay],
      versions:[t('版本对比','Versions'),GvsVersions]
    };
    tabs.sources=[t('数据源状态','Data sources'),Sources];
    if(!forward)tabs.workflow=['Workflow',Workflow];
    const links=forward?[['oil',t('两油预测','Oil forecasts')],['news',t('公司与黄金前向','Stock & gold forecasts')]]:
       [['companies',t('公司回放','Companies')],['gold',t('黄金回放','Gold')],['drivers',t('驱动因素','Drivers')],['assets',t('资产变量','Variables')]];
    const last=key=>data?.queries[key]?.rows.reduce((m,r)=>m>r.t?m:r.t,'');
    const frozen=['replay','versions'].includes(tab)&&!forward;
    const summary=tab==='issuer' ? !issuer?[]:forward?[
      t('已结算预测','Settled forecasts')+' '+human(issuer.settled)+' (LLM '+human(issuer.newsSettled)+')',
      t('待结算预测','Pending forecasts')+' '+human(issuer.pending)+' (LLM '+human(issuer.newsPending)+')',
      t('共同公司小时','Matched company-hours')+' '+human(data.queries.issuer.rows.length),
      t('待核验','Under review')+' '+human(issuer.quarantined)] : [
      t('同池公司小时','Matched company-hours')+' '+human(issuer.nWalk),
      t('其中有新闻','With news')+' '+human(issuer.hits),
      t('无新闻对照','No-news controls')+' '+human(issuer.noMatches),
      t('缺评排除','Excluded for missing reviews')+' '+human(issuer.unscored),
      t('回放完成','Replay finished')+' '+utc(issuer.backtestAt)+' UTC'] :
      g ? [g.version, ...(forward ? [
      t('GVS 已结算','GVS settled')+' '+human(g.settled)+' (LLM '+human(g.newsSettled)+')',
      t('GVS 待结算','GVS pending')+' '+human(g.pending)+' (LLM '+human(g.newsPending)+')',
      t('双源规则已结算','Cloud rules settled')+' '+human(cloud.settled),
      t('合计去重资产小时','Distinct asset-hours overall')+' '+human(history.hours)] : [
      t('GVS 资产小时','GVS asset-hours')+' '+human(g.nWalk),
      t('回测完成','Replay finished')+' '+utc(g.backtestAt)+' UTC',
      t('双源规则资产小时','Rule asset-hours')+' '+human(cloud.nWalk)])] :
      cloud ? [cloud.version, ...(forward ?
      [t('云端已结算','Cloud settled')+' '+human(cloud.settled),t('云端待结算','Cloud pending')+' '+human(cloud.pending),
        t('原版已结算','Archived settlements')+' '+human(history.settled-cloud.settled),
        t('合计去重资产小时','Distinct asset-hours overall')+' '+human(history.hours)] :
      [t('云端回测资产小时','Cloud replay asset-hours')+' '+human(cloud.nWalk),
        t('回测完成','Replay finished')+' '+utc(cloud.backtestAt)+' UTC'])] : forward?
      [t('原版已结算','Archived settlements')+' '+human(history.settled),t('去重资产小时','Distinct asset-hours')+' '+human(history.hours),t('原版快照待结算','Pending in archive')+' '+human(history.pending)] :
      [t('完成批次','Completed runs')+' '+runs.filter(r=>r.status==='complete').length,
        t('其中复用','Reused')+' '+runs.filter(r=>r.status==='complete'&&r.reused).length,
        t('失败或未完成','Failed or incomplete')+' '+runs.filter(r=>r.status!=='complete').length];
    return h(Provider,{value:en},
      h('header',null,
        h('div',{className:'head'},h('div',{className:'badge'},
          h('svg',{width:26,height:22,viewBox:'0 0 26 22',fill:'none',stroke:'currentColor',strokeWidth:2.4,'aria-hidden':true},
            h('path',{d:'M1 18L9 7L16 13L25 2'}),h('path',{d:'M16 19H25',opacity:.52})), 'GVS 04'),
          h('nav',{className:'boardNav','aria-label':t('看板','Dashboards')},
            h('a',{href:'../gvs04/','aria-current':forward||flow?undefined:'page'},'Backtest'),
            h('a',{href:'../predict/','aria-current':forward?'page':undefined},'Predict'),
            h('a',{href:'../gvs04/#workflow','aria-current':flow?'page':undefined},'Workflow'))),
        h('div',{className:'boardLang',role:'group','aria-label':'Language / 语言'},
          [['en','English'],['zh','中文']].map(([value,name])=>h('button',{key:value,lang:value,'data-lang':value,'aria-pressed':en===(value==='en'),onClick:()=>chooseLanguage(value)},name)))),
      !data&&!study&&!flow&&!coverage?h('p',{role:'alert'},t('数据暂时不可用，稍后将自动重试。','Data unavailable. Retrying automatically.')):
      h(Fragment,null,
        h('div',{className:'boardIntro'},
          h('h1',null,flow?t('流程状态','Pipeline status'):forward?t('前向预测','Forward forecasts'):t('历史回测','Historical backtests')),
          study?h('span',{className:'boardStatus'},t('历史研究 · 未部署','Past research · Not deployed')):
          h('span',{className:'boardStatus','data-live':status==='online'&&!stale,role:'status'},
            status==='online'?t('云端核验','Cloud check'):t('备用快照','Saved snapshot'),
            stale?' · '+t('更新滞后','Stale'):'',' · ',utc(freshAt),' UTC')),
        en&&!study&&h('p',{lang:'zh-CN',className:'zhContext'},flow?
          '收件、评分和签发分别计时。最近一次云端检查不代表刚刚签发。终价可用后，系统才能结算。':
          forward?'前向预测只用截止前可用的信息。待结记录不计入误差，迟到的评分不会改写已签发预测。':
          '历史回放按时间先后训练和测试。MAE 是平均绝对误差，单位为收益率百分点，越低越好。历史补评不能证明当时收到过该信息。'),
        !flow&&!study&&!coverage&&h('div',{className:'boardCounts'},summary.join('　·　')),
        forward&&cloud&&h('div',{className:'boardCounts'},
          t('最近签发（UTC） · 原规则 ','Last issued (UTC) · Rules '),utc(cloud.lastIssue),
          ' · GVS ',utc(g?.lastIssue),t(' · 公司 ',' · Companies '),utc(cloud.issuer?.lastIssue),
          ' · ',h('a',{href:'../gvs04/#workflow'},t('签发状态与时钟 →','Issuance status & clocks →'))),
        !flow&&h('nav',{className:'boardTabs','aria-label':t('详情','Views')},Object.entries(tabs).filter(([k])=>k!=='workflow').map(([k,[name]])=>
          h('button',{type:'button',key:k,'data-view':k,'aria-pressed':tab===k,onClick:()=>{
            window.location.hash=k; choose(k);
          }},name))),
        frozen&&h('div',{className:'boardNotice'},t('GVS 固定实验 · 最后样本起点','Fixed GVS study · Last sample start')+' '+utc(last('hours'))+' UTC · '+t('最新结果见滚动回测。','Recent results are under Rolling replay.')),
        visited.filter(k=>data||['workflow','studies','coverage'].includes(k)).map(k=>h('div',{key:k,hidden:k!==tab},h(tabs[k][1],{active:k===tab,en,data,history,status,clock}))),
        !flow&&h('footer',{className:'boardLinks'},h('span',null,t('专项分析','More analysis')),
          links.map(([hash,name])=>h('a',{key:hash,href:'../monitor/#'+hash},name+' ↗')))));
  };
}

const draw=mount(document.getElementById('research'),createBoard);
// The pinned release is self-contained, including when a live feed times out.
if(['studies','coverage','workflow'].includes(locationTab())) draw(null,'loading');
watch(monitor,draw);
