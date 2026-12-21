import test from 'node:test';
import assert from 'node:assert/strict';
import {combine} from './board-feed.mjs';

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
