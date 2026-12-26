import {fetchClock} from '../board-feed.mjs?v=r3a';

const repo='jonehandson11-spec/News-AI-quant-project';
const workflows=['crawl','board-cycle','issuer-collect','price-query-pages'];
const utc=v=>Number.isFinite(Date.parse(v))?new Date(v).toISOString().slice(0,19).replace('T',' '):'—';
const n=v=>Number.isSafeInteger(v)&&v>=0?v.toLocaleString('en-US'):'—';
const fresh=(v,now)=>Number.isFinite(Date.parse(v)) && now>=Date.parse(v) && now-Date.parse(v)<=3600000;
const time=r=>Date.parse(r.updated_at);
export function runsByJob(rows) {
  if(!Array.isArray(rows))throw Error('Missing Actions history');
  return workflows.map(job=>{
    const matched=rows.filter(r=>r.path==='.github/workflows/'+job+'.yml' &&
      r.head_branch==='main' && Number.isFinite(time(r)) && Number.isSafeInteger(r.id))
      .sort((a,b)=>time(b)-time(a));
    return {job,last:matched[0],ok:matched.find(r=>r.conclusion==='success'),
      failed:matched.find(r=>['failure','timed_out','startup_failure','action_required'].includes(r.conclusion)),
      pending:matched.filter(r=>r.status!=='completed').length};
  });
}
const labels={
  complete:['已完成','Complete'],partial:['部分成功','Partial'],paused:['暂停','Paused'],
  failed:['失败','Failed'],waiting:['等待','Waiting'],held:['暂缓','Held'],
  outside_window:['不在签发窗口或已封存','Outside window or already sealed'],
  missed:['错过签发窗口','Window missed'],closed:['休市','Closed'],sealed:['已签发','Sealed'],
  missing_lags:['历史行情不足','Missing price history'],
  schedule:['定时','Scheduled'],push:['推送','Push'],workflow_dispatch:['手动触发','Manual'],
  workflow_run:['上游触发','Upstream'],in_progress:['运行中','In progress'],queued:['排队','Queued'],
  success:['成功','Success'],failure:['失败','Failure'],cancelled:['取消','Cancelled'],skipped:['跳过','Skipped'],
  crawl:['采集与联动','Collection & refresh'],'board-cycle':['回放与结算','Replay & settlement'],
  'issuer-collect':['公司公告','Company disclosures'],'price-query-pages':['网站发布','Pages release']
};

export function createWorkflow({h,useState,useEffect,Coverage}) {
  return function Workflow({en,data,status,clock,active}){
    const t=(zh,eng)=>en?eng:zh;
    const label=k=>labels[k]?.[en?1:0]||k||'—';
    const c=data?.cloud;
    const [track,select]=useState('gvs');
    const [timing,setTiming]=useState(null);
    const [actions,setActions]=useState(null);
    const [late,setLate]=useState(false);
    const tracks=[['gvs',t('两油与黄金','Oil & gold'),c?.gvs],['issuer',t('24 家公司','24 companies'),c?.issuer],
      ['rule',t('原规则','Original rules'),c]];
    const meta=tracks.find(r=>r[0]===track)[2];
    const key=track+':'+meta?.settledHash;
    useEffect(()=>{
      if(!active||!meta)return;
      let done=false;
      fetchClock(meta,track).then(value=>{if(!done)setTiming({key,value});})
        .catch(()=>{if(!done)setTiming({key,error:true});});
      return ()=>{done=true;};
    },[active,key,meta?.settled,meta?.checked]);
    useEffect(()=>{
      if(!active)return;
      let done=false,started=0;
      const refresh=async()=>{
        if(document.hidden||Date.now()-started<290000)return;
        started=Date.now();
        try {
          // A cached API response can predate the Pages build showing it.
          const bucket=Math.floor(started/300000);
          const resp=await fetch('https://api.github.com/repos/'+repo+'/actions/runs?branch=main&per_page=60&t='+bucket,
            {cache:'no-store',credentials:'omit',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(12000),redirect:'error'});
          if(!resp.ok)throw Error('Unavailable');
          const body=await resp.json(), rows=runsByJob(body.workflow_runs);
          if(!done)setActions({rows,at:new Date().toISOString(),count:body.workflow_runs.length});
        }catch{if(!done)setActions({error:true});}
      };
      refresh();
      const id=setInterval(refresh,300000);
      document.addEventListener('visibilitychange',refresh);
      return ()=>{done=true;clearInterval(id);document.removeEventListener('visibilitychange',refresh);};
    },[active]);
    const aligned=timing?.key===key?timing:null;
    const stamp=aligned?.value;
    const heading=(title,desc)=>h('div',{className:'wfHeading'},h('h2',null,title),h('p',null,desc));
    const card=(id,title,main,detail,foot,warn=false)=>h('div',{className:'wfCard','data-warn':warn},
      h('span',null,id+'  /  '+title),h('strong',null,main),h('div',null,detail),h('small',null,foot));
    const table=(headers,rows)=>h('div',{className:'boardScroll'},h('table',null,
      h('thead',null,h('tr',null,headers.map((v,i)=>h('th',{key:i,scope:'col'},v)))),
      h('tbody',null,rows.map((r,j)=>h('tr',{key:j},r.map((v,i)=>h('td',{key:i},v)))))));
    const feeds=(c?.sources||[]).filter(r=>['sina','bbc','ft'].includes(r.name));
    const latest=feeds.filter(r=>r.name!=='ft'&&r.received).sort((a,b)=>Date.parse(b.received)-Date.parse(a.received))[0];
    const prices=(c?.sources||[]).filter(r=>!feeds.includes(r));
    const stalePrices=prices.filter(r=>!fresh(r.at,clock)).length;
    const tag=track==='rule';
    const audit=meta&&status==='online'&&fresh(meta.checked,clock);
    const ref=r=>r?h('a',{href:'https://github.com/'+repo+'/actions/runs/'+r.id},utc(r.updated_at)):'—';
    return h('section',{className:'nqFlow'},
      h('div',{className:'wfStrip'},
        h('a',{href:'#studies'},h('b',null,'Past'),t('封存研究 · 21,811 版 · R1 / R2 未部署','Frozen research · 21,811 editions · R1 / R2 not deployed')),
        h('a',{href:'../predict/'},h('b',null,'Live'),t('事前签发与结算 · 模拟预测','Forward issuance & settlement · Paper forecasts'))),
      heading(t('云端处理进度','Cloud processing'),t('各环节独立更新，时间均为 UTC。最近收到的新闻不一定用于最近一次预测。','Each stage updates independently in UTC. The latest article may postdate the latest forecast.')),
      h('div',{className:'wfChoice'},tracks.map(([id,name])=>h('button',{key:id,type:'button','aria-pressed':id===track,onClick:()=>select(id)},name))),
      !meta?h('p',{role:'status'},t('当前快照没有这条链路，不能核实进度。','This snapshot cannot verify the selected track.')):
      h('div',null,
        h('p',{className:'wfMeta'},audit?t('云端检查','Cloud check'):t('检查滞后或使用缓存','Stale check or cached data'),'  ',utc(meta.checked),'  ·  ',meta.version,'  ·  ',tag?c.signalVersion:meta.protocol,'  ·  ',tag?'Shared Ridge / XGBoost':meta.model),
        h('div',{className:'wfCards'},
          card('01',t('新闻实收','News received'),utc(latest?.received),t('新浪与 BBC 最近实收','Latest Sina / BBC receipt'),t('FT 暂停新增，仅保留历史','FT paused · Archive only'),!fresh(latest?.received,clock)),
          card('02',t('判读','Review'),tag?t('规则评分','Rules'):n(meta.scored)+' / '+n(meta.eligible),
            tag?c.signalVersion:t('待评或缺评 ','Pending or missing ')+n(meta.missing),
            tag?t('不使用 LLM','No LLM'):t('最近完成 ','Last scored ')+utc(meta.latestScore),!tag&&meta.missing>0),
          card('03',t('签发检查','Issuance check'),label(meta.issue),t('上次签发 ','Last issued ')+utc(meta.lastIssue),
            audit&&fresh(meta.lastIssue,clock)?t('最近一小时内已签发','Issued in the last hour'):t('最近一小时无可核实的新签发','No verified issue in the last hour'),!audit||!fresh(meta.lastIssue,clock)),
          card('04',t('结算记录','Outcomes'),n(meta.settled)+t(' 已结',' settled'),n(meta.pending)+t(' 待结 · ',' pending · ')+n(meta.quarantined)+t(' 隔离',' quarantined'),
            tag?t('按预测记录计','Forecast records'):t('其中新闻组已结 ','News arm settled ')+n(meta.newsSettled),meta.quarantined>0)),
        h('p',{className:'wfNote'},tag?'':t('评分包最近签收 ','Review package received ')+utc(meta.lastReceipt)+'  ·  ',
          t('最近回放完成 ','Replay completed '),utc(meta.backtestAt),'  ·  ',n(meta.nWalk),t(' 个资产小时',' asset-hours'),
          t('。评分按任务、结算按模型组记录计数。',' · Reviews count tasks. Settlements count model-arm records.')),
        en&&h('p',{lang:'zh-CN',className:'zhContext'},tag?'规则组无需 LLM 评分。':'应评 '+n(meta.eligible)+' 份，已评 '+n(meta.scored)+' 份，待评或缺评 '+n(meta.missing)+' 份。','已结 '+n(meta.settled)+' 条，待结 '+n(meta.pending)+' 条。各组按预测记录计数。'),
        h('div',{className:'wfBlock'},heading(t('最近终价可用的一笔已结预测','A settled forecast with the latest known outcome'),
          t('以下五个时刻来自同一条已核验记录。终价可用后才能结算，系统未单列结算执行时刻。','All five times come from one verified row. The settlement job time is not recorded separately from outcome availability.')),
          stamp?h('div',{className:'wfTimeline'},[['cutoff','输入截止','Input cutoff'],['issued','签发','Issued'],['t','预测起点','Start'],['target','目标时点','Target'],['known','终价可用','Outcome known']].map(([k,a,b])=>
            h('div',{key:k},h('span',null,t(a,b)),h('time',{dateTime:stamp[k]},utc(stamp[k]))))):
            h('p',{role:'status'},!aligned?t('核验结算摘要中…','Verifying settlement digest…'):aligned.error?t('无法核验此批次，暂不展示时钟。','Clocks withheld until this batch verifies.'):t('暂无结算记录。','No settlements yet.')),
          h('p',{className:'wfNote'},t('只有截止前实际收到并已可用的评分才能入模。历史补评不改签，待结不计入误差。','Only reviews available by cutoff qualify. Late scores never rewrite a forecast. Pending outcomes are excluded from errors.')))),
      h(Coverage,{en,data,status,clock,active,compact:true}),
      c&&h('div',{className:'wfBlock'},heading(t('来源与行情时效','Source and price coverage'),
        t('已收行情中，距今超过一小时或时间未知的资产 ','Quotes over an hour old or undated ')+n(stalePrices)+' / '+n(prices.length)+t('。休市可能产生间隔，检查成功不代表有新报价。',' · Market closures can cause gaps. A check does not imply a new quote.')),
        table([t('来源','Source'),t('采集状态','Collection'),t('批次检查','Batch check'),t('最近实收','Last received'),t('批次条数','Batch size')],
          feeds.map(f=>[f.name==='sina'?t('新浪财经','Sina Finance'):f.name.toUpperCase(),label(f.status),utc(f.at),utc(f.received),n(f.n)])),
        h('a',{href:'../predict/#quotes'},t('查看分资产行情时效 →','Quote timing by asset →'))),
      h('div',{className:'wfBlock'},heading(t('自动任务','Scheduled jobs'),t('网页打开时每分钟检查结果，任务状态约每五分钟刷新。计划周期可能因排队延迟。','The visible board checks results every minute and jobs every five minutes. Scheduled jobs can be delayed.')),
        actions?.rows?h('div',null,
          table([t('任务','Job'),t('最近触发方式','Trigger'),t('最近状态','Last state'),t('最近更新','Updated'),t('最近成功','Success'),t('最近失败','Failure'),t('未结束','Active')],
            actions.rows.map(r=>[label(r.job),label(r.last?.event),label(r.last?.conclusion||r.last?.status),ref(r.last),ref(r.ok),ref(r.failed),r.last?n(r.pending):'—'])),
          h('p',{className:'wfNote'},t('读取于 ','Read at '),utc(actions.at),t('。限主分支最近 ',' · Latest '),actions.count,t(' 次运行，横线表示窗口内无记录。成功不保证每个来源完整。',' main runs. Dashes mean no record in this window. A successful job may still have partial feeds.'))):
          h('p',{role:'status'},actions?.error?t('暂时无法读取任务状态，不能确认是否成功。','Job status unavailable. Success is unconfirmed.'):t('正在读取公开任务状态…','Loading public job status…')),
        h('a',{href:'https://github.com/'+repo+'/actions'},t('完整运行记录 ↗','All runs ↗'))),
      h('details',{className:'wfBlock'},h('summary',null,t('合成演示 · 截止前后如何处理同一篇稿件','Synthetic demo · How cutoff affects one review')),
        h('p',null,t('假设 09:30 收件，09:45 截止，预测 10:00 至 11:00。此例不读写真实记录。','Example only. Received at 09:30, cutoff at 09:45, forecast from 10:00 to 11:00. No live records are read or written by the demo.')),
        h('label',null,h('input',{type:'checkbox',checked:late,onChange:e=>setLate(e.target.checked)}),' ',t('模拟评分延迟','Simulate a late score')),
        h('p',{'aria-live':'polite'},late?t('09:48 可用 · 错过截止，排除本次输入。','Available 09:48 · Missed cutoff. Excluded.'):t('09:42 可用 · 通过时间检查，仍需证据合格。','Available 09:42 · Timing passes. Evidence must still qualify.'))));
  };
}
