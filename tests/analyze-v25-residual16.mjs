// Offline failure-path diagnosis. No provider requests or production/review edits.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
const run='test-results/v25-no-answer22-20261026',out='outputs/v25-residual16-analysis-20261026';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const summary=await read(run+'/summary.json');assert.equal(summary.sameVersion22,true);
// Case annotations explain observed logs; they are NOT runtime answer rules.
const notes={
 R004:'질문 계획 메타데이터가 거절돼 일반 검색으로 전환. 본문 18개가 돌아왔지만 승인 근거 0개, 보완 0회. 어느 필드가 거절됐는지는 원시 계획·필드별 사유가 없어 확정 불가.',
 R019:'첫 시도는 출처 정책 차단. 보완 후에는 타조 이름·몸 크기·외형 설명이 주로 남고 위험 시 행동에 직접 답하는 구간이 선택되지 않음.',
 R020:'성장 위치 질문이 classification으로 분류되고 검색에 가지·분류가 유지됨. 후보에 영양학 문서와 지시 대상이 불명확한 “이 끝” 설명이 섞이며 땅속 성장 문맥이 선택되지 않음.',
 R022:'질문 계획 검증 실패로 일반 검색. 물질의 상태 문서·인스타그램 등이 검색됐고 인스타그램 본문 추출 1건 실패. 일반 검색 비교 조건을 통과한 직접 근거 없음.',
 R023:'첫 시도는 출처 정책 차단. 보완 후보에는 네덜란드·스페인 온스와 상용 동음이의 문서가 들어감. 후보 예산 생략 0개여서 최종 24개 제한만의 문제라고 볼 수 없음.',
 R026:'질문 계획 검증 실패 후 전체 질문 일반 검색만 수행. 구조화한 요구 항목이 없어 보완 계획도 생성되지 않음. 메타데이터 거절 필드는 기록되지 않음.',
 R030:'원문은 수집됐지만 주소 표현·리터럴 이름 설명이 후보에 남음. 128비트가 포함된 DNS 표 구간은 표 구조 검증에서 거절된 샘플에 실제 존재. 따라서 단순 검색 실패뿐 아니라 표 처리 손실도 확인됨.',
 R035:'질문에는 최초 개통을 요구하지만 후보는 한신 전기 철도의 회사 설립·다른 노선 개통 등 다른 사건을 포함. 위키백과 429도 겹침. 숫자·연도만 있다고 같은 사건 근거는 아님.',
 R045:'질문은 A 한 자릿값인데 검색어에서 A가 빠짐. 정부 PDF의 파일명 자릿수·IBM 부동소수점 정밀도·F32 환산 예시가 후보에 들어감. 초기에는 출처 정책 차단도 있었음.',
 R052:'띄어쓰기 복구 패치 뒤에도 질문 계획 메타데이터 검증 실패. 일반 검색으로 본문은 수집했지만 승인 근거 없음, 보완 0회. 거절이 실제 띄어쓰기 때문이었다고 단정할 로그는 없음.',
 R054:'연소 반응·옛 플로지스톤설은 후보에 있지만 연료와 연소를 돕는 물질을 구분하는 직접 설명이 선택되지 않음. 관련 주제 언급과 질문 관계 증명은 다름. 위키백과 429도 동반.',
 R057:'검색어가 번개 장소로 축약돼 재낙뢰·반복이라는 관계가 드러나지 않음. 일기예보·번개 정의·어문 규정 등이 반환됨. 보완도 같은 검색어에 공식 원문만 덧붙임.',
 R061:'모든 금속의 자성 질문인데 광택·두께·금속 제품 분류 등이 후보에 들어감. 최종 후보에 자석·자성 직접 언급이 없음. 보편 명제는 일부 금속의 일반 설명만으로 답할 수 없음.',
 R066:'초기에는 출처 정책 차단. 보완 후보 16개는 털의 용도·혹 개수·기원 등으로 구성돼 혹의 저장 물질에 직접 답하지 못함. 후보 예산 생략 0개. 대상이 낙타의 혹으로 설정돼 일부 낙타 페이지 구간도 저관련성 필터에 걸림.',
 R085:'초기에는 출처 정책 차단. 보완에서는 베가·시리우스 설명과 미래 밝기 문장이 남았지만 북극성의 비교 질문에 선택된 근거 없음. 다른 별 설명과 지시어 문맥을 합치는 데 한계.',
 R089:'검색어에 물건을 세·물건을 세는 단위가 중복됨. 추가 조사 검색은 다스가 빠진 물건을 세 개수 공식 자료로 변질됨. 최종 보완 검색에는 메타데이터 3개만 남고 위키백과 429·뉴스 URLError가 동반. 최종 부족만으로 전 시도에 본문이 없었다고 볼 수 없음.'
};
const cases=[];
for(const [id,expected]of Object.entries(summary.recordHashes).sort()){
 const file=`${run}/${id}.json`,bytes=await fs.readFile(file);assert.equal(sha(bytes),expected);
 const record=JSON.parse(bytes),r=record.result;if(r.status!=='no_claims')continue;
 const coverage=r.answer_coverage??{},final=coverage.retrieval??[],history=[];
 for(const h of r.revision_history??[])for(const row of h.answer_coverage?.retrieval??[])
   history.push({iteration:h.iteration,...row});
 const all=[...history,...final];
 const group=coverage.question_plan?.status==='invalid_metadata'?'planning_invalid_metadata':
   final.some(row=>row.semantic_relevance?.status==='held')?'semantic_held':'no_candidates';
 const flags={finalInfrastructureBlocked:final.some(x=>x.infrastructure_blocked),
   wikipedia429AnyStage:all.some(x=>x.search_diagnostics?.source_errors?.includes('wikipedia:HTTP 429')),
   wikipedia429Final:final.some(x=>x.search_diagnostics?.source_errors?.includes('wikipedia:HTTP 429')),
   newsURLErrorAnyStage:all.some(x=>x.search_diagnostics?.source_errors?.includes('news:URLError')),
   sourcePolicyEarlier:history.some(x=>x.status==='source_policy_blocked'),
   candidateOmissionFinal:final.some(x=>x.semantic_relevance?.budget_omitted>0),
   returnedTavilyBodyAnyStage:all.some(x=>x.search_diagnostics?.providers?.tavily?.body_passages>0),
   returnedTavilyBodyFinal:final.some(x=>x.search_diagnostics?.providers?.tavily?.body_passages>0)};
 cases.push({id,question:record.question,group,notes:notes[id],sourceFile:file,sourceSHA256:expected,
   finalClaimVerdicts:r.verdicts.length,questionPlan:coverage.question_plan,
   repairCount:(coverage.repair_history??[]).length,flags,
   attempts:history.map(x=>({iteration:x.iteration,query:x.query,status:x.status,selected:x.selected,
     semanticStatus:x.semantic_relevance?.status,semanticSelected:x.semantic_relevance?.selected,
     sourcePolicyRejected:x.rejected??[]})),
   final:final.map(x=>({query:x.query,status:x.status,candidates:x.candidates,selected:x.selected,
     semantic:x.semantic_relevance??null,availability:x.availability,
     sourceErrors:x.search_diagnostics?.source_errors??[],
     tavily:x.search_diagnostics?.providers?.tavily??null})),
   supplementalResearch:(coverage.supplemental_research??[]).map(x=>({query:x.query,status:x.status,candidates:x.candidates}))});
}
assert.equal(cases.length,16);assert.ok(cases.every(c=>c.notes));
const count=p=>cases.filter(p).length;
const stats={unanswered:16,planningInvalid:count(c=>c.group==='planning_invalid_metadata'),
 semanticHeld:count(c=>c.group==='semantic_held'),noFinalCandidates:count(c=>c.group==='no_candidates'),
 finalClaimVerdicts:cases.reduce((s,c)=>s+c.finalClaimVerdicts,0),
 planningInvalidWithNoRepair:count(c=>c.group==='planning_invalid_metadata'&&c.repairCount===0),
 overlappingSourcePolicyEarlier:count(c=>c.flags.sourcePolicyEarlier),
 wikipedia429AnyStage:count(c=>c.flags.wikipedia429AnyStage),wikipedia429Final:count(c=>c.flags.wikipedia429Final),
 newsURLErrorAnyStage:count(c=>c.flags.newsURLErrorAnyStage),
 finalInfrastructureBlocked:count(c=>c.flags.finalInfrastructureBlocked),
 candidateOmissionFinal:count(c=>c.flags.candidateOmissionFinal),
 tavilyBodyAnyStage:count(c=>c.flags.returnedTavilyBodyAnyStage),tavilyBodyFinal:count(c=>c.flags.returnedTavilyBodyFinal)};
const artifact={pipelineVersion:'question-first-v25-candidate-recall-20261026',apiCalls:0,
 modelInferences:0,productionChanged:false,humanReviewChanged:false,stats,cases,
 limitations:['No raw rejected question-plan output or field-level rejection reason was stored.',
  'Candidate manifests and rejection samples do not contain all source pages or all dropped text.',
  'An empty relevance selection alone cannot distinguish missing evidence from selector error.',
  'Earlier source-policy, provider and final semantic failures overlap; counts are not additive.',
  'No live rerun or factual recovery rate is estimated.']};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/미생성16건_단계별_근거분석.json',JSON.stringify(artifact,null,2),{flag:'wx'});
const esc=s=>String(s??'').replaceAll('|','\\|').replaceAll('\n',' ');
const groups={planning_invalid_metadata:'질문 계획 실패',semantic_held:'의미 선택 보류',no_candidates:'최종 후보 없음'};
const table=cases.map(c=>`| ${c.id} | ${esc(c.question)} | ${groups[c.group]} | ${esc(c.notes)} |`).join('\n');
const text=`# v25 미생성 16건 원인 분석\n\n`+
`## 결론\n\n22건 모두 HTTP 200으로 저장됐지만 16건은 사실 답변이 생성되지 않았다. 이 16건의 최종 답변 주장 NLI 판정은 총 ${stats.finalClaimVerdicts}개다. 즉 NLI가 생성 답변을 모순·중립으로 판정해 막은 것이 아니라 질문 계획·검색·근거 선택 단계에서 대부분 멈췄다. API 실행 완료는 답변 생성 완료가 아니다.\n\n`+
`## 최종 경로와 겹치는 원인\n\n`+
`| 최종 경로 | 문항 수 | 의미 |\n|---|---:|---|\n| 질문 계획 검증 실패 | ${stats.planningInvalid} | 메타데이터가 거절돼 일반 검색 경로로 전환 |\n| 의미 선택 보류 | ${stats.semanticHeld} | 원문 후보는 있으나 질문 직접 근거로 선택된 문장이 없음 |\n| 최종 후보 없음 | ${stats.noFinalCandidates} | 마지막 시도에서 쓸 수 있는 본문 후보가 없음 |\n\n`+
`이 분류는 최종 정지 지점이다. 전 이력을 함께 보면 ${stats.overlappingSourcePolicyEarlier}건은 앞선 시도에서 관련 문장이 선택됐으나 출처 정책 때문에 차단됐고, 보완 뒤 최종 사유가 의미 선택 보류로 바뀌었다. 따라서 11건을 모두 LLM 선택기의 오판으로 보면 안 된다.\n\n`+
`16건 중 적어도 한 단계에서 Tavily 본문이 반환된 문항은 ${stats.tavilyBodyAnyStage}건, 마지막 시도에서 반환된 문항은 ${stats.tavilyBodyFinal}건이다. 본문 개수는 관련 사실 개수가 아니다. ${stats.candidateOmissionFinal}건에는 후보 예산 초과 생략이 있지만, 생략된 구간에 답이 있었다고 증명된 것은 아니다.\n\n`+
`## 1. 질문 계획 실패가 검색·복구 경로를 함께 막음\n\n`+
`R004(탁구), R022(창유리), R026(강의 흐름), R052(주사위)는 모두 invalid_metadata다. 원시 JSON·거절 필드가 저장되지 않아 정확히 어떤 단어·타입·필드 때문에 실패했는지 단정할 수 없다. 현재 검증기는 질문에 없는 단어, 일부 숫자, 필드 구조 오류 등에 엄격하며 띄어쓰기만 복구한다. 네 건 모두 일반 검색 뒤 승인 근거 0개·보완 0회다. 코드상 repair_plan은 question_intents 또는 구조 규칙 요구 항목이 없으면 보완 계획을 만들지 않는다. 질문 계획 오류가 단순 표시 문제가 아니라 의미 선택·보완 기회를 잃는 분기로 연결된다.\n\n`+
`개선 우선순위: 필드별 안전한 거절 사유 기록 → 원문 복사 범위만 이용한 메타데이터 정상화 → 필요한 경우 제한된 계획 재추출. 정답이나 외부 사실을 계획에 끼워 넣거나 모든 잘못된 계획을 그대로 허용해서는 안 된다.\n\n`+
`## 2. 질문 대상보다 주변 키워드가 검색을 지배함\n\n`+
`R045는 A를 물어보는데 검색어가 '16진수 십진수 자릿값'으로 A를 잃는다. R057은 반복 낙뢰 질문인데 '번개 장소'로 줄어든다. R020의 성장 위치와 R066의 저장 물질은 분류 검색으로 처리된다. R023은 상용/다른 온스 구분에 필요한 문맥 대신 다른 단위 변형이 후보에 들어온다. R035는 최초 철도 개통 대신 다른 회사·노선의 연도가 섞인다.\n\n`+
`보완 대부분은 기존 검색어에 '공식 원문'을 덧붙일 뿐 질의의 빠진 속성을 복구하지 않는다. R089의 추가 조사는 '다스'를 잃은 '물건을 세 개수 공식 자료'로 검색했다. 코드상 plan_research가 이미 검증한 question_intents 대신 question_requirements로 다시 해석하는 경로가 있어 앞서 확보한 대상을 잃을 수 있다.\n\n`+
`개선 우선순위: 대상·기호·속성·조건·반복/범위 정보를 구조적으로 유지하고, 보완은 실패 종류에 맞춰 질문을 다시 검색한다. 잘못 제안된 정답 값은 빼되 A 같은 관계 대상까지 지우면 안 된다.\n\n`+
`## 3. 가져온 원문을 후보로 만드는 과정에도 손실이 있음\n\n`+
`R030에서는 128비트 IPv6 주소를 포함한 표 구간이 실제 거절 샘플에 있다. 표 구조 판정 때문에 탈락했고 선택 후보에는 주소 예시나 리터럴 문자열이 남았다. 이것은 외부에 정보가 전혀 없었던 경우와 다르다. 다만 해당 표를 곧바로 승인해도 된다는 뜻은 아니다. 행·열 대응과 주소 길이/필드 길이를 보존해 별도 확인해야 한다.\n\n`+
`R020은 '이 끝이 부풀어...'처럼 지시 대상이 빠진 구간이 남고, R066은 털 용도·혹 개수, R061은 광택·금속 제품 분류가 남는다. R085는 다른 별·미래 밝기 문맥이 섞인다. 단순히 후보 개수를 더 늘리기보다 속성별 문단 순위와 원문 연속 문맥·정의·표 보존을 고쳐야 한다. UI를 없애는 동시에 필요한 표나 본문을 잘못 지우는지 회귀 테스트가 필요하다.\n\n`+
`## 4. API 문제는 전면 차단이 아니지만 완전히 사라진 것도 아님\n\n`+
`최종 infrastructure_blocked는 ${stats.finalInfrastructureBlocked}건이지만, 전 과정에서 위키백과 429를 기록한 문항은 ${stats.wikipedia429AnyStage}건(최종 시도 ${stats.wikipedia429Final}건), 뉴스 URLError는 ${stats.newsURLErrorAnyStage}건이다. 개별 공급자 오류와 전체 실행 실패를 구분해야 한다. 특히 R089 마지막 보완은 본문 0개·메타데이터 3개·위키백과 429다. 이때 전체 차단 플래그가 false여도 자료 공급이 충분했다는 뜻은 아니다. 뉴스 URLError의 상세 원인은 로그에 없어 DNS·차단·설정 중 무엇인지 확정하지 않는다.\n\n`+
`## 문항별 확인 내용\n\n| 번호 | 질문 | 최종 정지 지점 | 관찰·분석 |\n|---|---|---|---|\n${table}\n\n`+
`## 다음 개선 순서\n\n1. 계획 실패 4건의 복구 경로와 필드별 감사.\n2. 모든 검색·보완 단계가 동일한 질문 의도를 재사용하도록 정리.\n3. 속성 기반 문단 순위·연속 문맥·표 처리 및 UI 오검출 개선.\n4. 출처 정책 차단에는 검증 가능한 원출처를 재탐색하고, 부분 공급자 장애에는 본문 확보 상태를 따로 표시.\n5. 독립 출처 단위 교차 확인과 불필요한 부연 사실 제한.\n\n`+
`단순 임계값 완화나 블로그 자동 승인은 권하지 않는다. 이번 실행의 R014는 잘못된 출처 날짜를 NLI가 일치한다고 지지한 사례다. 미생성 감소와 사실 정확성을 함께 측정해야 한다.\n\n`+
`## 분석 범위\n\n저장된 로그와 현재 코드를 읽은 오프라인 분석이다. 추가 API 호출 0회, 모델 추론 0회, 운영 코드·원본 결과·사람 검수 변경 없음. 현재 자료만으로 의미 선택기의 오판 수나 패치 후 회복 수를 확정할 수 없다.\n`;
await fs.writeFile(out+'/미생성16건_원인분석과_개선우선순위.md',text,{flag:'wx'});
console.log(JSON.stringify({stats,cases:cases.map(c=>({id:c.id,group:c.group,flags:c.flags,repairCount:c.repairCount}))},null,2));
