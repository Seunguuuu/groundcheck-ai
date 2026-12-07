// Offline targeted-cohort report and explicitly MIXED-version work-status view.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {hasGeneratedAnswer} from './lib/no-answer-recovery.mjs';
const run='test-results/v24-api-recovery20-20261026',out='outputs/v24-api-recovery20-20261026';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const plan=await read(run+'/plan-before-inference.json'),summary=await read(run+'/summary.json');
const ledger=await read(run+'-budget.json');assert.ok(ledger.retired);
assert.ok(ledger.events.length<=22);assert.equal(ledger.events.length,summary.approvedSubmissions);
const selected=[];
const stage=r=>{
  if(!r?.result)return 'execution_unknown';if(hasGeneratedAnswer(r))return 'answer_generated';
  const a=r.result.answer_coverage??{},rows=a.retrieval??[];
  return a.question_plan?.status==='failed'?'planning_error':rows.some(x=>x.status==='conflict')?'source_conflict':
    rows.some(x=>x.status==='source_policy_blocked')?'source_policy_blocked':
    rows.some(x=>x.status==='search_error')?'search_error':
    rows.some(x=>x.semantic_relevance?.status==='failed')?'selection_error':
    rows.some(x=>x.semantic_relevance?.status==='held')?'semantic_selection_held':'no_direct_evidence';
};
for(const c of plan.cohort){
  const reuse=plan.reused.find(x=>x.id===c.id);
  const path=reuse?.sourceFile??`${run}/${c.id}.json`;
  let bytes;try{bytes=await fs.readFile(path);}catch(e){if(e.code!=='ENOENT')throw e;}
  const r=bytes?JSON.parse(bytes):null;
  if(bytes)assert.equal(sha(bytes),reuse?.sourceSHA256??summary.recordHashes[c.id]);
  if(r?.result){assert.equal(r.result.pipeline_version,plan.pipelineVersion);assert.equal(r.question,c.question);}
  const coverage=r?.result?.answer_coverage??{};
  selected.push({...c,sourceFile:bytes?path:null,sourceSHA256:bytes?sha(bytes):null,
    reused:!!reuse,status:r?.result?.status??(bytes?'execution_unknown':'not_executed'),
    hasGeneratedAnswer:hasGeneratedAnswer(r),failureStage:bytes?stage(r):'not_executed',answer:r?.result?.answer??null,
    questionCoverage:coverage.status??null,scopeIssues:coverage.scope_issues??[],
    directCoveragePassed:hasGeneratedAnswer(r)&&coverage.status==='answered'&&!(coverage.scope_issues??[]).length,
    error:r?.error,decision:r?.result?.revision_history?.at(-1)?.decision,
    questionPlan:coverage.question_plan,
    retrieval:(coverage.retrieval??[]).map(row=>({query:row.query,status:row.status,selected:row.selected,
      availability:row.availability,infrastructureBlocked:row.infrastructure_blocked,
      errors:row.search_diagnostics?.source_errors,semantic:row.semantic_relevance,
      rejected:row.rejected})),
    claims:(r?.result?.verdicts??[]).map(v=>({claim:v.claim,label:v.label,confidence:v.confidence,method:v.verification_method}))});
}
assert.equal(selected.length,25);
const counts={};for(const c of selected)counts[c.status]=(counts[c.status]??0)+1;
const residual=selected.filter(c=>!c.hasGeneratedAnswer),reasons={};for(const c of residual)reasons[c.failureStage]=(reasons[c.failureStage]??0)+1;
const target={pipelineVersion:plan.pipelineVersion,cohortSize:25,newApprovedQuestions:20,reusedQuestions:5,
  sameVersion20:summary.sameVersion20,summary,statuses25:counts,generated25:selected.filter(c=>c.hasGeneratedAnswer).length,
  directCoveragePassed25:selected.filter(c=>c.directCoveragePassed).length,
  blockingAPICases25:selected.filter(c=>c.retrieval.some(r=>r.infrastructureBlocked)).map(c=>c.id),
  wikipedia429Cases25:selected.filter(c=>c.retrieval.some(r=>r.errors?.includes('wikipedia:HTTP 429'))).map(c=>c.id),
  residualReasons:reasons,cases:selected,humanAssessment:null,
  note:'Targeted API-associated failures, including overlapping source-policy cases. Not a full100 v24 evaluation or factual accuracy.'};
// Start with the original saved100; use only saved, verified same-v24 records.
const oldSummary=await read('test-results/final-v23-1-100-20261026/summary.json');
const prior8=await read('outputs/v24-no-answer8-20261026-final/8문항_회복진단_현재상태.json');
const latest=[];
for(let i=1;i<=100;i++){
  const id='R'+String(i).padStart(3,'0');let path=`test-results/final-v23-1-100-20261026/${id}.json`;
  let b=await fs.readFile(path);assert.equal(sha(b),oldSummary.recordHashes[id]);let r=JSON.parse(b);
  const earlier=prior8.cases.find(c=>c.id===id);
  if(earlier){path=id==='R088'?'test-results/v24-midi-approved1-20261026/R088.json':`test-results/v24-no-answer8-20261026-db-recovered/${id}.json`;
    b=await fs.readFile(path);r=JSON.parse(b);assert.equal(r.result.pipeline_version,plan.pipelineVersion);}
  const current=selected.find(c=>c.id===id);
  if(current?.sourceFile){path=current.sourceFile;b=await fs.readFile(path);assert.equal(sha(b),current.sourceSHA256);r=JSON.parse(b);}
  latest.push({id,question:r.question,status:r.result?.status??'execution_unknown',
    answer:r.result?.answer??null,hasGeneratedAnswer:hasGeneratedAnswer(r),
    pipelineVersion:r.result?.pipeline_version??r.pipelineVersion,sourceFile:path,sourceSHA256:sha(b),
    humanLabelsTransferred:0});
}
const latestCounts={},versions={};for(const c of latest){latestCounts[c.status]=(latestCounts[c.status]??0)+1;versions[c.pipelineVersion]=(versions[c.pipelineVersion]??0)+1;}
const workStatus={kind:'MIXED_VERSION_WORK_STATUS_NOT_BENCHMARK',planned:100,
  statuses:latestCounts,generated:latest.filter(c=>c.hasGeneratedAnswer).length,versionCounts:versions,
  cases:latest,humanLabelsTransferred:0,
  note:'Per-question latest saved work status only. Different versions and dates MUST NOT be presented as same-version100 performance or linked to old human labels.'};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/API관련25건_선별재검증_결과.json',JSON.stringify(target,null,2),{flag:'wx'});
await fs.writeFile(out+'/100건_작업현황_혼합버전_평가지표아님.json',JSON.stringify(workStatus,null,2),{flag:'wx'});
const names={completed:'자동처리',needs_review:'검수 필요',no_claims:'미생성',execution_unknown:'실행 결과 미확인',not_executed:'미실행'};
const esc=x=>String(x??'').replaceAll('|','\\|').replaceAll('\n',' ');
const table=selected.map(c=>`| ${c.id} | ${esc(c.question)} | ${c.reused?'재사용':'새 실행'} | ${names[c.status]} | ${c.hasGeneratedAnswer?'있음':'없음/미확인'} |`).join('\n');
const details=selected.map(c=>`### ${c.id} — ${c.question}\n\n상태: ${names[c.status]}, 경로: ${c.reused?'기존 v24 결과 재사용':'승인된 새 실행'}.\n\n답변: ${esc(c.answer)||'실행 결과 미확인 또는 미실행. 근거 부재 판정으로 취급하지 않음.'}\n\n최종 사유: ${esc(c.decision?.reasons?.join(' / '))||c.failureStage}\n`).join('\n');
const text=`# API 문제로 미생성이었던 문항 — v24 선별 재검증\n\n`+
`기존 v23.1 100건 중 답변 미생성이며 infrastructure_blocked 표시가 있던 25건을 선택했다. 이 중 5건은 같은 v24 코드의 정상 저장 결과를 재사용하고, 나머지 20건만 새 승인으로 실행했다. 과거 NLI 검수 필요 답변을 반복 호출하지 않았다. 25건에는 출처 정책 차단이 겹친 5건도 있어 순수 API 오류만의 표본은 아니다.\n\n`+
`## 실제 결과\n\n전체 대상 25건 중 실제 주장 답변 생성 ${target.generated25}건. 상태: ${Object.entries(counts).map(([k,v])=>names[k]+' '+v+'건').join(', ')}. 새 20건 실행 완료 여부: ${summary.sameVersion20?'동일 버전으로 모두 정상 저장':'중단/미완료 — 상세 JSON의 stopReason 확인'}.\n\n`+
`새 검증 요청 ${summary.approvedSubmissions}회, 연결 오류 재시도 ${summary.connectionRetries}회. 기존 결과 재사용은 모델 재호출이 아니다. 시간 초과를 자동 재실행하지 않았으며, 실행 결과 미확인은 중립·미생성으로 바꾸지 않는다.\n\n`+
`| ID | 질문 | 경로 | 시스템 상태 | 실제 주장 답변 |\n|---|---|---|---|---|\n${table}\n\n`+
`남은 미생성·미확인 관측 단계: ${Object.entries(reasons).map(([k,v])=>k+' '+v+'건').join(', ')||'없음'}. 실제 답변이 있어도 NLI/질문 충족 검사에서 검수 필요이면 그대로 남겼다. 정답을 추측하거나 출처 기준·임계값을 낮춰 응답 성공으로 채우지 않았다.\n\n`+
`참고로 사실 주장이 포함된 답변 생성과 질문 직접 충족은 별개다. 자동 질문 충족 검사까지 통과한 것은 ${target.directCoveragePassed25}/25건이며, 이 검사도 사람의 답변 적절성 평가나 사실 정확도는 아니다.\n\n`+
`최종 질문 검색 행의 API 차단 표시는 ${target.blockingAPICases25.length}건이다. 위키백과429 기록 자체는 ${target.wikipedia429Cases25.length}건(${target.wikipedia429Cases25.join(', ')||'없음'})에 남아 있다. 해당 제공자의 실패를 숨긴 것이 아니라 다른 정상 자료를 유지해 검증을 계속한 것이다.\n\n`+
`## 전체 100개 질문의 최신 작업 현황 — 혼합 버전\n\n`+
`각 질문에 대해 현재 확보한 가장 최근 결과를 연결하면 실제 주장 답변 ${workStatus.generated}/100건이다. 상태: ${Object.entries(latestCounts).map(([k,v])=>names[k]+' '+v+'건').join(', ')}. 버전별 기록 수: ${Object.entries(versions).map(([k,v])=>k+' '+v+'건').join(', ')}.\n\n`+
`이 숫자는 **혼합 버전 작업 현황이며 동일 버전 100건 실험 결과가 아니다.** 이전 v23.1 100건과 새 v24 선별 실행을 섞어 v24 정확도·성능이라고 발표하면 안 된다. 별도 JSON에 문항별 실제 버전·출처 파일·해시를 남겼다. 기존 A 검수는 옛 입력 평가이며 새 답변에 이전하지 않았다. 기존 100건 검수 파일도 변경하지 않았다.\n\n`+
`## ‘응답은 모두’ 목표의 정의\n\nAPI가 HTTP200을 반환하거나 확인 불가 안내문을 내는 것과, 질문에 대한 사실 주장 답변을 생성하는 것은 다르다. 이번 회복 수는 실제 주장 답변 기준이다. 근거가 부족하면 무엇이 부족한지 안내할 수 있지만 정답 응답으로 더하지 않는다. 선택된 실패 사례이므로 전체 100건 자동처리율/정답률 개선의 인과 증거나 일반 성능이 아니다. 새 답변의 사람 평가·NLI 관계 일치율은 아직 미측정이다.\n\n`+
`로그에 보이는 새 검색 ${summary.visibleReportedSearchCredits}크레딧은 불완전하며 Gemini 비용과 전체 청구를 포함하지 않는다.\n\n`+
`## 문항별 실제 답변\n\n${details}`;
await fs.writeFile(out+'/API실패_선별회복_결과와_남은과제.md',text,{flag:'wx'});
console.log(JSON.stringify({out,statuses25:counts,generated25:target.generated25,latest100Mixed:workStatus.generated,
  latestStatuses:latestCounts,versionCounts:versions,notFull100Benchmark:true}));
