// Offline historical join. Never copy labels onto changed answer/evidence versions.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {parseSavedCases,restoreSession} from '../app/lib/blindReview.ts';
import {buildFinalReview} from './lib/final-review-cohort.mjs';
import {hasGeneratedAnswer} from './lib/no-answer-recovery.mjs';
const root='outputs/recovery100-human-comparison-20261026';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const inputs={};
async function read(file){const b=await fs.readFile(file);inputs[file]=sha(b);return JSON.parse(b);}
const humanPath='outputs/review-A-v23-1-upload5-20261026/GroundCheck_A_v23_1_검수확정_R085정정_20261026.json';
const human=await restoreSession(await read(humanPath));assert.equal(human.cases.length,100);
const work=await read('outputs/v26-recovery17-20261026/100건_최신작업현황_혼합버전_평가지표아님.json');
const overlay=await read('outputs/v29-five-combined-20261026/v29_5건_통합결과.json');
const oldSummary=await read('test-results/final-v23-1-100-20261026/summary.json');
const selectedMap=new Map(overlay.cases.map(c=>[c.id,c]));
const latest=[],before=[];
for(const c of work.cases){
 const originalPath='test-results/final-v23-1-100-20261026/'+c.id+'.json';
 const original=await read(originalPath);assert.equal(inputs[originalPath],oldSummary.recordHashes[c.id]);before.push(original);
 const replacement=selectedMap.get(c.id),p=replacement?.rawFile??c.sourceFile;
 const current=await read(p);assert.equal(inputs[p],replacement?.rawSHA256??c.sourceSHA256);
 assert.equal(current.question,original.question);assert.equal(current.id,original.id);assert.equal(current.httpStatus,200);
 latest.push(current);
}
assert.equal(new Set(latest.map(c=>c.id)).size,100);
const oldCases=(await buildFinalReview(await parseSavedCases(before))).session.cases;
const newCases=(await buildFinalReview(await parseSavedCases(latest))).session.cases;
const humanMap=new Map(human.cases.map(c=>[c.id,c]));
for(const c of oldCases)assert.equal(c.fingerprint,humanMap.get(c.id).fingerprint,'human origin '+c.id);
const cases=latest.map((r,i)=>{
 const old=before[i],oldCase=oldCases[i],nowCase=newCases[i],review=human.reviews[r.id];
 const oldDraft=old.result.answer_coverage?.reference_explanation;
 const draft=r.result.answer_coverage?.reference_explanation;
 const fact=hasGeneratedAnswer(r),draftAvailable=draft?.status==='unverified'&&!!draft.text;
 const sameInput=oldCase.fingerprint===nowCase.fingerprint;
 // Draft delivery is not present in the old answer-only review input. Never reuse that judgment.
 const comparable=sameInput&&fact;
 return {id:r.id,question:r.question,previousStatus:old.result.status,currentStatus:r.result.status,
  previousPipeline:old.result.pipeline_version,currentPipeline:r.result.pipeline_version,
  oldHumanReview:review,oldReviewedAnswer:oldCase.answer,
  currentMainAnswer:r.result.answer,currentDraft:draftAvailable?draft:null,
  currentDeliveredText:fact?r.result.answer:draftAvailable?draft.text:'',
  deliveredKind:fact?'verification_pipeline_answer':draftAvailable?'unverified_draft':'no_answer',
  factAnswerGenerated:fact,oldFactAnswerGenerated:hasGeneratedAnswer(old),
  originalDraftAvailable:oldDraft?.status==='unverified'&&!!oldDraft.text,
  originalDraftWasHumanReviewed:false,sameReviewInput:sameInput,
  comparableWithOldHumanReview:comparable,currentHumanAdequacy:comparable?review.adequacy:null,
  reviewState:comparable?'original_review_input_unchanged':'new_review_required',
  currentHumanReview:comparable?null:{adequacy:null,coverage:null,reason:'',reviewer:null,reviewedAt:null},
  currentEvidence:nowCase.evidence,currentNliPairs:nowCase.pairs,
  warning:r.id==='R014'?'기존 별도 품질점검에서 부연 장소 오류 지적. 사람 재검수 필요.':
   r.id==='R085'?'보조 답변에 요청하지 않은 미검증 순위 수치가 있음. 사람 재검수 필요.':null};
});
assert.equal(cases.filter(c=>c.comparableWithOldHumanReview).length+
 cases.filter(c=>!c.comparableWithOldHumanReview).length,100);
assert(cases.filter(c=>!c.comparableWithOldHumanReview).every(c=>c.currentHumanAdequacy===null
 && c.currentHumanReview.adequacy===null && c.currentHumanReview.reviewer===null));
const countBy=(list,key)=>list.reduce((a,c)=>(a[c[key]]=(a[c[key]]??0)+1,a),{});
const groupStats=status=>{
 const rows=cases.filter(c=>c.currentStatus===status),known=rows.filter(c=>c.comparableWithOldHumanReview);
 return {total:rows.length,existingComparableHumanReviews:known.length,needNewReview:rows.length-known.length,
  knownAppropriate:known.filter(c=>c.currentHumanAdequacy==='appropriate').length,
  knownInappropriate:known.filter(c=>c.currentHumanAdequacy==='inappropriate').length,
  knownUnverifiable:known.filter(c=>c.currentHumanAdequacy==='unverifiable').length,
  wholeGroupHumanAppropriateRate:null};
};
const previousGenerated=before.filter(hasGeneratedAnswer).length;
const generated=cases.filter(c=>c.factAnswerGenerated).length;
const summary={kind:'MIXED_VERSION_RECOVERY_WORK_STATUS_WITH_VERSION_BOUND_HUMAN_REVIEWS',total:100,
 previous:{pipeline:'question-first-v23-1-domainfix-20261026',statuses:countBy(before.map(r=>r.result),'status'),
  generated:previousGenerated,humanAdequacy:countBy(Object.values(human.reviews),'adequacy')},
 current:{statuses:countBy(cases,'currentStatus'),versions:countBy(cases,'currentPipeline'),generated,
  generatedChangePercentagePoints:generated-previousGenerated,deliveryKinds:countBy(cases,'deliveredKind'),
  responseAvailableIncludingUnverifiedDraft:cases.filter(c=>c.currentDeliveredText).length,
  draftAlreadyAvailableBefore:cases.filter(c=>c.originalDraftAvailable).length,
  unchangedReviewComparable:cases.filter(c=>c.comparableWithOldHumanReview).length,
  newHumanReviewRequired:cases.filter(c=>!c.comparableWithOldHumanReview).length,
  currentHumanAppropriateRateAll100:null,currentHumanNliAgreement:null,
  groups:{automatic:groupStats('completed'),reviewNeeded:groupStats('needs_review'),noClaims:groupStats('no_claims')}},
 recoveredFromOriginalNoAnswer:cases.filter(c=>!c.oldFactAnswerGenerated&&c.factAnswerGenerated).map(c=>c.id),
 paidApiCalls:0,humanLabelsAdded:0,inputs,cases};
await fs.mkdir(root,{recursive:true});
await fs.writeFile(root+'/100건_개선반영_사람검수_비교.json',JSON.stringify(summary,null,2));
const queue=cases.filter(c=>!c.comparableWithOldHumanReview);
await fs.writeFile(root+'/추가검수_대상.json',JSON.stringify({schema:'groundcheck-recovery-answer-review-v1',
 purpose:'Changed fact answers and previously unreviewed draft text; do not import as old blind-review format.',
 humanLabelsPreFilled:false,cases:queue},null,2));
const rows=cases.map(c=>`| ${c.id} | ${c.previousStatus} → ${c.currentStatus} | ${c.deliveredKind} | ${c.oldHumanReview.adequacy} | ${c.comparableWithOldHumanReview?'기존 입력 동일':'재검수 필요'} |`).join('\n');
const g=summary.current.groups;
const md=`# 100건 복구 반영 및 사람 검수 비교\n\n`+
`실제 API 추가 호출 없이 원본 로그를 문항 ID·질문·SHA256로 연결했다. 기존 v23.1 100건 + 이후 v24~v26 복구 + v29 실제 5건을 반영한 **혼합 버전 작업 현황**이다. 최신 단일 버전 100건 정확도 실험이 아니다.\n\n`+
`## 처리 결과\n\n| 지표 | 기존 v23.1 | 복구 반영 | 변화 |\n|---|---:|---:|---:|\n`+
`| 자동 검증 처리 | 43 | ${summary.current.statuses.completed} | +${summary.current.statuses.completed-43} |\n`+
`| 생성 후 검수 필요 | 18 | ${summary.current.statuses.needs_review} | +${summary.current.statuses.needs_review-18} |\n`+
`| 검증 대상 사실 답변 미생성 | 39 | ${summary.current.statuses.no_claims} | ${summary.current.statuses.no_claims-39} |\n`+
`| 사실 답변 생성 | 61 | ${generated} | +${generated-61}%p |\n\n`+
`보조 답변은 사실 답변 생성·자동 검증 성공에 포함하지 않는다. 현재 미생성 문항 중 보조 답변은 ${summary.current.deliveryKinds.unverified_draft??0}건이며, `+
`전체 텍스트 제공 가능은 ${summary.current.responseAvailableIncludingUnverifiedDraft}/100건이다. 이것은 정확도 100%가 아니다. 기존 자료에도 미검증 설명이 있었으므로 v29로 모두 처음 회복됐다는 뜻도 아니다.\n\n`+
`## 사람 평가와 비교 가능한 범위\n\n`+
`기존 A 검수는 적절 60·부적절 0·확인 불가 40건. 원본 정정 R085를 그대로 적용했다. `+
`현재 입력 중 ${summary.current.unchangedReviewComparable}건은 기존 질문·답변·근거·NLI 입력 지문이 같아 원래 검수와 비교 가능하다. `+
`변경 또는 새 보조 답변 ${queue.length}건은 판정을 비워 두었다. 같은 질문이라는 이유로 예전 ‘확인 불가’를 새 답변의 판정으로 복사하지 않았다.\n\n`+
`| 현재 시스템 그룹 | 전체 | 기존 입력 그대로 비교 가능 | 재검수 필요 | 비교 가능분 A 적절 / 확인 불가 |\n|---|---:|---:|---:|---|\n`+
`| 자동 검증 처리 | ${g.automatic.total} | ${g.automatic.existingComparableHumanReviews} | ${g.automatic.needNewReview} | ${g.automatic.knownAppropriate} / ${g.automatic.knownUnverifiable} |\n`+
`| 생성 후 검수 필요 | ${g.reviewNeeded.total} | ${g.reviewNeeded.existingComparableHumanReviews} | ${g.reviewNeeded.needNewReview} | ${g.reviewNeeded.knownAppropriate} / ${g.reviewNeeded.knownUnverifiable} |\n`+
`| 사실 답변 미생성·보조 답변 | ${g.noClaims.total} | ${g.noClaims.existingComparableHumanReviews} | ${g.noClaims.needNewReview} | ${g.noClaims.knownAppropriate} / ${g.noClaims.knownUnverifiable} |\n\n`+
`재검수가 끝나기 전에는 현재 전체 적절률이나 두 그룹 적절률 차이를 계산하지 않는다. A 검수는 답변 수준이므로 사람–NLI 지지·모순·중립 일치율도 계산할 수 없다. `+
`실제 NLI와 비교하려면 동일 근거–주장 쌍에 대한 사람 판정을 별도로 받아야 한다.\n\n`+
`## 품질 위험\n\nR014는 복구 답변의 부연 장소 오류가 이미 별도 점검에서 지적됐다. R085 보조 답변은 미요청 밝기 순위를 덧붙였다. `+
`따라서 생성률 89%를 정확도 89%로 발표하지 않는다.\n\n`+
`## 다음 검수\n\n추가검수_대상.md의 ${queue.length}건만 먼저 검수하면 된다. 새 답변과 보조 답변은 적절/부적절/확인 불가, 충족/부분 충족/미충족으로 평가한다. `+
`기존 100건 전체를 다시 판정할 필요는 없지만, 동일 입력이어도 새로 점검하고 싶으면 원본 평가와 분리해 기록한다.\n\n`+
`## 문항별 연결\n\n| ID | 처리 상태 전후 | 현재 답변 종류 | 예전 A 판정 | 현재 사람 비교 |\n|---|---|---|---|---|\n${rows}\n`;
await fs.writeFile(root+'/100건_개선반영_비교보고서.md',md);
await fs.writeFile(root+'/추가검수_대상.md','# 변경·보조 답변 추가 검수\n\n빈칸만 작성하세요. 기존 판정은 새 답변에 적용되지 않습니다. 외부 확인이 안 되면 확인 불가로 남겨도 됩니다.\n\n'+queue.map(c=>
 `## ${c.id} — ${c.question}\n\n종류: ${c.deliveredKind}\n\n현재 답변:\n\n${c.currentDeliveredText||'(답변 없음)'}\n\n`+
 `${c.warning?'주의: '+c.warning+'\n\n':''}`+
 `- 적절성(적절 / 부적절 / 확인 불가): \n- 질문 충족(충족 / 부분 충족 / 미충족): \n- 이유(선택): \n`).join('\n'));
for(const [p,h] of Object.entries(inputs))assert.equal(sha(await fs.readFile(p)),h,'input unchanged '+p);
console.log(JSON.stringify({...summary,cases:undefined,inputs:undefined},null,2));
