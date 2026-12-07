import assert from 'node:assert/strict';
import test from 'node:test';
import {getNliExecutionView} from '../app/lib/nliExecutionView.ts';

const hypothesis = 'The sample text is the same size.';
const premise = 'Original passage, including the condition.';
const source = 'first-party original';
const base = {text: hypothesis, evidence: premise, evidenceId: 'source-1', source,
  label: 'neutral', confidence: 0, verificationMethod: 'insufficient_evidence'};
const actual = {evidence_id:'source-1', source, nli_evaluated:true,
  input_snapshot:{premise, hypothesis},
  raw_prediction:{label:'supported',confidence:.9825,model:'actual-nli-model'}};
const view = (claim, opts)=>getNliExecutionView({...base,...claim}, opts);

test('no model call is not a zero-percent neutral',()=>{
  const result=view({relationChecks:[]},{nliMode:'transformers'});
  assert.equal(result.kind,'not_compared');
  assert.equal(result.confidence,null);
  assert.equal(result.hasComparison,false);
  assert.equal(view({relationChecks:[{evidence_role:'scope_held',nli_evaluated:false,held:true}]}).kind,'not_compared');
  assert.equal(view({relationChecks:[{...actual,nli_evaluated:false}]}).kind,'not_compared');
  assert.equal(view({relationChecks:[]}).kind,'unknown');
  assert.equal(view({relationChecks:[]},{knownNoComparison:true}).kind,'not_compared');
});

test('model execution followed by policy hold is not a neutral prediction',()=>{
  for (const method of ['insufficient_evidence','conflicting_evidence']) {
    const result=view({relationChecks:[actual],verificationMethod:method});
    assert.equal(result.kind,'held_after_comparison');
    assert.equal(result.hasComparison,true);
    assert.equal(result.confidence,null);
  }
  assert.equal(view({label:'supported',verificationMethod:'nli',relationChecks:[{...actual,held:true}]}).kind,'held_after_comparison');
});

test('real neutral has a score only if it belongs to the displayed pair',()=>{
  const relationChecks=[{...actual, raw_prediction:{...actual.raw_prediction,label:'neutral',confidence:.624}}];
  const result=view({relationChecks,confidence:.624,verificationMethod:'nli'});
  assert.equal(result.kind,'neutral');
  assert.equal(result.confidence,.624);
  assert.equal(view({relationChecks,verificationMethod:'nli',evidenceId:undefined,evidence:'Other passage'}).confidence,null);
  assert.equal(view({relationChecks,verificationMethod:'nli',evidenceId:'wrong-evidence-id'}).confidence,null);
  assert.equal(view({relationChecks,verificationMethod:'nli',text:'A different claim.'}).hasComparison,false);
});

test('separate failure, whole-input limits and diagnostics-only runs',()=>{
  const failure={...actual,raw_prediction:{label:'neutral',confidence:0,processing_failed:true}};
  const limited={...actual,raw_prediction:{label:'neutral',confidence:0,input_limit_exceeded:true}};
  for (const row of [failure,
    {...actual,statute_exception_recheck:{prediction:{processing_failed:true}}}]) {
    assert.equal(view({relationChecks:[row]}).kind,'error');
    assert.equal(view({relationChecks:[row]}).confidence,null);
  }
  assert.equal(view({relationChecks:[limited]}).kind,'input_limit');
  assert.equal(view({relationChecks:[limited]}).confidence,null);
});

test('never derive a model score from aggregate, missing provenance or heuristic mode',()=>{
  const claim={label:'supported',confidence:.99,verificationMethod:'nli'};
  assert.equal(view({...claim,relationChecks:[]}).kind,'unknown');
  assert.equal(view({...claim,relationChecks:[actual]},{engine:'heuristic'}).kind,'demo');
  assert.equal(view({...claim,relationChecks:[actual]},{nliMode:'heuristic'}).confidence,null);
  assert.equal(view({...claim,relationChecks:[{...actual,raw_prediction:{label:'supported',confidence:.98}}]}).kind,'unknown');
  assert.equal(view({...claim,relationChecks:[actual]}).confidence,.9825);
});

test('preserve original model state after human review and hold on raw-policy disagreement',()=>{
  const claim={label:'refuted',confidence:1,humanReviewed:true,verificationMethod:'nli',
    humanDecision:{label:'refuted',comment:'Human annotation.'},relationChecks:[actual]};
  assert.equal(view(claim).kind,'unknown');
  const original={label:'supported',confidence:.98,explanation:'Model saw support.',verificationMethod:'nli'};
  assert.equal(view({...claim,automaticVerdict:original}).kind,'supported');
  assert.equal(view({...claim,humanReviewed:false,humanDecision:null}).kind,'held_after_comparison');
});

test('do not guess a score among multiple candidate premises',()=>{
  const secondary={...actual,evidence_id:'source-2',input_snapshot:{premise:'Another premise.',hypothesis},
    raw_prediction:{...actual.raw_prediction,confidence:.77}};
  const claim={label:'supported',confidence:.98,verificationMethod:'nli',
    relationChecks:[actual,secondary]};
  assert.equal(view(claim).confidence,.9825);
  assert.equal(view({...claim,evidenceId:'source-2',evidence:'Another premise.'}).confidence,.77);
  assert.equal(view({...claim,evidenceId:undefined,evidence:'Unknown source'}).confidence,null);
});
