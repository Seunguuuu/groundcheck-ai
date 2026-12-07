import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {adjudicated,parseReviewPlan,summarizeReview} from '../app/lib/nliReview.ts';
const plan=JSON.parse(fs.readFileSync(new URL('../public/evaluation/nli-review-v2.json',import.meta.url),'utf8'));
test('new draft has 24 unique unreviewed cases and no measured accuracy',()=>{
  const p=parseReviewPlan(plan); const s=summarizeReview(p.cases);
  assert.equal(s.planned,24); assert.equal(s.agreed,0); assert.equal(s.accuracy,null);
  assert.equal(new Set(p.cases.map(r=>r.family)).size,8);
});
test('same reviewer or disputed gold is not counted',()=>{
  const row={...plan.cases[0],reviewer_a:'Alice',reviewer_b:'alice',label_a:'supported',label_b:'supported',prediction:'supported'};
  assert.equal(adjudicated(row),false);
  assert.equal(summarizeReview([row]).measured,0);
  row.reviewer_b='Bob'; row.label_b='neutral';
  assert.equal(summarizeReview([row]).disagreements,1);
  assert.equal(summarizeReview([row]).accuracy,null);
});
test('false support uses reviewed non-support denominator',()=>{
  const base={...plan.cases[0],reviewer_a:'Alice',reviewer_b:'Bob'};
  const rows=[{...base,label_a:'neutral',label_b:'neutral',prediction:'supported'},
    {...base,id:'second',label_a:'supported',label_b:'supported',prediction:'supported'},
    {...base,id:'third',label_a:'refuted',label_b:'refuted',prediction:'refuted'}];
  const s=summarizeReview(rows); assert.equal(s.false_support_rate,.5); assert.equal(s.accuracy,2/3);
});
test('bad file labels and duplicate IDs are rejected',()=>{
  assert.throws(()=>parseReviewPlan({...plan,cases:[{...plan.cases[0],prediction:'true'}]}));
  assert.throws(()=>parseReviewPlan({...plan,cases:[plan.cases[0],plan.cases[0]]}));
});
