// Offline paired comparison. Never mutates original runs or human reviews.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {hasGeneratedAnswer} from './lib/no-answer-recovery.mjs';
const run='test-results/v26-recovery17-20261026',out='outputs/v26-recovery17-20261026';
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const plan=await read(run+'/plan-before-inference.json'),summary=await read(run+'/summary.json');
const budget=await read(run+'-budget.json');assert.ok(budget.retired);
assert.equal(budget.events.length,summary.approvedSubmissions);
const stage=r=>{
 if(!r?.result)return 'execution_unknown';if(hasGeneratedAnswer(r))return 'answer_generated';
 const a=r.result.answer_coverage??{},rows=a.retrieval??[];
 return a.question_plan?.status==='failed'?'planning_error':a.question_plan?.status==='invalid_metadata'?'planning_invalid_metadata':
  rows.some(x=>x.status==='conflict')?'source_conflict':rows.some(x=>x.infrastructure_blocked||x.status==='search_error')?'infrastructure':
  rows.some(x=>x.semantic_relevance?.status==='failed')?'selection_error':rows.some(x=>x.status==='source_policy_blocked')?'source_policy':
  rows.some(x=>x.semantic_relevance?.status==='held')?'semantic_held':'no_direct_evidence';
};
const cases=[];
for(const c of plan.pending){
 const beforeBytes=await fs.readFile(c.sourceFile);assert.equal(sha(beforeBytes),c.sourceSHA256);
 const before=JSON.parse(beforeBytes);let bytes;
 try{bytes=await fs.readFile(`${run}/${c.id}.json`);}catch(e){if(e.code!=='ENOENT')throw e;}
 const r=bytes?JSON.parse(bytes):null;
 if(bytes)assert.equal(sha(bytes),summary.recordHashes[c.id]);
 if(r?.result){assert.equal(r.result.pipeline_version,plan.pipelineVersion);assert.equal(r.question,c.question);}
 const a=r?.result?.answer_coverage??{},rows=a.retrieval??[];
 cases.push({...c,sourceFileBefore:c.sourceFile,sourceSHA256Before:c.sourceSHA256,
  sourceFile:bytes?`${run}/${c.id}.json`:null,sourceSHA256:bytes?sha(bytes):null,
  previousAnswer:before.result.answer,status:r?.result?.status??(bytes?'execution_unknown':'not_executed'),
  generated:hasGeneratedAnswer(r),stage:bytes?stage(r):'not_executed',answer:r?.result?.answer??null,
  questionCoverage:a.status??null,scopeIssues:a.scope_issues??[],
  directCoveragePassed:hasGeneratedAnswer(r)&&a.status==='answered'&&!(a.scope_issues??[]).length,
  questionPlan:a.question_plan,elapsedMs:r?.elapsedMs,error:r?.error,
  finalRetrieval:rows.map(x=>({query:x.query,status:x.status,selected:x.selected,availability:x.availability,
   infrastructureBlocked:x.infrastructure_blocked,semantic:x.semantic_relevance,rejected:x.rejected,
   errors:x.search_diagnostics?.source_errors})),
  research:a.supplemental_research??[],claims:(r?.result?.verdicts??[]).map(x=>({
   claim:x.claim,label:x.label,confidence:x.confidence,method:x.verification_method,
   tracedNeuralPairs:(x.relation_checks??[]).filter(k=>k.input_snapshot&&k.raw_prediction?.model).length})),
  humanLabelsTransferred:0});
}
const counts=xs=>{const o={};for(const x of xs)o[x]=(o[x]??0)+1;return o;};
const failures=cases.filter(c=>c.role==='previous_no_answer'),control=cases.find(c=>c.id==='R014');
const controlCheck={kind:'ASSISTANT_LITERAL_CHECK_NOT_HUMAN_REVIEW',previousWrongDate:'1989-10-09',
  generated:control.generated,answer:control.answer,
  oldWrongDateLiteralPresent:!!control.answer&&/1989년\s*10월\s*9일/.test(control.answer),
  correctWallDateLiteralPresent:!!control.answer&&/1989년\s*11월\s*9일/.test(control.answer),
  reunification1990LiteralPresent:!!control.answer&&/1990년/.test(control.answer),
  primarySource:'https://www.bundesregierung.de/breg-de/schwerpunkte/deutsche-einheit/die-mauer-ist-offen--403858',
  note:'Literal checks only. Omitting an unnecessary false date is not correcting the original source or establishing full factual accuracy.',
  humanLabelsAdded:0};
const stats={planned:17,executed:summary.attempted,sameVersion17:summary.sameVersion17,
  statuses:counts(cases.map(c=>c.status)),generatedAll17:cases.filter(c=>c.generated).length,
  recoveryDenominator:16,recoveredFrom16:failures.filter(c=>c.generated).length,
  recoveryStatuses16:counts(failures.map(c=>c.status)),
  recoveredDirectCoverageFrom16:failures.filter(c=>c.directCoveragePassed).length,
  residualReasons16:counts(failures.filter(c=>!c.generated).map(c=>c.stage)),
  controlStatus:control.status,localMetadataRecoveryCases:cases.filter(c=>c.questionPlan?.recovered).map(c=>c.id),
  planStatuses:counts(cases.map(c=>c.questionPlan?.status??'not_recorded')),
  sourceErrors:counts(cases.flatMap(c=>[...new Set(c.finalRetrieval.flatMap(r=>r.errors??[]))])),
  stopReason:summary.stopReason,submissions:summary.approvedSubmissions,connectionRetries:summary.connectionRetries,
  visibleReportedSearchCredits:summary.visibleReportedSearchCredits,completeBilling:false,humanAssessment:null};
const qualityCheck=await read(out+'/품질점검_R014_부연장소오류.json');
const previousWork=await read('outputs/v25-no-answer22-20261026/100건_최신작업현황_혼합버전_평가지표아님.json');
const work=previousWork.cases.map(old=>{const c=cases.find(c=>c.id===old.id);
 return c?.sourceFile&&c.status!=='execution_unknown'?{id:c.id,question:c.question,status:c.status,answer:c.answer,
  hasGeneratedAnswer:c.generated,pipelineVersion:plan.pipelineVersion,sourceFile:c.sourceFile,
  sourceSHA256:c.sourceSHA256,humanLabelsTransferred:0}:old;});
const mixed={kind:'MIXED_VERSION_WORK_STATUS_NOT_BENCHMARK',planned:100,
 generated:work.filter(c=>c.hasGeneratedAnswer).length,statuses:counts(work.map(c=>c.status)),
 versionCounts:counts(work.map(c=>c.pipelineVersion)),cases:work,humanLabelsTransferred:0};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/17건_실제재시험_이전비교.json',JSON.stringify({pipelineVersion:plan.pipelineVersion,stats,
 controlCheck,assistantSourceChecks:[qualityCheck],cases,note:'Selected recovery16 + one quality control. Not independent100 accuracy.'},null,2),{flag:'wx'});
await fs.writeFile(out+'/100건_최신작업현황_혼합버전_평가지표아님.json',JSON.stringify(mixed,null,2),{flag:'wx'});
const labels={completed:'자동처리',needs_review:'검수 필요',no_claims:'미생성',execution_unknown:'실행 결과 미확인',not_executed:'미실행'};
const reasons={answer_generated:'답변 생성',planning_error:'계획 API 오류',planning_invalid_metadata:'질문 계획 검증 실패',
 source_conflict:'출처 충돌',infrastructure:'API·인프라 오류',selection_error:'선택 처리 오류',source_policy:'출처 정책',
 semantic_held:'직접 근거 선택 보류',no_direct_evidence:'직접 근거 미확보',execution_unknown:'실행 결과 미확인',not_executed:'미실행'};
const esc=s=>String(s??'').replaceAll('|','\\|').replaceAll('\n',' ');
const table=cases.map(c=>`| ${c.id} | ${esc(c.question)} | ${c.role==='previous_no_answer'?'미생성 재시험':'날짜 오류 대조'} | ${labels[c.status]} | ${reasons[c.stage]} |`).join('\n');
const details=cases.map(c=>`### ${c.id} — ${c.question}\n\n이전 답변: ${c.previousAnswer}\n\n`+
 `v26 답변: ${c.answer??'미실행 또는 결과 미확인'}\n\n계획: ${c.questionPlan?.status??'없음'} / 로컬 복구 ${c.questionPlan?.recovered?'사용':'미사용'}. 질문 충족: ${c.questionCoverage??'미측정'}.\n\n`+
 `최종 주장: ${c.claims.map(x=>`${x.label} (${x.confidence}) — ${x.claim}`).join('; ')||'없음'}.\n`).join('\n');
let controlText=!control.generated?'이번에는 사실 답변이 생성되지 않았다. 잘못된 날짜가 사라졌다는 이유만으로 개선 성공으로 세지 않는다.':
 controlCheck.oldWrongDateLiteralPresent?'이전의 잘못된 날짜 1989년 10월 9일이 답변에 다시 등장했다. 날짜 오류 개선은 실패다.':
 controlCheck.correctWallDateLiteralPresent?'답변에 1989년 11월 9일이 등장하고 이전 잘못된 날짜는 없다. 다른 주장과 출처까지 정확하다는 보증은 아니다.':
 '이전 잘못된 장벽 붕괴 날짜는 답변에 등장하지 않는다. 불필요한 부연 사실 누락과 원출처 사실 오류 해결은 구분해야 한다.';
const text=`# v26 미생성 16건 + 날짜 오류 대조 1건 실제 시험\n\n`+
`## 결과\n\n${stats.executed}/17건 실행. 동일 버전 정상 저장 완료: ${stats.sameVersion17?'예':'아니오'}. 중단 사유: ${stats.stopReason??'없음'}.\n\n`+
`기존 미생성 16건 중 **${stats.recoveredFrom16}건에서 주장 답변 생성**. 상태: ${Object.entries(stats.recoveryStatuses16).map(([k,v])=>labels[k]+' '+v+'건').join(', ')}. 기계적 질문 충족까지 통과한 회복 문항 ${stats.recoveredDirectCoverageFrom16}건. 날짜 오류 대조 1건은 회복률 분모 16에 포함하지 않는다.\n\n`+
`전체 17건 상태: ${Object.entries(stats.statuses).map(([k,v])=>labels[k]+' '+v+'건').join(', ')}. 로컬 질문 계획 복구 사용: ${stats.localMetadataRecoveryCases.join(', ')||'없음'}.\n\n`+
`이전 100건에 이번 결과를 반영한 최신 작업 현황은 ${mixed.generated}/100건 생성이다. 버전 혼합 작업 현황이며 동일 버전 100건 성능·정확도가 아니다. 생성 성공과 사실 정확도, 자동처리와 사람 동의는 다르다.\n\n`+
`## 날짜 오류 대조 — R014\n\n${controlText}\n\n실제 답변: ${control.answer??'미실행 또는 결과 미확인'}\n\n`+
`[독일 연방정부의 장벽 개방 기록](https://www.bundesregierung.de/breg-de/schwerpunkte/deutsche-einheit/die-mauer-ist-offen--403858)은 1989년 11월 9일로 명시한다. 이번 분석의 문자열 점검은 사람 A 판정이 아니며, 외부 확인 문서를 파이프라인에 주입하지 않았다.\n\n`+
`추가 품질 점검에서 **장소 오류가 남아 있음**을 확인했다. 답변은 브란덴부르크 문 위 국기 게양을 덧붙였지만, [독일 연방정부의 재통일 기록](https://www.bundesregierung.de/breg-de/schwerpunkte/deutsche-einheit/die-einheit-ist-wirklichkeit-432814)은 국회의사당(Reichstag) 앞 깃대의 게양으로 기록한다. 선택된 위키백과 원문에 잘못된 장소가 있고 NLI는 그 원문과의 일치를 지지했다. 따라서 R014를 완전한 품질 개선 성공으로 제시하면 안 된다. 이는 분석자의 별도 출처 점검이며 사람 A 판정이나 파이프라인의 독립 검증 결과가 아니다.\n\n`+
`## 남은 미생성 경로\n\n${Object.entries(stats.residualReasons16).map(([k,v])=>reasons[k]+' '+v+'건').join(', ')||'없음'}. 최종 상태는 복합 원인의 마지막 정지 지점이지 단일 근본 원인의 증명이 아니다.\n\n`+
`## 문항별 결과\n\n| 번호 | 질문 | 역할 | v26 상태 | 최종 경로 |\n|---|---|---|---|---|\n${table}\n\n${details}\n`+
`## 실행·비용·평가 범위\n\n검증 요청 ${stats.submissions}회, 연결 오류 재시도 ${stats.connectionRetries}회. 로그 관측 검색 크레딧 ${stats.visibleReportedSearchCredits}이며 전체 청구액이 아니다. 문항 내부 Gemini·검색 호출이 여러 번 발생한다. 시간 초과는 자동 재실행하지 않았다. 승인된 실행이 끝난 뒤 예산은 종료했다.\n\n`+
`실행 중 코드를 변경하지 않았고 저장 기록의 코드 버전·질문·원본 해시·POST/DB 일치를 확인했다. 이전 결과·사람 검수는 보존하고 새 답변에 이전 검수를 전이하지 않았다. 검색 시점·모델 출력 변동도 있어 변화 전부를 특정 패치의 효과로 단정하지 않는다. 사람-NLI 일치율·사실 정확도는 이번 자동 집계로 계산하지 않는다.\n`;
await fs.writeFile(out+'/v26_17건_실제결과와_개선비교.md',text,{flag:'wx'});
console.log(JSON.stringify({stats,controlCheck,mixedGenerated:mixed.generated},null,2));
