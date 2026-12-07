import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import {hasGeneratedAnswer} from './lib/no-answer-recovery.mjs';
const run=process.argv[2];
const baseline=process.argv.includes('--baseline');
if(!/^test-results\/pre-review-v20-20261025-[a-z0-9-]+$/.test(run??''))throw new Error('Specify run');
const plan=JSON.parse(await fs.readFile(`${run}/plan-before-inference.json`));
const summary=JSON.parse(await fs.readFile(`${run}/summary.json`));
assert.equal(summary.sameVersion100,true);
const cases=[];const reasons={};const oldStatuses={};const transitions={};
for(const c of plan.cases){
  const fresh=JSON.parse(await fs.readFile(`${run}/${c.id}.json`));
  const old=JSON.parse(await fs.readFile(`test-results/feedback-random-100-v17.1-20261015/${c.id}.json`));
  const coverage=fresh.result.answer_coverage??{};
  const final=coverage.retrieval??[];
  const key=old.result.status+' → '+fresh.result.status;transitions[key]=(transitions[key]??0)+1;
  oldStatuses[old.result.status]=(oldStatuses[old.result.status]??0)+1;
  const reason=hasGeneratedAnswer(fresh)?fresh.result.status==='completed'?'automatic_completed':'answer_needs_review'
    : final.some(r=>r.status==='source_policy_blocked')?'source_policy_blocked'
    : final.some(r=>r.status==='planning_error'||r.status==='selection_error')?'processing_error'
    : fresh.result.status==='abstained'?'unverifiable_closed':'no_direct_evidence';
  reasons[reason]=(reasons[reason]??0)+1;
  cases.push({id:c.id,question:c.question,oldStatus:old.result.status,status:fresh.result.status,
    answer:fresh.result.answer,reason,completionKind:fresh.result.completion_kind,
    stopReason:fresh.result.stop_reason,
    finalRetrieval:final.map(r=>({query:r.query,status:r.status,selected:r.selected})),
    providerErrors:[...new Set(final.flatMap(r=>r.search_diagnostics?.source_errors??[]))]});
}
const out='outputs/pre-review-v20-20261025';await fs.mkdir(out,{recursive:true});
await fs.writeFile(`${out}/100건_실행분석.json`,JSON.stringify({pipelineVersion:plan.health.pipeline_version,
  oldStatuses,newSummary:summary,transitions,reasons,humanAccuracy:null,humanNLIAgreement:null,
  limitations:['Different provider availability, retrieval results and model sampling confound before/after changes.',
    'All questions are development regression, not independent held-out testing.',
    'No accuracy or human/model agreement is measured before actual A review.'],cases},null,2));
const table=Object.entries(summary.statuses).map(([k,v])=>`| ${k} | ${v} |`).join('\n');
let text=`# 검수 전 개선 및 100건 실행 결과\n\n버전: ${plan.health.pipeline_version}\n\n`+
`## 구현한 개선\n\n`+
`- 같은 대상이라도 발표/출생, 가입/설립, 출범/해체 등 서로 다른 사건은 NLI 비교 전에 제외. 같은 사건의 다른 날짜 반박은 유지.\n`+
`- 추가 검색 결과가 의미 관련성 검사를 우회하던 경로를 통합. 질문 문맥을 상대 대상 식별에만 사용.\n`+
`- 질문 행위자와 관계 대상, 사건 및 주어진 규격 보존. 긴 단일 사건 문장의 날짜를 단순 문자 거리만으로 버리지 않음.\n`+
`- 표 머리글 없는 행과 위키 관리·분류 정보를 본문 판정에서 분리. 표와 본문이 섞인 자료는 본문까지 일괄 폐기하지 않음.\n`+
`- 생성·수정 문장에 기관명과 사건명 유지 요청. 주장 분해가 원답변 밖 숫자·부정·문장을 만들면 원문 문장 분리로 대체.\n`+
`- 주장별 검색 사용량·오류 진단을 기록. 내부 API 실패 후 반복 호출 중단. 기존 출처 기준 및 .8 확정 임계값 유지.\n`+
`- 검수 화면에 입력 버전과 다음 미검수 이동 추가. 원래 사람 판정·기존 백업은 변경하지 않음.\n\n`+
`이번 변경은 NLI 모델 가중치의 재학습이 아니라 검색·비교 입력·검증 정책 개선이다. 모델 자체의 일반 정확도가 상승했다고 주장하지 않는다. Tavily 가이드의 원문 추출·관련성 확인 원칙에 따라 추가 검색도 같은 입력 검사를 거친다.\n\n`+
`## 검증\n\n백엔드 500개 통과 / 5개 건너뜀, 검수·지표 Node 테스트 26개 통과, TypeScript 검사 통과. 격리된 브라우저 검수 테스트 통과(API 호출 0, 새 사람 판정 0).\n\n`+
`예비 v20: 정상 4건 완료 / 실패 4건 미생성. 과도한 본문 제외 및 행위자 누락을 보완한 v20.1 예비: 완료 5 / 검수 필요 1 / 미생성 2. 허블 사례는 출생 문장을 반박에서 제외하고 발표 원문으로 완료. OECD는 서명일과 가입일의 구분이 남아 자동 확정하지 않음.\n\n`+
`## 동일 버전 100건\n\n| 시스템 상태 | 건수 |\n|---|---:|\n${table}\n\n`+
`사실 주장 답변 생성 ${summary.withAnswer}/100. DB 응답 일치 ${summary.savedMatches}/100. 동일 버전 예비 ${summary.seededSameVersion}건은 입력·코드 해시 검증 후 재사용했다. 중단 시점의 ${summary.recoveredFromDatabase??0}건은 DB에 이미 저장된 결과를 GET으로 복구해 중복 유료 요청을 피했다. 이들의 HTTP 200은 복구 GET의 응답이며 원래 POST의 관측 응답을 뜻하지 않는다. 연결 오류 등 실패 시도 ${summary.archivedFailedAttempts??0}건은 failed-attempts에 별도 보존한다. 최종 100건과 총 요청 시도 수는 동일하지 않을 수 있다. 질문 100개는 공백·문장부호 정규화 기준 중복 없음. 주제가 모두 통계적으로 독립된 100개 지식이라는 뜻은 아니다.\n\n`+
`이 수치는 실행 상태이지 정확도가 아니다. 사람 A 판정과 NLI 일치율은 아직 미측정이다. 기존 v17.1은 ${JSON.stringify(oldStatuses)}이지만, 그때와 API 가용성·검색 결과·LLM 출력 조건이 달라 차이를 코드 단독 효과로 해석할 수 없다.\n\n`+
`## 최종 검수 방법\n\n`+
`다운로드 폴더의 GroundCheck_A_최종검수준비_100문항_v20_20261025.json 하나를 A 블라인드 검수에서 불러온다. 기존 검수는 먼저 JSON 백업 후, 입력 버전이 다른 새 파일은 ‘현재 검수를 보존하며 합치기’를 해제하고 명시적으로 교체한다. 기존 백업은 그대로 보관한다.\n\n`+
`100문항의 답변 적절성·질문 충족·이유를 판정한다. 최대 30문항은 상세 NLI 검수 모드를 미리 선택해 두되 판정 값은 전부 공란이다. 사례 ID 해시로 고르며 예측 라벨로 선택하지 않는다. 상세 문항의 모든 기록된 쌍을 유지한다. 모드 변경은 가능하나, 간단 검수만 한 사례는 NLI 일치율 분모에 포함되지 않는다. 비교 입력 자체가 없는 사례는 답변 수준만 검수한다.\n\n`+
`실제 검수 백업을 받은 뒤 tests/summarize-pre-review-v20-a.mjs로 원문 버전을 대조하고 A 판정과의 일치표·불일치 목록·사건/수치/부정/분류별 집계를 계산할 수 있다. 유형은 질문 표현에 따른 중복 가능한 추정 분류이며 오판 원인을 자동 확정하지 않는다. 미검수는 분모에서 제외한다.\n\n`+
`## 남은 한계\n\n모든 질문을 자동 완료하도록 만들지는 않았다. 직접 근거 미확보, 미등록 출처의 신뢰 검증, 표의 사건별 열 대응, 서로 다른 표기·부정·수치에서의 NLI 오판은 남는다. 외부 GDELT 경로 장애도 다른 검색 경로와 구분해 기록한다. 근거 없이 보류를 지지로 바꾸지 않는다. 80% 목표나 정답률은 사람 검수 전에 달성했다고 보고하지 않는다.\n\n`+
`이번 100건은 이미 개발에 사용한 회귀셋이며 독립 블라인드 시험이 아니다. A 1인 검수의 편향·불확실성도 명시해야 한다. 최종 검수 도중에는 이 버전과 답변을 고정하고, 이후 수정은 새 버전/새 실험으로 분리한다.\n\n`+
`원본 실행: ${run}. 상세 사건별 결과: 100건_실행분석.json. 실제 청구액·Gemini 토큰 비용은 이 보고서로 확정하지 않는다.\n`;
if(baseline){
  text=text.split('## 최종 검수 방법')[0]+'## 비교 기준 자료 안내\n\n이 결과는 추가 개선판과 비교할 개발 회귀 기준 자료입니다. 최종 A 검수 파일은 아직 배포하지 않았습니다. 다음 코드 버전과 실제 API 검증이 끝나면 검수 입력을 별도로 고정합니다. 지금 이 자료로 100건 최종 검수를 시작하지 마세요.\n\n정답률·사람/NLI 일치율은 미측정이며 코드 변경과 API 가용성·검색 결과 변화의 효과를 분리한 실험도 아닙니다.\n';
}
await fs.writeFile(`${out}/${baseline?'v20_1_100건_비교기준보고서.md':'검수전_개선결과_안내.md'}`,text);
console.log(JSON.stringify({oldStatuses,statuses:summary.statuses,withAnswer:summary.withAnswer,reasons,accuracy:'unmeasured'}));
