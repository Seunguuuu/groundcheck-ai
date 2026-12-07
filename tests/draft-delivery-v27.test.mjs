import test from 'node:test';
import assert from 'node:assert/strict';
import {deliveryKind,hasUnverifiedDraft} from '../app/lib/draftDelivery.ts';
const draft={status:'unverified',text:'미검증 초안',notice:'미검증',origin:'llm_prior_knowledge',
  included_in_verification:false,usable_as_evidence:false};
test('unverified draft delivery is distinct from fact generation and verification success',()=>{
  assert.equal(deliveryKind('no_claims',0,'보류',draft),'unverified_draft');
  assert.equal(deliveryKind('completed',1,'사실 답변',draft),'verification_answer');
  assert.equal(deliveryKind('abstained',0,'확인 불가',draft),'no_answer');
  assert.equal(deliveryKind('no_claims',0,'보류',{...draft,text:''}),'no_answer');
});
test('unsafe or malformed draft metadata is not available',()=>{
  for(const patch of [{status:'unavailable'},{included_in_verification:true},{usable_as_evidence:true},{origin:'unknown'}]){
    assert.equal(hasUnverifiedDraft({...draft,...patch}),false);
  }
  assert.equal(hasUnverifiedDraft(undefined),false);
});
