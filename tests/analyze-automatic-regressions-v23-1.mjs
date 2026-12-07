// Saved outcomes + actual A assessments only. No production writes or API calls.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
const out='outputs/automatic-regression-audit-v23-1-20261026';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const source=await read('outputs/review-A-v23-1-upload5-20261026/이전검수_현재검수_100건_전후비교.json');
const noAnswer=await read('outputs/final-v23-1-no-answer-audit-20261026/39건_답변미생성_상세진단.json');
const plan=await read('test-results/final-v23-1-100-20261026/plan-before-inference.json');
for(const [file,sha]of Object.entries(plan.codeHashes))assert.equal(crypto.createHash('sha256').update(await fs.readFile(file)).digest('hex'),sha);
const why={
  R005:'答변 주장은 지지(0.9986)·질문 충족인데, 같은 거리 문장을 포함하는 짧은/긴 근거가 정방향 모순·역방향 지지로 달라 비교 불확실성이 최종 보류를 유발했다. 출처 비교 입력 구성·모델 오판 의심.',
  R010:'답변 주장은 지지(0.9974). 근거 한쪽의 스푸트니크 1·2·3호 발사를 사건명 ‘발사’로 묶어, 3호의 1958년을 1호의 1957년과 대조한 규칙 검사가 불확실성을 올렸다. 개체–사건 결합 오류.',
  R047:'최종 검색 행은 오류/차단이지만 보존된 보완 근거 1개로 답변했다. 단백질 섬유 원문에 대해 ‘식물성 섬유가 아닙니다’는 NLI 모순, ‘천연 단백질 섬유입니다’는 지지. 부정·분류 추론의 오판/충분성 점검과 검색 상태–최종 근거 동기화가 필요하다. A의 답변 적절 판정은 NLI 쌍의 지지 정답을 뜻하지 않는다.',
  R051:'답변 주장 NLI는 지지(0.9980), 의미 관련성 선택도 1개였지만 전칭 질문 후처리가 특정 부정·범위 어휘가 없는 사실 문장을 탈락시켜 coverage를 missing으로 바꿨다. 짠 얼음이라는 전제에 담수라고 답해도 규칙상 누락될 수 있다.',
  R058:'원문은 현재 주소체계와 01000 예시를 설명하지만 ‘전체 우편번호는 5자리’라는 일반 규칙을 직접 서술하지 않는다. 추가 일반화 주장에 NLI 중립(0.9865), 검색 오류도 함께 남았다. 중립을 즉시 오판으로 단정할 수 없으며 규격을 직접 명시한 근거가 필요하다.',
  R065:'선택 자료는 양치류라는 정의 중심이고, 생성 답변은 꽃·씨앗·속씨식물 속성은 확인하지 못했다고 말한다. 질문 충족도 abstained와 NLI 중립이 남았고 A도 확인 불가·부분 충족으로 평가했다. 현재 근거/답변 수준에서는 보류가 타당할 수 있다.',
  R007:'질문 검색과 답변 생성은 됐지만 주장별 검색 후 사건–연도 비교 조건을 통과한 근거가 0개였다. 두 주장 모두 insufficient_evidence/확률0의 대체 중립이며 실제 NLI 모델 중립이 아니다. 필레 착륙·로제타 도착 등 개체/사건 구분과 원문 문장 연결을 확인해야 한다.',
  R048:'원출력 NLI는 두 근거 모두 지지(약0.9293/0.8858). 첫 근거의 수치 검사에서는 명시적 ‘6개’만 잡아 주장 ‘면 4개’와 원문의 ‘모서리 6개’를 비교했다. 다른 속성 수치를 연결한 held가 전체 결과를 중립/확률0으로 바꿨다. 이는 모델 원출력 중립이 아닌 후처리 보류다.',
  R083:'답변 NLI는 지지(0.9967)지만 공기의 기체 비율·적외선 흡수 설명과 대기의 탄소 형태 설명을 출처끼리 비교하면서 모순 신호/방향 불확실성이 남았다. 같은 질문 속성인지 먼저 정렬해야 하며, A가 답변을 적절하다고 봤다고 출처 관계가 검수된 것은 아니다.',
  R097:'보완 근거로 일부 설명을 생성했지만 질문 선택지의 관계는 확인 못했다고 답했다. 메타 불확실 문장 1개는 insufficient_evidence이고 다른 분류 설명은 NLI 지지. 질문 미충족과 검색 오류가 함께 남았다. 생성 시 속성 직접성 및 메타 문장 분해를 개선해야 한다.'};
why.R005=why.R005.replace('答변','답변');
const groups={};
for(const [key,label]of [['old','이전 실제 검수 v17.1'],['intermediateV22','직전 시스템 v22']]){
  const rows=source.cases.filter(c=>c[key].status==='completed');
  groups[key]={label,total:rows.length,statuses:rows.reduce((o,c)=>(o[c.current.status]=(o[c.current.status]??0)+1,o),{}),
    changedIds:rows.filter(c=>c.current.status!=='completed').map(c=>c.id)};
}
assert.deepEqual(groups.old.statuses,{completed:18,needs_review:6,no_claims:11});
assert.equal(groups.intermediateV22.total,51);
const cases=[];
for(const c of source.cases.filter(c=>groups.old.changedIds.includes(c.id)||groups.intermediateV22.changedIds.includes(c.id))){
  const r=await read(`test-results/final-v23-1-100-20261026/${c.id}.json`),x=r.result,a=x.answer_coverage??{};
  const savedCause=noAnswer.cases.find(row=>row.id===c.id);
  const explanation=why[c.id]??(savedCause?`최종 단계 ${savedCause.stage}. `+
    (savedCause.rows.some(row=>row.infrastructureBlocked)?'위키백과429가 있고 직접 근거 미선택 상태라 부분 제공자 오류가 전역 차단으로 이어졌다. ':'')+
    (savedCause.stage==='source_policy_blocked'?'의미 선택된 자료가 일반 웹/기고여서 자동 승인되지 않았다. ':savedCause.stage==='semantic_selection_held'?'원문 후보는 있었으나 질문 직접 근거로 선택되지 않았다. ':savedCause.stage==='source_conflict'?'같은 기사 중첩 구간에 모순 신호가 발생했다. ':''):'추가 로그 확인 필요');
  cases.push({id:c.id,question:c.question,oldReviewedStatus:c.old.status,v22SystemStatus:c.intermediateV22.status,
    currentStatus:c.current.status,oldHuman:c.old.review.adequacy,currentHuman:c.current.review.adequacy,
    oldAnswer:c.old.answer,currentAnswer:c.current.answer,observedCause:explanation,
    finalDecision:x.revision_history?.at(-1)?.decision,questionCoverage:a.checks,
    retrieval:a.retrieval,claimRetrieval:a.claim_retrieval,
    finalVerdicts:x.verdicts,repair:a.repair_history,sourceFailureStage:savedCause?.stage??null});
}
const primary=cases.filter(c=>groups.old.changedIds.includes(c.id));
const review=primary.filter(c=>c.currentStatus==='needs_review'),missing=primary.filter(c=>c.currentStatus==='no_claims');
const oldBad=primary.filter(c=>c.oldHuman==='inappropriate').map(c=>c.id);
const report={createdAt:new Date().toISOString(),apiCalls:0,productionCodeChanged:false,reviewDataChanged:false,
  groups,oldAlreadyHumanInappropriate:oldBad,cases,
  caution:'System completed is not human factual gold. Current A labels are answer-only, not NLI pair judgments. Saved control paths explain routing, not counterfactual recovery rates.'};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/자동처리_전환문항_상세분석.json',JSON.stringify(report,null,2),{flag:'wx'});
const label={completed:'자동처리',needs_review:'검수 필요',no_claims:'답변 미생성'};
const human={appropriate:'적절',inappropriate:'부적절',unverifiable:'확인 불가'};
const esc=x=>String(x??'').replaceAll('|','\\|').replaceAll('\n',' ').replaceAll('<','&lt;').replaceAll('>','&gt;');
const reviewTable=review.map(c=>`| ${c.id} | ${esc(c.question)} | ${human[c.currentHuman]} | ${esc(c.observedCause)} |`).join('\n');
const noTable=missing.map(c=>`| ${c.id} | ${esc(c.question)} | ${c.sourceFailureStage} | ${human[c.oldHuman]} |`).join('\n');
const appendix=cases.map(c=>`| ${c.id} | ${esc(c.question)} | ${label[c.oldReviewedStatus]} | ${label[c.v22SystemStatus]} | ${label[c.currentStatus]} | ${human[c.currentHuman]} |`).join('\n');
const text=`# 자동처리에서 보류·미생성으로 바뀐 문항 원인 분석\n\n분석일 2026-10-26. 기존 로그·동결 코드·R085 정정 반영 A 검수만 사용했다. API 호출 0회. 운영 코드와 사람 검수 파일은 변경하지 않았다.\n\n`+
`## 1. 비교 기준을 먼저 구분\n\n| 이전 자동처리 집단 | 이전 자동처리 수 | 현재도 자동처리 | 현재 검수 필요 | 현재 답변 미생성 |\n|---|---:|---:|---:|---:|\n| 이전에 실제 A 검수한 v17.1 | 35 | 18 | 6 | 11 |\n| 직전 시스템 v22(당시 A 평가 없음) | 51 | 30 | 7 | 14 |\n\n`+
`‘검수 필요’는 시스템 상태이고 ‘확인 불가’는 A의 답변 평가다. 둘을 같은 상태로 합치지 않는다. v17.1 자동처리에서 바뀐 17건 중 현재 검수 필요 6건은 A 적절 5건·확인 불가 1건이고, 미생성 11건은 A 확인 불가 11건이다. 현재 A 확인 불가 12건은 이 두 집단에 걸쳐 있다.\n\n`+
`이 17건 중 ${oldBad.length}건(${oldBad.join(', ')})은 예전에도 A가 부적절하다고 판정했다. 따라서 ‘예전에 자동처리했으니 예전 답이 맞았고 지금 틀렸다’고 해석할 수 없다. 자동처리 감소, 답변 유용성 감소, 검증 안전성 향상 여부를 각각 봐야 한다.\n\n`+
`## 2. 답변은 있지만 검수 필요로 바뀐 6건\n\n| ID | 질문 | 현재 A | 실제 차단 원인 |\n|---|---|---|---|\n${reviewTable}\n\n`+
`R005·R010·R051은 답변 주장 자체 NLI가 지지이고 질문/근거끼리의 추가 검사에서 보류된 사례다. NLI 지지 임계값을 낮춰도 해당 규칙은 해결되지 않는다. R047은 모델의 부정/분류 관계 판정 점검이 필요하고, R058·R065는 요청 속성을 직접 뒷받침하는 원문이 더 필요한 경우다. 이 6건을 모두 ‘과잉 보류’ 또는 ‘모델 오답’으로 묶지 않는다.\n\n`+
`### R005 마라톤 — 중첩 원문 비교\n\n짧은 근거의 거리 설명이 긴 근거에 그대로 포함되어 있으나, 긴 쪽의 추가 역사 설명 때문에 정방향 NLI는 모순 약97.4%, 역방향은 지지 약99.8%로 갈렸다. 현재 답변은 별도 NLI 지지 약99.86%다. 서로 다른 독립 출처가 상반된 거리를 말한 상황과 다르므로 중첩 구간·원자 주장 단위·속성 정렬을 먼저 점검해야 한다.\n\n`+
`### R010 스푸트니크 — 개체가 다른 날짜를 결합\n\n한쪽 근거는 1호·2호·3호의 발사일을 모두 담는다. 다른 쪽은 1호의 발사일을 담는다. 현재 규칙은 문단 차원의 대상 일치 후 사건명이 ‘발사’인 항목을 대조해, 3호의 1958년을 1호의 1957년과 맞붙였다. 사건–연도만이 아니라 개체–사건–연도를 함께 묶어야 한다.\n\n`+
`### R051 빙산 — 의미 관련성 통과 후 특정 어휘가 없다고 탈락\n\n의미 선택기는 현재 답변을 질문에 관련된 것으로 선택했고 답변 NLI도 지지했다. 하지만 전칭 질문 후처리는 정해진 부정/범위 단어가 답변에 있어야 통과시킨다. ‘담수 얼음’이라는 속성 설명만으로는 해당 단어가 없어 missing으로 내려갔다. 의미적 응답 충족을 특정 단어 유무로 덮어쓰는 지점이다. 그렇다고 대조 단어가 있다는 이유만으로 모든 전칭 질문을 자동 반박해도 안 된다.\n\n`+
`## 3. 아예 답변 미생성으로 바뀐 11건\n\n| ID | 질문 | 최종 관측 단계 | 이전 A 평가 |\n|---|---|---|---|\n${noTable}\n\n`+
`8건(R012·R018·R020·R039·R040·R086·R088·R089)은 위키백과429와 직접 근거 미선택이 겹쳐 전역 검색 차단 표시가 남았다. R039는 관련 문장이 있어도 블로그 출처라 거절된 요인이 함께 있고, R086·R088은 언어/본문 구간 처리도 점검 대상이다. 단순히 요금 문제 8건 또는 NLI가 틀린 8건으로 세지 않는다.\n\n`+
`R037·R052는 보완 검색 후에도 선택 근거 0개였다. R037 검색어는 번식 속성을 잃은 ‘이끼 분류 공식 원문’이었고, R052는 주사위 합 속성에 직접 답하지 않는 자료가 후보에 들어왔다. 후보가 없어서가 아니라 질문에 직접 답하는 본문을 확보·선택하지 못한 문제다.\n\n`+
`R069는 같은 밤무지개 기사에서 질문형 도입부를 포함한 짧은 구간과 그 구간이 포함된 긴 본문을 NLI가 양방향 모순으로 판단했다. 실제 독립 출처 충돌보다 입력 구성과 모델 오판이 의심된다.\n\n`+
`이 11건은 최종 답변 주장 NLI가 0개다. R069의 근거 간 비교를 제외하면 답변 NLI가 정답을 반박해서 답변이 사라진 경로가 아니다.\n\n`+
`## 4. 직전 v22 기준에서 추가로 중요한 사례\n\n- R007 필레: 답변 생성 후 주장별 사건/날짜 근거 선택이 0개가 되어 실제 NLI 없이 insufficient_evidence로 보류됐다. 초기 질문 근거와 최종 주장 근거 연결을 감사해야 한다.\n- R048 정사면체: 원 NLI는 지지지만 규칙이 면 4개와 모서리 6개를 비교했다. 한 근거의 held가 다른 정상 지지까지 덮어써 최종 중립·확률0으로 내려갔다. 이 중립은 모델 원출력 중립이 아니다.\n- R083 이산화탄소: 답변 주장은 지지인데 기체 구성/적외선 흡수와 대기의 탄소 형태라는 서로 다른 설명의 근거 비교가 불확실 신호를 냈다. 질문에 필요한 존재 여부보다 불필요한 연도·농도까지 답변에 넣은 점도 개선 대상이다.\n- R097 해파리: 일부 분류 설명은 지지되지만 질문의 선택지 관계는 확인 못했다고 답한다. 메타 불확실 문장까지 주장으로 남았고 검색 오류가 함께 작용했다. A가 답변 적절이라고 평가한 것과 NLI 검증 완료는 구분한다.\n\n`+
`R047·R048·R058·R097은 최종 보존 근거/답변이 있는데도 검색 행에 selected0·오류가 남은 사례다. 정상 근거를 확보했더라도 원래 검색 오류 상태가 전체 보류 사유로 남을 수 있어, 제공자 상태·근거 상태·주장 검증 상태를 분리해야 한다. 오류를 삭제해서 통과시키라는 뜻은 아니다.\n\n`+
`## 5. 개선 순서 — 임계값 완화나 질문별 예외가 아님\n\n1. 제공자별 부분 성공을 유지하고, 보완 후 최종 근거와 라우팅 상태를 동기화한다. 인증/결제 오류 재시도 제한은 유지한다.\n2. 개체–사건–날짜, 대상–속성–수치–단위를 결합해 비교한다. 단순 숫자·사건명 일치만으로 모순/보류를 만들지 않는다.\n3. 같은 출처 중첩 문장과 질문/메타 도입부를 사실 비교 입력에서 분리하고, 동일 속성의 원자 주장끼리 비교한다.\n4. 전칭·부정 질문 충족 검사는 특정 단어 목록만으로 덮어쓰지 않도록 한다. 단, 설명되지 않은 추론을 정답으로 주입하지 않는다.\n5. NLI에는 답변의 실제 사실 주장만 전달한다. 예/아니요 응답 접두사와 메타 문장을 구분하되 원래 부정·범위는 보존한다.\n6. R058·R065처럼 직접 근거가 부족하면 규격/속성을 직접 설명하는 원문을 찾는다. A 적절만으로 중립을 지지로 바꾸지 않는다.\n\n`+
`구현과 재실행은 이번 분석에 포함하지 않았다. 현재 검수셋은 고정되어 있고, 회복 가능한 건수나 향후 자동처리율은 실제 다음 버전 평가 전에는 미확정이다. A 검수는 전부 답변 간단 평가라 NLI 관계 정답으로 사용하지 않았다.\n\n`+
`## 6. 두 기준의 전환 문항 전체 목록\n\n| ID | 질문 | v17.1 | v22 | 현재 v23.1 | 현재 A |\n|---|---|---|---|---|---|\n${appendix}\n\n`+
`상세 JSON에는 원래 최종 decision·근거 비교·raw NLI·정책 감사·주장 검색·보완 기록을 함께 저장했다. 코드 근거: graph.py의 근거 비교/라우팅/held 통합, relation_audit.py의 사건·수치 대조, semantic_selection.py의 universal_question 후처리, llm.py의 주장 분해.\n`;
await fs.writeFile(out+'/자동처리_퇴행사례_원인과_개선순서.md',text,{flag:'wx'});
console.log(JSON.stringify({out,apiCalls:0,groups,unionCases:cases.length,oldAlreadyInappropriate:oldBad}));
