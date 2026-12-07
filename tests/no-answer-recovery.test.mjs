import test from 'node:test';
import assert from 'node:assert/strict';
import {needsAnswer,chooseRecoveryCases,hasGeneratedAnswer,visibleSearchUsage,blockingError,refusalText} from './lib/no-answer-recovery.mjs';
test('recovery only selects no-answer rows, never already generated review answers',()=>{
  const rows=Array.from({length:100},(_,i)=>({id:`R${i}`,question:'질문',httpStatus:200,
    result:{status:i===7?'no_claims':'needs_review',answer:i===7?refusalText:'근거 기반 실제 답변'}}));
  assert.deepEqual(chooseRecoveryCases(rows).map(r=>r.id),['R7']);
  assert.equal(needsAnswer({httpStatus:500,result:{answer:''}}),false);
});
test('usage deduplicates repeated audits and explicitly remains incomplete',()=>{
  const audit={query:'검색',search_diagnostics:{providers:{tavily:{reported_credits:2}}}};
  const coverage={retrieval:[audit]};const result={answer_coverage:coverage,revision_history:[{answer_coverage:coverage}]};
  assert.deepEqual(visibleSearchUsage(result),{visibleQueries:1,visibleReportedCredits:2,completeBilling:false});
});
test('quota/auth/http errors stop the paid batch',()=>{
  assert.equal(blockingError(502,{}),'HTTP_502');
  assert.equal(blockingError(200,{answer_coverage:{retrieval:[{search_diagnostics:{source_errors:['tavily:HTTP 432']}}]}}),'tavily_access_or_quota');
  assert.equal(blockingError(200,{answer_coverage:{retrieval:[]}}),null);
});

test('invalid search request stops a batch rather than becoming evidence absence',()=>{
  for(const code of [400,422])assert.equal(blockingError(200,{answer_coverage:{retrieval:[{
    search_diagnostics:{source_errors:[`tavily:HTTP ${code}`]}}]}}),'tavily_invalid_request');
});
test('a refusal closure without claims is not counted as a generated factual answer',()=>{
  assert.equal(hasGeneratedAnswer({httpStatus:200,result:{status:'abstained',answer:'확인할 수 없습니다.',verdicts:[]}}),false);
  assert.equal(hasGeneratedAnswer({httpStatus:200,result:{status:'needs_review',answer:'근거 기반 답변',verdicts:[{claim:'검증할 주장'}]}}),true);
});

test('internal selector errors stop paid batches even when HTTP is 200',()=>{
  assert.equal(blockingError(200,{answer_coverage:{retrieval:[{
    semantic_relevance:{status:'failed',error_type:'ClientError'}}]}}),'selection_provider_error');
});
