import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {combine} from './board-feed.mjs';
import {assetsFor,seriesFor,decodeDaily,dailyFor} from './gvs04/series.mjs';
import {commonRows,errorText,limitView,magnify,split,transform} from './gvs04/chart.mjs';

test('zoom around the pointer, clamp both boundaries and support tiny samples',()=>{
  assert.deepEqual(magnify(497,[425,72],.5,1),[461,36]);
  assert.deepEqual(magnify(497,[0,72],.5,0),[0,36]);
  assert.deepEqual(limitView(497,-8,1000),[0,497]);
  assert.deepEqual(limitView(2,8,1),[0,2]);
  assert.deepEqual(limitView(0,0,72),[0,0]);
});
test('gaps and contract changes break traces and all return views preserve missing data',()=>{
  const a={t:'2026-10-12T10:00:00Z',contract:'A'},b={...a,t:'2026-10-12T11:00:00Z'};
  assert.equal(split(a,b),false);
  assert.equal(split(a,{...b,contract:'B'}),true);
  assert.equal(split(a,{...a,t:'2026-10-12T12:00:00Z'}),true);
  for(const view of ['return','direction','magnitude'])assert.equal(transform(null,view),null);
  assert.equal(transform(-.12,'direction'),-1);
  assert.equal(transform(-.12,'magnitude'),.12);
});
test('only common rows drive metrics, with a separate non-flat direction denominator',()=>{
  const rows=[{actual:0,model:.2,price:0},{actual:.1,model:null,price:0},{actual:-1,model:0,price:.5}];
  assert.deepEqual(commonRows(rows,['actual','price'],'return'),rows);
  assert.deepEqual(commonRows(rows,['actual','model','price'],'return'),[rows[0],rows[2]]);
  assert.deepEqual(commonRows(rows,['actual','model','price'],'direction'),[rows[2]]);
});

const load=folder=>JSON.parse(gunzipSync(readFileSync(new URL('./'+folder+'/results.json.gz',import.meta.url))));
const past=load('gvs04'), forward=load('predict');
const xgb='pooled_xgb', ridge='shared_heads';
const dailyBytes=readFileSync(new URL('./gvs04/daily-v1.json',import.meta.url));
test('daily snapshot is pinned, contains only rounded returns and is excluded from Forward', async()=>{
  const d=await decodeDaily(dailyBytes);
  await assert.rejects(decodeDaily(dailyBytes.subarray(1)),/digest/);
  assert.deepEqual(Object.keys(d).sort(),['columns','horizon','schema','series','type','unit','version']);
  assert.deepEqual(d.columns,['startUTCMinute','endUTCMinute','contract','actual','xgb','ridge','xgbPrice','ridgePrice']);
  assert.deepEqual(Object.keys(d.series).sort(),assetsFor(null,'backtest').sort());
  assert.deepEqual(dailyFor(d,'predict','Brent',xgb),[]);
  assert.deepEqual(dailyFor(d,'backtest','Brent','unknown'),[]);
  assert.deepEqual(seriesFor(d,'backtest','Brent',xgb),[]);
  assert.equal(errorText(.8507,.4192),'+0.4315 pp');
  assert.equal(errorText(-.02,.08),'-0.1000 pp');
  assert.equal(errorText(-.02,.08,false),'0.1000 pp');
  for(const block of Object.values(d.series))for(const r of block){
    assert.equal(r.length,8);
    assert.ok(r[2]===null || /^(BZ|CL|GC)[A-Z]\d\d\.(NYM|CMX)$/.test(r[2]));
    for (const v of r.slice(3)){
      assert.ok(Number.isFinite(v));
      assert.equal(v,Number(v.toFixed(Math.abs(v)<.00005?5:4)));
    }
  }
});
test('paired daily rows reproduce all 60 published model summaries within rounding tolerance',async()=>{
  const d=await decodeDaily(dailyBytes);
  const g=JSON.parse(readFileSync(new URL('./gvs04/research-v1.json',import.meta.url))).gvs;
  assert.equal(g.version,d.version);
  const groups=g.rows.filter(r=>r.horizon==='1d');
  assert.equal(groups.length,60);
  for(const family of [xgb,ridge]){
    const groupsByAsset=Object.entries(d.series).map(([asset])=>[asset,dailyFor(d,'backtest',asset,family)[0].rows]);
    for(const group of groups.filter(r=>r.model===(family===ridge?'ridge':'xgb'))){
      const rows=groupsByAsset.filter(([k])=>group.asset==='all'||group.asset===k||
        (group.asset==='companies'&&!['Brent','WTI','GC=F','GLD'].includes(k))).flatMap(([,a])=>a);
      assert.equal(rows.length,group.n);
      assert.equal(new Set(rows.map(r=>r.t.slice(0,10))).size,group.days);
      const mae=k=>rows.reduce((s,r)=>s+Math.abs(r[k]-r.actual),0)/rows.length;
      assert.ok(Math.abs(mae('model')-group.layers)<.000101,group.asset);
      assert.ok(Math.abs(mae('price')-group.price)<.000101,group.asset);
      const nonzero=rows.filter(r=>r.actual!==0);
      assert.ok(Math.abs(nonzero.filter(r=>r.actual*r.model>0).length/nonzero.length-group.accuracy)<.00000051);
    }
  }
});
test('daily traces follow matching target times through weekends and DST, breaking on rolls and missing sessions',async()=>{
  const d=await decodeDaily(dailyBytes);
  let total=0,gaps=0,dst=0,weekends=0;
  for(const asset of Object.keys(d.series)){
    const rows=dailyFor(d,'backtest',asset,xgb)[0].rows;
    for(const [i,r] of rows.entries()){
      assert.equal(r.horizon,'1d');assert.equal(r.issued,undefined);
      const elapsed=(Date.parse(r.target)-Date.parse(r.t))/3600000;
      assert.ok([24,48,72,73,96].includes(elapsed));total++;
      if(i){
        const prev=rows[i-1];
        assert.ok(prev.target<=r.t);
        const gap=split(prev,r);
        assert.equal(gap,prev.target!==r.t||prev.contract!==r.contract);
        if(gap)gaps++;
        if(!gap&&Date.parse(r.t)-Date.parse(prev.t)===73*3600000)dst++;
        if(!gap&&Date.parse(r.t)-Date.parse(prev.t)===72*3600000)weekends++;
      }
    }
  }
  assert.equal(total,3078);assert.equal(gaps,31);assert.ok(dst>0&&weekends>0);
});
const historical=(data=past,asset='Brent',model=xgb)=>seriesFor(data,'backtest',asset,model);
const forecast=(data=forward,asset='Brent',model=xgb)=>seriesFor(data,'predict',asset,model);
const stamp='2026-12-22T14:00:00Z';
const issue={asset:'Brent',t:'2026-12-22T12:00:00Z',target:'2026-12-22T13:00:00Z',
  contract:'BZH27.NYM',cutoff:'2026-12-22T11:45:00Z',issued:'2026-12-22T11:46:00Z',
  known:'2026-12-22T13:05:00Z',study:'gvs04',version:'v1',mask:'sina,bbc',
  actual:0,arm:'news',pooled_xgb:-.24,shared_heads:.13};
const control={...issue,arm:'price',known:'2026-12-22T13:07:00Z',pooled_xgb:0,shared_heads:-.42};
const paper=(...rows)=>({queries:{paper:{rows}}});
const cloud={schema:1,version:'rule-v1',checked:stamp,sources:[],nWalk:0,backtestAt:stamp,
  settled:0,nBars:0,pending:0};
const gvs={version:'v1',checked:stamp,backtestAt:stamp,nWalk:1,settled:2,newsSettled:1,pending:0};

test('all 28 assets stay visible, including the four with no archived forward issues',()=>{
  const symbols=assetsFor(forward,'predict');
  assert.equal(symbols.length,28);
  assert.deepEqual(symbols.slice(0,4),['Brent','WTI','GC=F','GLD']);
  assert.deepEqual(symbols,assetsFor(past,'backtest'));
  assert.deepEqual(symbols.filter(a=>!forecast(forward,a).length),['0386.HK','0857.HK','0883.HK','2222.SR']);
  assert.deepEqual(seriesFor(undefined,'predict','WTI',ridge),[]);
  assert.deepEqual(historical(forward),[]);
  assert.deepEqual(forecast(past),[]);
});

test('pinned GVS m0/m15 hours stay ordered, in percent and strictly separate by model and phase',()=>{
  for(const model of [xgb,ridge]) {
    let count=0;
    for(const a of ['Brent','WTI','GC=F','GLD']) {
      const [original,december]=historical(past,a,model);
      assert.equal(original.rows.length,a==='GLD'?75:497);
      assert.match(original.label,/Frozen · Original/);
      assert.match(december.label,/December/);
      for(const s of [original,december]) {
        const byTime=new Map(past.queries.hours.rows.filter(r=>r.asset===a && r.model===model).map(r=>[r.t,r]));
        assert.equal(s.horizon,'1h');
        let last='';
        for(const row of s.rows) {
          const r=byTime.get(row.t);
          assert.ok(last<row.t);
          last=row.t;
          assert.deepEqual([row.actual,row.model,row.price,row.contract,row.issued,row.known],
            [r.actual,r.m15,r.m0,r.contract,null,null]);
          count++;
        }
      }
    }
    assert.equal(count,2303);
  }
});

test('walk offers only row-level XGBoost and never projects raw price fields',()=>{
  const rows=assetsFor(past,'backtest').flatMap(a=>historical(past,a))
    .filter(s=>s.source==='Rules').flatMap(s=>s.rows);
  assert.equal(rows.length,5778);
  assert.ok(rows.every(r=>!('start' in r || 'end' in r) && r.target>r.t));
  assert.deepEqual(historical(past,'SHEL',ridge),[]);
  assert.equal(historical(past,'SHEL')[0].rows[0].contract,'SHEL');
});

test('archived forward controls never supply other studies or an unverified futures contract',()=>{
  const all=assetsFor(forward,'predict').flatMap(a=>forecast(forward,a));
  assert.equal(all.filter(s=>s.version==='487de09f5bef').flatMap(s=>s.rows).length,16);
  const [news,only]=forecast();
  assert.equal(news.rows.length,5);
  assert.equal(only.rows.length,8);
  assert.ok(news.rows.every(r=>Number.isFinite(r.price) && Number.isFinite(r.model)));
  assert.ok(only.rows.every(r=>r.model===null));
  assert.ok(forecast(forward,'SHEL')[0].rows.every(r=>r.price===null));
  assert.deepEqual(forecast(paper({...issue,contract:null})),[]);
});

test('verified feeds take precedence, without duplicating matching frozen hours or borrowing replay clocks',()=>{
  const walk={...issue,period:'cloud',phase:'archive',full:1,price:2,no_ft:3,
    ridge_full:4,ridge_price:5,ridge_no_ft:6};
  const data=combine('backtest',past,{...cloud,gvs},{at:stamp,version:cloud.version,walk:[],runs:[]},
    [],undefined,{at:stamp,version:gvs.version,walk:[walk],coverage:{byPhase:[]}});
  const segments=historical(data,'Brent',ridge);
  assert.equal(segments.length,2);
  assert.equal(segments[0].label,'GVS 04 · Original');
  assert.equal(segments[1].label,'GVS 04 · Frozen · December');
  const [r]=segments[0].rows;
  assert.deepEqual([r.model,r.price,r.known,r.issued],[4,5,null,null]);
});

test('board-feed commitments are paired on their own clocks and never coerce a genuine zero to null',()=>{
  const data=combine('predict',forward,{...cloud,gvs},[],[],undefined,[issue,control]);
  const [s]=forecast(data),[r]=s.rows;
  assert.equal(s.source,'GVS 04');
  assert.deepEqual([r.actual,r.model,r.price,r.known],[0,-.24,0,control.known]);
  const [rr]=forecast(data,'Brent',ridge)[0].rows;
  assert.deepEqual([rr.model,rr.price],[.13,-.42]);
});

test('never join by timestamp alone or fill a missing prediction from another version',()=>{
  for(const diff of [{issued:'2026-12-22T11:47:00Z'},{mask:'bbc'},{version:'v2'},{study:'cloud'},
    {contract:'BZG27.NYM'},{cutoff:'2026-12-22T11:44:00Z'}]) {
    const groups=forecast(paper({...control,...diff},issue));
    assert.equal(groups.length,2);
    assert.equal(groups[0].rows[0].price,null);
    assert.equal(groups[1].rows[0].model,null);
    assert.notEqual(groups[0].id,groups[1].id);
  }
  assert.deepEqual(forecast(paper(control,{...issue,actual:.01})),[]);
  assert.deepEqual(forecast(paper(issue,{...issue,pooled_xgb:1},control)),[]);
  assert.equal(forecast(paper(issue,issue,control,control))[0].rows.length,1);
});

test('reject unsealed, premature, unlabeled, malformed and non-hourly outcomes',()=>{
  for(const patch of [{issued:issue.t},{known:issue.t},{known:null},{actual:null},{cutoff:null},
    {cutoff:'2026-12-22T11:50:00Z'},{target:'2026-12-22T12:30:00Z'},{issued:'2026-12-22T11:48:00'}])
    assert.deepEqual(forecast(paper({...issue,...patch})),[]);
  assert.deepEqual(forecast({...paper(issue),cloud:{gvs:{checked:issue.t}}}),[]);
});

test('retain intervening price-only hours with nulls and prefer a real forecast over an entirely empty arm',()=>{
  const previous={...control,t:'2026-12-22T11:00:00Z',target:issue.t,issued:'2026-12-22T10:52:00Z',
    cutoff:'2026-12-22T10:45:00Z'};
  const s=forecast(paper(control,issue,previous));
  assert.deepEqual(s[0].rows.map(r=>r.model),[null,-.24]);
  const other=forecast(paper(control,{...issue,study:'cloud'}));
  assert.equal(other[0].source,'Cloud rules');
  assert.equal(other[1].rows[0].model,null);
});

test('the verified issuer panel supplies both model families without inventing mask metadata',()=>{
  const rows=['price','rule','news'].map((arm,i)=>({...issue,asset:'BP',contract:'BP',arm,
    study:'issuer_gvs04',pooled_xgb:i+2,shared_heads:i+5}));
  const issuer={...gvs,eligible:3,scored:3,missing:0,newsPending:0,settled:3,hits:1,noMatches:0,unscored:0};
  const data=combine('predict',forward,{...cloud,issuer},[],[],undefined,undefined,rows);
  const [s]=forecast(data,'BP',ridge);
  assert.equal(s.source,'Issuer GVS 04');
  assert.deepEqual([s.rows[0].contract,s.rows[0].model,s.rows[0].price,s.rows[0].mask],['BP',7,5,null]);
});
