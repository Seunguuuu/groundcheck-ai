import test from 'node:test';
import assert from 'node:assert/strict';
import {parseSavedCases,digest} from '../app/lib/blindReview.ts';

const draft={status:'unverified',text:'합성 보조 답변 A',notice:'검증 전 안내',origin:'llm_prior_knowledge',
  included_in_verification:false,usable_as_evidence:false};
const fixture=()=>({id:'R001',question:'합성 질문',httpStatus:200,result:{thread_id:'uuid-fixture',question:'합성 질문',
  answer:'합성 보류 안내',status:'no_claims',verdicts:[],answer_coverage:{reference_explanation:{...draft}}}});

test('notice, original verification notice, and displayed delivery mode affect input identity',async()=>{
  const source=fixture(), [before]=await parseSavedCases([source]);
  for(const edit of [x=>x.result.answer='변경된 보류 안내',
    x=>x.result.answer_coverage.reference_explanation.notice='변경된 주의 문구',
    x=>x.result.answer_coverage.reference_explanation.delivery_mode='common_knowledge_fallback']){
    const changed=structuredClone(source);edit(changed);
    assert.notEqual((await parseSavedCases([changed]))[0].fingerprint,before.fingerprint);
  }
});

test('conflicting snake/camel fields cannot silently select a different draft',async()=>{
  const input=fixture();
  input.result.answerCoverage={reference_explanation:{...draft,text:'다른 답변 B'}};
  await assert.rejects(()=>parseSavedCases([input]),/충돌/);
});

test('conflicting run IDs and questions are rejected rather than guessed',async()=>{
  const input=fixture();input.result.runId='other-id';
  await assert.rejects(()=>parseSavedCases([input]),/충돌/);
  delete input.result.runId; input.result.question='다른 질문';
  await assert.rejects(()=>parseSavedCases([input]),/질문/);
});

test('question missing in a UI backup is not invented from its answer',async()=>{
  await assert.rejects(()=>parseSavedCases([{schema:'groundcheck-verification-result-backup-v1',result:{
    runId:'uuid-fixture',answer:'답변만 존재',status:'no_claims',claims:[],answerCoverage:{reference_explanation:draft}}}]));
});

test('lossy UI evidence remains human context and never becomes a measured NLI pair',async()=>{
  const [row]=await parseSavedCases([{schema:'groundcheck-verification-result-backup-v1',result:{runId:'ui-fixture',
    question:'합성 질문',answer:'합성 검증 대상 답변',status:'needs_review',questionEvidence:[],
    claims:[{id:'c',text:'합성 검증 대상 답변',label:'supported',confidence:.99,evidence:'보이는 원문',source:'합성 출처',
      verificationMethod:'nli',relationChecks:[{evidence_id:'missing-original-id',raw_prediction:{model:'fixture',
        label:'supported',probabilities:{supported:.99,refuted:.005,neutral:.005}}}]}]}}]);
  assert.deepEqual(row.pairs,[]);
  assert.deepEqual(row.evidence,[{text:'보이는 원문',source:'합성 출처',url:''}]);
  assert.equal(row.delivery,undefined);
});

test('ordinary raw non-draft inputs retain the exact legacy base and fingerprint',async()=>{
  const input=fixture();delete input.result.answer_coverage.reference_explanation;
  const [row]=await parseSavedCases([input]);
  const old={id:'R001',question:'합성 질문',answer:'합성 보류 안내',evidence:[],pairs:[],originalStatus:'no_claims'};
  assert.deepEqual(row,{...old,fingerprint:await digest(JSON.stringify(old))});
});

test('new delivery metadata is detached from the source object and ignores hidden gold',async()=>{
  const input=fixture();input.result.answer_coverage.reference_explanation.expected_gold='DO_NOT_IMPORT';
  const before=JSON.stringify(input),[row]=await parseSavedCases([input]);
  assert.doesNotMatch(JSON.stringify(row),/DO_NOT_IMPORT/);
  row.delivery.referenceDraft.text='수정된 검수 사본';
  assert.equal(JSON.stringify(input),before);
});
