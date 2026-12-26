// Frozen aggregate research. Fail closed here without affecting the live monitor.
const PIN='42cdfcc3c7d62242907b120dc3f00d8cb41c3757f7d5455bd26c1d89e2eba45b'
const URL_DATA=new URL('./research-v1.json',import.meta.url)
async function load(signal){
  const res=await fetch(URL_DATA,{signal,credentials:'omit',cache:'no-cache'})
  if(!res.ok) throw Error('HTTP')
  const bytes=await res.arrayBuffer()
  const digest=await globalThis.crypto.subtle.digest('SHA-256',bytes)
  if(Array.from(new Uint8Array(digest),v=>v.toString(16).padStart(2,'0')).join('')!==PIN) throw Error('Digest')
  const data=JSON.parse(new TextDecoder().decode(bytes))
  if(data.schema!==1||data.version!=='2026-12-26.1'||data.gvs.rows.length!==120||
     data.r1.rows.length!==344||data.r2.rows.length!==10) throw Error('Schema')
  return data
}
const fixed=(x,n=6)=>x==null?'—':x.toFixed(n)
const signed=(x,n=6)=>(x>0?'+':'')+fixed(x,n)
const percent=x=>x==null?'—':fixed(100*x,2)+'%'
const count=x=>x.toLocaleString('en-US')
const unique=list=>[...new Set(list)]
const modelName={ridge:'Shared Ridge',xgb:'XGBoost'}
export function createStudies({h,useState,useEffect}){
  const div=(c,...kids)=>h('div',{className:c},...kids)
  return function Studies({en}){
    const t=(zh,eng)=>en?eng:zh
    const [data,setData]=useState(null)
    const [retry,setRetry]=useState(0)
    const [tab,setTab]=useState('gvs')
    const [choices,setChoices]=useState({gvs:['all','1h'],r1:['GC=F','1d'],r2:['GC=F','1h']})
    useEffect(()=>{
      let active=true
      const controller=new AbortController()
      load(controller.signal).then(result=>{if(active)setData(result)}).catch(()=>{if(active)setData(false)})
      return ()=>{active=false;controller.abort()}
    },[retry])
    if(data===null)return h('div',{className:'nqStudies nqStudyNotice',role:'status'},t('正在核验研究快照…','Verifying research snapshot…'))
    if(!data)return h('div',{className:'nqStudies nqStudyNotice',role:'alert'},
      t('研究快照未通过校验，已隐藏研究指标。其他视图可继续使用。','Research snapshot could not be verified. Study metrics are hidden. Other views remain available.'),
      h('button',{type:'button',onClick:()=>{setData(null);setRetry(retry+1)}},t('重试','Retry')))
    const [asset,hz]=choices[tab],study=data[tab],isG=tab==='gvs',isR1=tab==='r1',isR2=tab==='r2'
    const switchChoice=(a,f)=>setChoices({...choices,[tab]:[a,f]})
    const tabs={gvs:t('GVS 04 · 全量复评','GVS 04 · Full rescore'),r1:t('R1 · 收益分布','R1 · Return distribution'),r2:t('R2 · 黄金基线','R2 · Gold baselines')}
    const assets=unique(study.rows.map(r=>r.asset)),periods=unique(study.rows.map(r=>r.horizon))
    const period={'1h':t('1 小时','1 hour'),'1d':t('1 交易日','1 day'),'5d':t('5 交易日','5 days')}
    const labels={all:t('全部资产','All assets'),companies:t('公司合计','Equities'), 'GC=F':t('黄金期货 · GC=F','Gold futures · GC=F')}
    const name=a=>labels[a]||a
    const rows=study.rows.filter(r=>r.asset===asset&&r.horizon===hz)
    const arm=k=>rows.find(r=>r.arm===k)
    const pp=t(' 个百分点',' pp')
    const buttons=(keys,labels,active,change,aria)=>h('div',{className:'nqsButtons',role:'group','aria-label':aria},
      keys.map(k=>h('button',{type:'button',key:k,'aria-pressed':active===k,onClick:()=>change(k)},labels[k])))
    const label=(title,body)=>div('nqsField',h('span',null,title),body)
    const note=(s)=>h('p',{className:'nqsNote'},s)
    const table=(headers,body)=>h('div',{className:'nqsScroll',tabIndex:0,role:'region','aria-label':tabs[tab]},
      h('table',null,h('thead',null,h('tr',null,headers.map((v,i)=>h('th',{scope:'col',key:i},v)))),
        h('tbody',null,body.map(([title,...cells])=>h('tr',{key:title},h('th',{scope:'row'},title),cells.map((v,i)=>h('td',{key:i},v)))))))
    const fact=(title,number)=>div('nqsFact',h('small',null,title),h('strong',null,number))
    const facts=isG?div('nqsFacts',fact(t('统一评分版本数','Editions scored'),count(data.gvs.total)),
      fact(t('来自 LTC','From LTC'),count(data.gvs.ltc)),fact(t('关联稿件','At least one match'),count(data.gvs.relevant))):null
    const limiter=isR2?div('nqsWarning',h('strong',null,t('公告效应尚未验证','Release effect remains untested')),
       h('p',null,t('可证实事前收到的日历样本 '+study.calendarEligible+' 个。另有 '+study.calendarProxy+' 个历史排期代理，仅供探索，不能用来证明提前知道了公告。','Eligible advance calendar records · '+study.calendarEligible+'. The '+study.calendarProxy+' reconstructed calendar observations cannot establish what was known before release.'))):
       hz==='5d'?div('nqsWarning',t('仅含不重叠五日窗口。Brent、2222.SR、ATD.TO 和 CNQ.TO 未达到样本要求，汇总不含这四个标的。','Non-overlapping five-day windows only. Brent, 2222.SR, ATD.TO and CNQ.TO lack sufficient coverage and are excluded from totals.')):null
    const heading=isG?t('换成分层评分后，收益误差如何变化？','What changes with layered scoring?'):
      isR1?t('方向与幅度分开预测，新闻提供了什么？','What does news add to direction and magnitude?'):
      t('黄金的时段与市场状态校正','Gold by time of day and market regime')
    const desc=isG?t('同一合并新闻库、同一批价格标签。分层 GVS 同时改变相关稿件选择与特征结构，差异不能全部归因于 LLM。','Same merged archive and price labels. Layered GVS changes both article selection and features. Differences cannot be attributed solely to the LLM.'):
      isR1?t('A 仅用行情和时间，B 增加事件热度与时效，C 再加语义。D 使用历史方向频率与波动率缩放，作为独立对照。','A uses market and time features. B adds event activity and recency. C adds semantics. D is a separate benchmark based on historical direction frequency and volatility scaling.'):
      t('T 在 A 的基础上按美东时段校正，M 再区分趋势与波动状态。两者只改尺度。F₀ 独立校正 R1 的 D。日频固定美东中午，不能比较早晚时段。','T adjusts A for US Eastern time bands. M adds trend and volatility regimes. Both change scale only. F₀ separately adjusts R1 D. Daily observations at noon ET cannot identify morning versus afternoon effects.')
    function details(){
      if(!rows.length)return div('nqsMissing',t('当前组合没有合格样本。请切换资产或周期。','No eligible observations for this selection. Choose another asset or horizon.'))
      const {n,days}=rows[0]
      const variants=isG?rows.map(r=>[modelName[r.model],r.rule,r.layers,r.ruleAccuracy,r.accuracy]):
        (isR1?[['B','A'],['C','B'],['C','A'],['D','A']]:[['T','A'],['M','T'],['M','A'],['F0','A']]).map(([a,b])=>{
          const before=arm(b),after=arm(a)
          return [b+' → '+a,before.mag,after.mag,before.ba,after.ba]
        })
      const scale=Math.max(...variants.map(x=>Math.abs(x[2]-x[1])),1e-12)
      const title=isG?t('分层 GVS 减原规则','Layered GVS minus rules'):t('后者减前者','Second minus first')
      const diffLabel=isG?t('收益 MAE 差','Return MAE Δ'):t('幅度 MAE 差','Magnitude MAE Δ')
      const chart=div('nqsChart',
        div('nqsRow nqsHead',h('span',null,title),h('span',null,t('← 误差降低　　误差增加 →','← Lower error　Higher error →')),h('span',null,diffLabel),h('span',null,isG?t('准确率差','Accuracy Δ'):t('平衡准确率差','Balanced acc. Δ'))),
        ...variants.map(([v,x,y,b,a])=>{
          const diff=y-x,w=50*Math.abs(diff)/scale
          return h('div',{className:'nqsRow',key:v},h('b',null,v),
            div('nqsTrack',h('i',{className:diff>0?'nqsWorse':'nqsBetter',style:{width:w+'%',left:(diff<0?50-w:50)+'%'}})),
            h('span',{className:diff<0?'nqsBetter':diff>0?'nqsWorse':''},signed(diff)),
            h('span',null,a==null||b==null?'—':signed((a-b)*100,3)))
        }),
        note(t('两列差值均以百分点计。误差差值为负更好，准确率差值为正更好。图条按当前最大误差差值的绝对值缩放。','Both deltas are in pp. Negative error changes and positive accuracy changes are favorable. Bar lengths are scaled to the largest absolute error change shown.')))
      const ma=t('幅度 MAE','Magnitude MAE'),sa=t('收益 MAE','Return MAE')
      const armName=isR1?{A:t('A · 行情','A · Market'),B:t('B · 热度','B · Activity'),C:t('C · 语义','C · Semantics'),D:t('D · 简单基准','D · Simple baseline')}:
        {A:t('A · 行情','A · Market'),T:t('T · 时段','T · Time'),M:t('M · 市场状态','M · Regime'),F0:t('F₀ · 星期与时段','F₀ · Weekday and time'),slot:t('时段中位数','Time-slot median')}
      const grid=isG?table([t('模型','Model'),t('纯行情 MAE','Market MAE'),t('规则 MAE','Rule MAE'),t('分层 MAE','Layered MAE'),t('规则准确率','Rule accuracy'),t('分层准确率','Layered accuracy')],
        rows.map(r=>[modelName[r.model],fixed(r.price),fixed(r.rule),fixed(r.layers),percent(r.ruleAccuracy),percent(r.accuracy)])):
        table([t('输入','Input'),ma,sa,t('平衡准确率','Balanced accuracy'),t('方向 Brier','Direction Brier')],
          rows.map(r=>[armName[r.arm],fixed(r.mag),fixed(r.signed),percent(r.ba),fixed(r.brier)]))
      const describe=(v,unit=' 个百分点')=>Math.abs(v)<0.0000005?'基本不变':(v>0?'增加 ':'减少 ')+fixed(Math.abs(v))+unit
      const chinese=isG?
        '相同样本下，以规则评分为基准，换用分层 GVS 后，'+rows.map(r=>modelName[r.model]+' 的收益 MAE '+describe(r.layers-r.rule)).join('，')+'。MAE 越小越好。':
        isR1?'加入热度与语义后，相比纯行情，幅度误差'+describe(arm('C').mag-arm('A').mag)+'。平衡准确率取上涨和下跌命中率的平均值，Brier 越小表示概率误差越小。':
        '加入时段与市场状态后，相比基础模型，黄金幅度误差'+describe(arm('M').mag-arm('A').mag)+'。相比同一时段的历史中位数，误差'+describe(arm('M').mag-arm('slot').mag)+'。公告日历尚无可证实的事前样本。'
      return div('nqsResults',
        div('nqsMeta',h('strong',null,name(asset)+' · '+period[hz]),h('span',null,t(count(n)+' 个资产时点 · '+count(days)+' 个交易日期',count(n)+' asset windows · '+count(days)+' session dates'))),
        en&&h('p',{lang:'zh-CN',className:'zhContext','aria-live':'polite'},chinese),
        chart,grid,
        isR1?div('nqsBase',t('时段中位数的幅度 MAE','Time-slot magnitude MAE')+' '+fixed(rows[0].slot)+'　·　'+t('不变价的收益 MAE','Unchanged-price return MAE')+' '+fixed(rows[0].zero)):null,
        note(isG?t('收益 MAE 的单位为百分点。方向准确率剔除实际零收益。原规则为 dual-text-v1，采用与分层评分相同的合库版本。','Return MAE is in percentage points. Direction accuracy excludes actual zero returns. The dual-text-v1 rules use the same merged archive as layered scoring.'):
          t('MAE 单位为百分点，幅度指绝对收益，收益列使用带符号中位数。方向平衡准确率是实际涨、跌两组命中率的均值，剔除平盘。Brier 衡量概率误差，越小越好。','MAE is in pp. Magnitude is absolute return. Return MAE uses the signed median. Balanced accuracy averages hit rates on up and down moves, excluding flat outcomes. Lower Brier scores indicate lower probability error.')),
        isR2?note(t('R2 的 MAE 与 Brier 按交易日期等权，平衡准确率按全部时点计算。时段中位数仅预测幅度。','R2 MAE and Brier weight dates equally. Balanced accuracy pools windows. The time-slot median predicts magnitude only.')):null)
    }
    return h('section',{className:'nqStudies','aria-label':t('研究快照','Research snapshots')},
      div('nqsTop',buttons(Object.keys(tabs),tabs,tab,setTab,t('切换研究','Select study')),h('a',{href:'./research-manifest.json',target:'_blank',rel:'noopener'},t('版本清单 ↗','Version manifest ↗'))),
      div('nqsPanel',h('h2',null,heading),note(desc),facts,
        div('nqsControls',label(t('资产','Asset'),h('select',{'aria-label':t('资产','Asset'),value:asset,disabled:assets.length===1,onChange:e=>switchChoice(e.target.value,hz)},assets.map(a=>h('option',{key:a,value:a},name(a))))),
          label(t('预测周期','Horizon'),buttons(periods,period,hz,f=>switchChoice(asset,f),t('预测周期','Horizon')))),
        limiter,details(),
        div('nqsFooter',note(t('旧样本回放，历史补评不代表当时已收到或已评分。仅展示汇总结果，不能据此判定稳定提升或真实前向表现。','Previously examined historical samples. Retrospective scoring does not establish timely receipt or scoring. Aggregates cannot establish stable gains or live performance.')),
          h('span',null,study.version+(isG?' · '+data.gvs.model:'')+' · '+data.version),
          h('span',null,t('快照导出时间（非行情时间）','Snapshot export time, not market time')+' '+data.asOf.replace('T',' ').replace('Z',' UTC')))))
  }
}
