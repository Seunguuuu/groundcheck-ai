import test from 'node:test';
import assert from 'node:assert/strict';
import {nextUnreviewedIndex} from '../app/lib/blindReview.ts';
import {visibleSearchUsage,blockingError} from './lib/no-answer-recovery.mjs';
test('navigation does not write labels, skips locked rows and wraps',()=>{
  const s={cases:[{id:'1'},{id:'2'},{id:'3'}],reviews:{'2':{lockedAt:'date'}}};
  const before=JSON.stringify(s);
  assert.equal(nextUnreviewedIndex(s,0),2);
  assert.equal(nextUnreviewedIndex(s,2),0);
  assert.equal(JSON.stringify(s),before);
  assert.equal(nextUnreviewedIndex({cases:[],reviews:{}},0),-1);
  assert.equal(nextUnreviewedIndex({cases:[{id:'1'}],reviews:{}},0),-1);
  assert.equal(nextUnreviewedIndex({cases:[{id:'1'}],reviews:{'1':{lockedAt:'date'}}},0),-1);
});
test('claim search costs/errors are visible rather than silently omitted',()=>{
  const c={claim_retrieval:[{query:'사건',search_diagnostics:{providers:{tavily:{reported_credits:2}},source_errors:['tavily:HTTP 432']}}]};
  assert.equal(visibleSearchUsage({answer_coverage:c}).visibleReportedCredits,2);
  assert.equal(blockingError(200,{answer_coverage:c}),'tavily_access_or_quota');
});
