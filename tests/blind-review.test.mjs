import test from 'node:test';
import assert from 'node:assert/strict';
import {parseSavedCases,blankReview,newSession,restoreSession,reviewComplete,reviewSummary,digest,reviewMode,mergeSessions,draftReviewProgress,confirmCompleteReviews} from '../app/lib/blindReview.ts';

const raw={model:'real-nli-fixture',label:'supported',probabilities:{supported:.9,refuted:.05,neutral:.05}};
function saved(id='R001') {return {id,question:'가상대상은 어떤 분류인가요?',expected_draft:'NEVER_IMPORT_THIS_GOLD',result:{answer:'가상대상은 베타류입니다.',status:'completed',
  verdicts:[{claim:'가상대상은 베타류입니다.',verification_method:'nli',relation_checks:[{evidence_id:'e',source:'원문',raw_prediction:raw}],
  comparison_items:[{evidence:{id:'e',source:'원문',text:'가상대상은 베타류이다.',source_url:'https://example.org'}}]}]}};}
function done(row) {return {...blankReview('detailed'),adequacy:'appropriate',coverage:'full',reason:'원문과 답변의 대상 및 분류가 같다.',
  pairs:Object.fromEntries(row.pairs.map(p=>[p.id,{label:'supported',reason:'근거가 해당 분류를 명시한다.'}]))};}

test('single-file import preserves the original session provenance',async()=>{
  const session=newSession(await parseSavedCases([saved()]));
  session.createdAt='2026-10-25T00:00:00.000Z';
  assert.deepEqual(mergeSessions([session]),session);
});

test('batch confirmation locks completed drafts only, preserving labels and old locks',async()=>{
  const cases=await parseSavedCases([saved(),saved('R002'),saved('R003'),saved('R004')]);
  const s=newSession(cases),time='2026-10-25T13:00:00.000Z';
  s.reviews.R001=done(cases[0]);
  s.reviews.R002={...done(cases[1]),pairs:{}}; // Detailed: missing relation judgments.
  s.reviews.R003={...done(cases[2]),lockedAt:'2026-10-24T00:00:00.000Z'};
  const before=JSON.stringify(s);
  assert.deepEqual(draftReviewProgress(s),{readyIds:['R001'],incompleteIds:['R002','R004'],locked:1});
  const next=confirmCompleteReviews(s,time);
  assert.equal(JSON.stringify(s),before,'input and existing backup remain unchanged');
  assert.deepEqual(next.reviews.R001,{...s.reviews.R001,lockedAt:time});
  assert.deepEqual(next.reviews.R002,s.reviews.R002);assert.equal(next.reviews.R004,undefined);
  assert.deepEqual(next.reviews.R003,s.reviews.R003);assert.equal(next.reviews.R001.revealedAt,undefined);
  assert.equal(confirmCompleteReviews(next,time),next,'second confirmation does nothing');
  assert.throws(()=>confirmCompleteReviews(s,'invalid'),/시각/);
  await restoreSession(next);
});

test('all answer-only drafts can be confirmed together without adding pair judgments',async()=>{
  const cases=await parseSavedCases([saved(),saved('R002')]),s=newSession(cases);
  for(const c of cases)s.reviews[c.id]={...blankReview(),adequacy:'unverifiable',coverage:'missing',reason:'합성 테스트 문항으로 확인 불가.'};
  assert.equal(reviewSummary(s).locked,0);
  const next=confirmCompleteReviews(s);
  assert.equal(reviewSummary(next).locked,2);assert.equal(reviewSummary(next).measuredPairs,0);
  assert.ok(Object.values(next.reviews).every(r=>Object.keys(r.pairs).length===0&&!r.revealedAt));
});

test('answer reasons are optional but explicit answer selections and detailed pairs remain required',async()=>{
  const [c]=await parseSavedCases([saved()]);
  const r={...blankReview(),adequacy:'appropriate',coverage:'full'};
  assert.equal(reviewComplete(c,r),true);
  assert.equal(reviewComplete(c,{...r,adequacy:''}),false);
  assert.equal(reviewComplete(c,{...r,coverage:''}),false);
  assert.equal(reviewComplete(c,{...r,mode:'detailed'}),false);
  const s=newSession([c]);s.reviews[c.id]=r;
  const next=confirmCompleteReviews(s);assert.equal(reviewSummary(next).locked,1);
  assert.equal(next.reviews[c.id].reason,'');await restoreSession(next);
});

test('imports only review inputs, never expected answers or model rationales',async()=>{
  const cases=await parseSavedCases([saved()]);
  assert.equal(cases[0].pairs[0].prediction,'supported');
  assert.equal(cases[0].pairs[0].trace,'legacy_order');
  assert.doesNotMatch(JSON.stringify(cases),/NEVER_IMPORT_THIS_GOLD/);
  assert.equal(reviewComplete(cases[0],blankReview()),false);
  const s=newSession(cases);
  assert.equal(reviewSummary(s).agreement,null);
  s.reviews.R001=done(cases[0]);
  assert.equal(reviewSummary(s).locked,0,'draft judgments are never measured');
  s.reviews.R001.lockedAt=new Date().toISOString();
  assert.equal(reviewSummary(s).agreement,1);
  assert.deepEqual(await restoreSession(JSON.parse(JSON.stringify(s))),s);
});

test('placeholder neutral is excluded, not treated as actual neural output',async()=>{
  const input=saved();input.result.verdicts[0].verification_method='insufficient_evidence';
  const [c]=await parseSavedCases([input]);
  assert.equal(c.pairs[0].prediction,null);
  const s=newSession([c]);s.reviews.R001={...done(c),lockedAt:new Date().toISOString()};
  assert.equal(reviewSummary(s).measuredPairs,0);
  assert.equal(reviewSummary(s).excludedPairs,1);
  assert.equal(reviewSummary(s).agreement,null);
});

test('unreviewable pair is excluded, not relabelled neutral',async()=>{
  const [c]=await parseSavedCases([saved()]);const r=done(c);
  r.pairs[c.pairs[0].id].label='unreviewable';r.lockedAt=new Date().toISOString();
  const s=newSession([c]);s.reviews.R001=r;
  assert.equal(reviewSummary(s).measuredPairs,0);
  assert.equal(reviewSummary(s).excludedPairs,1);
});

test('rejects mismatched versions, premature reveal, duplicate records, and unexecuted plans',async()=>{
  const s=newSession(await parseSavedCases([saved()]));
  const edited=JSON.parse(JSON.stringify(s));edited.cases[0].answer='다른 답변';
  await assert.rejects(()=>restoreSession(edited));
  s.reviews.R001={...blankReview(),revealedAt:new Date().toISOString()};
  await assert.rejects(()=>restoreSession(s));
  await assert.rejects(()=>parseSavedCases([saved(),saved()]));
  await assert.rejects(()=>parseSavedCases([{id:'R001',question:'미실행'}]));
  await assert.rejects(()=>parseSavedCases([saved('__proto__')]));
});

test('new trace verifies original text and hashes; never falls back on corrupted snapshot',async()=>{
  const input=saved(),v=input.result.verdicts[0],p=v.comparison_items[0].evidence.text,h=v.claim;
  v.relation_checks[0].input_snapshot={trace_version:1,premise:p,hypothesis:h,premise_sha256:await digest(p),
    hypothesis_sha256:await digest(h),input_sha256:await digest(`[${JSON.stringify(p)}, ${JSON.stringify(h)}]`)};
  assert.equal((await parseSavedCases([input]))[0].pairs[0].trace,'snapshot');
  v.relation_checks[0].input_snapshot.premise='변조된 원문';
  assert.equal((await parseSavedCases([input]))[0].pairs[0].prediction,null);
});

test('no-claim logs still allow answer evaluation without fabricated NLI agreement',async()=>{
  const input=saved();input.result.verdicts=[];input.result.status='no_claims';
  const [c]=await parseSavedCases([input]);const r=done(c);r.lockedAt=new Date().toISOString();
  assert.equal(reviewComplete(c,r),true);
  const s=newSession([c]);s.reviews.R001=r;
  assert.equal(reviewSummary(s).agreement,null);
  assert.equal(reviewSummary(s).reviewedCompleted,0);
});

test('answer-only confirmation needs no pair labels and never enters NLI denominator',async()=>{
  const [c]=await parseSavedCases([saved()]);const r={...blankReview(),adequacy:'appropriate',coverage:'full',reason:'질문에 맞는 답변이다.'};
  assert.equal(reviewComplete(c,r),true);
  const s=newSession([c]);s.reviews.R001={...r,lockedAt:new Date().toISOString()};
  const summary=reviewSummary(s);
  assert.equal(summary.locked,1);assert.equal(summary.answerOnly,1);
  assert.equal(summary.detailedCases,0);assert.equal(summary.measuredPairs,0);
  assert.equal(summary.excludedPairs,0);assert.equal(summary.agreement,null);
  assert.equal(summary.appropriateAnswers,1);
  await restoreSession(s);
});

test('old completed backups without mode remain detailed and unchanged',async()=>{
  const [c]=await parseSavedCases([saved()]);const r=done(c);delete r.mode;r.lockedAt=new Date().toISOString();
  const s=newSession([c]);s.reviews.R001=r;
  const restored=await restoreSession(JSON.parse(JSON.stringify(s)));
  assert.deepEqual(restored.reviews.R001,r);
  assert.equal(reviewMode(restored.reviews.R001),'detailed');
  assert.equal(reviewSummary(restored).measuredPairs,1);
});

test('mixed modes separate answer counts from detailed relations',async()=>{
  const cases=await parseSavedCases([saved(),saved('R002')]);const s=newSession(cases);
  s.reviews.R001={...done(cases[0]),lockedAt:new Date().toISOString()};
  s.reviews.R002={...done(cases[1]),mode:'answer_only',lockedAt:new Date().toISOString()};
  const summary=reviewSummary(s);
  assert.equal(summary.locked,2);assert.equal(summary.measuredPairs,1);
  assert.equal(summary.detailedCases,1);assert.equal(summary.answerOnly,1);
});

test('merge retains overlapping identical labels and rejects input/judgment conflicts',async()=>{
  const a=newSession(await parseSavedCases([saved()]));a.reviews.R001={...done(a.cases[0]),lockedAt:new Date().toISOString()};
  const b=newSession(await parseSavedCases([saved(),saved('R002')]));
  b.reviews.R001=JSON.parse(JSON.stringify(a.reviews.R001));
  const merged=mergeSessions([a,b]);assert.equal(merged.cases.length,2);assert.deepEqual(merged.reviews.R001,a.reviews.R001);
  b.reviews.R001.reason='서로 다른 검수 이유';assert.throws(()=>mergeSessions([a,b]),/자동 덮어쓰기/);
  delete b.reviews.R001;b.cases[0].fingerprint='different';assert.throws(()=>mergeSessions([a,b]),/입력 버전/);
});
