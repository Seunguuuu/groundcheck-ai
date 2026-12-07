// Offline interruption report. Never exports an incomplete run as a final100 review cohort.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {hasGeneratedAnswer} from './lib/no-answer-recovery.mjs';
const run='test-results/final-v23-1-100-20261026';
const out='outputs/final-v23-1-100-20261026-interrupted';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const summary=await read(run+'/summary.json'),plan=await read(run+'/plan-before-inference.json');
assert.equal(summary.sameVersion100,false);assert.ok(summary.stopReason);
const ledger=await read(run+'-approved-budget.json');
const cases=[],sourceErrorCases={},failed=[],baseline={statuses:{},withAnswer:0},stages={};
for(const c of plan.cases){
  const hash=summary.recordHashes[c.id];if(!hash)continue;
  const bytes=await fs.readFile(`${run}/${c.id}.json`),r=JSON.parse(bytes);
  assert.equal(sha(bytes),hash);assert.equal(r.question,c.question);
  assert.equal(r.result.pipeline_version,plan.pipelineVersion);assert.equal(r.savedAnswerMatches,true);
  const old=await read(`test-results/pre-review-v22-20261025-full/${c.id}.json`);assert.equal(old.question,c.question);
  baseline.statuses[old.result.status]=(baseline.statuses[old.result.status]??0)+1;
  if(hasGeneratedAnswer(old))baseline.withAnswer++;
  const coverage=r.result.answer_coverage??{},retrieval=coverage.retrieval??[];
  const errors=[...new Set(retrieval.flatMap(x=>x.search_diagnostics?.source_errors??[]))];
  for(const e of errors)sourceErrorCases[e]=(sourceErrorCases[e]??0)+1;
  const providerFailed=coverage.question_plan?.status==='failed';
  if(providerFailed)failed.push({id:c.id,question:c.question,questionPlan:coverage.question_plan,
    threadId:r.result.thread_id,searchStarted:!retrieval.every(x=>x.status==='planning_error')});
  const stage=providerFailed?'planning_provider_error':hasGeneratedAnswer(r)?'answer_generated':
    retrieval.some(x=>x.status==='conflict')?'source_conflict':
    retrieval.some(x=>x.status==='source_policy_blocked')?'source_policy_blocked':
    retrieval.some(x=>x.status==='search_error')?'search_error':
    retrieval.some(x=>x.semantic_relevance?.status==='held')?'semantic_selection_held':'no_direct_evidence';
  stages[stage]=(stages[stage]??0)+1;
  cases.push({id:c.id,question:c.question,status:r.result.status,hasAnswer:hasGeneratedAnswer(r),stage,
    sourceErrors:errors,v22Status:old.result.status,v22HasAnswer:hasGeneratedAnswer(old)});
}
assert.equal(cases.length,summary.attempted);
const notAttempted=plan.cases.filter(c=>!summary.recordHashes[c.id]).map(c=>c.id);
const report={createdAt:new Date().toISOString(),pipelineVersion:plan.pipelineVersion,
  complete100:false,summary,attemptedQuestions:cases.length,notAttempted,failed,stages,sourceErrorCases,
  v22SameAttemptedSubset:baseline,cases,codeFingerprint:plan.codeFingerprint,
  approvedConnectionRetriesUsed:ledger.events.filter(e=>e.retry).length,
  finalReviewExported:false,humanLabelsAdded:0,humanComparison:null,
  notes:['Do not present this interrupted subset as final100 results or accuracy.',
    'HTTP 402 occurred in the Gemini planning stage; the sanitized record does not establish the precise billing/account cause.',
    'Failed provider execution is not an NLI neutral judgment.',
    'Existing answers and human reviews were not overwritten. No extra paid retry was made.']};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/실행중단_진단.json',JSON.stringify(report,null,2),{flag:'wx'});
const md=`# v23.1 100건 실행 중단 보고\n\n`+
`100문항 중 ${cases.length}문항을 실행·저장한 뒤 중단했다. 최종 100건 평가가 아니다. 미실행 ${notAttempted.length}문항(${notAttempted[0]}–${notAttempted.at(-1)}). 기존 결과를 덮어쓰거나 새 답변에 사람 판정을 옮기지 않았다.\n\n`+
`## 실제 중단 사유\n\n${failed.map(f=>`${f.id}: ${f.question}\n\n질문 분석 단계 Gemini ${f.questionPlan.error_type}, HTTP ${f.questionPlan.http_status}. 검색 시작: ${f.searchStarted?'예':'아니요'}. 재시도 가능 표시: ${f.questionPlan.retryable}.`).join('\n\n')}\n\n`+
`요금·결제·계정 제한 등은 제공자 계정에서 확인해야 하며, 저장된 정제 오류만으로 정확한 원인은 확정할 수 없다. 단순 연결 오류가 아니므로 승인된 연결 재시도 범위로 다시 호출하지 않았다.\n\n`+
`## 중간 집계\n\n| 상태 | 건수 |\n|---|---:|\n| 자동처리 | ${summary.statuses.completed??0} |\n| 검수 필요 | ${summary.statuses.needs_review??0} |\n| 답변 미생성(실행 오류 포함) | ${summary.statuses.no_claims??0} |\n| 미실행 | ${notAttempted.length} |\n\n`+
`실제 사실 주장 답변 생성 ${summary.withAnswer}/${cases.length}. DB 저장 답변 일치 ${summary.savedMatches}/${cases.length}. 실행 오류 ${failed.length}건은 NLI 중립이 아니다. 처리 완료는 사실 정답을 의미하지 않는다.\n\n`+
`미생성·실패 단계 분류: ${Object.entries(stages).filter(([k])=>k!=='answer_generated').map(([k,v])=>k+' '+v+'건').join(', ')}. 관측 단계이며 단일 원인 확정이 아니다.\n\n`+
`외부 제공자 오류가 기록된 문항 수: ${Object.entries(sourceErrorCases).map(([k,v])=>k+' '+v+'건').join(', ')}. 정상 근거로 답변한 문항도 포함하므로 오류 건수를 답변 실패 건수로 해석하지 않는다.\n\n`+
`같은 ${cases.length}개 질문의 v22 상태는 자동처리 ${baseline.statuses.completed??0}건, 검수 필요 ${baseline.statuses.needs_review??0}건, 미생성 ${baseline.statuses.no_claims??0}건이었다. 선택된 앞부분만의 중간 비교이며 전체 100건 성능 차이로 보고할 수 없다. 검색 가용성도 달랐다.\n\n`+
`## 이어서 할 일\n\nGemini 계정의 결제·사용 한도를 확인한다. 복구 후 미실행 ${notAttempted.length}문항은 기존 승인 범위에 남아 있지만, ${failed.map(f=>f.id).join(', ')} 재실행은 연결 오류 재시도에 해당하지 않으므로 추가 1문항 재실행 승인이 필요하다. 그때도 같은 코드 버전을 유지하고 옛 실패 기록을 별도로 보존해야 한다. 코드 수정이 필요하다면 버전을 바꾸고 결과를 하나의 동일 버전 실험으로 섞지 않는다.\n\n`+
`100건이 끝나기 전에는 새 최종 검수 JSON을 만들거나 등록하지 않았다. 현재 화면의 예전 검수 자료를 이번 실행 결과라고 생각하고 새로 검수하지 않도록 주의한다. 실제 사람 비교는 미측정이다.\n\n`+
`검증 요청 ${summary.approvedSubmissions}회, 연결 오류 재시도 ${summary.connectionRetries}회. 로그에 보이는 검색 ${summary.reportedVisibleCredits}크레딧은 불완전하며 Gemini 청구액을 포함하지 않는다.\n\n원본 실행: ${run}\n\n버전: ${plan.pipelineVersion}\n`;
await fs.writeFile(out+'/실행중단_현황과_이어가기.md',md,{flag:'wx'});
console.log(JSON.stringify({out,attempted:cases.length,notAttempted:notAttempted.length,failed,stages,baseline,finalReviewExported:false}));
