// Frozen saved-run comparison; no API calls, review transfer or result mutation.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {hasGeneratedAnswer} from './lib/no-answer-recovery.mjs';
const run='test-results/v25-no-answer22-20261026',out='outputs/v25-no-answer22-20261026';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const plan=await read(run+'/plan-before-inference.json'),summary=await read(run+'/summary.json');
const budget=await read(run+'-budget.json');assert.ok(budget.retired);
assert.equal(budget.data?.events?.length??budget.events.length,summary.approvedSubmissions);
const latest=await read('outputs/v24-api-recovery20-20261026/100건_작업현황_혼합버전_평가지표아님.json');
const reason=r=>{
  if(!r?.result)return 'execution_unknown';if(hasGeneratedAnswer(r))return 'answer_generated';
  const rows=r.result.answer_coverage?.retrieval??[];
  return r.result.answer_coverage?.question_plan?.status==='failed'?'planning_error':
    r.result.answer_coverage?.question_plan?.status==='invalid_metadata'?'planning_invalid_metadata':
    r.result.answer_coverage?.question_plan?.status==='empty'?'planning_empty':
    rows.some(x=>x.status==='conflict')?'source_conflict':
    rows.some(x=>x.status==='source_policy_blocked')?'source_policy':
    rows.some(x=>x.infrastructure_blocked||x.status==='search_error')?'infrastructure':
    rows.some(x=>x.semantic_relevance?.status==='failed')?'selection_error':
    rows.some(x=>x.semantic_relevance?.status==='held')?'semantic_held':'no_direct_evidence';
};
const cases=[];
for(const c of plan.pending){
  const before=await fs.readFile(c.sourceFile);assert.equal(sha(before),c.sourceSHA256);
  let bytes;try{bytes=await fs.readFile(`${run}/${c.id}.json`);}catch(e){if(e.code!=='ENOENT')throw e;}
  const r=bytes?JSON.parse(bytes):null;
  if(bytes)assert.equal(sha(bytes),summary.recordHashes[c.id]);
  if(r?.result){assert.equal(r.result.pipeline_version,plan.pipelineVersion);assert.equal(r.question,c.question);}
  const a=r?.result?.answer_coverage??{},rows=a.retrieval??[];
  cases.push({...c,sourceFileBefore:c.sourceFile,sourceSHA256Before:c.sourceSHA256,
    sourceFile:bytes?`${run}/${c.id}.json`:null,sourceSHA256:bytes?sha(bytes):null,
    status:r?.result?.status??(bytes?'execution_unknown':'not_executed'),generated:hasGeneratedAnswer(r),
    stage:bytes?reason(r):'not_executed',answer:r?.result?.answer??null,
    coverage:a.status??null,scopeIssues:a.scope_issues??[],
    directCoveragePassed:hasGeneratedAnswer(r)&&a.status==='answered'&&!(a.scope_issues??[]).length,
    plan:a.question_plan,elapsedMs:r?.elapsedMs,errors:r?.error,
    retrieval:rows.map(x=>({query:x.query,status:x.status,selected:x.selected,
      infrastructureBlocked:x.infrastructure_blocked,availability:x.availability,
      semantic:x.semantic_relevance,rejected:x.rejected,errors:x.search_diagnostics?.source_errors})),
    claims:(r?.result?.verdicts??[]).map(x=>({claim:x.claim,label:x.label,confidence:x.confidence,
      method:x.verification_method})),humanLabelsTransferred:0});
}
const counts=values=>{const o={};for(const v of values)o[v]=(o[v]??0)+1;return o;};
const stats={planned:22,executed:summary.attempted,statuses:counts(cases.map(c=>c.status)),
  generated:cases.filter(c=>c.generated).length,directCoveragePassed:cases.filter(c=>c.directCoveragePassed).length,
  residualReasons:counts(cases.filter(c=>!c.generated).map(c=>c.stage)),
  sameVersion22:summary.sameVersion22,stopReason:summary.stopReason,submissions:summary.approvedSubmissions,
  connectionRetries:summary.connectionRetries,visibleReportedSearchCredits:summary.visibleReportedSearchCredits,
  finalInfrastructureBlockedCases:cases.filter(c=>c.retrieval.some(r=>r.infrastructureBlocked)).map(c=>c.id),
  questionPlanStatuses:counts(cases.map(c=>c.plan?.status??'not_recorded')),
  billingComplete:false,humanAssessment:null};
const qualityCheck=await read(out+'/품질점검_출처오류_R014.json');
const artifact={pipelineVersion:plan.pipelineVersion,stats,cases,assistantSourceChecks:[qualityCheck],
  note:'Targeted residual cohort. Response generation/automatic status are not factual accuracy or human agreement.'};
const work=[];
for(const old of latest.cases){const c=cases.find(c=>c.id===old.id);
  work.push(c?.sourceFile&&c.status!=='execution_unknown'?{id:c.id,question:c.question,
    status:c.status,answer:c.answer,hasGeneratedAnswer:c.generated,pipelineVersion:plan.pipelineVersion,
    sourceFile:c.sourceFile,sourceSHA256:c.sourceSHA256,humanLabelsTransferred:0}:old);}
const mixed={kind:'MIXED_VERSION_WORK_STATUS_NOT_BENCHMARK',planned:100,
  generated:work.filter(c=>c.hasGeneratedAnswer).length,statuses:counts(work.map(c=>c.status)),
  versionCounts:counts(work.map(c=>c.pipelineVersion)),cases:work,humanLabelsTransferred:0};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/22건_실제재시험_비교결과.json',JSON.stringify(artifact,null,2),{flag:'wx'});
await fs.writeFile(out+'/100건_최신작업현황_혼합버전_평가지표아님.json',JSON.stringify(mixed,null,2),{flag:'wx'});
const labels={completed:'자동처리',needs_review:'검수 필요',no_claims:'미생성',execution_unknown:'결과 미확인',not_executed:'미실행'};
const reasons={answer_generated:'답변 생성',source_conflict:'출처 충돌',source_policy:'출처 신뢰 정책',infrastructure:'API·인프라',
  planning_invalid_metadata:'질문 계획 메타데이터 검증 실패',planning_empty:'질문 계획 빈 결과',
  selection_error:'문장 선택 처리 오류',semantic_held:'질문 직접 근거 선택 보류',planning_error:'계획 API 오류',no_direct_evidence:'직접 근거 미확보',
  execution_unknown:'실행 결과 미확인',not_executed:'미실행'};
const esc=x=>String(x??'').replaceAll('|','\\|').replaceAll('\n',' ');
const table=cases.map(c=>`| ${c.id} | ${esc(c.question)} | ${labels[c.status]} | ${c.generated?'생성':'없음/미확인'} | ${reasons[c.previousStage]} → ${reasons[c.stage]} |`).join('\n');
const details=cases.map(c=>`### ${c.id} — ${c.question}\n\n답변: ${c.answer??'미실행 또는 결과 미확인'}\n\n`+
  `질문 충족도: ${c.coverage??'미측정'} / 주장 판정: ${c.claims.map(x=>x.label+' — '+x.claim).join('; ')||'없음'}.\n`).join('\n');
const text=`# v25 미생성 22건 실제 재시험\n\n`+
`## 결과\n\n승인 대상 22건 중 ${stats.executed}건 실행. 실제 주장 답변 생성 ${stats.generated}건, 기계적 질문 충족 통과 ${stats.directCoveragePassed}건. 상태: ${Object.entries(stats.statuses).map(([k,v])=>labels[k]+' '+v+'건').join(', ')}. 동일 v25 22건 정상 저장 완료: ${stats.sameVersion22?'예':'아니오'}. 중단 사유: ${stats.stopReason??'없음'}.\n\n`+
`직전 미생성 22건은 v23.1 11건·v24 11건의 혼합 상태였다. 이번에는 같은 코드·모델 설정으로 고정했고 원본 로그·사람 검수를 보존했다. 검색 시점과 모델 출력 차이도 있어 변화 전체를 특정 패치 하나의 효과로 단정할 수 없다. 생성률과 자동처리율은 정확도나 사람-NLI 일치율이 아니다.\n\n`+
`기존 100건에 이번 저장 결과를 반영한 최신 작업 현황은 답변 ${mixed.generated}/100건이다. 이는 버전 혼합 작업 현황일 뿐 동일 버전 100건 평가가 아니다.\n\n`+
`## 남은 원인\n\n${Object.entries(stats.residualReasons).map(([k,v])=>reasons[k]+' '+v+'건').join(', ')||'미생성 잔여 없음'}.\n\n`+
`## 생성됐지만 사실 오류가 남은 사례 — R014\n\n`+
`자동처리된 독일 통일 답변은 통일 연도(1990)는 맞지만 장벽 붕괴 날짜를 1989년 10월 9일이라고 덧붙였다. 선택된 KCI 논문 초록 자체에 그 날짜가 적혀 있고, 같은 논문의 중첩 구간 3개에 대해 NLI가 지지했다. 따라서 NLI의 문장 관계 지지가 현실의 진실을 보증하지 않는 사례다. [독일 연방정부 기록](https://www.bundesregierung.de/breg-de/schwerpunkte/deutsche-einheit/die-mauer-ist-offen--403858)은 1989년 11월 9일로 명시한다.\n\n`+
`이는 별도의 보조 도구로 확인한 분석자 출처 점검이며 사람 A 검수가 아니다. 원본 자동처리 상태와 NLI 입력·출력은 변경하지 않았다. 해당 외부 확인 자료를 실행 중인 파이프라인에 넣거나 추가 유료 검증을 하지 않았다. 생성 건수에 포함되지만 정확성 성공 사례로 제시하면 안 된다. 후속 개선은 불필요한 부연 사실 최소화, 독립 출처 단위 교차 확인, 호스트 신뢰도와 실제 저자·문서 종류의 구분이다.\n\n`+
`## 문항별 비교\n\n| 번호 | 질문 | v25 상태 | 답변 | 직전 → v25 경로 |\n|---|---|---|---|---|\n${table}\n\n`+
`## 답변 및 NLI 기록\n\n${details}\n`+
`## 비용·보존·한계\n\n검증 요청 ${stats.submissions}회, 연결 오류 재시도 ${stats.connectionRetries}회. 로그에 관측된 검색 크레딧 ${stats.visibleReportedSearchCredits}; 전체 청구 내역이 아니며 Gemini·일부 실패 호출 비용은 포함되지 않을 수 있다. 시간 초과는 자동 재실행하지 않았다. API 차단은 근거 부족이나 NLI 중립으로 바꾸지 않았다. 이번 실행으로 사람 판정을 새로 만들거나 이전 검수를 전이하지 않았다.\n`;
await fs.writeFile(out+'/v25_22건_실제결과와_이전비교.md',text,{flag:'wx'});
console.log(JSON.stringify({stats,mixedGenerated:mixed.generated,mixedStatuses:mixed.statuses},null,2));
