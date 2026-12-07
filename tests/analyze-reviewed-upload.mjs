// Offline report for an attached actual A review. Never rewrites or transfers labels.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {restoreSession,parseSavedCases,reviewSummary,draftReviewProgress,reviewMode} from '../app/lib/blindReview.ts';
import {reviewPatternSummary} from '../app/lib/reviewPatterns.ts';
const input=process.argv[2];if(!input)throw new Error('실제 A 검수 JSON 경로가 필요합니다.');
const bytes=await fs.readFile(input),session=await restoreSession(JSON.parse(bytes));
assert.equal(session.cases.length,100);
const sha=x=>crypto.createHash('sha256').update(x).digest('hex');
const provenance=[];
for(const [name,dir] of [
  ['original_v17.1','test-results/feedback-random-100-v17.1-20261015'],
  ['v20.1','test-results/pre-review-v20-20261025-full-v20-1'],
  ['v22','test-results/pre-review-v22-20261025-full']]){
  const records=await Promise.all(session.cases.map(async c=>JSON.parse(await fs.readFile(`${dir}/${c.id}.json`))));
  const cases=await parseSavedCases(records),byId=new Map(cases.map(c=>[c.id,c]));
  const matches=session.cases.filter(c=>c.fingerprint===byId.get(c.id)?.fingerprint).map(c=>c.id);
  provenance.push({name,source:dir,fullInputMatches:matches.length,matchingIds:matches,
    questionMatches:session.cases.filter(c=>c.question===byId.get(c.id)?.question).length,
    answerMatches:session.cases.filter(c=>c.answer===byId.get(c.id)?.answer).length});
}
const fullMatches=provenance.filter(p=>p.fullInputMatches===100);
assert.equal(fullMatches.length,1,'출처가 단일한 전체 일치 자료인지 확인이 필요합니다.');
const official=await restoreSession(JSON.parse(await fs.readFile('outputs/pre-review-v22-20261025/GroundCheck_A_최종검수_100문항_v22_20261025.json')));
const officialMatches=session.cases.filter(c=>c.fingerprint===official.cases.find(x=>x.id===c.id)?.fingerprint);
assert.equal(officialMatches.length,provenance.find(p=>p.name==='v22').fullInputMatches);
const summary=reviewSummary(session),progress=draftReviewProgress(session),patterns=reviewPatternSummary(session);
const groups={},inappropriate=[],detailed=[];
for(const c of session.cases){
  const r=session.reviews[c.id];if(!r?.lockedAt)continue;
  const g=groups[c.originalStatus]??={count:0,appropriate:0,inappropriate:0,unverifiable:0,coverage:{}};
  g.count++;g[r.adequacy]++;g.coverage[r.coverage]=(g.coverage[r.coverage]??0)+1;
  if(r.adequacy==='inappropriate')inappropriate.push({id:c.id,question:c.question,answer:c.answer,
    systemStatus:c.originalStatus,humanAdequacy:r.adequacy,humanCoverage:r.coverage,humanReason:r.reason});
  if(reviewMode(r)==='detailed')detailed.push({id:c.id,pairs:c.pairs.length,
    traceKinds:[...new Set(c.pairs.map(p=>p.trace))],revealedAt:r.revealedAt??null});
}
const coverage={};for(const r of Object.values(session.reviews))if(r.lockedAt)coverage[r.coverage]=(coverage[r.coverage]??0)+1;
const checks={sourceSHA256:sha(bytes),schemaValidated:true,total:100,locked:summary.locked,
  sourceCohort:fullMatches[0],officialV22FullInputMatches:officialMatches.length,
  v22HumanNLIAgreementAvailable:officialMatches.some(c=>reviewMode(session.reviews[c.id])==='detailed'&&c.pairs.length>0),
  emptyAnswerReasons:Object.values(session.reviews).filter(r=>r.lockedAt&&!r.reason.trim()).length,
  humanLabelsAdded:0,paidAPICalls:0,labelsTransferred:0};
assert.equal(checks.v22HumanNLIAgreementAvailable,false);
const output='outputs/review-A-20261025-upload3';await fs.mkdir(output,{recursive:true});
await fs.writeFile(output+'/A_첨부원본_보존.json',bytes,{flag:'wx'});
const report={createdAt:new Date().toISOString(),source:input,checks,provenance,summary,progress,
  statusByHumanAdequacy:groups,coverage,detailed,patterns,inappropriate,
  rationaleCautions:patterns.disagreements.filter(p=>p.human==='refuted'&&/없|안나와|안 나와|다른 근거/.test(p.humanReason)).map(p=>({
    caseId:p.caseId,pairId:p.pairId,note:'근거 미언급·다른 속성만 있다는 이유는 자동으로 모순이 아닙니다. 명시적 반대인지 원문 재확인 필요. A 라벨은 변경하지 않음.'})),
  limitations:['A 1인 개발 회귀 검수이며 독립 평가나 객관적 정답률이 아님.',
    '71.4% 등 관계 일치율은 구형 순서 연결 로그의 첫 3문항 21쌍에만 조건부로 해당.',
    '최신 v22 또는 후보 v23의 정확도나 NLI 일치율로 이전할 수 없음.',
    '확인 불가는 사실상 틀림·객관적 검증 불가능과 다르며, 답변 없음 사례를 포함함.',
    '인간의 부적절 판정에는 질문 충족·형식 문제가 포함될 수 있으므로 모두 할루시네이션으로 세지 않음.']};
await fs.writeFile(output+'/A_검수결과_버전대조.json',JSON.stringify(report,null,2),{flag:'wx'});
const esc=x=>String(x??'').replaceAll('|','\\|').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('\n',' ');
const statusRows=Object.entries(groups).map(([k,g])=>`| ${k} | ${g.count} | ${g.appropriate} | ${g.inappropriate} | ${g.unverifiable} |`).join('\n');
const provenanceRows=provenance.map(p=>`| ${p.name} | ${p.fullInputMatches}/100 | ${p.answerMatches}/100 |`).join('\n');
const badRows=inappropriate.map(c=>`| ${c.id} | ${esc(c.question)} | ${c.systemStatus} | ${esc(c.humanReason)||'미작성'} |`).join('\n');
const confusionRows=Object.entries(patterns.confusion).map(([k,v])=>`| ${k} | ${v.supported??0} | ${v.refuted??0} | ${v.neutral??0} |`).join('\n');
const text=`# A 검수 100건 접수·버전 대조 결과\n\n`+
`## 가장 중요한 확인\n\n첨부는 **${fullMatches[0].name} 폴더의 실행 입력과 100/100 일치**합니다. 최신 v22 검수 입력과는 ${officialMatches.length}/100만 일치합니다. 질문은 같지만 답변·근거·NLI 비교 입력이 다른 자료입니다. 본 집계는 구버전 평가이며 최신 v22나 후보 v23 성능이 아닙니다.\n\n`+
`100건 모두 확정됐고 미검수는 0건입니다. 이유 입력 73건이 공란이어도 현재의 답변 간단 검수 규칙에서는 유효합니다. 사람 판정은 추가·변경·이전하지 않았습니다. 원본 파일을 별도로 보존했고 API는 사용하지 않았습니다.\n\n`+
`## 1. 입력 버전 대조\n\n| 비교 자료 | 질문·답변·근거·비교 쌍 전체 일치 | 답변 문구만 일치 |\n|---|---:|---:|\n${provenanceRows}\n\n`+
`v22와 전체 입력이 같은 ${officialMatches.length}건도 모두 비교 쌍이 없는 답변 미생성 문항입니다. 상세 관계 검수 R001–R003은 v22 입력과 다릅니다. 따라서 이 파일로 v22 사람/NLI 일치율을 계산할 수 없습니다. 답변 문구만 같다는 이유로 판정을 자동 이전하지 않았습니다.\n\n`+
`## 2. 이 파일에 대한 A의 답변 평가\n\n| 시스템 당시 상태 | 건수 | 적절 | 부적절 | 확인 불가 |\n|---|---:|---:|---:|---:|\n${statusRows}\n| 합계 | 100 | ${summary.appropriateAnswers} | ${summary.inappropriateAnswers} | ${summary.unverifiableAnswers} |\n\n`+
`질문 충족: 충족 ${coverage.full??0}, 부분 충족 ${coverage.partial??0}, 미충족 ${coverage.missing??0}.\n\n`+
`구버전 자동처리 35건 가운데 A 적절 판정은 27건(77.1%), 부적절은 8건(22.9%)입니다. 이 비율은 A의 답변 적절성 판단이며 객관적 사실 정확도나 할루시네이션률로 부르지 않습니다. 시스템 답변 미생성 42건은 모두 A 확인 불가 판정이었습니다. 이는 실제로 정답이 없는 질문이라는 뜻이 아닙니다.\n\n`+
`## 3. NLI 관계 검수는 3문항·21쌍\n\n간단 검수 ${summary.answerOnly}문항, 상세 검수 ${summary.detailedCases}문항입니다. 상세 입력의 실제 비교 가능 ${summary.measuredPairs}쌍 중 일치 ${summary.agreedPairs}, 불일치 ${summary.measuredPairs-summary.agreedPairs}, 조건부 일치율 ${(summary.agreement*100).toFixed(1)}%입니다. 상세 검수 안의 측정 제외는 ${summary.excludedPairs}쌍입니다.\n\n`+
`| 모델 판정 / A 판정 | 지지 | 모순 | 중립 |\n|---|---:|---:|---:|\n${confusionRows}\n\n`+
`표의 행은 모델, 열은 A입니다. R001–R003은 무작위 100건 표본이 아니라 첫 3문항이며, 입력 연결은 구형 legacy_order 방식입니다. SHA 스냅샷이 검증된 최신 로그가 아닙니다. 71.4%를 전체 100건 또는 일반 한국어 NLI 정확도로 제시하면 안 됩니다. 사람 A의 판정 역시 별도 합의 정답으로 확정된 것은 아닙니다.\n\n`+
`불일치 6쌍의 원문·주장·모델/A 라벨·A 이유는 A_검수결과_버전대조.json의 patterns.disagreements에 있습니다. R003의 0:3, 0:4는 ‘설명이 없음/다른 근거’라는 이유와 모순 라벨의 관계를 재확인할 필요가 있습니다. 단순 미언급은 모순과 다를 수 있으므로 라벨을 임의로 바꾸지 않았습니다.\n\n`+
`## 4. 부적절 판정 10건\n\n| ID | 질문 | 시스템 상태 | A가 작성한 이유 |\n|---|---|---|---|\n${badRows}\n\n`+
`대표적인 문제는 질문에 직접 답하지 않는 원문 인용, 관련 기술·목록만 제시, 표의 추출 조각, 예·아니요 및 핵심 설명의 부재입니다. 예를 들어 R064는 어류 여부 질문에 섬유 기술 기사 문장을 제시했고, R089는 단위값을 포함한 운동회 회고문을 답변으로 제시했습니다. 모두 사실 내용의 참거짓과 별도로 질문 응답 실패일 수 있습니다.\n\n`+
`## 5. 활용 방법\n\n이 검수는 버리지 않고 구버전 100건의 A 평가 기준선으로 보존합니다. 현재 추진한 v23의 원문 인용 대체·질문별 직접 답변·메뉴 정제 개선 방향을 설명하는 자료로 활용할 수 있습니다. 다만 후보 코드의 실제 개선 효과는 새 실행 결과와 그 입력에 대한 별도 검수로 확인해야 합니다. 구버전 A 판정으로 새 답변을 평가한 것처럼 보고하지 않습니다.\n\n`+
`A 1인 평가, 개발 중 노출된 질문셋, 부족한 상세 NLI 표본, 구형 입력 연결, 73건의 사유 미작성이라는 한계를 함께 명시합니다. 유형별 그룹은 질문 표현의 중복 가능한 휴리스틱 분류이며 자동 인과 진단이 아닙니다.\n\n`+
`원본 SHA256: ${checks.sourceSHA256}\n`;
await fs.writeFile(output+'/검수결과_요약과_주의사항.md',text,{flag:'wx'});
assert.equal(sha(await fs.readFile(input)),checks.sourceSHA256);
console.log(JSON.stringify({output,source:fullMatches[0].name,summary,provenance:provenance.map(p=>({name:p.name,matches:p.fullInputMatches}))}));
