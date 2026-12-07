// Local analysis only. Never sends a question, expected label, or review to an API.
import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import {hasGeneratedAnswer} from './lib/no-answer-recovery.mjs';
import {questionPatterns} from '../app/lib/reviewPatterns.ts';
const variant=process.env.LIVE_VARIANT??'v22';
assert.equal(variant,'v22');
const run=`test-results/pre-review-${variant}-20261025-full`;
const out=`outputs/pre-review-${variant}-20261025`;
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const plan=await read(run+'/plan-before-inference.json'),summary=await read(run+'/summary.json');
assert.equal(summary.sameVersion100,true);assert.equal(plan.cases.length,100);
const seal=await read(out+'/동일버전_확인.json');assert.equal(seal.recordsHashChecked,100);
assert.equal(seal.runtimeMatchesWorkspaceAndPlan,true);
const finalUI=await read(`test-results/pre-review-${variant}-final-ui/result.json`);
assert.equal(finalUI.passed,true);assert.equal(finalUI.apiCalls,0);
const baselineDir='test-results/pre-review-v20-20261025-full-v20-1';
const baseline=await read(baselineDir+'/summary.json');
const reasons={},transitions={},patterns={},cases=[];
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
for(const c of plan.cases){
  const bytes=await fs.readFile(`${run}/${c.id}.json`),fresh=JSON.parse(bytes);
  assert.equal(hash(bytes),summary.recordHashes[c.id]);
  assert.equal(fresh.result.pipeline_version,plan.health.pipeline_version);
  assert.equal(fresh.question,c.question);assert.equal(fresh.savedAnswerMatches,true);
  const old=await read(`${baselineDir}/${c.id}.json`);assert.equal(old.question,c.question);
  const result=fresh.result,coverage=result.answer_coverage??{},retrieval=coverage.retrieval??[];
  const hasAnswer=hasGeneratedAnswer(fresh);
  const reason=hasAnswer?(result.status==='completed'?'automatic_completed':'answer_needs_review')
    :retrieval.some(r=>r.status==='planning_error'||r.status==='selection_error')?'processing_error'
    :retrieval.some(r=>r.status==='source_policy_blocked')?'source_policy_blocked'
    :retrieval.some(r=>r.semantic_relevance?.status==='held')?'semantic_evidence_held'
    :'no_direct_evidence';
  reasons[reason]=(reasons[reason]??0)+1;
  const transition=old.result.status+' → '+result.status;
  transitions[transition]=(transitions[transition]??0)+1;
  for(const tag of questionPatterns(c.question)){
    const g=patterns[tag]??={questions:0,completed:0,needs_review:0,no_claims:0,other:0};
    g.questions++;if(result.status in g)g[result.status]++;else g.other++;
  }
  const verdicts=result.verdicts??[];
  cases.push({id:c.id,question:c.question,patterns:questionPatterns(c.question),
    oldStatus:old.result.status,oldAnswer:old.result.answer,status:result.status,answer:result.answer,hasGeneratedAnswer:hasAnswer,
    changedAnswer:old.result.answer!==result.answer,reason,coverage:coverage.status,
    coverageIssues:coverage.issues??[],stopReason:result.stop_reason,
    finalRetrieval:retrieval.map(r=>({query:r.query,status:r.status,selected:r.selected,candidates:r.candidates,
      semanticRelevance:r.semantic_relevance,
      providerErrors:r.search_diagnostics?.source_errors??[]})),
    verdicts:verdicts.map(v=>({claim:v.claim,label:v.label,verificationMethod:v.verification_method,
      sources:(v.comparison_items??[]).map(x=>({source:x.evidence?.source,url:x.evidence?.source_url}))}))});
}
await fs.mkdir(out,{recursive:true});
const analysis={pipelineVersion:plan.health.pipeline_version,codeFingerprint:plan.codeFingerprint,run,
  summary,seal,finalUI,baseline:{run:baselineDir,summary:baseline},transitions,reasons,patterns,cases,
  humanAccuracy:null,humanNLIAgreement:null,humanGoldAdded:0,
  limitations:['Development regression set, not independent held-out testing.',
    'Availability, query plans, source contents and stochastic model outputs confound before/after comparison.',
    'System completion is not factual accuracy. Detailed NLI sample agreement is not whole-set model accuracy.',
    'Failure categories are final-stage log descriptions, not independently adjudicated root causes.']};
await fs.writeFile(out+'/100건_실행분석.json',JSON.stringify(analysis,null,2),{flag:'wx'});
const statusRow=(label,key)=>`| ${label} | ${baseline.statuses[key]??0} | ${summary.statuses[key]??0} | ${(summary.statuses[key]??0)-(baseline.statuses[key]??0)} |`;
const transitionRows=Object.entries(transitions).map(([k,v])=>`| ${k} | ${v} |`).join('\n');
const reasonNames={source_policy_blocked:'출처 신뢰 정책에서 제한',semantic_evidence_held:'의미 관련성·원문 적격성 단계에서 보류',no_direct_evidence:'질문에 직접 대응하는 근거 미확보',processing_error:'계획·선별 처리 오류'};
const pending=cases.filter(c=>!c.hasGeneratedAnswer);
const recovered=cases.filter(c=>c.oldStatus==='no_claims'&&c.hasGeneratedAnswer).length;
const lost=cases.filter(c=>c.oldStatus!=='no_claims'&&!c.hasGeneratedAnswer).length;
const pendingRows=pending.map(c=>`| ${c.id} | ${c.question} | ${reasonNames[c.reason]??c.reason} |`).join('\n');
const examples=[...cases.filter(c=>c.oldStatus==='no_claims'&&c.status==='completed').slice(0,2),
  ...cases.filter(c=>c.oldStatus==='needs_review'&&c.status==='completed').slice(0,2),
  ...cases.filter(c=>c.oldStatus==='completed'&&c.status!=='completed').slice(0,2)];
const exampleText=examples.map(c=>`### ${c.id}: ${c.question}\n\n이전(${c.oldStatus}): ${c.oldAnswer}\n\n현재(${c.status}): ${c.answer}\n`).join('\n');
const name=`GroundCheck_A_최종검수_100문항_${variant}_20261025.json`;
const text=`# 최종 검수 전 개선 및 100건 실행 결과\n\n`+
`버전: ${plan.health.pipeline_version}\n\n`+
`## 1. 이번에 개선한 부분\n\n`+
`- 사건 구분: 같은 인물·기관이 등장해도 출생/발표, 가입/설립, 출범/해체 등 다른 사건은 직접 비교에서 제외한다. 같은 사건의 반대 날짜·명시적 부정은 의미 관련성 검사를 거쳐 NLI에 전달한다.\n`+
`- 입력 보존: 긴 문장의 날짜를 문자 거리만으로 버리지 않으며, 주장 분해가 원답변 밖 숫자나 부정을 만들면 실제 답변 문장으로 대체한다.\n`+
`- 검색 경로 통일: 추가 검색 결과도 최초 검색과 동일한 관련성 선별을 거친다. 질문의 행위자·관계·주어진 단위를 보존한다.\n`+
`- 후보 누락 보완: 같은 페이지의 여러 문단이 후보 예산을 독점하지 않도록 묶는다. 질문이 연도·수량을 요구할 때 해당 형식과 사건을 함께 포함한 원문 구간을 우선한다. 특정 정답 숫자를 우선하지 않는다.\n`+
`- 원문 보존: Tavily 검색 요약이나 AI 답변 대신 선별한 URL의 본문을 추출해 로컬에서 관련 구간을 고른다. 문장 중간을 잘라 부정어·날짜가 사라지지 않도록 문장 경계를 유지한다. 대형 본문의 제한·절단 여부도 기록한다.\n`+
`- 안전장치 유지: 확정 임계값과 출처 정책을 낮추지 않았다. 출처 미확인·직접 근거 부족을 지지로 강제 전환하지 않는다. NLI 가중치를 재학습한 것은 아니다.\n`+
`- 검수 안정성: 입력 버전 표시, 다음 미검수 이동, 단일 파일 가져오기/내보내기의 생성 시각·내용 보존을 확인한다. 사람 판정은 자동 작성하지 않는다.\n\n`+
`Tavily 연동 가이드의 검색 후 URL 선별→원문 추출 원칙을 적용했다. 일반 사실 질문의 문맥 누락을 줄이기 위해 본문을 받은 뒤 로컬에서 선별한다. 정확도 상승이나 비용 절감이 이 원칙만으로 보장되지는 않는다.\n\n`+
`## 2. 실제 실행 비교\n\n`+
`| 상태 | v20.1 기준 | v22 | 차이(건) |\n|---|---:|---:|---:|\n`+
statusRow('자동처리 완료','completed')+'\n'+statusRow('답변 생성·검수 필요','needs_review')+'\n'+statusRow('사실 주장 답변 미생성','no_claims')+'\n\n'+
`답변 생성 ${summary.withAnswer}/100, DB 저장 응답 일치 ${summary.savedMatches}/100. 이들은 처리율·저장 일관성 지표이지 정답률이 아니다. 사람 A 검수 및 NLI 일치율은 아직 미측정이다.\n\n`+
`기존 미생성 문항 중 ${recovered}건에서 답변을 생성했지만, 기존 답변 문항 중 ${lost}건은 이번에 미생성이 되어 순증만으로 개선을 판단하면 안 된다. 자동처리 건수는 기준보다 감소했고 80% 목표에는 미달했다. 미생성의 최종 로그 분류는 출처 정책 ${reasons.source_policy_blocked??0}건, 의미 관련성·원문 적격성 ${reasons.semantic_evidence_held??0}건, 직접 근거 미확보 ${reasons.no_direct_evidence??0}건이다. 같은 문항의 출처·답변·NLI 입력을 A 검수로 대조한 뒤 다음 개선 방향을 결정한다.\n\n`+
`사이트 전체 기록·성능 리포트에는 과거 버전의 실행도 포함될 수 있다. 발표의 ‘이번 100건’ 수치는 전체 DB 합계가 아니라 이 실행 폴더와 검수셋을 기준으로 집계한다.\n\n`+
`| 상태 이동 | 건수 |\n|---|---:|\n${transitionRows}\n\n`+
`예비 v21 8건은 별도 보존했고 본 실험에 섞지 않았다. v22 예비 8건의 입력·코드·응답 해시를 검증해 재사용한 뒤 같은 버전으로 92건을 실행했다. 이번 승인 범위 누적 검증 요청은 ${summary.totalApprovalScopeSubmissions}회이며, 연결 오류 재시도 ${summary.approvedConnectionRetriesUsed}회가 포함된다. 검증 요청 하나 안에 여러 Gemini·검색 호출이 있을 수 있다. 로그상 확인되는 Tavily 사용량 ${summary.reportedVisibleCredits}크레딧은 불완전한 관측치이며 청구액·전체 토큰 비용이 아니다.\n\n`+
`동일 100개 질문을 비교했지만 API 가용성·검색 결과·질문 계획·LLM 출력도 달라질 수 있어 차이를 코드 단독 효과로 해석하지 않는다. 자동처리 80% 달성 여부와 사실 정확도는 서로 다른 문제다. 질문 문자열은 중복 없지만 주제가 모두 독립인 표본은 아니다.\n\n`+
`### 상태 변화 예시\n\n미생성→완료, 검수 필요→완료, 완료→그 외 상태에서 ID 순으로 최대 2건씩 골랐다. 대표성·정답·할루시네이션 수정 성공을 보장하는 표본이 아니다. 출처와 비교 쌍을 보고 실제 A 검수로 판단해야 한다.\n\n${exampleText}\n`+
`## 3. 답변 미생성 ${pending.length}건의 최종 단계 진단\n\n`+
`| 문항 | 질문 | 로그상 제약 |\n|---|---|---|\n${pendingRows}\n\n`+
`위 분류는 마지막 단계 로그에 따른 기술적 분류다. 검색 실패·표 구조·번역·출처 제한 등이 함께 작용할 수 있으므로 단일 인과나 LLM/NLI의 객관적 오판으로 확정하지 않는다. 전체 경로·선별 사유·출처 URL은 100건_실행분석.json과 원본 실행 기록에 보존했다.\n\n`+
`## 4. 검수 방법\n\n`+
`1. 사이트의 기존 검수를 먼저 JSON으로 백업한다. 기존 파일은 삭제하지 않는다.\n`+
`2. A 블라인드 검수에서 다운로드 폴더의 ${name} 하나를 불러온다. 입력 버전이 다르므로 ‘현재 검수를 보존하며 합치기’를 해제하고 명시적으로 교체한다.\n`+
`3. 100문항의 답변 적절성·질문 충족 여부를 선택한다. 답변 판정 이유·한계는 선택 입력이다. 답변 미생성도 정당한 보류인지, 근거가 있었는데 놓쳤는지 평가한다.\n`+
`4. 실제 NLI 입력이 있는 최대 30문항은 상세 검수로 배정한다. 질문 유형과 ID 해시로 고르며 예측 라벨로 뽑지 않는다. 선택 문항의 모든 기록된 비교 쌍을 유지한다. 나머지는 간단 답변 검수다.\n`+
`5. 완료 뒤 JSON 백업 하나를 전달하면 실제 확정된 A 판정만 집계한다. 기존 판정은 새 답변에 자동 이전하지 않았다.\n\n`+
`NLI의 지지·모순·중립은 주어진 근거와 주장 사이의 관계이다. 사실 정확도와 동일하지 않다. 상세 검수의 일치율은 선택된 비교 쌍에 한정하며 전체 100건이나 일반 한국어 NLI 정확도로 보고하지 않는다. 비교 입력 없음·미검수는 중립으로 채우지 않고 분모에서 제외한다.\n\n`+
`## 5. 검증 및 남은 한계\n\n`+
`로컬 백엔드 530개 통과 / 5개 건너뜀(기존 라이브러리 경고 2개), 화면 산출물·검수·지표 등 Node 테스트 34개 통과, TypeScript 검사 및 프로덕션 빌드 통과. 최종 100건 검수 파일 가져오기·내보내기 동일성, 판정 숨김, 새 사람 판정 0개를 격리 브라우저에서 확인했다(모델/API 호출 0). 검증 기록·성능 리포트 화면은 실제 DB GET 조회로 별도 통과했다. 이 로컬 테스트 수는 실제 모델 정확도 표본 수가 아니다.\n\n`+
`이 100건은 개발 중 노출된 회귀셋이며 독립 비공개 시험이 아니다. 사람 검수자는 A 1인이며 B의 일치나 정답을 가정하지 않는다. 유형별 분류는 질문 표현에 따른 중복 가능한 태그다. NLI 불일치는 원문·범위·번역을 다시 검토해야 하며 곧 객관적 오답이라는 뜻은 아니다.\n\n`+
`출처의 오류, 문서 간 상충, 제목 없는 표, 다국어 근거, 비교급·전칭·수치·부정에서의 모델 한계가 남는다. 최종 검수 중에는 이 코드·답변을 고정하고 추가 개선은 다음 버전으로 분리한다.\n\n`+
`원본 실행: ${run}\n\n동일 버전·실행 종료 시점 코드/이미지/파일 해시 확인: 동일버전_확인.json. 이번 유료 실행 승인 장부는 완료 후 닫았다. 이후 추가 유료 실행은 새 승인 없이는 하지 않는다.\n\n코드 지문: ${plan.codeFingerprint}\n`;
await fs.writeFile(out+'/최종_개선결과_검수안내.md',text,{flag:'wx'});
console.log(JSON.stringify({statuses:summary.statuses,withAnswer:summary.withAnswer,transitions,reasons,humanAccuracy:null}));
