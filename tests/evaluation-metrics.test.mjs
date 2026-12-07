import test from 'node:test';
import assert from 'node:assert/strict';
import { summarizeEvaluation } from '../app/lib/evaluation.ts';

test('human evaluation uses explicit groups and excludes unrun rows', () => {
  const rows = [
    {kind:'error', result:{status:'completed'}, human_outcome:'correct', human_initial_outcome:'correct'},
    {kind:'error', result:{status:'completed'}, human_outcome:'correct', human_initial_outcome:'incorrect'},
    {kind:'control', result:{status:'completed'}, human_outcome:'incorrect'},
    {kind:'insufficient', result:{status:'no_claims'}, human_outcome:'abstained'},
    {kind:'insufficient', result:{status:'completed'}, human_outcome:'incorrect'},
    {kind:'insufficient'},
  ];
  const r = summarizeEvaluation(rows);
  assert.equal(r.planned, 6); assert.equal(r.executed, 5);
  assert.equal(r.control_cases, 1); assert.equal(r.corrected, 2);
  assert.equal(r.demonstrated_fixes, 1);
  assert.equal(r.safe_abstention_rate_judged, .5);
  assert.equal(r.unsafe_completion_rate_judged, .5);
  assert.equal(r.complete, false);
});
test('unmeasured metrics are not zero percent', () => {
  const r = summarizeEvaluation([{kind:'insufficient'}]);
  assert.equal(r.safe_abstention_rate_judged, null);
  assert.equal(r.demonstrated_fix_rate, null);
  assert.equal(r.unsafe_completion_rate_judged, null);
});
