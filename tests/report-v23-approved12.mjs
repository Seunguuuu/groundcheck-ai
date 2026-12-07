// Offline analysis/export only; no provider calls and no transfer of human labels.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {parseSavedCases,newSession,blankReview,restoreSession,digest} from '../app/lib/blindReview.ts';
import {hasGeneratedAnswer} from './lib/no-answer-recovery.mjs';
const run='test-results/v23-approved12-20261025',out='outputs/v23-approved12-20261026';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const plan=await read(run+'/plan-before-inference.json'),summary=await read(run+'/summary.json');
assert.equal(summary.sameVersion12,true);assert.equal(summary.attempted,12);assert.equal(summary.stopReason,null);
const ledger=await read(run+'-budget.json');assert.ok(ledger.retired);assert.equal(ledger.events.length,12+summary.connectionRetries);
assert.ok(summary.connectionRetries<=2);
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),plan.codeHashes);
const records=[],cases=[],baselineStatuses={},transitions={};
for(const c of plan.cases){
  const bytes=await fs.readFile(`${run}/${c.id}.json`),r=JSON.parse(bytes);
  assert.equal(sha(bytes),summary.recordHashes[c.id]);assert.equal(r.question,c.question);
  assert.equal(r.result.pipeline_version,plan.pipelineVersion);assert.equal(r.savedAnswerMatches,true);records.push(r);
  const old=await read(`test-results/feedback-random-100-v17.1-20261015/${c.id}.json`);
  const v22=await read(`test-results/pre-review-v22-20261025-full/${c.id}.json`);
  assert.equal(old.question,c.question);assert.equal(v22.question,c.question);
  for(const [label,row]of[['original_v17.1',old],['v22',v22]]){
    const counts=baselineStatuses[label]??={};counts[row.result.status]=(counts[row.result.status]??0)+1;}
  const transition=v22.result.status+' → '+r.result.status;transitions[transition]=(transitions[transition]??0)+1;
  const coverage=r.result.answer_coverage??{},rows=coverage.retrieval??[];
  const answered=hasGeneratedAnswer(r);
  const reason=answered?(r.result.status==='completed'?'automatic_completed':'answer_needs_review')
    :rows.some(x=>x.status==='conflict')?'source_conflict'
    :rows.some(x=>x.status==='source_policy_blocked')?'source_policy_blocked'
    :rows.some(x=>x.semantic_relevance?.status==='held')?'semantic_selection_held'
    :rows.some(x=>x.status==='search_error')?'search_error':'no_direct_evidence';
  cases.push({id:c.id,group:c.group,target:c.diagnosticTarget,question:c.question,
    original:{status:old.result.status,answer:old.result.answer},v22:{status:v22.result.status,answer:v22.result.answer},
    v23:{status:r.result.status,answer:r.result.answer,hasGeneratedAnswer:answered,reason,
      answerMode:coverage.answer_provenance?.mode,delivery:coverage.answer_delivery,
      relationChecks:(r.result.verdicts??[]).map(v=>({claim:v.claim,label:v.label,confidence:v.confidence,
        method:v.verification_method,checks:v.relation_checks})),
      retrieval:rows.map(x=>({query:x.query,status:x.status,selected:x.selected,
        sourceErrors:x.search_diagnostics?.source_errors??[],semantic:x.semantic_relevance})),
      sourceURLs:[...new Set((r.result.question_evidence??[]).map(e=>e.source_url).filter(Boolean))]}});
}
await fs.mkdir(out,{recursive:true});
const session=newSession(await parseSavedCases(records));
for(const c of session.cases)session.reviews[c.id]=blankReview('answer_only');
await restoreSession(session);
assert.ok(Object.values(session.reviews).every(r=>r.adequacy===''&&r.coverage===''&&!r.reason&&!r.lockedAt&&!r.revealedAt));
const name='GroundCheck_A_v23_12문항_검수.json',bytes=JSON.stringify(session,null,2);
await fs.writeFile(out+'/'+name,bytes,{flag:'wx'});
await fs.writeFile('C:/Users/doris/Downloads/'+name,bytes,{flag:'wx'});
await fs.writeFile(out+'/검수셋_명세.json',JSON.stringify({pipelineVersion:plan.pipelineVersion,
  questionCount:12,reviewSHA256:await digest(bytes),run,codeFingerprint:plan.codeFingerprint,
  humanLabelsAdded:0,reviewMode:'answer_only; detailed optional',independentBlindTest:false,
  sourceSelection:'8 known problem cases + 4 controls fixed before inference; no human labels transferred'},null,2),{flag:'wx'});
const sourceFile='C:/Users/doris/Downloads/groundcheck-A-blind-review (3).json';
const preserved='outputs/review-A-20261025-upload3/A_첨부원본_보존.json';
assert.equal(sha(await fs.readFile(sourceFile)),sha(await fs.readFile(preserved)));
const analysis={createdAt:new Date().toISOString(),localDate:'2026-10-26',pipelineVersion:plan.pipelineVersion,
  run,codeFingerprint:plan.codeFingerprint,summary,baselineStatuses,transitions,cases,
  humanAccuracy:null,humanNLIAgreement:null,old100ReviewUnchanged:true,humanLabelsTransferred:0,
  limitations:['Purposive development regression, not 12 independent unseen samples.',
    'Source/provider availability, query plans and stochastic outputs confound code-only effects.',
    'System completion is not human-rated factual correctness or question satisfaction.',
    'Experimental structured table checker is not connected to this v23 run.',
    'Visible Tavily usage is incomplete and excludes Gemini billing; not an invoice.']};
await fs.writeFile(out+'/12문항_비교분석.json',JSON.stringify(analysis,null,2),{flag:'wx'});
const label={completed:'자동처리',needs_review:'답변 생성·검수 필요',no_claims:'답변 미생성'};
const rows=['completed','needs_review','no_claims'].map(k=>`| ${label[k]} | ${baselineStatuses['original_v17.1'][k]??0} | ${baselineStatuses.v22[k]??0} | ${summary.statuses[k]??0} |`).join('\n');
const esc=x=>String(x??'').replaceAll('|','\\|').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('\n',' ');
const resultRows=cases.map(c=>`| ${c.id} | ${c.group==='problem'?'문제 사례':'대조 사례'} | ${esc(c.question)} | ${label[c.v22.status]??c.v22.status} | ${label[c.v23.status]??c.v23.status} |`).join('\n');
const examples=cases.map(c=>`### ${c.id}: ${c.question}\n\nv22(${c.v22.status}): ${c.v22.answer}\n\nv23(${c.v23.status}): ${c.v23.answer}\n\n진단: ${c.v23.reason}. 근거 URL: ${c.v23.sourceURLs.map(esc).join(', ')||'질문 직접 근거 없음'}.\n`).join('\n');
const text=`# v23 실제 12문항 점검 결과\n\n실행 확인일: 2026년 10월 26일(한국 시간). 코드 버전 식별자: ${plan.pipelineVersion}.\n\n`+
`## 1. 범위와 결과\n\n문제 사례 8건과 대조 사례 4건을 실행 전에 고정했다. 동일 코드·이미지로 12건을 실행하고 DB 저장 답변 ${summary.savedMatches}/12건 일치를 확인했다. 연결 오류 재시도 ${summary.connectionRetries}회, 승인 범위 검증 요청 ${summary.approvedSubmissions}회. 요청 한 번 안에 여러 Gemini·검색 호출이 있을 수 있다.\n\n`+
`| 상태 | 기존 v17.1의 같은 12문항 | v22의 같은 12문항 | v23 |\n|---|---:|---:|---:|\n${rows}\n\n`+
`v23 사실 주장 답변 생성 ${summary.withAnswer}/12. 이 표는 처리 상태이며 정답률이 아니다. 문제 사례를 의도적으로 많이 포함한 개발 회귀셋이므로 전체 100건 또는 일반 사용자 질문의 성능으로 일반화하지 않는다. 새 답변에 대한 A 평가와 NLI 일치율은 미측정이다.\n\n`+
`| ID | 구분 | 질문 | v22 | v23 |\n|---|---|---|---|---|\n${resultRows}\n\n`+
`## 2. 이번 코드에서 확인하려는 변화\n\n원문을 그대로 최종 답변으로 내보내던 보완 경로를 없애고, 질문별 직접 답변을 생성한 뒤 전체 주장을 다시 NLI로 검증한다. 메뉴·푸터 정제와 질문 문맥 보존, 분류 검색의 잘못된 전제 편향 완화, 위키백과 문맥 검색을 포함한다. 기존 확정 임계값을 낮추거나 정답·사람 라벨을 프롬프트에 넣지 않았다.\n\n`+
`검색 결과와 LLM 출력이 달라질 수 있으므로 전후 변화가 코드만의 효과라고 단정하지 않는다. 관련 사실이 있어도 질문에 직접 답하지 않거나 NLI가 잘못 지지할 수 있어 원문과 실제 답변을 사람이 확인해야 한다.\n\n`+
`## 3. 문항별 실제 답변\n\n${examples}\n`+
`## 4. 검수·버전 안전장치\n\n기존 A 100건 검수 원본은 별도 보존했으며 변경하지 않았다. 그 검수는 구버전 입력에 대한 평가이고 v23으로 옮기지 않았다. 새 파일 ${name}에는 이 12건의 실제 답변·근거만 넣었으며 사람 판정은 모두 공란이다. 다운로드 폴더에도 같은 파일을 두었다. 간단 검수가 기본이고 NLI 관계 평가가 필요하면 상세 검수로 전환할 수 있다.\n\n`+
`화면에서 검수 자료·실행 서버·개발 코드 버전을 구분한다. 파일명 대신 실제 입력 해시로 등록 자료와 대조하고, 미확인/혼합은 추정하지 않는다. 기존 검수 교체 전에는 반드시 JSON 백업을 보관한다.\n\n`+
`## 5. 표·수치 후보와 남은 한계\n\n실험용 표·수치 모듈은 운영 v23에 연결하지 않았다. 명시적 열·행 키와 원문 셀 위치를 보존하고 같은 단위의 단순 수치를 비교하는 로컬 후보다. NLI 판정·세계의 참거짓·자동완료를 대신하지 않는다. 이 12건의 결과를 표 모듈의 실제 개선 효과로 설명하면 안 된다.\n\n`+
`전체 자동처리 80% 달성 여부, 사실 오류 감소율, 새 답변의 사람/NLI 일치율은 이 실행만으로 확정할 수 없다. 상세 NLI 표본 확장과 평가 기준 교정은 실제 사람 판정이 필요하다. ‘근거에 없음’을 곧 모순으로 취급하지 않는다.\n\n`+
`로그에 보이는 Tavily 사용량 ${summary.reportedVisibleCredits}크레딧은 불완전하며 Gemini 토큰 비용을 포함하지 않는다. 최종 청구액이 아니다. 이번 유료 요청 장부는 종료했으므로 추가 실행은 새 승인이 필요하다.\n\n원본 실행: ${run}. 코드 지문: ${plan.codeFingerprint}.\n`;
await fs.writeFile(out+'/실제12문항_변경결과와_한계.md',text,{flag:'wx'});
console.log(JSON.stringify({output:out,statuses:summary.statuses,withAnswer:summary.withAnswer,baselineStatuses,
  old100ReviewUnchanged:true,humanLabelsAdded:0}));
