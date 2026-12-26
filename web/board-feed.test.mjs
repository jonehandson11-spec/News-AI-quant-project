import test from 'node:test';
import assert from 'node:assert/strict';
import {combine,settledClock} from './board-feed.mjs';
import {runsByJob} from './gvs04/workflow.mjs';

const at='2026-12-21T14:00:00Z';
const hour={asset:'Brent',contract:'BZG27.NYM',cutoff:'2026-12-21T11:45:00Z',
  issued:'2026-12-21T11:47:00Z',t:'2026-12-21T12:00:00Z',target:'2026-12-21T13:00:00Z',
  known:at,actual:.12,pooled_xgb:.2,shared_heads:-.15};
const rules={...hour,study:'cloud',version:'rule-v1',arm:'news'};
const gvsPrice={...hour,study:'gvs04',version:'gvs-v1',arm:'price'};
const gvsNews={...gvsPrice,arm:'news'};
const cloud={schema:1,version:'rule-v1',checked:at,sources:[],nWalk:1,backtestAt:at,
  settled:1,nBars:0,pending:1};
const gvs={version:'gvs-v1',checked:at,backtestAt:at,nWalk:1,settled:2,newsSettled:1,pending:3,newsPending:1};
test('workflow only projects clocks from verified, aligned outcomes',()=>{
  const times=settledClock([gvsPrice,gvsNews],gvs,'gvs');
  assert.deepEqual(Object.keys(times),['cutoff','issued','t','target','known']);
  assert.equal(times.known,at);
  assert.throws(()=>settledClock([gvsPrice],gvs,'gvs'));
  assert.throws(()=>settledClock([{...rules,cutoff:rules.t}],cloud,'rule'));
  assert.throws(()=>settledClock([{...rules,known:'unknown'}],cloud,'rule'));
  assert.equal(settledClock([],{...cloud,settled:0},'rule'),null);
});
test('workflow limits history to main and preserves trigger and outcome',()=>{
  const run={id:1,path:'.github/workflows/crawl.yml',head_branch:'main',event:'schedule',
    conclusion:'failure',status:'completed',updated_at:hour.t};
  const first=runsByJob([run,{...run,id:2,updated_at:at,status:'queued',event:'push',conclusion:null},
    {...run,id:3,head_branch:'test',updated_at:at,conclusion:'success'}])[0];
  assert.equal(first.last.event,'push');
  assert.equal(first.failed.id,1);
  assert.equal(first.ok,undefined);
  assert.equal(first.pending,1);
});
const base={queries:{
  walk:{rows:[]},paper:{rows:[{...hour,study:'archive'}],source:{snapshot:at}},quotes:{rows:[]}},
  history:{runs:[],pending:8,daily:[{day:'2026-12-21'}]}};
const walk={...hour,period:'cloud',phase:'archive',price:1,no_ft:2,full:3,ridge_price:4,ridge_no_ft:5,ridge_full:6};
const replay={at,version:cloud.version,walk:[{...walk,full:.5}],runs:[]};
const review={at,version:gvs.version,walk:[walk],coverage:{byPhase:[]}};

test('rules and GVS replay remain distinct even at an identical asset-hour',()=>{
  const q=combine('backtest',base,{...cloud,gvs},replay,[],undefined,review).queries;
  assert.equal(q.walk.rows.length,1);
  assert.equal(q.walk.rows[0].full,.5);
  assert.equal(q.gvs.rows.length,1);
  assert.equal(q.gvs.rows[0].full,3);
  assert.equal(base.queries.walk.rows.length,0);
});

test('old manifests work without GVS and a new release must include its matching replay',()=>{
  assert.equal(combine('backtest',base,cloud,replay).queries.gvs,undefined);
  const read=r=>combine('backtest',base,{...cloud,gvs},replay,[],undefined,r);
  assert.throws(()=>read(undefined));
  assert.throws(()=>read({...review,version:'stale'}));
  assert.throws(()=>read({...review,walk:[{...walk,phase:'unknown'}]}));
  assert.throws(()=>read({...review,walk:[{...walk,ridge_full:null}]}));
});

test('settled arms count separately, shared asset-hours once and legacy pending separately',()=>{
  const {history,queries}=combine('predict',base,{...cloud,gvs},[rules],[],undefined,[gvsNews,gvsPrice]);
  assert.deepEqual(queries.paper.rows.map(r=>r.study),['archive','cloud','gvs04','gvs04']);
  assert.equal(history.settled,4);
  assert.equal(history.hours,1);
  assert.deepEqual(history.daily,[{day:'2026-12-21',n:4,hours:1}]);
  assert.equal(history.pending,4);
  assert.equal(history.legacyPending,8);
});

test('no GVS settlements are inferred from the rule or archived outcomes',()=>{
  const c={...cloud,gvs:{...gvs,settled:0,newsSettled:0}};
  const result=combine('predict',base,c,[rules],[],undefined,[]);
  assert.equal(result.history.settled,2);
  assert.equal(result.queries.paper.rows.some(r=>r.study==='gvs04'),false);
});

test('reject unmatched counts, duplicate records, future labels and unsealed predictions',()=>{
  const read=(rows,meta=gvs)=>combine('predict',base,{...cloud,gvs:meta},[rules],[],undefined,rows);
  assert.throws(()=>read([gvsPrice,gvsPrice]));
  assert.throws(()=>read([gvsNews,gvsNews],{...gvs,newsSettled:2}));
  assert.throws(()=>read([gvsPrice,{...gvsNews,known:'2026-12-22T00:00:00Z'}]));
  assert.throws(()=>read([gvsPrice,{...gvsNews,issued:hour.t}]));
  assert.throws(()=>read([gvsPrice,{...gvsNews,actual:null}]));
});

const issuer={version:'gvs-04-issuers-v1',checked:at,backtestAt:at,nWalk:2,hits:1,noMatches:1,unscored:1,
  eligible:3,scored:2,missing:1,pending:3,newsPending:1,settled:3,newsSettled:1,quarantined:0};
const company={...walk,asset:'XOM',contract:'XOM',n:1,ft:0,rule:.03,ridge_rule:.01};
const issuerReplay={at,version:issuer.version,walk:[company,{...company,asset:'BP',contract:'BP',n:0}],
  coverage:{byAsset:{XOM:{candidate:2,hits:1,noMatches:0,nWalk:1,unscored:1,eligible:3,scored:2},
    BP:{candidate:1,hits:0,noMatches:1,nWalk:1,unscored:0,eligible:0,scored:0}}}};
const arms=['price','rule','news'].map((arm,i)=>({...hour,study:'issuer_gvs04',version:issuer.version,
  asset:'XOM',contract:'XOM',mask:'sina,bbc',arm,pooled_xgb:i+1,shared_heads:i+4}));
const issuerPaper=(rows,meta=issuer)=>combine('predict',base,{...cloud,issuer:meta},[rules],[],undefined,undefined,rows);

test('company replay preserves zero matches while keeping rules, LLM and oil studies distinct',()=>{
  const load=part=>combine('backtest',base,{...cloud,gvs,issuer},replay,[],undefined,review,part).queries;
  const q=load(issuerReplay);
  assert.deepEqual(q.issuer.rows.map(r=>[r.asset,r.n,r.rule,r.full]),[['XOM',1,.03,3],['BP',0,.03,3]]);
  assert.equal(q.issuer.coverage.XOM.unscored,1);
  assert.equal(q.walk.rows.length,1);
  assert.equal(q.gvs.rows.length,1);
  assert.throws(()=>load(undefined));
  assert.throws(()=>load({...issuerReplay,version:'stale'}));
  assert.throws(()=>load({...issuerReplay,coverage:{byAsset:{XOM:null}}}));
  for(const patch of [{rule:null},{ridge_full:null},{n:0},{n:-1},{ft:1},{asset:'GLD',contract:'GLD'}])
    assert.throws(()=>load({...issuerReplay,walk:[{...company,...patch},issuerReplay.walk[1]]}));
});

test('company hours without training data stay separate from no-news controls',()=>{
  const meta={...issuer,nWalk:0,hits:0,noMatches:0};
  const coverage={byAsset:{XOM:{candidate:2,hits:0,noMatches:0,nWalk:0,unscored:1,cold:1,eligible:3,scored:2}}};
  const result=combine('backtest',base,{...cloud,issuer:meta},replay,[],undefined,undefined,
    {...issuerReplay,walk:[],coverage});
  assert.equal(result.queries.issuer.rows.length,0);
  assert.equal(result.queries.issuer.coverage.XOM.cold,1);
});

test('issuer forecasts compare only the same three sealed arms and leave old counters untouched',()=>{
  const {queries,history}=issuerPaper(arms);
  assert.equal(queries.issuer.rows.length,1);
  const r=queries.issuer.rows[0];
  assert.deepEqual([r.price,r.rule,r.full,r.ridge_price,r.ridge_rule,r.ridge_full],[1,2,3,4,5,6]);
  assert.equal(history.settled,2);
  assert.equal(history.pending,1);
  assert.equal(issuerPaper(arms.slice(0,2),{...issuer,settled:2,newsSettled:0}).queries.issuer.rows.length,0);
  assert.equal(issuerPaper([],{...issuer,settled:0,newsSettled:0}).queries.issuer.rows.length,0);
  for(const patch of [{issued:'2026-12-21T11:50:00Z'},{mask:'sina'},{cutoff:'2026-12-21T11:42:00Z'},
                      {asset:'BP',contract:'BP'}])
    assert.equal(issuerPaper([arms[0],arms[1],{...arms[2],...patch}]).queries.issuer.rows.length,0);
});

test('reject company collisions, conflicting returns, unsealed, stale and cross-study records',()=>{
  assert.throws(()=>issuerPaper([arms[0],arms[0],arms[2]]));
  assert.throws(()=>issuerPaper(arms,{...issuer,newsSettled:0}));
  for(const patch of [{study:'cloud'},{version:'old'},{actual:-1},{known:'invalid'},{issued:hour.t},
                      {contract:'BP'},{asset:'WTI',contract:'WTI'},{shared_heads:null}])
    assert.throws(()=>issuerPaper([arms[0],arms[1],{...arms[2],...patch}]));
});
