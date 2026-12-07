import test from 'node:test';
import assert from 'node:assert/strict';
import {visibleSearchUsage,blockingError} from './lib/no-answer-recovery.mjs';
test('cited-origin extraction credits are visible once, not hidden or double counted',()=>{
 const row={query:'질문',search_diagnostics:{providers:{tavily:{reported_credits:2}}},
  origin_lookup:{diagnostics:{allowed_urls:['https://example.edu/data'],reported_credits:1}}};
 const usage=visibleSearchUsage({answer_coverage:{retrieval:[row]},revision_history:[{answer_coverage:{retrieval:[row]}}]});
 assert.equal(usage.visibleReportedCredits,3);assert.equal(usage.completeBilling,false);
});
test('origin selector API failure stops the paid batch, not an evidence-absence label',()=>{
 assert.equal(blockingError(200,{answer_coverage:{retrieval:[{origin_lookup:{selection:{status:'failed',failure_kind:'provider_error'}}}]}}),
  'origin_selection_provider_error');
});
