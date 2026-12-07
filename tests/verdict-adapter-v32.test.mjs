import test from 'node:test';
import assert from 'node:assert/strict';
import {provenanceFromBackend} from '../app/lib/automaticVerdictAdapter.ts';
import {getAutomaticVerdict} from '../app/lib/verdictPresentation.ts';

test('separate backend model and human metadata survive camelCase mapping',()=>{
  const result=provenanceFromBackend({automatic_verdict:{label:'refuted',confidence:.99,
    probabilities:{refuted:.99,supported:.005,neutral:.005},explanation:'original',verification_method:'nli'},
    human_decision:{label:'supported',comment:'separate human comment'}});
  assert.equal(result.automaticVerdict.label,'refuted');
  assert.equal(result.automaticVerdict.confidence,.99);
  assert.equal(result.automaticVerdict.verificationMethod,'nli');
  assert.deepEqual(result.humanDecision,{label:'supported',comment:'separate human comment'});
});
test('absent legacy metadata is different from explicit unknown original',()=>{
  assert.deepEqual(provenanceFromBackend({}),{});
  assert.deepEqual(provenanceFromBackend({automatic_verdict:null}),{automaticVerdict:null});
  assert.equal(getAutomaticVerdict({label:'supported',confidence:.99,
    ...provenanceFromBackend({automatic_verdict:null})}),null);
});
test('invalid or nonfinite backend originals remain unknown',()=>{
  for(const value of [[],true,{}, {label:'supported',confidence:NaN,explanation:'bad'},
    {label:'refuted',confidence:.99,explanation:12}]){
    assert.equal(provenanceFromBackend({automatic_verdict:value}).automaticVerdict,null);
  }
});
test('invalid human metadata is not converted to a model label',()=>{
  assert.deepEqual(provenanceFromBackend({human_decision:{label:'truth',comment:'bad'}}),{humanDecision:null});
});
