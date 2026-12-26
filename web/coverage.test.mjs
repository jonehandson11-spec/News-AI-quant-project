import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {aligned,checkedProjection,follow,totals} from './gvs04/coverage.mjs';

const read=()=>JSON.parse(readFileSync(new URL('./gvs04/coverage-frozen.json',import.meta.url)));
test('frozen real cohorts, disjoint losses and the strict three-arm intersection',()=>{
  const data=checkedProjection(read());
  for(const [id,p,n,pairs,triples] of [['gvs',213,25,19,15],['issuer',281,101,1,1]]){
    const rows=data[id].days,s=totals(rows);
    assert.deepEqual(s.funnel,[p,pairs,pairs,pairs,pairs,pairs,pairs]);
    assert.deepEqual([s.price,s.triple,s.unverified],[n,triples,0]);
    assert.equal(s.empty,id==='gvs'?3:100);
    assert.equal(s.masked,id==='gvs'?3:0);
    assert.equal(follow(rows,data.followAfter).observed,0);
    assert.equal(new Set(rows.filter(r=>totals([r]).price).map(r=>r.day)).size,3);
  }
  assert.equal(totals(data.issuer.days.filter(r=>r.asset==='SHEL'&&r.day==='2026-12-22')).paired,1);
});
test('new dates and no-news controls count once, incomplete sessions and missing seals do not count',()=>{
  const day=n=>'2027-01-0'+n;
  const rows=[1,2,3,4,5].flatMap(n=>[{day:day(n),closed:true,empty:1},{day:day(n),closed:true,paired:2}]);
  rows.push({day:day(6),closed:false,paired:3},{day:day(7),closed:true,unknown:1},{day:day(8),closed:true,unverified:1});
  assert.deepEqual(follow(rows,'2026-12-26'),{observed:5,planned:7,dates:[1,2,3,4,5].map(day)});
});
test('no duplicate asset-day, foreign version, extra payload or inconsistent triples',()=>{
  for(const mutate of [x=>x.days.push(x.days[0]),x=>x.version='replay',x=>x.days[0].quote=1,x=>x.days[0].triple=99]){
    const raw=read();
    mutate(raw.issuer);
    assert.throws(()=>checkedProjection(raw,read()));
  }
});
test('cross-generation data never gets a current badge',()=>{
  const data=read(), cloud=read();
  for(const k of ['gvs','issuer']){
    const s=totals(cloud[k].days);
    Object.assign(cloud[k],{settled:s.price+s.paired+(k==='issuer'?s.rule:0),newsSettled:s.paired});
  }
  assert.equal(aligned(data,cloud),true);
  cloud.issuer.settledHash='f'.repeat(64);
  assert.equal(aligned(data,cloud),false);
  assert.equal(aligned(data,null),false);
});
test('later exclusions are nested without manufacturing receipt or use',()=>{
  const s=totals([{unknown:3,unverified:1,masked:1,empty:2,late:2,unscored:1,unused:1,paired:1}]);
  assert.deepEqual(s.funnel,[12,5,3,2,1,1,1]);
  assert.equal(s.price,9);
});
