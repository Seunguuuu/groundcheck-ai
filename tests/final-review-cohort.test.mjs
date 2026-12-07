import test from 'node:test';
import assert from 'node:assert/strict';
import {digest} from '../app/lib/blindReview.ts';
import {buildFinalReview} from './lib/final-review-cohort.mjs';
test('cohort preserves all snapshot labels and original answers, excludes only unmeasured/untraced pairs',async()=>{
  const pairs=['supported','refuted','neutral',null].map((prediction,i)=>({id:`0:${i}`,premise:'원문',hypothesis:'주장',source:'s',url:'',prediction,trace:prediction?'snapshot':'unmeasured'}));
  pairs.push({...pairs[0],id:'0:4',trace:'legacy_order'});
  const base={id:'R001',question:'질문',answer:'답변',evidence:[],pairs,originalStatus:'completed'};
  const row={...base,fingerprint:await digest(JSON.stringify(base))};
  const saved=JSON.stringify(row),{session,selection}=await buildFinalReview([row]);
  assert.equal(JSON.stringify(row),saved);assert.equal(session.cases[0].answer,'답변');
  assert.deepEqual(session.cases[0].pairs.map(p=>p.prediction),['supported','refuted','neutral']);
  assert.equal(selection[0].excludedPairs.length,2);assert.equal(session.reviews.R001.mode,'detailed');
  assert.equal(session.reviews.R001.adequacy,'');assert.deepEqual(session.reviews.R001.pairs,{});
  assert.notEqual(session.cases[0].fingerprint,row.fingerprint);
});
test('no measured pairs remains answer-only, never receives a neutral human label',async()=>{
  const base={id:'R002',question:'질문',answer:'',evidence:[],pairs:[],originalStatus:'no_claims'};
  const {session}=await buildFinalReview([{...base,fingerprint:await digest(JSON.stringify(base))}]);
  assert.equal(session.reviews.R002.mode,'answer_only');assert.deepEqual(session.reviews.R002.pairs,{});
  assert.equal(session.reviews.R002.coverage,'');
});
