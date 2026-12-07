/** Descriptive comparison only. AI is neither a human rater nor ground truth. */
import fs from 'node:fs/promises';import crypto from 'node:crypto';import assert from 'node:assert/strict';
import {agreement} from './lib/human-answer-comparison.mjs';
const dir='outputs/AI-assisted100-20261109';
const pFile='outputs/independent-review100-20261108/B_100건_입력자료.json';
const abFile='outputs/review-B100-20261109/A_B_100건_비교.json';
const aFile=dir+'/AI_보조판정_작성본.json';
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const [pRaw,abRaw,aRaw]=await Promise.all([fs.readFile(pFile),fs.readFile(abFile),fs.readFile(aFile)]);
const packet=JSON.parse(pRaw),ab=JSON.parse(abRaw),annotations=JSON.parse(aRaw);
assert.equal(packet.datasetSha256,hash(JSON.stringify(packet.cases)));assert.equal(packet.datasetSha256,ab.datasetSha256);
assert.equal(annotations.rows.length,100);assert.equal(new Set(annotations.rows.map(r=>r[0])).size,100);
const aMap={a:'appropriate',i:'inappropriate',u:'unverifiable'},cMap={f:'full',p:'partial',m:'missing'},sMap={s:'supported_in_stored_text',n:'no_stored_evidence',q:'needs_source_or_concept_review'};
const labels={appropriate:'적절',inappropriate:'부적절',unverifiable:'확인 불가',full:'충족',partial:'부분 충족',missing:'미충족'};
const rows=packet.cases.map(c=>{const a=annotations.rows.find(r=>r[0]===c.id),h=ab.rows.find(r=>r.id===c.id);
 assert.ok(a&&h);assert.equal(h.fingerprint,c.fingerprint);assert.equal(h.answer,c.answer);
 assert.ok(aMap[a[1]]&&cMap[a[2]]&&sMap[a[3]]&&typeof a[4]==='string'&&a[4].length>5&&Array.isArray(a[5]));
 const AI={reviewerType:'AI_assisted_not_human',adequacy:aMap[a[1]],coverage:cMap[a[2]],sourceSupport:sMap[a[3]],
  reason:a[4],issues:a[5],fingerprint:c.fingerprint,evidenceTextHashes:c.evidence.map(e=>hash(e.text))};
 assert.ok(c.evidence.length>0||AI.sourceSupport==='no_stored_evidence');
 assert.ok(AI.sourceSupport!=='no_stored_evidence'||c.evidence.length===0);
 return {...h,AI};});
const pairwise={};
for(const [left,right]of [['A','B'],['A','AI'],['B','AI']]){
 const mapped=rows.map(r=>({A:r[left],B:r[right]}));pairwise[left+'_'+right]={
  adequacy:agreement(mapped,'adequacy',['appropriate','inappropriate','unverifiable']),
  coverage:agreement(mapped,'coverage',['full','partial','missing'])};}
const counts={};for(const role of ['A','B','AI'])counts[role]={
 appropriate:rows.filter(r=>r[role].adequacy==='appropriate').length,
 inappropriate:rows.filter(r=>r[role].adequacy==='inappropriate').length,
 unverifiable:rows.filter(r=>r[role].adequacy==='unverifiable').length,
 full:rows.filter(r=>r[role].coverage==='full').length,partial:rows.filter(r=>r[role].coverage==='partial').length,
 missing:rows.filter(r=>r[role].coverage==='missing').length};
const groups={};for(const r of rows){const key=r.deliveredKind==='unverified_draft'?'unverified_draft':r.systemStatus==='completed'?'automatic_group':'needs_review_group';
 const g=groups[key]??={n:0,AI:{appropriate:0,inappropriate:0,unverifiable:0}};g.n++;g.AI[r.AI.adequacy]++;}
const different=rows.filter(r=>r.A.adequacy!==r.AI.adequacy||r.B.adequacy!==r.AI.adequacy||r.A.coverage!==r.AI.coverage||r.B.coverage!==r.AI.coverage);
const result={schema:'groundcheck-human-and-AI-descriptive-comparison-v1',dateKorea:'2026-11-09',
 datasetId:packet.datasetId,datasetSha256:packet.datasetSha256,caseCount:100,
 humanReviewerCount:2,AIAssessorCount:1,AIIsIndependentBlindReviewer:false,AIExposedToHumanResults:true,
 assessmentProtocol:'posthoc_stored_material_assistant_review',AIRubric:annotations.rubric,
 AIMethodDiffersFromHumanProcess:true,externalFactCheckingPerformed:false,additionalGeminiCalls:0,searchCalls:0,
 modelIdentity:{assessor:annotations.assessor,modelVersion:annotations.modelVersion},
 measuresFactualAccuracy:false,measuresHumanNliAgreement:false,adjudicationApplied:false,
 sourceHashes:{packet:hash(pRaw),humanComparison:hash(abRaw),AIAnnotations:hash(aRaw)},
 counts,pairwise,groups,AIAndHumanDifferenceIds:different.map(r=>r.id),
 allThreeAdequacyAgree:rows.filter(r=>r.A.adequacy===r.B.adequacy&&r.B.adequacy===r.AI.adequacy).length,
 allThreeCoverageAgree:rows.filter(r=>r.A.coverage===r.B.coverage&&r.B.coverage===r.AI.coverage).length,rows};
await fs.writeFile(dir+'/A_B_AI_100건_비교.json',JSON.stringify(result,null,2),{flag:'wx'});
const pct=x=>(x*100).toFixed(0)+'%',fmt=x=>x===null?'정의되지 않음':x.toFixed(3);
const lines=['# 고정 답변 100건 — 사람 A·B와 AI 보조 평가 비교','',
 '분석일: 2026-11-09(한국). 사람은 2명이며 AI 보조 평가가 1개 추가됐다. **사람 3명의 독립 검수 결과가 아니다.**','',
 '## 평가 방식','',
 '- A·B의 기존 판정은 변경하지 않았다. AI는 이미 A·B 결과를 본 현재 대화의 Codex 어시스턴트가 저장 질문·답변·근거를 읽어 수행했다.',
 '- AI가 사람 판정을 사전 열람했으므로 독립 블라인드 평가가 아니다. 기준 역시 사후 자료 기반 점검이며 사전 등록 실험이 아니다.',
 '- 추가 Gemini·검색 API 호출은 0회다. 외부 사실 확인과 새 NLI 추론은 하지 않았다. 모델의 세부 버전은 세션 메타데이터에 없어 임의로 기입하지 않았다.',
 '- AI는 저장 근거 없음, 미해결 문맥·범위·용어 문제를 확인 불가로 남겼다. 틀린 답변이라는 뜻은 아니다. 질문에 답하는지는 별도 평가했다.',
 '- 100건의 전체 원문을 점검할 때 다른 긴 원문에 완전히 포함된 짧은 중복은 표시에서만 생략했다. 원본 자료·해시·사람 판정은 그대로 보존했다.',
 '- 사람 A·B의 판단 과정이 AI와 똑같았다고 가정하지 않는다. 특히 근거 없는 보조 답변을 상식으로 수용한 사람과 저장 자료만으로 확인을 보류한 AI의 차이는 곧바로 사람 오류나 AI 우수성을 뜻하지 않는다.',
 '- 자료는 기존 복구 반영 혼합 버전 100건이다. 최신 v77 성능·객관적 정확도·할루시네이션 제거율·사람–NLI 일치율을 새로 측정한 것이 아니다.','',
 '## 결과','', '| 평가 주체 | 적절 | 부적절 | 확인 불가 | 질문 충족 | 부분 충족 |','|---|---:|---:|---:|---:|---:|'];
for(const role of ['A','B','AI']){const c=counts[role];lines.push(`| ${role==='AI'?'AI 보조':`사람 ${role}`} | ${c.appropriate} | ${c.inappropriate} | ${c.unverifiable} | ${c.full} | ${c.partial} |`);}
lines.push('','## 판정의 단순 일치 — 정확도 아님','','| 비교 | 적절성 일치 | 질문 충족 일치 | 적절성 κ | 충족 κ |','|---|---:|---:|---:|---:|');
for(const [key,p]of Object.entries(pairwise))lines.push(`| ${key.replace('_','–')} | ${p.adequacy.matched}/100 (${pct(p.adequacy.observedAgreement)}) | ${p.coverage.matched}/100 (${pct(p.coverage.observedAgreement)}) | ${fmt(p.adequacy.cohensKappa)} | ${fmt(p.coverage.cohensKappa)} |`);
lines.push('',`세 평가 주체의 동일 판정은 적절성 ${result.allThreeAdequacyAgree}건, 질문 충족 ${result.allThreeCoverageAgree}건이다.`,
 '','κ는 단순 일치율과 달리 주변 판정 분포를 반영한다. B가 모든 문항을 같은 범주로 판정했으므로 B가 포함된 비교의 κ는 0이다. AI와 사람의 절차·사전 노출·보수성 차이가 있어 κ를 평가자 신뢰도 순위나 모델 성능 순위로 사용하지 않는다. 혼합 평가자에 대한 하나의 종합 신뢰도 지표로 뭉치지 않았다.','',
 '## 주요 차이와 개선 후보','',
 '- 저장 근거가 없는 보조 답변 11건: 모두 확인 불가로 평가했다. 사실 오류 11건이라고 집계하지 않는다.',
 '- R014: 연도 정정과 별개로 원문의 상징적 의식을 사건 성립 관계로 강화한 표현을 문제로 봤다. 장소의 진실성은 독립 확인하지 않았다.',
 '- R019: 가능한 신화 기원을 확정적 원인으로 표현했다. 부연의 확실성 범위를 보존할 필요가 있다.',
 '- R027·R040·R041·R092: 저장 원문을 그대로 따라도 물리 관계·기준계·화학 용어의 적절성이 저절로 보증되지 않는 사례로 원출처 검토를 남겼다. 확정 오류 판정은 아니다.',
 '- R058·R066: 예시나 하위 대상의 원문을 일반 규칙·상위 대상에 적용하는 범위를 보수적으로 확인했다.',
 '- R081: 곰과 소속 여부라는 질문보다 아무런 생물학적 연관도 없다는 단정이 넓다고 봤다.',
 '- R065·R097: 부분 사실과 확인 한계를 제시하는 안전한 답변은 적절할 수 있지만 원래 분류 선택에는 부분 충족으로 평가했다.',
 '- R071: 근거의 근사 범위에는 일치하지만 최대 몇 가지라는 질문에 정확한 최대값이 없어 부분 충족으로 평가했다.','',
 '위 항목은 사람이 재확인할 개선 후보이며 AI의 정답지나 사람 판정 수정 명령이 아니다. 변경 제안은 향후 코드에 적용하고, 고정한 100건의 답변·A·B 판정을 소급 변경하지 않는다.','',
 '## 문항별 AI 보조 판정','', '| ID | 적절성 | 질문 충족 | AI 점검 이유 |','|---|---|---|---|');
for(const r of rows)lines.push(`| ${r.id} | ${labels[r.AI.adequacy]} | ${labels[r.AI.coverage]} | ${r.AI.reason.replaceAll('|','\\|').replaceAll('\n',' ')} |`);
lines.push('','## 보존과 해석','',
 '`AI_보조판정_작성본.json`은 100건 각각의 실제 AI 점검 이유와 판정이다. `A_B_AI_100건_비교.json`에는 고정 입력 지문·원문 해시·원래 A·B 판정과 비교 수치를 저장했다. 사람의 2인 평가와 사후 AI 보조 점검을 구분해 보관한다. 외부 원문을 다시 조회해 사실성을 확정한 보고서가 아니다.','');
await fs.writeFile(dir+'/A_B_AI_100건_보조비교보고서.md',lines.join('\n'),{flag:'wx'});
assert.equal(hash(await fs.readFile(abFile)),hash(abRaw));assert.equal(hash(await fs.readFile(pFile)),hash(pRaw));
console.log(JSON.stringify({counts,pairwise:Object.fromEntries(Object.entries(pairwise).map(([k,v])=>[k,{adequacyAgreement:v.adequacy.observedAgreement,coverageAgreement:v.coverage.observedAgreement,adequacyKappa:v.adequacy.cohensKappa,coverageKappa:v.coverage.cohensKappa}])),groups,different:different.length,humanReviewers:2,AI:1,additionalGeminiCalls:0}));
