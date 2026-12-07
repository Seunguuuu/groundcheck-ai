// Offline report for a mixed observed-response / persisted-result recovery audit.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {hasGeneratedAnswer} from './lib/no-answer-recovery.mjs';
const run='test-results/v24-no-answer8-20261026',recovered=run+'-db-recovered';
const finalized=process.argv.includes('--final');
const out=finalized?'outputs/v24-no-answer8-20261026-final':'outputs/v24-no-answer8-20261026-recovered';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const plan=await read(run+'/plan-before-inference.json'),initial=await read(run+'/summary.json');
const recovery=await read(recovered+'/recovery-summary.json'),cases=[];
let extra=null;
if(finalized){
  extra=await read('test-results/v24-midi-approved1-20261026/summary.json');
  const budget=await read('test-results/v24-midi-approved1-20261026-budget.json');
  assert.ok(budget.retired);assert.equal(budget.events.length,1);assert.equal(extra.newPaidSubmissions,1);
}
const statuses={};let withAnswer=0;
for(const c of plan.cases){
  const oldBytes=await fs.readFile(`test-results/final-v23-1-100-20261026/${c.id}.json`);
  assert.equal(sha(oldBytes),c.baselineSHA256);const baseline=JSON.parse(oldBytes);
  const bytes=await fs.readFile(finalized&&c.id==='R088'?'test-results/v24-midi-approved1-20261026/R088.json':`${recovered}/${c.id}.json`),r=JSON.parse(bytes);
  if(finalized&&c.id==='R088')assert.equal(sha(bytes),extra.recordSHA256);
  if(r.result){assert.equal(r.result.pipeline_version,plan.pipelineVersion);
    const p=r.result.answer_coverage.execution_profile;
    assert.equal(p.llm_provider+':'+p.configured_llm_model,plan.health.llm_mode);
    assert.equal(p.configured_nli_model,plan.health.nli_model);}
  else assert.equal(sha(bytes),initial.recordHashes[c.id]);
  const key=r.result?.status??'execution_unknown';statuses[key]=(statuses[key]??0)+1;
  if(hasGeneratedAnswer(r))withAnswer++;
  cases.push({id:c.id,question:c.question,previousStatus:baseline.result.status,
    currentStatus:key,hasGeneratedAnswer:hasGeneratedAnswer(r),answer:r.result?.answer??null,
    responseOrigin:r.responseOrigin??(r.result?'observed POST then DB GET matched':'client timeout, saved result not found'),
    error:r.error,decision:r.result?.revision_history?.at(-1)?.decision,
    baselineWikipedia429:(baseline.result.answer_coverage?.retrieval??[]).some(row=>(row.search_diagnostics?.source_errors??[]).includes('wikipedia:HTTP 429')),
    currentWikipedia429:(r.result?.answer_coverage?.retrieval??[]).some(row=>(row.search_diagnostics?.source_errors??[]).includes('wikipedia:HTTP 429')),
    retrieval:r.result?.answer_coverage?.retrieval,questionPlan:r.result?.answer_coverage?.question_plan,
    questionEvidence:r.result?.question_evidence,
    finalClaims:r.result?.verdicts?.map(v=>({claim:v.claim,label:v.label,confidence:v.confidence,method:v.verification_method}))});
}
await fs.mkdir(out,{recursive:true});
const file='outputs/final-v23-1-100-20261026/GroundCheck_A_v23_1_최종100문항_20261026.json';
const manifest=await read('outputs/final-v23-1-100-20261026/검수셋_명세.json');
assert.equal(sha(await fs.readFile(file)),manifest.reviewSHA256);
const report={createdAt:new Date().toISOString(),pipelineVersion:plan.pipelineVersion,
  planned:8,submitted:8,observedPOSTResponses:recovery.observedPOSTResponses+(finalized?1:0),
  recoveredFromDB:recovery.recoveredSavedResults,resolved:finalized?8:recovery.resolved,
  executionUnknown:finalized?0:recovery.unresolved.length,statuses,withAnswer,
  additionalPaidCallsDuringRecovery:finalized?1:0,originalSubmissions:initial.approvedSubmissions,
  originalTimeoutsPreserved:2,serverRestartedForMIDI:finalized,
  completeEightCaseResult:finalized||recovery.unresolved.length===0,humanAssessment:null,
  previous100ReviewUnchanged:true,baselineAnswerCount:0,cases,
  limitations:['Selected previous failures; no population accuracy or 100-case improvement estimate.',
    'New answers have not been human-reviewed and no old labels were transferred.',
    'Unobserved client timeout is not evidence absence or NLI neutral.',
    'Client elapsed times may include pause/sleep; not a reliable API latency benchmark.']};
await fs.writeFile(out+'/8문항_회복진단_현재상태.json',JSON.stringify(report,null,2),{flag:'wx'});
const labels={completed:'자동처리',needs_review:'검수 필요',no_claims:'미생성',execution_unknown:'실행 결과 미확인'};
const esc=x=>String(x??'').replaceAll('|','\\|').replaceAll('\n',' ');
const table=cases.map(c=>`| ${c.id} | ${esc(c.question)} | 미생성 | ${labels[c.currentStatus]} |`).join('\n');
const examples=cases.map(c=>`### ${c.id}: ${c.question}\n\n현재: ${labels[c.currentStatus]}\n\n답변: ${esc(c.answer)||'저장 결과 미확인. 실제 미생성 판정이 아님.'}\n\n`+
  `기록 경로: ${c.responseOrigin}\n\n최종 사유: ${esc(c.decision?.reasons?.join(' / '))||'결과 미확인'}\n`).join('\n');
const md=finalized?`# v24 미생성 8문항 실제 시험 — 최종 확인 결과\n\n`+
`동일 코드·모델 설정의 8개 질문 결과를 확인했다. 최초 제출은 8회이며, 응답 시간 초과 2건 중 밤무지개는 DB GET으로 복구하고 MIDI는 사용자 추가 승인 1회로 재실행했다. 최초 시간 초과 파일·초기 요약은 그대로 보존한다. MIDI 전에는 늦은 DB 결과를 다시 확인한 뒤 미완료 요청을 정리하려 서버를 재시작했다. 이는 한도 우회를 위한 것이 아니며 서버 재시작은 제공자 한도를 초기화하지 않는다. 최종 결과는 POST 관측 7건+DB 복구 1건이고, 검증 요청은 최초 8회+추가 1회다. 연결 오류 재시도는 0회다.\n\n`+
`## 핵심 결과\n\n| 상태 | 같은 8건의 v23.1 | v24 |\n|---|---:|---:|\n| 자동처리 | 0 | ${statuses.completed??0} |\n| 검수 필요 | 0 | ${statuses.needs_review??0} |\n| 답변 미생성 | 8 | ${statuses.no_claims??0} |\n\n`+
`실제 주장 답변 생성은 0→${withAnswer}/8건으로 회복됐다. 이 중 5건은 자동처리, 2건은 답변은 있지만 검수 필요다. 이는 선택된 실패 사례의 생성 회복이며 사실 정확도·할루시네이션 해결률 또는 전체 100건의 개선율이 아니다. 새 답변의 사람 평가는 아직 없다.\n\n`+
`| ID | 질문 | v23.1 | v24 |\n|---|---|---|---|\n${table}\n\n`+
`바이올린·이끼·라이트 형제·버섯·MIDI는 자동처리됐다. 갤런·밤무지개는 검수 필요이며, 주사위는 여전히 미생성이다. 주사위는 구조화된 질문 계획이 채택되지 않은 일반 경로에서 직접 근거를 확보하지 못했다. 계획이 채택되지 않은 세부 이유를 저장 로그만으로 확정할 수 없어 별도 진단 보강이 필요하다.\n\n`+
`위키백과429가 최종 질문 검색 기록에 있는 문항은 같은 8건에서 ${cases.filter(c=>c.baselineWikipedia429).length}→${cases.filter(c=>c.currentWikipedia429).length}건이다. 제한 정책·검색 가용성·시간·LLM 출력도 변하므로 이 차이가 코드만의 효과라고 단정하지 않는다. 모든 검색 단계의 요청 총수나 제공자 청구액도 아니다.\n\n`+
`## 검증과 보존\n\n백엔드 692 테스트 통과·5 건너뜀, 프론트 48 통과, 타입 검사·빌드 통과. 실제 v24 서버와 v23.1 A 검수100을 별도 브라우저에서 대조해, 버전 경고와 입력/판정 그대로의 백업을 확인했다. 로컬 정책 재생은 모델 재추론 없이 원문 스냅샷을 사용했다. 이 테스트 수는 NLI 정확도가 아니다.\n\n`+
`기존 v23.1 100건·A 원본·R085 정정본은 변경하지 않았다. 이번 8건을 기존 100건에 끼워 넣거나 옛 사람 판정을 새 답변에 이전하지 않는다. 의도적으로 선택한 실패 사례이며 정상 대조·독립 평가가 없어 전체 일반 성능을 추정할 수 없다. 클라이언트 경과 시간에는 중단/절전이 포함됐을 수 있어 응답속도 개선 수치로 사용하지 않는다. 원래 MIDI 요청의 부분 사용량은 확인할 수 없어 실제 청구액은 제공자에서 확인해야 한다.\n\n`+
`## 문항별 실제 답변과 사유\n\n${examples}\n`:
`# v24 미생성 8문항 실제 시험 — 저장 결과 복구 후 현황\n\n`+
`v23.1에서 답변 미생성이었던 39문항 중 8개를 사전에 선택했다. 승인된 8문항은 모두 1회씩 제출했고 추가 연결 오류 재시도는 없었다. 클라이언트에서 관측한 응답은 6개, 응답 시간 초과 뒤 DB GET만으로 복구한 결과는 1개다. MIDI 1개는 저장 결과를 찾지 못해 실행 결과 미확인으로 남긴다. 유료 재호출은 하지 않았다.\n\n`+
`## 결과\n\n자동처리 4건·검수 필요 2건·미생성 1건·실행 결과 미확인 1건. 실제 주장 답변 생성은 ${withAnswer}건으로 확인된다. 기존 같은 8건은 답변 생성 0건이었다. 다만 선택한 실패 사례에 대한 답변 생성 회복이며 정답률·전체 100건 성능·80% 자동처리 달성이 아니다.\n\n`+
`| ID | 질문 | v23.1 | v24 |\n|---|---|---|---|\n${table}\n\n`+
`## 완료와 보류를 분리\n\n바이올린·이끼·라이트 형제·버섯은 자동처리, 갤런·밤무지개는 답변을 생성했지만 검수 필요로 남았다. 주사위는 여전히 직접 근거/질문 구조화 경로를 개선해야 한다. MIDI는 클라이언트 시간 초과이며 NLI가 중립·거짓이라고 판정한 것이 아니다.\n\n`+
`밤무지개는 같은 버전·동일 질문·요청 시간 창에서 유일한 DB 저장 결과를 확인하여 복구했다. 원 POST 응답을 보지 못했으므로 HTTP200 POST 성공으로 소급 표시하지 않는다. 원래 시간 초과 파일과 최초 실행 요약은 변경하지 않았다. 복구 GET은 모델을 재실행하지 않는다.\n\n`+
`## 코드 변경과 검증 범위\n\n위키백과 부분 성공 보존·요청 큐/캐시/429 쿨다운, 제공자별 가용성 분리, 같은 속성의 사건/수치 비교, 중첩 출처 처리, 비본문 정제·속성 검색 메타데이터·주장 분해를 적용했다. 로컬 테스트는 백엔드 692 통과·5 건너뜀, 프론트 48 통과 및 빌드 성공이다. 테스트 통과 수는 모델 성능 지표가 아니다.\n\n`+
`기존 v23.1 100건과 A 원본·R085 정정본은 그대로다. 새 답변에 A 판정을 복사하지 않았다. 사용자 검수는 답변 간단 평가였으므로 이번 v24 NLI 일치율도 아직 미측정이다. 검색 가용성과 모델 출력이 달라질 수 있어 관측된 회복을 코드만의 인과 효과라고 단정하지 않는다.\n\n`+
`## 문항별 답변과 실제 사유\n\n${examples}\n`+
`## 남은 처리\n\nMIDI는 기존 요청의 미완료 상태를 정리하고 추가 1회 실행할지 사용자에게 별도로 확인했다. 승인 없이는 재호출하지 않는다. 8건 전체가 완결됐다고 발표하지 않는다.\n`;
await fs.writeFile(out+'/'+(finalized?'미생성8건_최종_개선결과.md':'미생성8건_개선결과와_미확인1건.md'),md,{flag:'wx'});
console.log(JSON.stringify({out,statuses,withAnswer,completeEightCaseResult:report.completeEightCaseResult,additionalPaidCalls:report.additionalPaidCallsDuringRecovery}));
