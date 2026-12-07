// Offline export only. Refuses partial, mixed-version or altered runs.
import fs from 'node:fs/promises';
import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {parseSavedCases} from '../app/lib/blindReview.ts';
import {buildFinalReview} from './lib/final-review-cohort.mjs';
import {hasGeneratedAnswer} from './lib/no-answer-recovery.mjs';
const run='test-results/final-v23-1-100-20261026',out='outputs/final-v23-1-100-20261026';
const read=async p=>JSON.parse(await fs.readFile(p,'utf8'));
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
const plan=await read(run+'/plan-before-inference.json'),summary=await read(run+'/summary.json');
assert.equal(plan.pipelineVersion,'question-first-v23-1-domainfix-20261026');
assert.equal(summary.sameVersion100,true);assert.equal(summary.attempted,100);
assert.equal(summary.stopReason,null);assert.equal(summary.previousResultsSeeded,0);
const budget=await read(run+'-approved-budget.json');assert.ok(budget.retired);
assert.equal(budget.events.length,100+summary.connectionRetries);assert.ok(summary.connectionRetries<=2);
let providerRecovery=null;
if(summary.separatelyApprovedProviderRecovery){
  assert.equal(summary.separatelyApprovedProviderRecovery,1);
  const extra=await read(run+'-r057-recovery-budget.json');assert.ok(extra.retired);
  assert.equal(extra.events.length,1);assert.equal(extra.events[0].id,'R057');assert.equal(extra.events[0].retry,false);
  const original=await read(run+'/interruption-before-recovery/R057.json');
  assert.equal(original.result.answer_coverage.question_plan.http_status,402);
  const before=await read(run+'/interruption-before-recovery/summary.json');
  assert.equal(sha(await fs.readFile(run+'/interruption-before-recovery/R057.json')),before.recordHashes.R057);
  providerRecovery={id:'R057',originalFailureHTTP:402,archive:run+'/interruption-before-recovery/R057.json',separatelyApprovedAttempts:1};
}
assert.equal(summary.approvedSubmissions,budget.events.length+(providerRecovery?1:0));
const py='import hashlib,json;from pathlib import Path;print(json.dumps({"backend/"+str(p.relative_to("/app")):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path("/app/app").rglob("*.py")}))';
assert.deepEqual(JSON.parse(execFileSync('docker',['exec','groundcheckai-api-1','python','-c',py],{encoding:'utf8'})),plan.codeHashes);
assert.equal(execFileSync('docker',['inspect','groundcheckai-api-1','--format','{{.Image}}'],{encoding:'utf8'}).trim(),plan.image);
const records=[],baselines={},transitions={},cases=[];
for(const c of plan.cases){
  const bytes=await fs.readFile(`${run}/${c.id}.json`),r=JSON.parse(bytes);
  assert.equal(sha(bytes),summary.recordHashes[c.id]);assert.equal(r.question,c.question);
  assert.equal(r.httpStatus,200);assert.equal(r.savedAnswerMatches,true);
  assert.equal(r.result.pipeline_version,plan.pipelineVersion);records.push(r);
  const profile=r.result.answer_coverage?.execution_profile;assert.ok(profile);
  assert.equal(profile.llm_provider+':'+profile.configured_llm_model,plan.profile.llm);
  assert.equal(profile.nli_mode,plan.profile.nli);assert.equal(profile.configured_nli_model,plan.profile.nliModel);
  const prior={};
  for(const [version,dir]of [['v17.1','feedback-random-100-v17.1-20261015'],['v20.1','pre-review-v20-20261025-full-v20-1'],['v22','pre-review-v22-20261025-full']]){
    const row=await read(`test-results/${dir}/${c.id}.json`);assert.equal(row.question,c.question);
    const b=baselines[version]??={statuses:{},withAnswer:0};
    b.statuses[row.result.status]=(b.statuses[row.result.status]??0)+1;
    const answered=hasGeneratedAnswer(row);if(answered)b.withAnswer++;
    prior[version]={status:row.result.status,hasAnswer:answered,answer:row.result.answer};
  }
  const key=prior.v22.status+' → '+r.result.status;transitions[key]=(transitions[key]??0)+1;
  const coverage=r.result.answer_coverage??{},retrieval=coverage.retrieval??[],answered=hasGeneratedAnswer(r);
  const sourceErrors=retrieval.flatMap(x=>x.search_diagnostics?.source_errors??[]);
  cases.push({id:c.id,question:c.question,prior,current:{status:r.result.status,answer:r.result.answer,
    hasAnswer:answered,answerDelivery:coverage.answer_delivery,answerProvenance:coverage.answer_provenance,
    retrievalStatus:coverage.retrieval_status,sourceErrors,
    retrieval:retrieval.map(x=>({query:x.query,status:x.status,semantic:x.semantic_relevance,selected:x.selected,
      sourceErrors:x.search_diagnostics?.source_errors??[]})),
    sourceURLs:[...new Set((r.result.question_evidence??[]).map(e=>e.source_url).filter(Boolean))]}});
}
const raw=await parseSavedCases(records),{session,selection}=await buildFinalReview(raw);
assert.equal(session.cases.length,100);
const bytes=JSON.stringify(session,null,2),name='GroundCheck_A_v23_1_최종100문항_20261026.json';
const detailedCases=session.cases.filter(c=>c.pairs.length).length;
const pairCount=session.cases.reduce((n,c)=>n+c.pairs.length,0);
const excludedPairs=selection.reduce((n,c)=>n+c.excludedPairs.length,0);
const answeredWithoutNLIPair=cases.filter(c=>c.current.hasAnswer&&!session.cases.find(r=>r.id===c.id).pairs.length).map(c=>c.id);
const noInputInsufficientClaims=records.reduce((n,r)=>n+(r.result.verdicts??[]).filter(v=>v.verification_method==='insufficient_evidence'&&!(v.comparison_items??[]).length&&!(v.relation_checks??[]).length&&!v.evidence?.text).length,0);
const unpairedInsufficientClaimCounts=Object.fromEntries(records.map(r=>[r.id,(r.result.verdicts??[]).filter(v=>v.verification_method==='insufficient_evidence'&&!(v.comparison_items??[]).length&&!(v.relation_checks??[]).length&&!v.evidence?.text).length]).filter(([,n])=>n));
const actualFinalRelationChecks=records.reduce((n,r)=>n+(r.result.verdicts??[]).reduce((m,v)=>m+(v.relation_checks??[]).length,0),0);
assert.equal(actualFinalRelationChecks,pairCount,'Every final model check must be linked to the review cohort; do not silently drop checks');
assert.ok(Object.values(session.reviews).every(r=>r.adequacy===''&&r.coverage===''&&!r.reason&&!r.lockedAt&&!r.revealedAt&&Object.keys(r.pairs).length===0));
const oldHuman='C:/Users/doris/Downloads/groundcheck-A-blind-review (3).json';
assert.equal(sha(await fs.readFile(oldHuman)),sha(await fs.readFile('outputs/review-A-20261025-upload3/A_첨부원본_보존.json')));
const recovered=cases.filter(c=>!c.prior.v22.hasAnswer&&c.current.hasAnswer).map(c=>c.id);
const lost=cases.filter(c=>c.prior.v22.hasAnswer&&!c.current.hasAnswer).map(c=>c.id);
const diagnostics={sourceErrorCases:{},noAnswerStages:{},noAnswerWithInfrastructureBlock:[]};
for(let i=0;i<cases.length;i++){
  const c=cases[i],retrieval=records[i].result.answer_coverage?.retrieval??[];
  for(const error of new Set(c.current.sourceErrors))diagnostics.sourceErrorCases[error]=(diagnostics.sourceErrorCases[error]??0)+1;
  if(c.current.hasAnswer)continue;
  const stage=retrieval.some(x=>x.status==='conflict')?'source_conflict':
    retrieval.some(x=>x.status==='source_policy_blocked')?'source_policy_blocked':
    retrieval.some(x=>x.status==='search_error')?'search_error':
    retrieval.some(x=>x.semantic_relevance?.status==='held')?'semantic_selection_held':'no_direct_evidence';
  diagnostics.noAnswerStages[stage]=(diagnostics.noAnswerStages[stage]??0)+1;
  if(retrieval.some(x=>x.infrastructure_blocked))diagnostics.noAnswerWithInfrastructureBlock.push(c.id);
}
const manifest={pipelineVersion:plan.pipelineVersion,questionCount:100,reviewSHA256:sha(bytes),
  run,codeFingerprint:plan.codeFingerprint,sourceRecordHashes:summary.recordHashes,humanLabelsAdded:0,
  independentBlindTest:false,datasetUse:'development_regression',
  protocol:'A rates all 100 answers; detailed review includes every valid NLI prediction with verified input snapshot, regardless of predicted label. No-answer is not neutral.',
  detailedCases,answerOnlyCases:100-detailedCases,pairCount,excludedPairs,selection,providerRecovery,answeredWithoutNLIPair,noInputInsufficientClaims,unpairedInsufficientClaimCounts,actualFinalRelationChecks};
const analysis={createdAt:new Date().toISOString(),pipelineVersion:plan.pipelineVersion,summary,baselines,
  transitions,recovered,lost,diagnostics,detailedCases,pairCount,excludedPairs,cases,providerRecovery,answeredWithoutNLIPair,noInputInsufficientClaims,unpairedInsufficientClaimCounts,actualFinalRelationChecks,
  humanAccuracy:null,humanNLIAgreement:null,humanLabelsTransferred:0,oldHumanReviewUnchanged:true};
await fs.mkdir(out,{recursive:true});
await fs.writeFile(out+'/'+name,bytes,{flag:'wx'});
await fs.writeFile('C:/Users/doris/Downloads/'+name,bytes,{flag:'wx'});
await fs.writeFile(out+'/검수셋_명세.json',JSON.stringify(manifest,null,2),{flag:'wx'});
await fs.writeFile(out+'/100건_실행분석.json',JSON.stringify(analysis,null,2),{flag:'wx'});
const label={completed:'자동처리',needs_review:'검수 필요',no_claims:'답변 미생성'};
const rows=['completed','needs_review','no_claims'].map(k=>`| ${label[k]} | ${baselines['v17.1'].statuses[k]??0} | ${baselines['v20.1'].statuses[k]??0} | ${baselines.v22.statuses[k]??0} | ${summary.statuses[k]??0} |`).join('\n');
const text=`# v23.1 최종 100건 실행 및 A 검수 안내\n\n`+
`질문 100개를 실행 전에 고정하고 같은 코드 버전으로 새로 실행했다. 기존 결과를 새 결과에 섞거나 기존 사람 판정을 옮기지 않았다. 승인 범위 검증 요청 ${summary.approvedSubmissions}회, 연결 오류 재시도 ${summary.connectionRetries}회, DB 저장 답변 일치 ${summary.savedMatches}/100. 요청 한 건 안에서 여러 Gemini·Tavily 호출이 발생할 수 있다.\n\n`+
(providerRecovery?`Gemini 402로 중단된 뒤 같은 코드·이미지·모델 설정을 확인하고 재개했다. 성공적으로 저장된 56건은 다시 호출하지 않고 유지했다. R057의 최초 API 실패는 별도 보존하고, 추가 승인 1회로 재실행했다. 따라서 문항은 100개지만 최초 실패를 포함한 검증 요청은 최소 101회다. 결제 복구 전후 및 외부 검색 가용성 차이가 있어 단일 시점의 실험으로 해석하지 않는다.\n\n`:'')+
`## 1. 실제 처리 결과\n\n| 상태 | v17.1 | v20.1 | v22 | v23.1 |\n|---|---:|---:|---:|---:|\n${rows}\n\n`+
`사실 주장 답변 생성: ${summary.withAnswer}/100. v22 대비 답변 생성 회복 ${recovered.length}건(${recovered.join(', ')||'없음'}), 미생성 전환 ${lost.length}건(${lost.join(', ')||'없음'}). 자동처리율은 정답률이 아니다. 사람 평가 전이므로 사실 정확도·사람/NLI 일치율은 아직 미측정이다.\n\n`+
`답변 미생성의 최종 관측 단계: ${Object.entries(diagnostics.noAnswerStages).map(([k,v])=>k+' '+v+'건').join(', ')}. 이 중 외부 서비스 오류 차단 표시 ${diagnostics.noAnswerWithInfrastructureBlock.length}건이다. 이는 로그의 단계 분류이지 단일 원인 확정이 아니다. 외부 제공자별 오류가 기록된 문항 수: ${Object.entries(diagnostics.sourceErrorCases).map(([k,v])=>k+' '+v+'건').join(', ')}. 다른 정상 출처로 답변한 문항도 포함하므로 제공자 오류 개수를 미생성 개수와 같게 취급하지 않는다.\n\n`+
`## 2. 이제 할 일\n\n1. 기존 검수 JSON을 먼저 백업한다.\n2. ‘현재 검수를 보존하며 합치기’를 해제한 뒤 검수 화면에서 ${name} 파일 하나를 불러온다. 옛 입력과 합치지 않는다. 새 100건이며 사람 판정은 공란이다.\n3. 100개 질문 각각에 답변 적절성·질문 충족도를 입력한다. 답변 수준 이유는 선택 사항이다. 답변이 없으면 미생성 상태를 평가하며 중립으로 대신 채우지 않는다.\n4. 실제 NLI 판정이 있는 ${detailedCases}문항은 상세 검수 기본값이다. 전체 ${pairCount}개 원문–주장 쌍을 보고 지지·모순·중립 또는 검수 불가와 이유를 적는다. 질문 100개가 NLI 쌍 100개라는 뜻은 아니다. 근거에 없는 내용은 보통 중립이며, 반대 근거가 있어야 모순이다.\n5. 다 작성한 뒤 완료한 초안을 일괄 확정하고 검수 JSON 하나를 백업해 전달한다. 답변 평가만 하려고 간단 검수로 바꾸면 해당 문항은 NLI 비교에서 빠진다.\n\n`+
`NLI는 원문에서 주장이 도출되면 지지, 주장의 반대가 도출되면 모순, 어느 쪽도 도출되지 않으면 중립으로 평가한다. 원문 자체가 사실과 다르더라도 그 원문과 같은 주장은 NLI 관계상 지지일 수 있다. 출처 신뢰도·답변의 현실 사실성·질문 만족도는 답변 평가에서 별도로 판단한다. 수치의 단위, 시점과 사건, 부정·전칭 범위를 유지해 비교한다.\n\n`+
`구성된 원문–주장 쌍 중 정상 모델 확률·입력 원문 해시가 확인되지 않아 제외한 쌍은 ${excludedPairs}개다. 제외 ID·사유 및 원본/검수 입력 지문은 검수셋_명세.json에 보존했다. 지지/모순/중립 예측값에 따라 선택하지 않았다. 검수 파일 생성 과정에서 실행 기록을 수정하지 않았다. NLI 쌍이 없는 ${100-detailedCases}문항도 답변 평가는 수행한다.\n\n`+
`답변은 있지만 실제 NLI 입력 쌍이 하나도 없는 문항은 ${answeredWithoutNLIPair.length}개(${answeredWithoutNLIPair.join(', ')||'없음'})다. 전체 기록에서 원문 부재로 insufficient_evidence가 된 주장 ${noInputInsufficientClaims}개(${Object.entries(unpairedInsufficientClaimCounts).map(([id,n])=>id+' '+n+'개').join(', ')})는 실제 모델 중립으로 집계하지 않는다. 쌍 자체가 없으므로 앞의 ‘제외 쌍’ 개수와 별개이며, 사람/NLI 일치율 분모에 넣지 않는다. 한 문항에 실제 NLI 쌍과 근거 없는 주장이 함께 있을 수도 있다.\n\n`+
`## 3. 최종 보고 지표\n\n- 시스템: 자동처리/검수 필요/미생성 각각 전체 100건 분모.\n- A 답변 평가: 전체 100건 및 답변 생성·자동처리 조건부 적절성, 질문 충족도 별도 보고.\n- NLI 관계 일치율: 실제 상세 검수된 유효 쌍 중 A와 모델이 같은 쌍 / 비교 가능한 쌍. 검수 불가·미측정·미검수는 분모에서 제외하고 개수를 공개.\n- 혼동행렬과 유형별 불일치: 사건·수치·부정·분류 등 중복 태그를 허용하며, 유형 개수 합이 100일 필요는 없다. 불일치를 즉시 모델 오답으로 단정하지 말고 원문을 재확인.\n\n`+
`A 한 명의 개발 회귀 평가이며 독립적인 다인 정답셋이나 비공개 테스트가 아니다. 이미 개선에 사용한 질문이므로 일반 성능으로 과장하지 않는다. 검색 원문 가용성·LLM 출력 변동도 전후 차이에 영향을 준다. 기존 A 검수는 옛 답변에 대한 것으로 새 결과와 직접 대조할 수 없다.\n\n`+
`로그에 보이는 검색 사용량 ${summary.reportedVisibleCredits}크레딧은 불완전하고 Gemini 비용을 포함하지 않아 최종 청구액이 아니다. 유료 실행 장부는 종료했다.\n\n코드 버전: ${plan.pipelineVersion}\n\n코드 지문: ${plan.codeFingerprint}\n`;
await fs.writeFile(out+'/100건_실행결과와_검수안내.md',text,{flag:'wx'});
console.log(JSON.stringify({out,statuses:summary.statuses,withAnswer:summary.withAnswer,detailedCases,pairCount,excludedPairs,recovered:recovered.length,lost:lost.length,humanLabelsAdded:0}));
