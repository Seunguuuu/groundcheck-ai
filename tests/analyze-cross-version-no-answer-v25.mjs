// Saved records only. No provider calls or changes to human reviews/results.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {hasGeneratedAnswer} from './lib/no-answer-recovery.mjs';
const out='outputs/v25-cross-version-20261026';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const latest=await read('outputs/v24-api-recovery20-20261026/100건_작업현황_혼합버전_평가지표아님.json');
const cohorts={v17_1:'test-results/feedback-random-100-v17.1-20261015',
  v20_1:'test-results/pre-review-v20-20261025-full-v20-1',
  v22:'test-results/pre-review-v22-20261025-full',v23_1:'test-results/final-v23-1-100-20261026'};
const names={answer_generated:'답변 생성',source_conflict:'출처 충돌',source_policy:'출처 정책',
  infrastructure:'API·인프라 차단',selection_error:'문장 선택 처리 오류',semantic_held:'질문 직접 근거 선택 보류',
  planning_error:'질문 계획 API 오류',no_direct_evidence:'직접 근거 미확보·일반 검색 경로'};
function diagnose(record,path,bytes){
  const r=record.result??{},coverage=r.answer_coverage??{},rows=coverage.retrieval??[];
  const generated=hasGeneratedAnswer(record);
  const stage=generated?'answer_generated':coverage.question_plan?.status==='failed'?'planning_error':
    rows.some(x=>x.status==='conflict')?'source_conflict':
    rows.some(x=>x.status==='source_policy_blocked')?'source_policy':
    rows.some(x=>x.infrastructure_blocked||x.status==='search_error')?'infrastructure':
    rows.some(x=>x.semantic_relevance?.status==='failed')?'selection_error':
    rows.some(x=>x.semantic_relevance?.status==='held')?'semantic_held':'no_direct_evidence';
  return {sourceFile:path,sourceSHA256:sha(bytes),version:r.pipeline_version??record.pipelineVersion??null,
    status:r.status,generated,stage,finalClaimCount:(r.verdicts??[]).length,
    plan:coverage.question_plan??null,
    flags:{infrastructureBlocked:rows.some(x=>x.infrastructure_blocked),
      sourceErrors:[...new Set(rows.flatMap(x=>x.search_diagnostics?.source_errors??[]))],
      candidateBudgetOmitted:rows.some(x=>x.semantic_relevance?.budget_omitted>0),
      noSemanticSelection:!rows.some(x=>x.semantic_relevance),
      returnedBody:rows.some(x=>x.search_diagnostics?.providers?.tavily?.body_passages>0)},
    retrieval:rows.map(x=>({query:x.query,status:x.status,selected:x.selected,
      semanticStatus:x.semantic_relevance?.status,candidates:x.semantic_relevance?.candidates,
      eligiblePool:x.semantic_relevance?.eligible_pool_size,budgetOmitted:x.semantic_relevance?.budget_omitted,
      rejected:x.rejected}))};
}
const cases=[];
for(const current of latest.cases){
  const history={};
  for(const [key,dir]of Object.entries(cohorts)){
    const path=`${dir}/${current.id}.json`,bytes=await fs.readFile(path),record=JSON.parse(bytes);
    assert.equal(record.question,current.question);
    history[key]=diagnose(record,path,bytes);
  }
  const bytes=await fs.readFile(current.sourceFile);assert.equal(sha(bytes),current.sourceSHA256);
  const now=diagnose(JSON.parse(bytes),current.sourceFile,bytes);
  cases.push({id:current.id,question:current.question,history,latest:now,humanLabelsTransferred:0});
}
const count=xs=>{const result={};for(const x of xs)result[x]=(result[x]??0)+1;return result;};
const baselines=Object.fromEntries(Object.keys(cohorts).map(key=>[key,{
  cases:100,generated:cases.filter(c=>c.history[key].generated).length,
  statuses:count(cases.map(c=>c.history[key].status)),
  noAnswerStages:count(cases.filter(c=>!c.history[key].generated).map(c=>c.history[key].stage))}]));
const residual=cases.filter(c=>!c.latest.generated);
const stats={baselines,latestKind:latest.kind,latestGenerated:latest.generated,
  latestResidual:residual.length,residualVersionCounts:count(residual.map(c=>c.latest.version)),
  residualStages:count(residual.map(c=>c.latest.stage)),
  residualInfrastructureBlocked:residual.filter(c=>c.latest.flags.infrastructureBlocked).length,
  residualFinalClaimCount:residual.reduce((n,c)=>n+c.latest.finalClaimCount,0),
  residualWithCandidateOmission:residual.filter(c=>c.latest.flags.candidateBudgetOmitted).length,
  v23NoAnswerNowGenerated:cases.filter(c=>!c.history.v23_1.generated&&c.latest.generated).length};
const artifact={analysisVersion:'v25-offline-diagnosis',apiCalls:0,modelInferences:0,
  humanLabelsTransferred:0,stats,cases,
  limitations:['Final-stage classification is not a uniquely proven cause.',
    'Current status mixes v23.1 and selected v24 cases, not a full v24 evaluation.',
    'Missing candidate text does not prove the external source lacks the fact.',
    'No answer recovery or factual accuracy can be claimed for v25 without inference and human review.']};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/이전_현재_100건_미생성_통합분석.json',JSON.stringify(artifact,null,2),{flag:'wx'});
const esc=s=>String(s??'').replaceAll('|','\\|').replaceAll('\n',' ');
const table=residual.map(c=>`| ${c.id} | ${esc(c.question)} | ${c.latest.version?.includes('v24')?'v24':'v23.1'} | ${names[c.history.v23_1.stage]} → ${names[c.latest.stage]} |`).join('\n');
const text=`# 이전·현재 버전 응답 미생성 통합 분석\n\n`+
`## 핵심 결과\n\n`+
`동일 질문 100개의 저장 로그를 비교했다. v23.1의 실제 주장 답변은 ${baselines.v23_1.generated}건이었다. 선별 v24 복구 후 질문별 최신 저장 상태는 ${latest.generated}건 생성·${residual.length}건 미생성이다. 이는 v23.1 72건과 v24 28건을 합친 작업 현황이며, 동일 버전 성능이나 정확도가 아니다. 기존 검수·원본 실행 결과는 변경하지 않았다.\n\n`+
`| 전체 100건 실행 버전 | 답변 생성 | 미생성 |\n|---|---:|---:|\n`+
Object.entries(baselines).map(([k,v])=>`| ${k.replaceAll('_','.')} | ${v.generated} | ${100-v.generated} |`).join('\n')+
`\n\n## 원인이 어떻게 바뀌었나\n\n`+
`v23.1 미생성 최종 경로: ${Object.entries(baselines.v23_1.noAnswerStages).map(([k,v])=>names[k]+' '+v+'건').join(', ')}. API 차단과 근거 부족은 겹칠 수 있다.\n\n`+
`최신 미생성 ${residual.length}건: ${Object.entries(stats.residualStages).map(([k,v])=>names[k]+' '+v+'건').join(', ')}. 이 중 인프라 차단 표시 ${stats.residualInfrastructureBlocked}건, 최종 답변 주장 판정 ${stats.residualFinalClaimCount}개다. 즉 대부분 NLI가 생성 답변을 틀렸다고 판정한 것이 아니라 그 전에 근거 선택·생성이 멈춘 것이다. 이전 버전 결과가 남은 11건을 v24 실패로 단정할 수 없다.\n\n`+
`후보 예산 생략 표시가 남은 문항은 ${stats.residualWithCandidateOmission}건이다. 생략되었다는 사실만으로 필요한 정답 근거가 있었음을 증명하지는 않는다. 다만 코드상 두 번의 축소(페이지별 상위 3개+소개 2개 → 전체 24개 선택)가 있고, 유사한 중첩 문장이 여러 후보 슬롯을 차지하는 경로를 확인했다. 일부 연도 후보는 본문 사건이 아니라 열람 날짜다. 일반 검색 경로로 빠진 문항은 모델 원시 계획을 보존하지 않아 띄어쓰기·스키마·의도적 빈 계획 중 무엇 때문인지 과거 로그만으로 확정할 수 없다.\n\n`+
`## v25 수정 사항\n\n`+
`1. 이미 수집한 원문에서 페이지별 상위 8개+소개 2개까지 보존한다. 추가 검색 요청 없이 조기 누락을 줄이고 의미 선택 모델 입력은 여전히 최대 24개다.\n`+
`2. 같은 페이지의 80% 이상 길이가 겹치는 포함 관계 문장은 삭제하지 않고 후순위로 보내 다른 속성 문장이 먼저 들어갈 기회를 준다. 원문 연결·요약·정답 삽입은 하지 않는다.\n`+
`3. 질문 계획의 띄어쓰기만 원문 연속 구간에 맞춰 복구한다. 새 단어·동의어·정답은 허용하지 않는다. 숫자 포함 대상 이름과 제안 정답 수치를 구분하고 대상이 이미 포함된 긴 주어의 중복 검색 삽입을 막는다.\n`+
`4. 의도적 빈 계획, 잘못된 JSON·메타데이터, API 오류를 구분해 기록한다. 검증 실패를 답변 생성 허가로 바꾸지 않는다.\n`+
`5. 순수 열람 날짜에는 연도 사실 가산점을 주지 않는다. 실제 사건 연도·반례 연도는 그대로 보존한다.\n\n`+
`출처 신뢰 정책, NLI 임계값, 사람 검수는 유지한다. R089의 비신뢰 출처 정의를 자동 승인하거나, 남은 문항의 정답을 코드에 넣는 방식은 사용하지 않았다.\n\n`+
`## 미생성 문항별 이력\n\n| 번호 | 질문 | 최신 저장 버전 | v23.1 → 최신 최종 경로 |\n|---|---|---|---|\n${table}\n\n`+
`## 검증 범위와 다음 단계\n\n이번 분석과 로컬 테스트는 API 호출 0회다. 수정 후 실제 회복 건수는 아직 측정하지 않았다. 질문 계획이 의도적으로 비어 있거나 신뢰할 직접 근거가 없으면 여전히 보류한다. 새 API 승인을 받으면 미생성 대상부터 동일 v25로 선별 시험하고, 원문 후보 도달 여부·생성률·질문 충족도·실제 NLI 경로를 확인해야 한다. 생성률을 높이기 위해 허위 지지를 허용하지 않는다. 이전 사람 검수는 새 답변에 전이하지 않는다.\n`;
await fs.writeFile(out+'/미생성_통합원인과_v25_개선보고서.md',text,{flag:'wx'});
console.log(JSON.stringify(stats,null,2));
