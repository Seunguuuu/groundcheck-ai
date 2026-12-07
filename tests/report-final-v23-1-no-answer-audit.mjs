// Read-only saved-run analysis -> separate diagnostic document; no paid calls.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
const out='outputs/final-v23-1-no-answer-audit-20261026';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const a=await read(out+'/39건_답변미생성_상세진단.json'),l=await read(out+'/로컬_원인재현_결과.json');
const baseline=await read('outputs/final-v23-1-100-20261026/100건_실행분석.json');
const s=a.stats;assert.equal(s.total,39);assert.equal(l.networkAttempts,0);
const final='outputs/final-v23-1-100-20261026/',name='GroundCheck_A_v23_1_최종100문항_20261026.json';
const reviewBytes=await fs.readFile(final+name),manifest=await read(final+'검수셋_명세.json');
assert.equal(crypto.createHash('sha256').update(reviewBytes).digest('hex'),manifest.reviewSHA256);
const plan=await read('test-results/final-v23-1-100-20261026/plan-before-inference.json');
for(const [file,hash]of Object.entries(plan.codeHashes))assert.equal(crypto.createHash('sha256').update(await fs.readFile(file)).digest('hex'),hash,'Production code must remain frozen during human review');
const names={search_error:'검색 오류로 분류',semantic_selection_held:'질문 직접 문장 미선택',source_policy_blocked:'출처 정책 차단',no_direct_evidence:'일반 검색 경로에서 직접 근거 미확보',source_conflict:'근거 간 NLI 모순 신호'};
const stages=Object.entries(s.stages).map(([k,v])=>`| ${names[k]} | ${v} |`).join('\n');
const esc=s=>String(s??'').replaceAll('|','\\|').replaceAll('\n',' ');
const cases=a.cases.map(c=>`| ${c.id} | ${esc(c.question)} | ${names[c.stage]} | ${c.rows.some(r=>r.tavily.bodyPassages>0)?'있음':'없음'} | ${c.repair.length?'실행함':'없음'} |`).join('\n');
const lost=a.cases.filter(c=>baseline.lost.includes(c.id));
const lostBlocked=lost.filter(c=>c.rows.some(r=>r.infrastructureBlocked));
const held=a.cases.filter(c=>c.stage==='semantic_selection_held');
const text=`# 답변 미생성 39건 원인 분석\n\n`+
`분석일: 2026-10-26(한국 시간). 대상: v23.1 최종 100건 중 no_claims 39건. 기존 로그와 동결 코드만 읽었다. 새 Gemini·Tavily·NLI 요청은 하지 않았고, 운영 코드·기존 검수 파일을 변경하지 않았다.\n\n`+
`## 핵심 결론\n\n39건 모두 최종 답변 주장에 대한 NLI 판정은 0개다. 따라서 대부분은 ‘NLI가 답변을 틀렸다고 판단해서’ 사라진 것이 아니라 답변 생성 전에 사용할 직접 근거를 확보·선택·승인하지 못해 차단됐다. 단, R069는 답변 생성 전 근거끼리 비교하는 별도 NLI 경로에서 모순 신호가 발생했다.\n\n`+
`Tavily 본문을 받은 문항 ${s.withTavilyBody}/39, 의미 선택 후보가 있었던 문항 ${s.withSemanticCandidates}/39다. ‘웹에 사실이 없다’ 또는 ‘LLM이 상식을 몰랐다’는 결론은 로그로 뒷받침되지 않는다. 받은 본문이 질문에 직접 답할 수 있었는지도 별도 문제다.\n\n`+
`## 1. 최종 관측 단계별 집계\n\n| 단계 | 건수 |\n|---|---:|\n${stages}\n\n합계 39건. 이것은 최종 시점의 배타적 단계 분류다. 아래의 서비스 오류·잡음·검색어 문제는 중복되는 진단이므로 이 표와 더해서 집계하지 않는다.\n\n`+
`## 2. 우선순위 1 — 일부 검색원의 실패가 전체 복구를 막음\n\n직접 근거가 선택되지 않은 상태에서 source_errors에 특정 HTTP 코드가 하나라도 있으면 graph.py가 infrastructure_blocked를 설정한다. 어느 제공자가 실패했는지, 다른 제공자의 본문 검색은 성공했는지를 조건에서 나누지 않는다. 그 후 라우팅은 보완 검색·복구보다 먼저 중단/사람 검토 경로로 간다.\n\n`+
`해당 표시 ${s.infrastructureBlocked}건 모두 위키백과 429 기록이 있었고, 이 중 ${s.blockedWithTavilyBody}건은 Tavily 본문이 있었다. 이 25건에서 Tavily HTTP 오류 기록은 ${s.blockedWithTavilyHTTPError}건이다. 21건은 보완 실행 기록이 없고 4건은 앞 단계에서 보완을 이미 시도했다. 따라서 ‘25건 모두 검색 자체가 안 됐다’는 설명은 부정확하다. ‘Tavily 본문이 있으면 모두 답할 수 있었다’는 주장도 할 수 없다.\n\n`+
`별도의 합성 로컬 재현에서는 위키백과 정확 제목 요청이 정상 자료 1개를 반환한 뒤 추가 문맥 검색이 429를 내면, 첫 번째 정상 결과까지 버리고 빈 목록을 반환하는 동작을 확인했다. 실제 429가 두 요청 중 어느 단계에서 발생했는지는 기존 로그에 없으므로 이 버그로 손실된 실제 문항 수는 미확정이다.\n\n`+
`개선 방향: 제공자별 정상·부분 성공·완전 실패를 나눠 정상 자료는 유지하고, 전 제공자의 실패와 관련 문장 미선택을 구분한다. 요금·인증 장애에 대한 무한 재시도는 금지하되, 정상 제공자를 이용한 제한된 보완은 별도 판단한다. 위키백과는 하위 요청별 예외 처리·속도 제어·캐시 및 Retry-After 기반 처리가 필요하다.\n\n`+
`## 3. 우선순위 2 — 문장 후보 예산을 잡음·무관한 페이지가 소모\n\n문장 선택 보류 ${held.length}건 전부 후보 24개 제한에 도달했고, ${l.heldWithBudgetOmission}건 전부 추가 후보가 생략됐다. 전체 미생성 중 후보 예산 생략은 ${s.withCandidateBudgetOmission}건이다. 생략됐다는 사실만으로 그 안에 정답 근거가 있었다고 단정하지 않는다.\n\n`+
`저장 후보에서 목차 링크·단독 이미지·단독 절 제목·정부 사이트 공통 배너처럼 명확한 비본문 구조 45개를 13문항에서 확인했다. 이 45개 모두 현재 품질 검사에서는 차단 사유가 없었다. 진단용 구조 태그이며 새 운영 필터나 사실 정답으로 적용하지 않았다.\n\n`+
`R001 일식 검색에는 목차·이미지와 송시열 문서가, R061 금속·자석 질문에는 유튜브 문서가, R080 개미 분류 질문에는 소설가·금융 기사·학살 사건 문서가 후보로 들어왔다. 페이지 다양성을 보장하더라도 관련성이 낮은 페이지까지 동일한 예산을 배정하면 핵심 본문이 밀릴 수 있다.\n\n`+
`개선 방향: 본문/배너/목차/각주/제목을 구조로 구분하고, 대상·속성 관련성이 확인된 페이지에만 후보 예산을 준다. 같은 의미의 중첩 구간을 정리하고 질문 대상 정의·요청 속성의 본문을 보존한다. 한편 실제 사실 문장에서 ‘공유’ 같은 단어만 보고 삭제하거나, 삭제 전후 문장을 이어 새 근거로 만드는 방식은 피한다.\n\n`+
`## 4. 우선순위 3 — 검색 질문을 줄이는 과정에서 중요한 속성이 사라짐\n\nclassification 검색어는 질문의 focus_terms 대신 discovery_context와 ‘분류’를 쓴다. 잘못 제시된 경쟁 분류를 그대로 검색하지 않으려는 목적이지만, 요청 속성까지 사라지는 문제가 있다. R054의 ‘산소·연소·연료’ 질문이 ‘산소 분류 공식 원문’으로, R061의 ‘금속·자석’ 질문이 ‘금속 분류 공식 원문’으로, R037의 ‘이끼·번식’ 질문이 ‘이끼 분류 공식 원문’으로 검색됐다.\n\n`+
`반대 방향의 문제도 있다. R030에서는 질문이 제안한 ‘64비트’가 숫자 조건 보존 규칙에 의해 검색어에 남았다. 계산에 필요한 조건과 검증 대상인 제안 수치를 구분하지 못하면 잘못된 전제의 표현을 검색·순위화에 과하게 반영할 수 있다.\n\n`+
`개선 방향: 질문을 대상·요청 속성·제안 답·계산 조건·사건·수식 범위로 나눠 검색한다. 질문별 정답 사전이나 ID별 분기는 만들지 않는다. 일반 검색 경로로 돌아간 R021은 거절 사유가 넓게 묶여 있어 단계별 상세 감사 로그도 보강해야 한다.\n\n`+
`## 5. 우선순위 4 — 관련 내용은 있으나 출처를 자동 승인할 수 없음\n\n최종 출처 정책 차단 5건은 R004, R026, R030, R039, R063이다. 의미 선택은 됐지만 블로그·카페·이용자 기고 등 일반 웹 자료라 source_tier 0으로 제외했다. 이것은 ‘내용이 거짓’이라는 판정이 아니다. 이 5건은 위의 25건 오류 차단 표시에도 포함된다.\n\n`+
`현재 도메인 분류는 제한된 목록/접미사에 의존한다. 로컬 함수 확인상 rfc-editor.org, ietf.org, ittf.com도 web/tier0으로 분류된다. 이는 해당 웹사이트를 새로 열어 검증한 결과가 아니라 현재 코드가 도메인을 어떻게 취급하는지에 대한 검사다. ‘신뢰할 수 있는 기관 원문’을 찾으려 해도 알려진 목록 밖의 기관은 자동 승인되지 않을 수 있다.\n\n`+
`개선 방향: 검증 가능한 발행 주체·기관 원문 등록/메타데이터·교차 출처 확인으로 출처 범위를 확장한다. .org 전체를 신뢰하거나 블로그를 자동 승인하는 방식은 피한다. 영어 본문·표·규격 자료의 안전한 처리도 필요하다. R088은 저장된 후보가 0개이고 외국어 구간 거절이 8회라, 모델을 부르기 전 언어/원문 처리 단계에서 막혔다.\n\n`+
`## 6. 별도 확인 — R069 밤무지개 ‘출처 충돌’은 오판 의심\n\n두 입력은 같은 MBC 기사 URL이고, 짧은 71자 구간이 긴 527자 구간에 그대로 포함된다. 짧은 입력에는 질문형 도입부와 방송 키워드 소개가 들어 있다. 저장된 NLI는 정방향 모순 약 99.5%, 역방향 모순 약 94.5%로 판단했다. 이 수치는 모델 출력 확률이지 ‘실제로 자료가 충돌할 확률’이 아니다.\n\n`+
`내용 검토상 독립 출처의 상반된 사실을 비교한 실험으로 보기 어렵다. 질문형/메타 문장과 중첩 원문을 비교한 입력 구성 및 모델 오판을 먼저 점검해야 한다. 다만 저장된 판정을 사람이 임의로 지지로 바꾸거나 이번 평가셋을 수정하지 않았다.\n\n`+
`개선 방향: 질문형 도입부·메타 문장과 사실 진술을 구별하고, 중첩된 같은 출처 구간을 독립 자료처럼 세지 않는다. 사건·대상·시점·동일 속성이 맞는 원자 주장끼리 비교하고, 고확률이라도 입력이 부적절한 경우에는 모델 모순과 실제 출처 충돌을 분리해 표시한다.\n\n`+
`## 7. 이전 v22 대비 감소와 해석 한계\n\n이전 답변이 이번에 미생성이 된 20문항 중 ${lostBlocked.length}문항이 외부 오류 차단 표시와 겹친다. 서로 원인이 중첩될 수 있고 검색 결과·실행 시점·질문 분석·본문 선택도 달라졌으므로 코드 변경만의 인과 효과로 단정하지 않는다. 현재 데이터로 80건 자동처리 회복을 보장할 수도 없다.\n\n`+
`미생성 중 13건에는 LLM 사전 지식 기반의 미검증 참고 설명이 별도로 저장돼 있다. 이 설명은 검증된 최종 답변이나 근거가 아니어서 ‘답변 생성 61건’에 더하지 않는다.\n\n`+
`지금 진행 중인 A 검수의 질문·답변·근거·NLI 쌍은 동결한다. 개선을 구현한다면 다음 버전으로 분리하고, 검색/코드 로컬 회귀 검사 후 별도 승인된 실제 표본으로 확인해야 한다. 기존 100건을 최신 답변으로 자동 갈아 끼우거나 사람 판정을 옮기지 않는다.\n\n`+
`## 8. 39문항 전체 목록\n\n| ID | 질문 | 최종 관측 단계 | Tavily 본문 | 보완 실행 기록 |\n|---|---|---|---|---|\n${cases}\n\n`+
`## 근거 코드와 재현 자료\n\n- backend/app/graph.py: 직접 근거 채택, infrastructure_blocked, 생성 차단, 라우팅.\n- backend/app/services/web_retrieval.py: 위키백과 하위 요청 예외와 정상 결과 유실.\n- backend/app/services/semantic_selection.py: 품질 검사·페이지별 후보 배정·24개 상한.\n- backend/app/services/passage_quality.py 및 completion_policy.py: 메뉴/본문 처리와 출처 정책.\n- backend/app/services/question_planning.py: 분류 검색어·숫자 조건 보존.\n- backend/app/services/tavily_search.py: 검색 후 선택 URL 본문 추출·일부 본문 보존·도메인 분류.\n- 39건_답변미생성_상세진단.json: 문항별 원래 후보·거절·보완·오류 기록.\n- 로컬_원인재현_결과.json: 네트워크 0회 합성 재현, 비본문 후보 45개, 같은 출처 모순 입력 검사.\n\n`+
`Tavily 가이드는 검색 URL 선택과 본문 추출을 분리해 보는 데 참고했다. 이번 원인은 프로젝트의 실제 코드와 저장 로그로 확인했으며, 제공자 문서만으로 현재 성능이나 회복률을 추정하지 않았다.\n`;
await fs.writeFile(out+'/답변미생성_39건_분석과_개선우선순위.md',text,{flag:'wx'});
await fs.writeFile(out+'/분석_무변경확인.json',JSON.stringify({paidAPICalls:0,productionCodeHashesMatchFrozenPlan:true,
  reviewSHA256:manifest.reviewSHA256,reviewBytesUnchanged:true,diagnosisOnly:true,
  totalNoAnswer:39,answerClaimNLIJudgments:0,lostVsV22:20,lostWithInfrastructureBlock:lostBlocked.length},null,2),{flag:'wx'});
console.log(JSON.stringify({out,paidAPICalls:0,reviewUnchanged:true,productionUnchanged:true,stages:s.stages,lostWithInfrastructureBlock:lostBlocked.length}));
