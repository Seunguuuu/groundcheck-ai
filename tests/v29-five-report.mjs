// Aggregate completed requests only. GETs inspect persistence; no paid requests.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const paths=['test-results/v29-five-20261026/R052.json',...['R045','R023','R026','R085'].map(id=>'test-results/v29-five-remaining4-20261026/'+id+'.json')];
const cases=[];
for(const file of paths){
 const raw=await fs.readFile(file),r=JSON.parse(raw);
 assert.equal(r.httpStatus,200);assert.equal(r.result.pipeline_version,'question-first-v29-common-knowledge-fallback-20261026');
 const response=await fetch('http://127.0.0.1:8000/verify/'+r.result.thread_id);assert(response.ok);
 const saved=await response.json();
 assert.equal(saved.pipeline_version,r.result.pipeline_version);assert.equal(saved.answer,r.result.answer);
 assert.deepEqual(saved.answer_coverage.reference_explanation,r.result.answer_coverage.reference_explanation);
 const oldFile='test-results/v26-recovery17-20261026/'+r.id+'.json';
 const old=await read(oldFile),draft=r.result.answer_coverage.reference_explanation;
 assert.equal(draft.delivery_mode,'common_knowledge_fallback');assert.equal(draft.status,'unverified');
 assert.equal(r.result.verdicts.length,0);assert.equal(r.result.status,'no_claims');
 cases.push({id:r.id,question:r.question,status:r.result.status,verifiedAnswerAvailable:false,
  unverifiedAnswer:draft.text,deliveryMode:draft.delivery_mode,elapsedMs:r.elapsedMs,
  previousDraft:old.result.answer_coverage?.reference_explanation??null,
  persistedAndDeepEqual:true,rawFile:file,rawSHA256:sha(raw),
  initialHarnessError:r.error??null,initialHarnessErrorResolvedReadOnly:!!r.error,
  visibleReportedCredits:r.visibleUsage?.visibleReportedCredits??0});
}
const budgets=await Promise.all(['test-results/v29-five-20261026-budget.json','test-results/v29-five-remaining4-20261026-budget.json'].map(read));
const events=budgets.flatMap(b=>b.events);assert.equal(events.length,5);assert.equal(new Set(events.map(e=>e.id)).size,5);
assert(events.every(e=>!e.retry));assert(budgets.every(b=>b.retired));
const summary={pipelineVersion:'question-first-v29-common-knowledge-fallback-20261026',planned:5,submissions:5,
 retries:0,storedExecutions:5,unverifiedCommonKnowledgeAnswers:5,verifiedAnswers:0,noAnswerOfAnyKind:0,
 finalClaimNliJudgments:0,automaticVerifiedCompleted:0,humanLabelsAdded:0,
 visibleReportedSearchCredits:cases.reduce((n,c)=>n+c.visibleReportedCredits,0),completeBilling:false,
 note:'Selected five cases, not full100 or accuracy evaluation. Original logs unchanged; first harness JSON-key ordering error resolved by read-only deep comparison.',cases};
await fs.mkdir('outputs/v29-five-combined-20261026',{recursive:true});
await fs.writeFile('outputs/v29-five-combined-20261026/v29_5건_통합결과.json',JSON.stringify(summary,null,2));
const rows=cases.map(c=>`| ${c.id} | ${c.question} | ${c.unverifiedAnswer} |`).join('\n');
const previousDrafts=cases.filter(c=>c.previousDraft?.status==='unverified'&&c.previousDraft.text).length;
const md=`# v29 상식 보조 답변 실제 5건 시험\n\n`+
`총 5문항 요청, 재실행 0회, HTTP 200 및 SQL 저장 5건. Gemini·검색은 문항 내부에서 여러 번 호출된다. 추가 API 요청은 하지 않았다.\n\n`+
`## 결과\n\n일반 상식 미검증 보조 답변 5건, 외부 근거 기반 검증 답변 0건, 최종 답변 주장 NLI 판정 0건, 자동 검증 완료 0건. `+
`모든 결과는 기존 no_claims 상태를 유지하며 보조 답변을 별도로 표시한다.\n\n`+
`| ID | 질문 | Gemini 보조 답변 원문 · 미검증 |\n|---|---|---|\n${rows}\n\n`+
`## 비교와 한계\n\n이전 v26 원본에도 이 5건 중 ${previousDrafts}건은 미검증 참고 설명이 있었다. `+
`따라서 이번 결과를 ‘무응답 5건을 처음 복구했다’고 해석하면 안 된다. 새 일반 상식 범위 판별·보조 전달 경로가 실제로 작동했음을 확인한 소규모 시험이다. `+
`표본은 기존 실패 문항에서 선택했으므로 전체 정확도나 100건 응답률을 추정하지 않는다. 검수 라벨을 새 답변에 이전하지 않았다.\n\n`+
`북극성 답변의 ‘약 45위’는 요청하지 않은 추가 수치이며 이번 파이프라인에서 검증되지 않았다. `+
`핵심 질문에 답하더라도 이런 부연이 추가 오류 위험을 만들 수 있다. 보조 답변을 검증 완료로 바꾸지 않는다.\n\n`+
`기존 검증 흐름 후에 보조 답변을 생성하므로 전체 소요 시간은 약 ${Math.round(Math.min(...cases.map(c=>c.elapsedMs))/1000)}~${Math.round(Math.max(...cases.map(c=>c.elapsedMs))/1000)}초였다. 즉각 답변·스트리밍 기능은 아니다. `+
`로그에 보이는 검색 크레딧 합계는 ${summary.visibleReportedSearchCredits}이며 전체 청구액은 아니다.\n\n`+
`## 테스트 도구 이슈\n\n첫 R052는 SQL JSON 키 순서가 달라 문자열 비교가 실패했다. 구조적 비교로 재확인해 저장 일치를 확인했다. `+
`해당 원본 오류 로그는 보존했고 주사위는 재호출하지 않았다. 남은 4건만 별도 예산으로 이어 실행해 총 승인 5건을 지켰다.\n`;
await fs.writeFile('outputs/v29-five-combined-20261026/v29_5건_실제시험_정리.md',md);
console.log(JSON.stringify({submissions:5,draftAnswers:5,verifiedAnswers:0,previousDrafts,noExtraPaidCalls:true}));
